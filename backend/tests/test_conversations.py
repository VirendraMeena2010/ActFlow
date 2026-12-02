import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.models import (
    DailyWorkspace,
    Organization,
    OrganizationMembership,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.llm import LLMGateway, MockProvider
from app.llm.factory import get_llm_gateway
from app.llm.types import ProviderUnavailableError
from app.main import create_application
from app.services.auth import create_access_token, hash_password
from tests.database import bind_database


class FailingProvider(MockProvider):
    name = "mock"

    async def complete(self, request):  # type: ignore[no-untyped-def]
        raise ProviderUnavailableError("provider down")


def _seed(engine):
    async def run():
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            org1 = Organization(name="Org1", slug=f"org1-{uuid.uuid4().hex[:6]}")
            org2 = Organization(name="Org2", slug=f"org2-{uuid.uuid4().hex[:6]}")
            session.add_all([org1, org2])
            await session.flush()
            user1 = User(
                email=f"u1-{uuid.uuid4().hex[:6]}@x.com",
                password_hash=hash_password("p"),
                display_name="U1",
            )
            user2 = User(
                email=f"u2-{uuid.uuid4().hex[:6]}@x.com",
                password_hash=hash_password("p"),
                display_name="U2",
            )
            session.add_all([user1, user2])
            admin1 = User(
                email=f"admin1-{uuid.uuid4().hex[:6]}@x.com",
                password_hash=hash_password("p"),
                display_name="Admin1",
            )
            admin2 = User(
                email=f"admin2-{uuid.uuid4().hex[:6]}@x.com",
                password_hash=hash_password("p"),
                display_name="Admin2",
            )
            session.add_all([admin1, admin2])
            await session.flush()
            session.add(
                OrganizationMembership(
                    organization_id=org1.id, user_id=user1.id, role="member", status="active"
                )
            )
            session.add(
                OrganizationMembership(
                    organization_id=org2.id, user_id=user2.id, role="member", status="active"
                )
            )
            ws1 = Workspace(organization_id=org1.id, workspace_type="general", name="General 1")
            session.add_all(
                [
                    OrganizationMembership(
                        organization_id=org1.id, user_id=admin1.id, role="admin", status="active"
                    ),
                    OrganizationMembership(
                        organization_id=org2.id, user_id=admin2.id, role="admin", status="active"
                    ),
                ]
            )
            ws2 = Workspace(organization_id=org2.id, workspace_type="general", name="General 2")
            session.add_all([ws1, ws2])
            await session.flush()
            # Explicit fixture assignments, not application auto-enrollment.
            session.add_all(
                [
                    WorkspaceMembership(
                        organization_id=org1.id,
                        workspace_id=ws1.id,
                        user_id=user1.id,
                        assigned_by=admin1.id,
                    ),
                    WorkspaceMembership(
                        organization_id=org2.id,
                        workspace_id=ws2.id,
                        user_id=user2.id,
                        assigned_by=admin2.id,
                    ),
                ]
            )
            start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
            daily_record = DailyWorkspace(
                organization_id=org1.id,
                workspace_id=ws1.id,
                user_id=user1.id,
                workspace_type="daily",
                operational_date=start.date(),
                timezone="UTC",
                day_start_at=start,
                day_end_at=start + timedelta(days=1),
                initialized_at=start,
            )
            session.add(daily_record)
            await session.commit()
            data = {
                "org1": str(org1.id),
                "org2": str(org2.id),
                "user1": str(user1.id),
                "user2": str(user2.id),
                "ws1": str(ws1.id),
                "ws_daily": str(ws1.id),
                "day1": str(daily_record.id),
                "ws2": str(ws2.id),
                "token1": create_access_token(str(user1.id)),
                "token2": create_access_token(str(user2.id)),
            }
        return data

    return asyncio.run(run())


def _client(engine, gateway: LLMGateway | None = None) -> TestClient:
    app = bind_database(create_application(), engine)
    app.dependency_overrides[get_llm_gateway] = lambda: (
        gateway or LLMGateway({"mock": MockProvider()})
    )
    return TestClient(app)


def test_create_list_and_history(database_engine):
    data = _seed(database_engine)
    with _client(database_engine) as client:
        headers = {"Authorization": f"Bearer {data['token1']}"}
        created = client.post(
            "/api/v1/conversations",
            headers=headers,
            json={"workspace_id": data["ws1"], "title": "Planning", "conversation_type": "general"},
        )
        assert created.status_code == 201, created.text
        conversation_id = created.json()["id"]
        listed = client.get(
            "/api/v1/conversations",
            headers=headers,
            params={"workspace_id": data["ws1"]},
        )
        assert listed.status_code == 200
        assert any(item["id"] == conversation_id for item in listed.json())
        sent = client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=headers,
            json={"content": "What should I prioritize today?"},
        )
        assert sent.status_code == 201, sent.text
        body = sent.json()
        assert body["user_message"]["content"] == "What should I prioritize today?"
        assert body["assistant_message"]["content"] == "mock response"
        assert body["assistant_message"]["status"] == "completed"
        assert body["generation_error"] is None
        history = client.get(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=headers,
        )
        assert history.status_code == 200
        messages = history.json()
        assert len(messages) == 2
        assert messages[0]["sequence_number"] == 1
        assert messages[1]["sequence_number"] == 2


