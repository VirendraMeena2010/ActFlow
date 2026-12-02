from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.routes.organizations import invitations_router
from app.api.routes.organizations import router as org_router
from app.db.models import Organization, OrganizationMembership, User
from app.db.models.audit_event import AuditEvent
from app.db.models.invitation import InvitationStatus, OrganizationInvitation
from app.services.audit import hash_invitation_token
from app.services.auth import create_access_token, hash_password
from tests.database import bind_database


def _setup(engine):
    async def run():
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            owner = User(
                email="current-admin@x.com", password_hash=hash_password("p"), display_name="Admin"
            )
            admin = User(
                email="successor@x.com", password_hash=hash_password("p"), display_name="Successor"
            )
            member = User(
                email="member@x.com", password_hash=hash_password("p"), display_name="Member"
            )
            outsider = User(
                email="outsider@x.com", password_hash=hash_password("p"), display_name="Out"
            )
            invitee = User(
                email="invitee@x.com", password_hash=hash_password("p"), display_name="Invitee"
            )
            other_owner = User(
                email="other-owner@x.com", password_hash=hash_password("p"), display_name="Other"
            )
            s.add_all([owner, admin, member, outsider, invitee, other_owner])
            await s.flush()
            org = Organization(name="Org", slug="org-mm")
            other_org = Organization(name="Other", slug="other-mm")
            s.add_all([org, other_org])
            await s.flush()
            s.add_all(
                [
                    OrganizationMembership(
                        organization_id=org.id, user_id=owner.id, role="admin", status="active"
                    ),
                    OrganizationMembership(
                        organization_id=org.id, user_id=member.id, role="member", status="active"
                    ),
                    OrganizationMembership(
                        organization_id=other_org.id,
                        user_id=other_owner.id,
                        role="admin",
                        status="active",
                    ),
                ]
            )
            await s.commit()
            data = {
                "org_id": str(org.id),
                "other_org_id": str(other_org.id),
                "owner": {
                    "id": str(owner.id),
                    "token": create_access_token(str(owner.id)),
                    "email": owner.email,
                },
                "admin": {
                    "id": str(owner.id),
                    "token": create_access_token(str(owner.id)),
                    "email": owner.email,
                },
                "successor": {
                    "id": str(admin.id),
                    "token": create_access_token(str(admin.id)),
                    "email": admin.email,
                },
                "member": {
                    "id": str(member.id),
                    "token": create_access_token(str(member.id)),
                    "email": member.email,
                },
                "outsider": {
                    "id": str(outsider.id),
                    "token": create_access_token(str(outsider.id)),
                    "email": outsider.email,
                },
                "invitee": {
                    "id": str(invitee.id),
                    "token": create_access_token(str(invitee.id)),
                    "email": invitee.email,
                },
                "other_owner": {
                    "id": str(other_owner.id),
                    "token": create_access_token(str(other_owner.id)),
                },
            }
        return data

    return asyncio.run(run())


def _app(engine):
    app = FastAPI()
    app.include_router(org_router, prefix="/api/v1")
    app.include_router(invitations_router, prefix="/api/v1")
    return bind_database(app, engine)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _audit_events(engine, org_id: str, event_type: str | None = None) -> list[AuditEvent]:
    async def run():
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            stmt = select(AuditEvent).where(AuditEvent.organization_id == uuid.UUID(org_id))
            if event_type:
                stmt = stmt.where(AuditEvent.event_type == event_type)
            res = await s.execute(stmt)
            rows = list(res.scalars().all())
        return rows

    return asyncio.run(run())


