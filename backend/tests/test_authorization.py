import asyncio
import uuid

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import require_organization_membership, require_workspace_access
from app.db.models import Organization, OrganizationMembership, User, Workspace
from app.services.auth import create_access_token, hash_password
from tests.database import bind_database


def _setup_data(engine):
    async def run():
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            org1 = Organization(name="Org1", slug="org1")
            org2 = Organization(name="Org2", slug="org2")
            s.add_all([org1, org2])
            await s.flush()
            user1 = User(email="u1@x.com", password_hash=hash_password("p"), display_name="U1")
            user2 = User(email="u2@x.com", password_hash=hash_password("p"), display_name="U2")
            s.add_all([user1, user2])
            await s.flush()
            s.add(
                OrganizationMembership(
                    organization_id=org1.id, user_id=user1.id, role="owner", status="active"
                )
            )
            s.add(
                OrganizationMembership(
                    organization_id=org2.id, user_id=user2.id, role="owner", status="active"
                )
            )
            ws1 = Workspace(organization_id=org1.id, workspace_type="general", name="WS1")
            ws2 = Workspace(organization_id=org2.id, workspace_type="general", name="WS2")
            s.add_all([ws1, ws2])
            await s.commit()
            data = {
                "org1": str(org1.id),
                "org2": str(org2.id),
                "user1": str(user1.id),
                "user2": str(user2.id),
                "ws1": str(ws1.id),
                "ws2": str(ws2.id),
                "token1": create_access_token(str(user1.id)),
                "token2": create_access_token(str(user2.id)),
            }
        return data

    return asyncio.run(run())


def _make_app(engine):
    app = FastAPI()

    @app.get("/orgs/{organization_id}")
    async def org_check(organization_id: str, _=Depends(require_organization_membership)):
        return {"ok": True}

    @app.get("/workspaces/{workspace_id}")
    async def ws_check(workspace_id: str, _=Depends(require_workspace_access)):
        return {"ok": True}

    return bind_database(app, engine)


def test_org_membership_authorized(database_engine):
    data = _setup_data(database_engine)
    app = _make_app(database_engine)
    with TestClient(app) as client:
        r = client.get(
            f"/orgs/{data['org1']}", headers={"Authorization": f"Bearer {data['token1']}"}
        )
        assert r.status_code == 200


def test_org_membership_denied(database_engine):
    data = _setup_data(database_engine)
    app = _make_app(database_engine)
    with TestClient(app) as client:
        r = client.get(
            f"/orgs/{data['org1']}", headers={"Authorization": f"Bearer {data['token2']}"}
        )
        assert r.status_code == 403


def test_workspace_authorized(database_engine):
    data = _setup_data(database_engine)
    app = _make_app(database_engine)
    with TestClient(app) as client:
        r = client.get(
            f"/workspaces/{data['ws1']}", headers={"Authorization": f"Bearer {data['token1']}"}
        )
        assert r.status_code == 200


def test_workspace_cross_org_denied(database_engine):
    data = _setup_data(database_engine)
    app = _make_app(database_engine)
    with TestClient(app) as client:
        r = client.get(
            f"/workspaces/{data['ws2']}", headers={"Authorization": f"Bearer {data['token1']}"}
        )
        assert r.status_code == 403


def test_workspace_missing(database_engine):
    data = _setup_data(database_engine)
    app = _make_app(database_engine)
    with TestClient(app) as client:
        r = client.get(
            f"/workspaces/{uuid.uuid4()}", headers={"Authorization": f"Bearer {data['token1']}"}
        )
        assert r.status_code == 404


def test_org_unauthenticated(database_engine):
    data = _setup_data(database_engine)
    app = _make_app(database_engine)
    with TestClient(app) as client:
        r = client.get(f"/orgs/{data['org1']}")
        assert r.status_code == 401


def test_inactive_membership_rejected(database_engine):
    async def run():
        factory = async_sessionmaker(database_engine, expire_on_commit=False)
        async with factory() as s:
            org = Organization(name="OrgX", slug="orgx")
            s.add(org)
            await s.flush()
            user = User(email="ux@x.com", password_hash=hash_password("p"), display_name="UX")
            s.add(user)
            await s.flush()
            s.add(
                OrganizationMembership(
                    organization_id=org.id, user_id=user.id, role="member", status="inactive"
                )
            )
            await s.commit()
            token = create_access_token(str(user.id))
            org_id = str(org.id)
        return token, org_id

    token, org_id = asyncio.run(run())
    app = _make_app(database_engine)
    with TestClient(app) as client:
        r = client.get(f"/orgs/{org_id}", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 403