def test_workspace_authorization_and_cross_tenant_isolation(database_engine):
    data = _seed(database_engine)
    with _client(database_engine) as client:
        headers1 = {"Authorization": f"Bearer {data['token1']}"}
        headers2 = {"Authorization": f"Bearer {data['token2']}"}
        created = client.post(
            "/api/v1/conversations",
            headers=headers1,
            json={"workspace_id": data["ws1"], "conversation_type": "general"},
        )
        conversation_id = created.json()["id"]
        denied_list = client.get(
            "/api/v1/conversations",
            headers=headers2,
            params={"workspace_id": data["ws1"]},
        )
        assert denied_list.status_code == 403
        denied_get = client.get(
            f"/api/v1/conversations/{conversation_id}",
            headers=headers2,
        )
        assert denied_get.status_code == 403
        denied_create = client.post(
            "/api/v1/conversations",
            headers=headers2,
            json={"workspace_id": data["ws1"], "conversation_type": "general"},
        )
        assert denied_create.status_code == 403
        tenant2 = client.post(
            "/api/v1/conversations",
            headers=headers2,
            json={
                "workspace_id": data["ws2"],
                "title": "Other tenant",
                "conversation_type": "general",
            },
        )
        assert tenant2.status_code == 201
        isolated = client.get(
            "/api/v1/conversations",
            headers=headers1,
            params={"workspace_id": data["ws1"]},
        )
        assert all(item["id"] != tenant2.json()["id"] for item in isolated.json())


def test_rejects_mismatched_conversation_type(database_engine):
    data = _seed(database_engine)
    with _client(database_engine) as client:
        headers = {"Authorization": f"Bearer {data['token1']}"}
        mismatch = client.post(
            "/api/v1/conversations",
            headers=headers,
            json={"workspace_id": data["ws1"], "conversation_type": "daily_user"},
        )
        assert mismatch.status_code == 422
        daily = client.post(
            "/api/v1/conversations",
            headers=headers,
            json={
                "workspace_id": data["ws_daily"],
                "conversation_type": "daily_user",
                "daily_workspace_id": data["day1"],
            },
        )
        assert daily.status_code == 201
        system = client.post(
            "/api/v1/conversations",
            headers=headers,
            json={"workspace_id": data["ws_daily"], "conversation_type": "daily_system"},
        )
        assert system.status_code == 422


def test_provider_failure_persists_user_message(database_engine):
    data = _seed(database_engine)
    gateway = LLMGateway({"mock": FailingProvider()})
    with _client(database_engine, gateway) as client:
        headers = {"Authorization": f"Bearer {data['token1']}"}
        created = client.post(
            "/api/v1/conversations",
            headers=headers,
            json={"workspace_id": data["ws1"], "conversation_type": "general"},
        )
        conversation_id = created.json()["id"]
        sent = client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=headers,
            json={"content": "Need a briefing"},
        )
        assert sent.status_code == 201, sent.text
        body = sent.json()
        assert body["user_message"]["status"] == "completed"
        assert body["assistant_message"]["status"] == "failed"
        assert body["generation_error"]
        history = client.get(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=headers,
        )
        messages = history.json()
        assert messages[0]["content"] == "Need a briefing"
        assert messages[1]["status"] == "failed"


def test_unauthenticated_conversation_access_denied(database_engine):
    data = _seed(database_engine)
    with _client(database_engine) as client:
        r = client.get("/api/v1/conversations", params={"workspace_id": data["ws1"]})
        assert r.status_code == 401
