"""Tests for derived in-app notifications (NX-07-02).

Notifications are computed from existing records and must stay organization
scoped, bounded, and free of message content or provider error text.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.api.routes.notifications import router
from app.db import get_db_session
from app.db.models import User
from app.services import notifications as module
from app.services.notifications import (
    NOTIFICATION_APPROVAL_AGE,
    NOTIFICATION_LIMIT,
    NotificationError,
    list_notifications,
)


class _Result:
    def __init__(self, rows=None) -> None:
        self._rows = rows or []

    def all(self):
        return self._rows


class _Session:
    def __init__(self, *, scalars=None, executions=None) -> None:
        self._scalars = list(scalars or [])
        self._executions = list(executions or [])

    async def scalars(self, _statement):
        return self._scalars.pop(0) if self._scalars else _Result()

    async def execute(self, _statement, *args):
        return self._executions.pop(0) if self._executions else _Result()


@pytest.fixture(autouse=True)
def _authorized(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _allow(*_args, **_kwargs):
        return (SimpleNamespace(id=uuid4()), SimpleNamespace(role="member"))

    monkeypatch.setattr(module, "get_authorized_organization", _allow)


def _proposal(
    *,
    status: str = "pending",
    created_at: datetime | None = None,
    executed_at: datetime | None = None,
):
    return SimpleNamespace(
        id=uuid4(),
        status=status,
        created_at=created_at or datetime.now(UTC),
        executed_at=executed_at,
    )


def _now() -> datetime:
    return datetime.now(UTC)


class TestPendingApprovals:
    def test_only_proposals_older_than_the_threshold_are_reported(self):
        old = _proposal(created_at=_now() - NOTIFICATION_APPROVAL_AGE - timedelta(minutes=1))
        fresh = _proposal(created_at=_now() - timedelta(minutes=1))
        session = _Session(scalars=[_Result([old, fresh]), _Result([])])
        items = asyncio.run(list_notifications(session, uuid4(), uuid4()))
        assert [item.id for item in items] == [f"approval:{old.id}"]
        assert items[0].type == "pending_approval"
        assert items[0].target == "/approvals"

    def test_no_pending_approvals_yields_no_notification(self):
        items = asyncio.run(
            list_notifications(_Session(scalars=[_Result([]), _Result([])]), uuid4(), uuid4())
        )
        assert items == []


class TestExecutionNotifications:
    def test_failed_and_uncertain_executions_are_distinct(self):
        failed = _proposal(status="failed", executed_at=_now() - timedelta(hours=1))
        uncertain = _proposal(status="uncertain", executed_at=_now() - timedelta(hours=2))
        items = asyncio.run(
            list_notifications(
                _Session(scalars=[_Result([]), _Result([failed, uncertain])]), uuid4(), uuid4()
            )
        )
        by_type = {item.type: item for item in items}
        assert by_type["failed_execution"].id == f"failed_execution:{failed.id}"
        assert by_type["uncertain_execution"].id == f"uncertain_execution:{uncertain.id}"
        assert "Reconcile" in by_type["uncertain_execution"].detail

    def test_notifications_are_ordered_newest_first(self):
        older = _proposal(status="failed", executed_at=_now() - timedelta(days=2))
        newer = _proposal(status="uncertain", executed_at=_now() - timedelta(minutes=5))
        items = asyncio.run(
            list_notifications(
                _Session(scalars=[_Result([]), _Result([newer, older])]), uuid4(), uuid4()
            )
        )
        assert [item.type for item in items] == ["uncertain_execution", "failed_execution"]


class TestIntegrationNotifications:
    @pytest.mark.parametrize("service", ["gmail", "calendar"])
    def test_sync_errors_are_reported_per_service(self, service):
        integration_id = uuid4()
        reported = _now() - timedelta(minutes=5)
        gmail_rows = [(integration_id, 3, reported)] if service == "gmail" else []
        calendar_rows = [(integration_id, 2, reported)] if service == "calendar" else []
        items = asyncio.run(
            list_notifications(
                _Session(
                    scalars=[_Result([]), _Result([])],
                    executions=[_Result(gmail_rows), _Result(calendar_rows)],
                ),
                uuid4(),
                uuid4(),
            )
        )
        assert len(items) == 1
        assert items[0].type == "integration_sync_error"
        assert items[0].id == f"integration_sync_error:{integration_id}:{service}"
        assert items[0].target == "/integrations"
        assert service.capitalize() in items[0].title
        # The timestamp reflects when the failure was recorded, not request time.
        assert items[0].created_at == reported

    def test_no_sync_errors_yield_no_notification(self):
        items = asyncio.run(
            list_notifications(
                _Session(
                    scalars=[_Result([]), _Result([])],
                    executions=[_Result([]), _Result([])],
                ),
                uuid4(),
                uuid4(),
            )
        )
        assert items == []


class TestBoundingAndPrivacy:
    def test_results_are_bounded(self):
        proposals = [
            _proposal(created_at=_now() - NOTIFICATION_APPROVAL_AGE - timedelta(minutes=i))
            for i in range(NOTIFICATION_LIMIT + 10)
        ]
        items = asyncio.run(
            list_notifications(
                _Session(scalars=[_Result(proposals), _Result([])]),
                uuid4(),
                uuid4(),
                limit=5,
            )
        )
        assert len(items) == 5

    def test_limit_bounds_are_enforced(self):
        with pytest.raises(NotificationError) as error:
            asyncio.run(list_notifications(_Session(), uuid4(), uuid4(), limit=0))
        assert error.value.status_code == 400
        with pytest.raises(NotificationError):
            asyncio.run(
                list_notifications(_Session(), uuid4(), uuid4(), limit=NOTIFICATION_LIMIT + 1)
            )

    def test_identifiers_are_stable_and_unique(self):
        proposal = _proposal(created_at=_now() - NOTIFICATION_APPROVAL_AGE - timedelta(hours=1))
        session = _Session(scalars=[_Result([proposal, proposal]), _Result([])])
        items = asyncio.run(list_notifications(session, uuid4(), uuid4()))
        assert {item.id for item in items} == {f"approval:{proposal.id}"}

    def test_titles_never_contain_message_content(self):
        proposal = _proposal(created_at=_now() - NOTIFICATION_APPROVAL_AGE - timedelta(hours=1))
        session = _Session(scalars=[_Result([proposal]), _Result([])])
        items = asyncio.run(list_notifications(session, uuid4(), uuid4()))
        assert len(items) == 1
        assert "@" not in items[0].title
        assert "@" not in items[0].detail


class TestAuthorization:
    def test_cross_organization_access_is_denied(self, monkeypatch):
        async def _deny(*_args, **_kwargs):
            raise HTTPException(status_code=403, detail="no")

        monkeypatch.setattr(module, "get_authorized_organization", _deny)
        with pytest.raises(NotificationError) as error:
            asyncio.run(list_notifications(_Session(), uuid4(), uuid4()))
        assert error.value.status_code == 403
        assert error.value.code == "no_organization_access"


class TestRoute:
    def _app(self, session, user) -> FastAPI:
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")

        async def get_session():
            yield session

        app.dependency_overrides[get_db_session] = get_session
        if user is not None:
            app.dependency_overrides[get_current_user] = lambda: user
        return app

    def _user(self) -> User:
        return User(
            id=uuid4(),
            email="reader@example.com",
            password_hash="hash",
            display_name="Reader",
            status="active",
        )

    def test_requires_authentication(self):
        app = self._app(_Session(), None)
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/notifications", params={"organization_id": str(uuid4())}
            )
        assert response.status_code == 401

    def test_returns_the_bounded_contract(self, monkeypatch):
        async def _items(*_args, **_kwargs):
            return [
                module.Notification(
                    id="approval:1",
                    type="pending_approval",
                    title="An action proposal is awaiting your approval",
                    detail="Review the exact parameters before approving.",
                    created_at=now,
                    target="/approvals",
                )
            ]

        now = _now()
        monkeypatch.setattr("app.api.routes.notifications.list_notifications", _items)
        app = self._app(_Session(), self._user())
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/notifications", params={"organization_id": str(uuid4())}
            )
        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 1
        assert body["items"][0]["target"] == "/approvals"
        assert body["mark_as_seen_supported"] is False

    def test_rejects_an_oversized_limit(self):
        app = self._app(_Session(), self._user())
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/notifications",
                params={"organization_id": str(uuid4()), "limit": 21},
            )
        assert response.status_code == 422

    def test_maps_authorization_failure(self, monkeypatch):
        async def _deny(*_args, **_kwargs):
            raise NotificationError("No access to this organization.", status_code=403,
                                    code="no_organization_access")

        monkeypatch.setattr("app.api.routes.notifications.list_notifications", _deny)
        app = self._app(_Session(), self._user())
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/notifications", params={"organization_id": str(uuid4())}
            )
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "no_organization_access"


class TestNotificationsDatabaseGated:
    """Controlled PostgreSQL coverage. Skipped without ACTFLOW_TEST_DATABASE_URL."""

    def test_derivation_is_organization_scoped_and_aged(self, database_engine):
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from app.db.models import (
            ActionProposal,
            Organization,
            OrganizationMembership,
            User,
        )

        async def seed():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                org = Organization(name="Notify Org", slug=f"notify-{uuid4().hex}")
                other = Organization(name="Other Notify", slug=f"other-notify-{uuid4().hex}")
                session.add_all([org, other])
                await session.flush()
                actor = User(
                    email=f"notify-{uuid4().hex}@example.com",
                    password_hash="hash",
                    display_name="Actor",
                    status="active",
                )
                session.add(actor)
                await session.flush()
                session.add(
                    OrganizationMembership(
                        organization_id=org.id, user_id=actor.id, role="member", status="active"
                    )
                )
                old = datetime.now(UTC) - NOTIFICATION_APPROVAL_AGE - timedelta(hours=1)
                session.add_all(
                    [
                        ActionProposal(
                            organization_id=org.id,
                            user_id=actor.id,
                            action_type="gmail.send_email",
                            action_parameters={},
                            status="pending",
                            approval_required=True,
                            created_at=old,
                        ),
                        ActionProposal(
                            organization_id=other.id,
                            user_id=actor.id,
                            action_type="gmail.send_email",
                            action_parameters={},
                            status="pending",
                            approval_required=True,
                            created_at=old,
                        ),
                    ]
                )
                await session.commit()
                return org.id, other.id, actor.id

        org_id, other_id, actor_id = asyncio.run(seed())

        async def notifications(organization_id):
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                return await list_notifications(session, actor_id, organization_id)

        mine = asyncio.run(notifications(org_id))
        foreign = asyncio.run(notifications(other_id))
        assert all(item.type == "pending_approval" for item in mine)
        assert len(mine) == 1
        assert len(foreign) == 1
        assert mine[0].id != foreign[0].id
