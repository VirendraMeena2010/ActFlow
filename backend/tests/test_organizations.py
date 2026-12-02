import asyncio
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.routes.organizations import router as org_router
from app.api.routes.workspaces import router as ws_router
from app.db.models import Organization, OrganizationMembership, User, Workspace, WorkspaceMembership
from app.services.auth import create_access_token, hash_password
from tests.database import bind_database


def _setup_two_orgs(engine):
    async def run():
        n = uuid.uuid4().hex[:8]
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            user_a = User(
                email=f"orga-{n}@x.com", password_hash=hash_password("p"), display_name="A"
            )
            user_b = User(
                email=f"orgb-{n}@x.com", password_hash=hash_password("p"), display_name="B"
            )
            admin_b = User(
                email=f"adminb-{n}@x.com", password_hash=hash_password("p"), display_name="Admin B"
            )
            s.add_all([user_a, user_b, admin_b])
            await s.flush()
            org_a = Organization(name="OrgA", slug=f"orga-{n}")
            org_b = Organization(name="OrgB", slug=f"orgb-{n}")
            s.add_all([org_a, org_b])
            await s.flush()
            s.add(
                OrganizationMembership(
                    organization_id=org_a.id, user_id=user_a.id, role="admin", status="active"
                )
            )
            s.add(
                OrganizationMembership(
                    organization_id=org_b.id, user_id=admin_b.id, role="admin", status="active"
                )
            )
            s.add(
                OrganizationMembership(
                    organization_id=org_a.id, user_id=user_b.id, role="member", status="active"
                )
            )
            s.add(
                OrganizationMembership(
                    organization_id=org_b.id, user_id=user_b.id, role="member", status="active"
                )
            )
            ws_a = Workspace(
                organization_id=org_a.id, workspace_type="general", name="WSA", created_by=user_a.id
            )
            ws_b = Workspace(
                organization_id=org_b.id, workspace_type="general", name="WSB", created_by=user_b.id
            )
            s.add_all([ws_a, ws_b])
            await s.flush()
            # Test setup explicitly assigns the employee; application creation never does.
            s.add_all(
                [
                    WorkspaceMembership(
                        organization_id=org_a.id,
                        workspace_id=ws_a.id,
                        user_id=user_b.id,
                        assigned_by=user_a.id,
                    ),
                    WorkspaceMembership(
                        organization_id=org_b.id,
                        workspace_id=ws_b.id,
                        user_id=user_b.id,
                        assigned_by=admin_b.id,
                    ),
                ]
            )
            await s.commit()
            data = {
                "org_a": str(org_a.id),
                "org_b": str(org_b.id),
                "user_a": str(user_a.id),
                "user_b": str(user_b.id),
                "ws_a": str(ws_a.id),
                "ws_b": str(ws_b.id),
                "token_a": create_access_token(str(user_a.id)),
                "token_b": create_access_token(str(user_b.id)),
            }
        return data

    return asyncio.run(run())


def _app(engine):
    app = FastAPI()
    app.include_router(org_router, prefix="/api/v1")
    app.include_router(ws_router, prefix="/api/v1")
    return bind_database(app, engine)