def test_role_change_cannot_convert_employee_identity_to_admin(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        r = client.patch(
            f"/api/v1/organizations/{data['org_id']}/members/{data['member']['id']}",
            json={"role": "admin"},
            headers=_auth(data["admin"]["token"]),
        )
        assert r.status_code == 409
        roster = client.get(
            f"/api/v1/organizations/{data['org_id']}/members", headers=_auth(data["admin"]["token"])
        )
        assert roster.status_code == 200
        assert sum(member["role"] == "admin" for member in roster.json()) == 1
        assert (
            next(member for member in roster.json() if member["user_id"] == data["member"]["id"])[
                "role"
            ]
            == "member"
        )
    assert not _audit_events(database_engine, data["org_id"], "membership.role_changed")


def test_role_change_rejects_assigning_owner_via_patch(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        r = client.patch(
            f"/api/v1/organizations/{data['org_id']}/members/{data['member']['id']}",
            json={"role": "owner"},
            headers=_auth(data["owner"]["token"]),
        )
        assert r.status_code == 422


def test_single_admin_cannot_be_demoted(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        r = client.patch(
            f"/api/v1/organizations/{data['org_id']}/members/{data['owner']['id']}",
            json={"role": "member"},
            headers=_auth(data["owner"]["token"]),
        )
        assert r.status_code == 409


def test_admin_cannot_convert_admin_identity_into_employee(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        r = client.patch(
            f"/api/v1/organizations/{data['org_id']}/members/{data['owner']['id']}",
            json={"role": "member"},
            headers=_auth(data["admin"]["token"]),
        )
        assert r.status_code == 409


def test_remove_member_audited_and_blocks_admin_removal(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        r = client.delete(
            f"/api/v1/organizations/{data['org_id']}/members/{data['member']['id']}",
            headers=_auth(data["admin"]["token"]),
        )
        assert r.status_code == 200
        assert r.json()["status"] == "removed"
        r2 = client.delete(
            f"/api/v1/organizations/{data['org_id']}/members/{data['owner']['id']}",
            headers=_auth(data["owner"]["token"]),
        )
        assert r2.status_code == 409
    assert any(
        e.event_type == "membership.removed" for e in _audit_events(database_engine, data["org_id"])
    )


def test_member_cannot_manage_members(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        r = client.delete(
            f"/api/v1/organizations/{data['org_id']}/members/{data['admin']['id']}",
            headers=_auth(data["member"]["token"]),
        )
        assert r.status_code == 403


def test_transfer_admin_retires_old_identity_without_employee_conversion(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        r = client.post(
            f"/api/v1/organizations/{data['org_id']}/members/{data['successor']['id']}/transfer-admin",
            json={},
            headers=_auth(data["owner"]["token"]),
        )
        assert r.status_code == 200
        by_user = {m["user_id"]: m for m in r.json()}
        assert by_user[data["successor"]["id"]]["role"] == "admin"
        assert by_user[data["successor"]["id"]]["status"] == "active"
        assert by_user[data["owner"]["id"]]["role"] == "admin"
        assert by_user[data["owner"]["id"]]["status"] == "removed"
        assert by_user[data["owner"]["id"]]["can_create_workspaces"] is False
        r2 = client.post(
            f"/api/v1/organizations/{data['org_id']}/members/{data['member']['id']}/transfer-ownership",
            json={},
            headers=_auth(data["owner"]["token"]),
        )
        assert r2.status_code == 403
    assert any(
        e.event_type == "membership.admin_transferred"
        for e in _audit_events(database_engine, data["org_id"])
    )


def test_invitation_create_returns_token_not_stored_raw_and_audited(database_engine):
    data = _setup(database_engine)
    raw_token = None
    inv_id = None
    with TestClient(_app(database_engine)) as client:
        r = client.post(
            f"/api/v1/organizations/{data['org_id']}/invitations",
            json={"email": "new-invitee@x.com", "role": "member", "expires_in_days": 7},
            headers=_auth(data["admin"]["token"]),
        )
        assert r.status_code == 201
        body = r.json()
        raw_token = body["invitation_token"]
        inv_id = body["id"]
        assert raw_token and len(raw_token) >= 20
        assert body["status"] == "pending"

    async def check():
        factory = async_sessionmaker(database_engine, expire_on_commit=False)
        async with factory() as s:
            inv = (
                await s.execute(
                    select(OrganizationInvitation).where(
                        OrganizationInvitation.id == uuid.UUID(inv_id)
                    )
                )
            ).scalar_one()
            assert inv.token_hash == hash_invitation_token(raw_token)
            assert raw_token not in (inv.token_hash or "")

    asyncio.run(check())
    assert any(
        e.event_type == "invitation.created" for e in _audit_events(database_engine, data["org_id"])
    )


def test_invitation_duplicate_pending_and_existing_member_rejected(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        r = client.post(
            f"/api/v1/organizations/{data['org_id']}/invitations",
            json={"email": "dup@x.com", "role": "member"},
            headers=_auth(data["admin"]["token"]),
        )
        assert r.status_code == 201
        r2 = client.post(
            f"/api/v1/organizations/{data['org_id']}/invitations",
            json={"email": "dup@x.com", "role": "member"},
            headers=_auth(data["admin"]["token"]),
        )
        assert r2.status_code == 409
        r3 = client.post(
            f"/api/v1/organizations/{data['org_id']}/invitations",
            json={"email": data["member"]["email"], "role": "member"},
            headers=_auth(data["admin"]["token"]),
        )
        assert r3.status_code == 409


def test_invitation_cancel_and_list(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        created = client.post(
            f"/api/v1/organizations/{data['org_id']}/invitations",
            json={"email": "cancelme@x.com", "role": "member"},
            headers=_auth(data["owner"]["token"]),
        ).json()
        listed = client.get(
            f"/api/v1/organizations/{data['org_id']}/invitations",
            headers=_auth(data["admin"]["token"]),
        )
        assert listed.status_code == 200
        assert any(i["id"] == created["id"] for i in listed.json())
        canceled = client.delete(
            f"/api/v1/organizations/{data['org_id']}/invitations/{created['id']}",
            headers=_auth(data["admin"]["token"]),
        )
        assert canceled.status_code == 204 and not canceled.content
        refreshed = client.get(
            f"/api/v1/organizations/{data['org_id']}/invitations",
            headers=_auth(data["admin"]["token"]),
        )
        assert (
            next(
                invitation for invitation in refreshed.json() if invitation["id"] == created["id"]
            )["status"]
            == "canceled"
        )
    assert any(
        e.event_type == "invitation.canceled"
        for e in _audit_events(database_engine, data["org_id"])
    )


def test_invitation_accept_requires_matching_email_and_audited(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        created = client.post(
            f"/api/v1/organizations/{data['org_id']}/invitations",
            json={"email": data["invitee"]["email"], "role": "member"},
            headers=_auth(data["owner"]["token"]),
        ).json()
        wrong = client.post(
            "/api/v1/invitations/accept",
            json={"token": created["invitation_token"]},
            headers=_auth(data["outsider"]["token"]),
        )
        assert wrong.status_code == 403
        ok = client.post(
            "/api/v1/invitations/accept",
            json={"token": created["invitation_token"]},
            headers=_auth(data["invitee"]["token"]),
        )
        assert ok.status_code == 200
        assert ok.json()["status"] == "accepted"
        access = client.get(
            f"/api/v1/organizations/{data['org_id']}/access",
            headers=_auth(data["invitee"]["token"]),
        )
        assert access.status_code == 200
        assert access.json()["environment"] == "employee" and access.json()["workspace_id"] is None
    assert any(
        e.event_type == "invitation.accepted"
        for e in _audit_events(database_engine, data["org_id"])
    )


def test_invitation_accept_rejects_expired(database_engine):
    data = _setup(database_engine)

    async def seed_expired():
        factory = async_sessionmaker(database_engine, expire_on_commit=False)
        async with factory() as s:
            inv = OrganizationInvitation(
                organization_id=uuid.UUID(data["org_id"]),
                invited_email=data["invitee"]["email"],
                invited_role="member",
                token_hash=hash_invitation_token("expired-token-value-123456"),
                status=InvitationStatus.PENDING,
                expires_at=datetime.now(UTC) - timedelta(days=1),
                invited_by_user_id=uuid.UUID(data["owner"]["id"]),
            )
            s.add(inv)
            await s.commit()

    asyncio.run(seed_expired())
    with TestClient(_app(database_engine)) as client:
        r = client.post(
            "/api/v1/invitations/accept",
            json={"token": "expired-token-value-123456"},
            headers=_auth(data["invitee"]["token"]),
        )
        assert r.status_code in (404, 409, 410)


def test_tenant_isolation_and_membership_required_for_management(database_engine):
    data = _setup(database_engine)
    with TestClient(_app(database_engine)) as client:
        for method, url, json_body in [
            ("get", f"/api/v1/organizations/{data['org_id']}/members", None),
            (
                "post",
                f"/api/v1/organizations/{data['org_id']}/invitations",
                {"email": "x@x.com", "role": "member"},
            ),
            (
                "delete",
                f"/api/v1/organizations/{data['org_id']}/members/{data['member']['id']}",
                None,
            ),
        ]:
            kwargs = {"headers": _auth(data["outsider"]["token"])}
            if json_body is not None:
                kwargs["json"] = json_body
            r = getattr(client, method)(url, **kwargs)
            assert r.status_code == 403, (method, url, r.status_code)
        r = client.get(
            f"/api/v1/organizations/{data['other_org_id']}/members",
            headers=_auth(data["owner"]["token"]),
        )
        assert r.status_code == 403
