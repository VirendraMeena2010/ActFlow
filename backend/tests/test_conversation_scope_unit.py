import asyncio
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.api.deps import get_current_user
from app.api.routes.conversations import router
from app.db import get_db_session
from app.db.models import Conversation, DailyWorkspace, User
from app.schemas.conversation import ConversationCreateRequest, MessageCreateRequest
from app.services import conversation as service
from tests.test_workspace_membership_service import scalar, scenario


def setup(monkeypatch, *, workspace_type="general"):
    data = scenario()
    data[4].workspace_type = workspace_type
    user = User(id=data[3].user_id, status="active", deleted_at=None, token_version=0)
    getter = AsyncMock(return_value=data[4])
    monkeypatch.setattr(service, "get_authorized_workspace", getter)
    return data, user, getter


def day_for(workspace, user, **overrides):
    now = datetime.now(UTC)
    parameters = dict(
        id=uuid4(),
        organization_id=workspace.organization_id,
        workspace_id=workspace.id,
        workspace_type="daily",
        user_id=user.id,
        operational_date=date.today(),
        timezone="UTC",
        day_start_at=now,
        day_end_at=now + timedelta(days=1),
        initialized_at=now,
        created_at=now,
    )
    parameters.update(overrides)
    return DailyWorkspace(**parameters)


def thread_for(workspace, user, **overrides):
    now = datetime.now(UTC)
    parameters = dict(
        id=uuid4(),
        organization_id=workspace.organization_id,
        workspace_id=workspace.id,
        created_by=user.id,
        title="Thread",
        conversation_type="general",
        daily_workspace_id=None,
        origin="user",
        status="active",
        deleted_at=None,
        created_at=now,
        updated_at=now,
    )
    parameters.update(overrides)
    return Conversation(**parameters)


@pytest.mark.parametrize("workspace_type", ["general", "daily"])
def test_general_creation_is_independent_of_legacy_type_and_daily_initialization(
    monkeypatch, workspace_type
):
    data, user, getter = setup(monkeypatch, workspace_type=workspace_type)
    thread = asyncio.run(
        service.create_conversation(
            data[0],
            workspace=data[4],
            created_by=user.id,
            title=" General planning ",
            conversation_type="general",
        )
    )
    assert thread.conversation_type == "general" and thread.daily_workspace_id is None
    assert thread.created_by == user.id and thread.title == "General planning"
    getter.assert_awaited_once_with(data[0], data[4].id, user.id, lock=True)
    data[0].execute.assert_not_awaited()
    data[0].commit.assert_awaited_once()


def test_daily_creation_binds_existing_employee_day_in_general_container(monkeypatch):
    data, user, _ = setup(monkeypatch)
    day = day_for(data[4], user)
    data[0].execute = AsyncMock(return_value=scalar(day))
    thread = asyncio.run(
        service.create_conversation(
            data[0],
            workspace=data[4],
            created_by=user.id,
            title="Today",
            conversation_type="daily_user",
            daily_workspace_id=day.id,
        )
    )
    assert thread.daily_workspace_id == day.id and thread.created_by == user.id
    sql = str(data[0].execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "daily_workspaces.user_id" in sql and "daily_workspaces.organization_id" in sql
    assert "daily_workspaces.workspace_id" in sql


@pytest.mark.parametrize("invalid", ["organization", "workspace", "user", "missing"])
def test_daily_creation_rejects_foreign_or_missing_day(monkeypatch, invalid):
    data, user, _ = setup(monkeypatch)
    day = day_for(data[4], user)
    day_id = day.id
    if invalid == "organization":
        day.organization_id = uuid4()
    elif invalid == "workspace":
        day.workspace_id = uuid4()
    elif invalid == "user":
        day.user_id = uuid4()
    else:
        day = None
    data[0].execute = AsyncMock(return_value=scalar(day))
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            service.create_conversation(
                data[0],
                workspace=data[4],
                created_by=user.id,
                title=None,
                conversation_type="daily_user",
                daily_workspace_id=day_id,
            )
        )
    assert error.value.status_code == 404
    data[0].add.assert_not_called()
    data[0].commit.assert_not_awaited()


@pytest.mark.parametrize(
    "kind,day", [("daily_user", None), ("general", "day"), ("daily_system", None)]
)
def test_conversation_creation_rejects_ambiguous_day_or_system_impersonation(
    monkeypatch, kind, day
):
    data, user, _ = setup(monkeypatch)
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            service.create_conversation(
                data[0],
                workspace=data[4],
                created_by=user.id,
                title=None,
                conversation_type=kind,
                daily_workspace_id=uuid4() if day else None,
            )
        )
    assert error.value.status_code == 400
    data[0].commit.assert_not_awaited()