def test_org_create_and_single_admin_without_employee_assignment(database_engine):
    data = _setup_two_orgs(database_engine)
    app = _app(database_engine)
    with TestClient(app) as client:
        r = client.post(
            "/api/v1/organizations",
            json={"name": "NewOrg", "slug": "neworg"},
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r.status_code == 201
        org_id = r.json()["id"]
        # Admin identity is organization-level, never an employee assignment.
        r2 = client.get(
            f"/api/v1/organizations/{org_id}/members",
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r2.status_code == 200
        assert sum(m["role"] == "admin" for m in r2.json()) == 1
        assert any(m["user_id"] == data["user_a"] and m["role"] == "admin" for m in r2.json())
        access = client.get(
            f"/api/v1/organizations/{org_id}/access",
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert access.status_code == 200 and access.json()["workspace_id"] is None


def test_org_list_scoped(database_engine):
    data = _setup_two_orgs(database_engine)
    app = _app(database_engine)
    with TestClient(app) as client:
        r = client.get(
            "/api/v1/organizations", headers={"Authorization": f"Bearer {data['token_a']}"}
        )
        assert r.status_code == 200
        ids = [o["id"] for o in r.json()]
        assert data["org_a"] in ids
        assert data["org_b"] not in ids


def test_org_get_update(database_engine):
    data = _setup_two_orgs(database_engine)
    app = _app(database_engine)
    with TestClient(app) as client:
        r = client.get(
            f"/api/v1/organizations/{data['org_a']}",
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r.status_code == 200
        r2 = client.patch(
            f"/api/v1/organizations/{data['org_a']}",
            json={"name": "OrgA2"},
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r2.status_code == 200
        assert r2.json()["name"] == "OrgA2"


def test_org_unauthenticated(database_engine):
    data = _setup_two_orgs(database_engine)
    app = _app(database_engine)
    with TestClient(app) as client:
        r = client.get(f"/api/v1/organizations/{data['org_a']}")
        assert r.status_code == 401


def test_member_list_and_add(database_engine):
    data = _setup_two_orgs(database_engine)
    app = _app(database_engine)
    with TestClient(app) as client:
        r = client.get(
            f"/api/v1/organizations/{data['org_a']}/members",
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r.status_code == 200
        # user_b is member of org_a already; adding duplicate should 409
        r2 = client.post(
            f"/api/v1/organizations/{data['org_a']}/members",
            json={"user_id": data["user_b"], "role": "member"},
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r2.status_code == 409


def test_member_permission_restrictions(database_engine):
    data = _setup_two_orgs(database_engine)
    app = _app(database_engine)
    with TestClient(app) as client:
        # user_b is ordinary member of org_a; cannot add member
        r = client.post(
            f"/api/v1/organizations/{data['org_a']}/members",
            json={"user_id": str(uuid.uuid4()), "role": "member"},
            headers={"Authorization": f"Bearer {data['token_b']}"},
        )
        assert r.status_code == 403
        # cannot assign owner
        r2 = client.post(
            f"/api/v1/organizations/{data['org_a']}/members",
            json={"user_id": str(uuid.uuid4()), "role": "owner"},
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r2.status_code == 422


def test_workspace_create_list_get_update(database_engine):
    data = _setup_two_orgs(database_engine)
    app = _app(database_engine)
    with TestClient(app) as client:
        r = client.post(
            f"/api/v1/organizations/{data['org_a']}/workspaces",
            json={"workspace_type": "general", "name": "NewWS"},
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r.status_code == 201
        ws_id = r.json()["id"]
        r2 = client.get(
            f"/api/v1/organizations/{data['org_a']}/workspaces",
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r2.status_code == 200
        assert any(w["id"] == ws_id for w in r2.json())
        r3 = client.get(
            f"/api/v1/organizations/{data['org_a']}/workspaces/{ws_id}",
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r3.status_code == 200
        employee_environment = client.get(
            f"/api/v1/workspaces/{ws_id}", headers={"Authorization": f"Bearer {data['token_a']}"}
        )
        assert employee_environment.status_code == 403
        r4 = client.patch(
            f"/api/v1/workspaces/{ws_id}",
            json={"name": "Renamed"},
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r4.status_code == 200
        assert r4.json()["name"] == "Renamed"


def test_workspace_member_restrictions(database_engine):
    data = _setup_two_orgs(database_engine)
    app = _app(database_engine)
    with TestClient(app) as client:
        # ordinary member cannot create workspace
        r = client.post(
            f"/api/v1/organizations/{data['org_a']}/workspaces",
            json={"workspace_type": "general", "name": "X"},
            headers={"Authorization": f"Bearer {data['token_b']}"},
        )
        assert r.status_code == 403


def test_tenant_isolation(database_engine):
    data = _setup_two_orgs(database_engine)
    app = _app(database_engine)
    with TestClient(app) as client:
        # user_a cannot retrieve org_b
        r = client.get(
            f"/api/v1/organizations/{data['org_b']}",
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r.status_code == 403
        # cannot list org_b workspaces
        r2 = client.get(
            f"/api/v1/organizations/{data['org_b']}/workspaces",
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r2.status_code == 403
        # cannot get org_b workspace
        r3 = client.get(
            f"/api/v1/workspaces/{data['ws_b']}",
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r3.status_code == 403
        # cannot update org_b workspace
        r4 = client.patch(
            f"/api/v1/workspaces/{data['ws_b']}",
            json={"name": "Hacked"},
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r4.status_code == 403
        # cannot add member to org_b
        r5 = client.post(
            f"/api/v1/organizations/{data['org_b']}/members",
            json={"user_id": data["user_a"], "role": "member"},
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r5.status_code == 403


def test_manipulated_ids(database_engine):
    data = _setup_two_orgs(database_engine)
    app = _app(database_engine)
    with TestClient(app) as client:
        fake_org = str(uuid.uuid4())
        r = client.get(
            f"/api/v1/organizations/{fake_org}",
            headers={"Authorization": f"Bearer {data['token_a']}"},
        )
        assert r.status_code in (403, 404)
        fake_ws = str(uuid.uuid4())
        r2 = client.get(
            f"/api/v1/workspaces/{fake_ws}", headers={"Authorization": f"Bearer {data['token_a']}"}
        )
        assert r2.status_code in (403, 404)
