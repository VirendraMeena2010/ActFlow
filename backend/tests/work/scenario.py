from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.db.models import (
    Conversation,
    Message,
    Organization,
    OrganizationMembership,
    User,
    Workspace,
)
from app.llm.factory import get_llm_gateway
from app.main import create_application
from app.services.auth import create_access_token
from tests.database import bind_database, isolated_database


@dataclass
class Scenario:
    client: AsyncClient
    engine: AsyncEngine
    factory: async_sessionmaker[AsyncSession]
    users: dict[str, User]
    workspaces: dict[str, Workspace]
    messages: dict[str, UUID]

    @property
    def params(self) -> dict[str, str]:
        return {"workspace_id": str(self.workspaces["general"].id)}

    def headers(self, actor: str = "creator") -> dict[str, str]:
        token = create_access_token(str(self.users[actor].id))
        return {"Authorization": f"Bearer {token}"}


@asynccontextmanager
async def scenario() -> AsyncIterator[Scenario]:
    async with isolated_database(migrate=True) as engine:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            organization = Organization(name="Manual Work", slug="manual-work")
            other = Organization(name="Other", slug="other")
            users = {
                name: User(
                    email=f"{name}@example.test",
                    display_name=name,
                    password_hash="test-only-not-a-login",
                    status="inactive" if name == "inactive_user" else "active",
                )
                for name in (
                    "owner",
                    "admin",
                    "creator",
                    "assignee",
                    "member",
                    "inactive_user",
                    "inactive_member",
                    "deleted_member",
                    "outsider",
                )
            }
            session.add_all([organization, other, *users.values()])
            await session.flush()
            for name, user in users.items():
                session.add(
                    OrganizationMembership(
                        organization_id=other.id if name == "outsider" else organization.id,
                        user_id=user.id,
                        role=name if name in {"owner", "admin"} else "member",
                        status="inactive" if name == "inactive_member" else "active",
                        deleted_at=datetime.now(UTC) if name == "deleted_member" else None,
                    )
                )
            workspaces = {
                name: Workspace(
                    organization_id=other.id if name == "foreign" else organization.id,
                    workspace_type="daily" if name == "daily" else "general",
                    name=name,
                    status="archived" if name == "archived" else "active",
                    deleted_at=datetime.now(UTC) if name == "deleted" else None,
                )
                for name in ("general", "daily", "foreign", "archived", "deleted")
            }
            session.add_all(list(workspaces.values()))
            await session.flush()
            conversations = {
                name: Conversation(
                    organization_id=workspace.organization_id,
                    workspace_id=workspace.id,
                    created_by=users["outsider" if name == "foreign" else "creator"].id,
                    conversation_type="daily_user" if name == "daily" else "general",
                )
                for name, workspace in workspaces.items()
                if name in {"general", "daily", "foreign"}
            }
            session.add_all(list(conversations.values()))
            await session.flush()
            messages: dict[str, UUID] = {}
            for index, name in enumerate(
                (
                    "own",
                    "other",
                    "assistant",
                    "system",
                    "tool",
                    "pending",
                    "failed",
                    "cancelled",
                    "deleted",
                    "cross_workspace",
                    "cross_org",
                    "mismatched_org",
                ),
                start=1,
            ):
                conversation = conversations[
                    "daily"
                    if name == "cross_workspace"
                    else "foreign"
                    if name == "cross_org"
                    else "general"
                ]
                message = Message(
                    conversation_id=conversation.id,
                    organization_id=other.id
                    if name == "mismatched_org"
                    else conversation.organization_id,
                    sender_type=name if name in {"assistant", "system", "tool"} else "user",
                    sender_id=users["member" if name == "other" else "creator"].id,
                    content="Maybe we should send a proposal to someone next month.",
                    sequence_number=index,
                    status=name if name in {"pending", "failed", "cancelled"} else "completed",
                    deleted_at=datetime.now(UTC) if name == "deleted" else None,
                )
                session.add(message)
                await session.flush()
                messages[name] = message.id
            await session.commit()
        app = bind_database(create_application(), engine)

        def forbid_model_calls() -> None:
            raise AssertionError("Manual work must not invoke an LLM")

        app.dependency_overrides[get_llm_gateway] = forbid_model_calls
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield Scenario(client, engine, factory, users, workspaces, messages)


async def create(
    context: Scenario, resource: str, *, actor: str = "creator", **values: Any
) -> dict[str, Any]:
    response = await context.client.post(
        f"/api/v1/{resource}",
        headers=context.headers(actor),
        json={"workspace_id": context.params["workspace_id"], "title": "Manual record", **values},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def detail(
    context: Scenario, resource: str, record: dict[str, Any], *, actor: str = "creator"
) -> dict[str, Any]:
    response = await context.client.get(
        f"/api/v1/{resource}/{record['id']}", params=context.params, headers=context.headers(actor)
    )
    assert response.status_code == 200, response.text
    return response.json()


async def patch(
    context: Scenario,
    resource: str,
    record: dict[str, Any],
    *,
    actor: str = "creator",
    **values: Any,
) -> Response:
    return await context.client.patch(
        f"/api/v1/{resource}/{record['id']}",
        params=context.params,
        headers=context.headers(actor),
        json={"expected_version": record["version_number"], **values},
    )


async def link(
    context: Scenario, commitment: dict[str, Any], task: dict[str, Any], *, actor: str = "creator"
) -> Response:
    return await context.client.post(
        f"/api/v1/commitments/{commitment['id']}/tasks",
        params=context.params,
        headers=context.headers(actor),
        json={
            "task_id": task["id"],
            "expected_version": commitment["version_number"],
            "expected_task_version": task["version_number"],
        },
    )


async def unlink(
    context: Scenario,
    commitment: dict[str, Any],
    task: dict[str, Any],
    *,
    actor: str = "creator",
) -> Response:
    return await context.client.delete(
        f"/api/v1/commitments/{commitment['id']}/tasks/{task['id']}",
        headers=context.headers(actor),
        params={
            **context.params,
            "expected_version": commitment["version_number"],
            "expected_task_version": task["version_number"],
        },
    )


async def archive(
    context: Scenario, resource: str, record: dict[str, Any], *, actor: str = "creator"
) -> Response:
    return await context.client.delete(
        f"/api/v1/{resource}/{record['id']}",
        headers=context.headers(actor),
        params={**context.params, "expected_version": record["version_number"]},
    )