def test_general_list_enforces_owner_organization_workspace_and_no_day(monkeypatch):
    data, user, _ = setup(monkeypatch)
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    data[0].execute = AsyncMock(return_value=result)
    assert (
        asyncio.run(service.list_conversations(data[0], workspace_id=data[4].id, user_id=user.id))
        == []
    )
    sql = str(data[0].execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    for field in (
        "conversations.created_by",
        "conversations.organization_id",
        "conversations.workspace_id",
        "conversations.conversation_type",
        "conversations.daily_workspace_id IS NULL",
    ):
        assert field in sql


def test_daily_list_is_bound_to_a_single_authorized_day(monkeypatch):
    data, user, _ = setup(monkeypatch)
    day = day_for(data[4], user)
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    data[0].execute = AsyncMock(side_effect=[scalar(day), result])
    assert (
        asyncio.run(
            service.list_conversations(
                data[0],
                workspace_id=data[4].id,
                user_id=user.id,
                conversation_type="daily_user",
                daily_workspace_id=day.id,
            )
        )
        == []
    )
    statement = data[0].execute.call_args.args[0].compile(dialect=postgresql.dialect())
    assert day.id in statement.params.values() and user.id in statement.params.values()


def test_omitted_type_with_day_lists_both_owned_daily_environments_not_general(monkeypatch):
    data, user, _ = setup(monkeypatch)
    day = day_for(data[4], user)
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    data[0].execute = AsyncMock(side_effect=[scalar(day), result])
    assert asyncio.run(service.list_conversations(data[0], workspace_id=data[4].id, user_id=user.id,
        daily_workspace_id=day.id)) == []
    statement = data[0].execute.call_args.args[0].compile(dialect=postgresql.dialect())
    assert ["daily_user", "daily_system"] in statement.params.values()
    assert "conversations.created_by" in str(statement) and " OR " in str(statement)
    assert day.id in statement.params.values()


def test_another_employees_general_conversation_is_not_workspace_shared(monkeypatch):
    data, user, _ = setup(monkeypatch)
    thread = thread_for(data[4], user, created_by=uuid4())
    data[0].execute = AsyncMock(return_value=scalar(thread))
    with pytest.raises(HTTPException) as error:
        asyncio.run(service.get_conversation(data[0], thread.id, user_id=user.id))
    assert error.value.status_code == 404


def test_system_daily_thread_ownership_follows_day_user_not_null_creator(monkeypatch):
    data, user, _ = setup(monkeypatch)
    day = day_for(data[4], user)
    thread = thread_for(
        data[4], user, created_by=None, conversation_type="daily_system", daily_workspace_id=day.id
    )
    data[0].execute = AsyncMock(side_effect=[scalar(thread), scalar(day)])
    assert asyncio.run(service.get_conversation(data[0], thread.id, user_id=user.id)) is thread


def test_history_is_authorized_and_can_be_cut_off_at_its_own_turn(monkeypatch):
    data, user, _ = setup(monkeypatch)
    thread = thread_for(data[4], user)
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    data[0].execute = AsyncMock(side_effect=[scalar(thread), result])
    assert (
        asyncio.run(service.list_messages(data[0], thread.id, user_id=user.id, through_sequence=7))
        == []
    )
    sql = str(data[0].execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "messages.sequence_number <=" in sql
    assert "messages.organization_id" in sql and "messages.conversation_id" in sql


@pytest.mark.parametrize(
    "payload",
    [
        {"conversation_type": "daily_user"},
        {"conversation_type": "general", "daily_workspace_id": str(uuid4())},
        {"conversation_type": "daily_system", "daily_workspace_id": str(uuid4())},
        {"origin": "system"},
        {"created_by": str(uuid4())},
    ],
)
def test_create_schema_cannot_mix_environments_or_assign_identity(payload):
    with pytest.raises(ValidationError):
        ConversationCreateRequest.model_validate({"workspace_id": str(uuid4()), **payload})


def test_message_schema_cannot_inject_sender_or_org():
    with pytest.raises(ValidationError):
        MessageCreateRequest.model_validate({"content": "Hello", "sender_id": str(uuid4())})


def test_conversation_api_schema_and_same_workspace_other_owner_denial_without_db(monkeypatch):
    data, user, getter = setup(monkeypatch)
    thread = thread_for(data[4], user, created_by=uuid4())
    data[0].execute = AsyncMock(return_value=scalar(thread))
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: user

    async def session():
        yield data[0]

    app.dependency_overrides[get_db_session] = session
    # Route-level workspace dependency is not reached on an owner-denied detail.
    client = TestClient(app)
    assert (
        client.post(
            "/api/v1/conversations",
            json={"workspace_id": str(data[4].id), "conversation_type": "daily_user"},
        ).status_code
        == 422
    )
    assert client.get(f"/api/v1/conversations/{thread.id}").status_code == 404
    getter.assert_awaited()
    client.close()
