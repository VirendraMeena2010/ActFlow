from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import get_current_user
from app.db.models import (
    MemoryRecord,
    MemoryVersion,
    Organization,
    OrganizationMembership,
    User,
    Workspace,
)
from app.db.models.audit_event import AuditEvent
from app.llm.factory import get_llm_gateway
from app.llm.types import LLMRequest, LLMResponse
from app.main import create_application
from app.memory.service import MemoryService
from app.memory.types import MemoryError
from app.schemas.memory import MemoryCreateRequest, MemorySupersedeRequest, MemoryUpdateRequest
from tests.database import bind_database, isolated_database

pytestmark = pytest.mark.skipif(
    not os.environ.get("ACTFLOW_TEST_DATABASE_URL"),
    reason="Explicit isolated test database required",
)


class CapturingGateway:
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []
        self.reply = "Controlled test-provider response"

    async def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return LLMResponse(content=self.reply, provider="test_double", model="memory-regression")


@dataclass
class Scenario:
    app: FastAPI
    client: AsyncClient
    factory: async_sessionmaker[AsyncSession]
    actor: User
    alice: User
    bob: User
    eve: User
    general: Workspace
    daily: Workspace
    foreign: Workspace
    gateway: CapturingGateway


@asynccontextmanager
async def scenario() -> AsyncIterator[Scenario]:
    async with isolated_database(migrate=True) as engine:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            alice = User(email="alice@example.com", display_name="Alice", password_hash="test-only")
            bob = User(email="bob@example.com", display_name="Bob", password_hash="test-only")
            eve = User(email="eve@example.com", display_name="Eve", password_hash="test-only")
            organization = Organization(name="Atlas", slug="atlas", timezone="UTC")
            foreign_organization = Organization(name="Other", slug="other", timezone="UTC")
            session.add_all([alice, bob, eve, organization, foreign_organization])
            await session.flush()
            session.add_all(
                [
                    OrganizationMembership(
                        organization_id=organization.id, user_id=alice.id, role="owner"
                    ),
                    OrganizationMembership(
                        organization_id=organization.id, user_id=bob.id, role="member"
                    ),
                    OrganizationMembership(
                        organization_id=foreign_organization.id, user_id=eve.id, role="owner"
                    ),
                ]
            )
            general = Workspace(
                organization_id=organization.id,
                workspace_type="general",
                name="General",
                created_by=alice.id,
            )
            daily = Workspace(
                organization_id=organization.id,
                workspace_type="daily",
                name="Daily",
                created_by=alice.id,
            )
            foreign = Workspace(
                organization_id=foreign_organization.id,
                workspace_type="general",
                name="Other",
                created_by=eve.id,
            )
            session.add_all([general, daily, foreign])
            await session.commit()
        app = bind_database(create_application(), engine)
        gateway = CapturingGateway()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            context = Scenario(
                app, client, factory, alice, alice, bob, eve, general, daily, foreign, gateway
            )
            app.dependency_overrides[get_current_user] = lambda: context.actor
            app.dependency_overrides[get_llm_gateway] = lambda: gateway
            yield context


async def create_memory(context: Scenario, content: str, **values: Any) -> dict[str, Any]:
    response = await context.client.post(
        "/api/v1/memories",
        json={
            "workspace_id": str(context.general.id),
            "memory_type": "business_knowledge",
            "content": content,
            **values,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def search(context: Scenario, query: str, **values: Any) -> list[dict[str, Any]]:
    response = await context.client.post(
        "/api/v1/memories/search",
        json={
            "workspace_id": str(context.general.id),
            "query": query,
            **values,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["method"] == "lexical"
    return response.json()["items"]


def test_memory_persists_and_enforces_user_workspace_and_organization_scopes() -> None:
    async def run() -> None:
        async with scenario() as context:
            private = await create_memory(context, "Atlas private launch details.")
            shared = await create_memory(
                context, "Atlas workspace launch details.", scope="workspace"
            )
            organization = await create_memory(
                context, "Atlas organization launch details.", scope="organization"
            )
            assert private["owner_user_id"] == str(context.alice.id)
            assert private["workspace_id"] is None
            assert private["verification_status"] == "user_confirmed"
            context.actor = context.bob
            records = await search(context, "Atlas launch")
            assert {item["memory"]["id"] for item in records} == {shared["id"], organization["id"]}
            detail = await context.client.get(
                f"/api/v1/memories/{private['id']}",
                params={"workspace_id": str(context.general.id)},
            )
            assert detail.status_code == 404
            change = await context.client.patch(
                f"/api/v1/memories/{shared['id']}",
                params={"workspace_id": str(context.general.id)},
                json={"expected_version": 1, "status": "excluded"},
            )
            assert change.status_code == 403
            daily_records = await search(
                context, "Atlas launch", workspace_id=str(context.daily.id)
            )
            assert [item["memory"]["id"] for item in daily_records] == [organization["id"]]
            context.actor = context.alice
            private_across_environments = await search(
                context, "Atlas launch", workspace_id=str(context.daily.id)
            )
            assert {item["memory"]["id"] for item in private_across_environments} == {
                private["id"],
                organization["id"],
            }
            context.actor = context.eve
            forbidden = await context.client.get(
                "/api/v1/memories", params={"workspace_id": str(context.general.id)}
            )
            assert forbidden.status_code == 403
            other = await search(context, "Atlas launch", workspace_id=str(context.foreign.id))
            assert other == []
            async with context.factory() as session:
                with pytest.raises(HTTPException) as error:
                    await MemoryService(session, context.eve.id).list_memories(context.general.id)
                assert error.value.status_code == 403
            del context.app.dependency_overrides[get_current_user]
            unauthenticated = await context.client.get(
                "/api/v1/memories", params={"workspace_id": str(context.general.id)}
            )
            assert unauthenticated.status_code == 401

    asyncio.run(run())


def test_archival_preserves_creator_cleanup_without_granting_other_writes() -> None:
    async def run() -> None:
        async with scenario() as context:
            private = await create_memory(context, "Archived private fact.")
            shared = await create_memory(context, "Archived shared fact.", scope="workspace")
            async with context.factory() as session:
                workspace = await session.get(Workspace, context.general.id)
                assert workspace is not None
                workspace.status = "archived"
                await session.commit()
            params = {"workspace_id": str(context.general.id)}
            blocked_create = await context.client.post(
                "/api/v1/memories",
                json={
                    **params,
                    "memory_type": "business_knowledge",
                    "content": "New archived fact",
                },
            )
            assert blocked_create.status_code == 409
            excluded = await context.client.patch(
                f"/api/v1/memories/{shared['id']}",
                params=params,
                json={"expected_version": 1, "status": "excluded"},
            )
            assert excluded.status_code == 200
            for payload in (
                {"expected_version": 2, "status": "active"},
                {
                    "expected_version": 2,
                    "status": "excluded",
                    "content": "Changed fact",
                    "change_reason": "Change",
                },
            ):
                blocked_change = await context.client.patch(
                    f"/api/v1/memories/{shared['id']}", params=params, json=payload
                )
                assert blocked_change.status_code == 409
            context.actor = context.bob
            forbidden = await context.client.delete(
                f"/api/v1/memories/{shared['id']}", params={**params, "expected_version": 2}
            )
            assert forbidden.status_code == 403
            context.actor = context.alice
            for record, version in ((private, 1), (shared, 2)):
                deleted = await context.client.delete(
                    f"/api/v1/memories/{record['id']}",
                    params={**params, "expected_version": version},
                )
                assert deleted.status_code == 204
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(MemoryRecord)) == 0
                assert await session.scalar(select(func.count()).select_from(MemoryVersion)) == 0

    asyncio.run(run())


def test_explicit_source_confirmation_does_not_automatically_save_messages() -> None:
    async def run() -> None:
        async with scenario() as context:
            conversation = await context.client.post(
                "/api/v1/conversations", json={"workspace_id": str(context.general.id)}
            )
            conversation_id = conversation.json()["id"]
            submitted = await context.client.post(
                f"/api/v1/conversations/{conversation_id}/messages",
                json={"content": "Maybe Atlas should launch in December."},
            )
            assert submitted.status_code == 201
            message = submitted.json()["user_message"]
            assert await search(context, "Atlas") == []
            assistant_id = submitted.json()["assistant_message"]["id"]
            invalid_source = await context.client.post(
                "/api/v1/memories",
                json={
                    "workspace_id": str(context.general.id),
                    "memory_type": "business_knowledge",
                    "content": "Inferred fact",
                    "source_message_id": assistant_id,
                },
            )
            assert invalid_source.status_code == 404
            context.actor = context.bob
            other_user_source = await context.client.post(
                "/api/v1/memories",
                json={
                    "workspace_id": str(context.general.id),
                    "memory_type": "business_knowledge",
                    "content": "Unconfirmed source",
                    "source_message_id": message["id"],
                },
            )
            assert other_user_source.status_code == 404
            context.actor = context.alice
            confirmed = await create_memory(
                context, "Atlas launch is confirmed for December.", source_message_id=message["id"]
            )
            assert confirmed["source_type"] == "conversation"
            assert confirmed["source_reference"] == message["id"]
            assert confirmed["verification_status"] == "user_confirmed"

    asyncio.run(run())


def test_correction_exclusion_supersession_and_hard_deletion_are_atomic_and_versioned() -> None:
    async def run() -> None:
        async with scenario() as context:
            record = await create_memory(
                context, "Atlas targets agencies.", fact_key="product.target"
            )
            memory_id = record["id"]
            params = {"workspace_id": str(context.general.id)}
            corrected = await context.client.patch(
                f"/api/v1/memories/{memory_id}",
                params=params,
                json={
                    "expected_version": 1,
                    "content": "Atlas targets mid-market businesses.",
                    "change_reason": "Founder confirmed target correction",
                },
            )
            assert corrected.status_code == 200
            assert corrected.json()["version_number"] == 2
            assert corrected.json()["source_reference"] == record["source_reference"]
            stale = await context.client.patch(
                f"/api/v1/memories/{memory_id}",
                params=params,
                json={"expected_version": 1, "status": "excluded"},
            )
            assert stale.status_code == 409
            excluded = await context.client.patch(
                f"/api/v1/memories/{memory_id}",
                params=params,
                json={"expected_version": 2, "status": "excluded"},
            )
            assert excluded.status_code == 200
            assert await search(context, "Atlas") == []
            restored = await context.client.patch(
                f"/api/v1/memories/{memory_id}",
                params=params,
                json={"expected_version": 3, "status": "active"},
            )
            assert restored.status_code == 200
            duplicate_topic = await context.client.post(
                "/api/v1/memories",
                json={
                    "workspace_id": str(context.general.id),
                    "memory_type": "business_knowledge",
                    "content": "Atlas targets enterprises.",
                    "fact_key": "product.target",
                },
            )
            assert duplicate_topic.status_code == 409
            replacement = await context.client.post(
                f"/api/v1/memories/{memory_id}/supersede",
                params=params,
                json={
                    "expected_version": 4,
                    "content": "Atlas targets enterprise clients.",
                    "change_reason": "Confirmed change of product direction",
                },
            )
            assert replacement.status_code == 201, replacement.text
            replacement_id = replacement.json()["id"]
            assert replacement.json()["supersedes_id"] == memory_id
            assert replacement.json()["scope"] == "private"
            assert [item["memory"]["id"] for item in await search(context, "Atlas")] == [
                replacement_id
            ]
            detail = await context.client.get(f"/api/v1/memories/{memory_id}", params=params)
            assert detail.json()["status"] == "superseded"
            assert detail.json()["versions_total"] == 5
            assert detail.json()["versions"][-1]["content_snapshot"] == "Atlas targets agencies."
            reactivate = await context.client.patch(
                f"/api/v1/memories/{memory_id}",
                params=params,
                json={"expected_version": 5, "status": "active"},
            )
            assert reactivate.status_code == 409
            stale_delete = await context.client.delete(
                f"/api/v1/memories/{replacement_id}", params={**params, "expected_version": 2}
            )
            assert stale_delete.status_code == 409
            deleted = await context.client.delete(
                f"/api/v1/memories/{memory_id}", params={**params, "expected_version": 5}
            )
            assert deleted.status_code == 204
            deleted_replacement = await context.client.delete(
                f"/api/v1/memories/{replacement_id}", params={**params, "expected_version": 1}
            )
            assert deleted_replacement.status_code == 204
            assert await search(context, "Atlas") == []
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(MemoryRecord)) == 0
                assert await session.scalar(select(func.count()).select_from(MemoryVersion)) == 0
                audits = list(
                    await session.scalars(
                        select(AuditEvent).where(AuditEvent.target_type == "memory")
                    )
                )
                assert len([audit for audit in audits if audit.event_type == "memory.deleted"]) == 2
                assert "Atlas targets" not in json.dumps([audit.details for audit in audits])

    asyncio.run(run())


def test_retrieval_filters_expired_records_and_validates_pagination_and_input() -> None:
    async def run() -> None:
        async with scenario() as context:
            now = datetime.now(UTC)
            invalid = await context.client.post(
                "/api/v1/memories",
                json={
                    "workspace_id": str(context.general.id),
                    "memory_type": "recent_operations",
                    "content": "Recent Atlas meeting",
                },
            )
            assert invalid.status_code == 400
            recent = await create_memory(
                context,
                "Recent Atlas supplier meeting.",
                memory_type="recent_operations",
                valid_until=(now + timedelta(days=7)).isoformat(),
            )
            await create_memory(
                context, "Atlas customer pilot starts in November.", scope="organization"
            )
            async with context.factory() as session:
                record = await session.get(MemoryRecord, recent["id"])
                assert record is not None
                record.valid_from = now - timedelta(days=2)
                record.valid_until = now - timedelta(days=1)
                await session.commit()
            assert await search(context, "supplier meeting") == []
            response = await context.client.get(
                "/api/v1/memories",
                params={"workspace_id": str(context.general.id), "limit": 1, "offset": 1},
            )
            assert response.status_code == 200
            assert response.json()["total"] == 2
            assert len(response.json()["items"]) == 1
            for payload in (
                {"query": " "},
                {"query": "Atlas", "limit": 21},
                {"query": "Atlas", "memory_type": "ephemeral_context"},
            ):
                invalid_search = await context.client.post(
                    "/api/v1/memories/search",
                    json={"workspace_id": str(context.general.id), **payload},
                )
                assert invalid_search.status_code == 422
            malformed = await context.client.get(
                "/api/v1/memories", params={"workspace_id": "invalid"}
            )
            assert malformed.status_code == 422

    asyncio.run(run())


def test_deterministic_lexical_retrieval_evaluation_and_query_safety() -> None:
    async def run() -> None:
        async with scenario() as context:
            preference = await create_memory(
                context, "Prefer concise customer email replies.", memory_type="founder_profile"
            )
            initiative = await create_memory(
                context,
                "Atlas customer pilot launches in November.",
                summary="Atlas product launch",
            )
            unrelated = await create_memory(context, "Supplier meeting concerns payment terms.")
            cases = [
                ("How should I write customer emails?", {preference["id"]}),
                ("email reply preference", {preference["id"]}),
                ("Atlas launch", {initiative["id"]}),
                ("supplier payment", {unrelated["id"]}),
                ("the and of", set()),
                ("hiking trails", set()),
            ]
            for query, expected in cases:
                records = await search(context, query)
                assert {item["memory"]["id"] for item in records} == expected
                scores = [item["score"] for item in records]
                assert scores == sorted(scores, reverse=True)
                assert all(0 < score <= 1 for score in scores)
            assert len(await search(context, "customer", memory_type="founder_profile")) == 1
            assert await search(context, "Atlas", source_type="conversation") == []
            assert (
                await search(
                    context,
                    "Atlas",
                    updated_since=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
                )
                == []
            )
            await search(context, "'); DROP TABLE memory_records; --")
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(MemoryRecord)) == 3

    asyncio.run(run())


def test_concurrent_duplicate_creation_corrections_and_supersession_do_not_lose_data() -> None:
    async def run() -> None:
        async with scenario() as context:
            actor_id, workspace_id = context.alice.id, context.general.id
            payload = MemoryCreateRequest(
                workspace_id=workspace_id,
                memory_type="business_knowledge",
                scope="workspace",
                content="Atlas launch direction.",
                fact_key="atlas.direction",
            )

            async def create() -> Any:
                async with context.factory() as session:
                    try:
                        return await MemoryService(session, actor_id).create(payload)
                    except MemoryError as error:
                        return error

            outcomes = await asyncio.gather(create(), create())
            records = [result for result in outcomes if isinstance(result, MemoryRecord)]
            assert len(records) == 1
            assert (
                len(
                    [
                        result
                        for result in outcomes
                        if isinstance(result, MemoryError) and result.status_code == 409
                    ]
                )
                == 1
            )
            memory_id = records[0].id

            async def correct(content: str) -> Any:
                async with context.factory() as session:
                    try:
                        return await MemoryService(session, actor_id).update(
                            workspace_id,
                            memory_id,
                            MemoryUpdateRequest(
                                expected_version=1,
                                content=content,
                                change_reason="Explicit correction",
                            ),
                        )
                    except MemoryError as error:
                        return error

            corrected = await asyncio.gather(
                correct("Atlas launch direction is agencies."),
                correct("Atlas launch direction is businesses."),
            )
            assert len([result for result in corrected if isinstance(result, MemoryRecord)]) == 1
            assert (
                len(
                    [
                        result
                        for result in corrected
                        if isinstance(result, MemoryError) and result.code == "stale_memory_version"
                    ]
                )
                == 1
            )

            async def supersede() -> Any:
                async with context.factory() as session:
                    try:
                        return await MemoryService(session, actor_id).supersede(
                            workspace_id,
                            memory_id,
                            MemorySupersedeRequest(
                                expected_version=2,
                                content="Atlas launch direction is enterprise.",
                                change_reason="Confirmed new direction",
                            ),
                        )
                    except MemoryError as error:
                        return error

            superseded = await asyncio.gather(supersede(), supersede())
            assert len([result for result in superseded if isinstance(result, MemoryRecord)]) == 1
            async with context.factory() as session:
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(MemoryRecord)
                        .where(MemoryRecord.status == "active")
                    )
                    == 1
                )
                assert await session.scalar(select(func.count()).select_from(MemoryVersion)) == 4

    asyncio.run(run())


def test_database_write_and_deletion_failures_roll_back_and_redact_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def run() -> None:
        async with scenario() as context:
            record = await create_memory(context, "Atlas retained business fact.")

            async def failing_audit(*args: Any, **kwargs: Any) -> None:
                raise SQLAlchemyError("private-database-detail-not-for-users")

            monkeypatch.setattr("app.memory.service.record_audit_event", failing_audit)
            failed = await context.client.post(
                "/api/v1/memories",
                json={
                    "workspace_id": str(context.general.id),
                    "memory_type": "business_knowledge",
                    "content": "Should be rolled back",
                },
            )
            assert failed.status_code == 503
            assert "private-database-detail" not in failed.text
            deletion = await context.client.delete(
                f"/api/v1/memories/{record['id']}",
                params={"workspace_id": str(context.general.id), "expected_version": 1},
            )
            assert deletion.status_code == 503
            assert [item["memory"]["id"] for item in await search(context, "Atlas")] == [
                record["id"]
            ]
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(MemoryRecord)) == 1
                assert await session.scalar(select(func.count()).select_from(MemoryVersion)) == 1

    asyncio.run(run())


def test_conversations_use_only_shared_relevant_current_memory_without_merging_histories() -> None:
    async def run() -> None:
        async with scenario() as context:
            await create_memory(context, "Atlas private confidential plan.")
            workspace_memory = await create_memory(
                context, "Atlas general-only workspace launch plan.", scope="workspace"
            )
            shared = await create_memory(
                context, "Atlas organization launch plan.", scope="organization"
            )
            general_response = await context.client.post(
                "/api/v1/conversations",
                json={"workspace_id": str(context.general.id), "title": "General-only discussion"},
            )
            general_id = general_response.json()["id"]
            context.gateway.reply = "OLD_ATLAS_ASSISTANT_REPLY"
            first = await context.client.post(
                f"/api/v1/conversations/{general_id}/messages",
                json={"content": "What is the Atlas launch plan? UNIQUETRANSCRIPT9F64"},
            )
            assert first.status_code == 201, first.text
            prompt = "\n".join(message.content for message in context.gateway.requests[-1].messages)
            assert "Atlas organization launch plan" in prompt
            assert "general-only workspace launch plan" in prompt
            assert "private confidential" not in prompt
            references = first.json()["assistant_message"]["content_metadata"]["memory_context"][
                "references"
            ]
            assert {reference["id"] for reference in references} == {
                workspace_memory["id"],
                shared["id"],
            }
            assert "Atlas organization launch plan" not in json.dumps(
                first.json()["assistant_message"]["content_metadata"]
            )
            daily_response = await context.client.post(
                "/api/v1/conversations",
                json={"workspace_id": str(context.daily.id), "conversation_type": "daily_user"},
            )
            daily_id = daily_response.json()["id"]
            context.gateway.reply = "Daily test response"
            daily = await context.client.post(
                f"/api/v1/conversations/{daily_id}/messages",
                json={"content": "What is the Atlas launch plan?"},
            )
            assert daily.status_code == 201
            daily_prompt = "\n".join(
                message.content for message in context.gateway.requests[-1].messages
            )
            assert "Atlas organization launch plan" in daily_prompt
            assert "UNIQUETRANSCRIPT9F64" not in daily_prompt
            assert "general-only workspace launch plan" not in daily_prompt
            changed = await context.client.patch(
                f"/api/v1/memories/{shared['id']}",
                params={"workspace_id": str(context.general.id)},
                json={
                    "expected_version": 1,
                    "content": "Atlas organization launch plan has changed.",
                    "change_reason": "Confirmed correction",
                },
            )
            assert changed.status_code == 200
            followup = await context.client.post(
                f"/api/v1/conversations/{general_id}/messages",
                json={"content": "Explain the Atlas launch plan now."},
            )
            assert followup.status_code == 201
            fresh_prompt = "\n".join(
                message.content for message in context.gateway.requests[-1].messages
            )
            assert "OLD_ATLAS_ASSISTANT_REPLY" not in fresh_prompt
            history = await context.client.get(f"/api/v1/conversations/{general_id}/messages")
            assert any(
                message["content"] == "OLD_ATLAS_ASSISTANT_REPLY" for message in history.json()
            )
            async with context.factory() as session:
                assert await session.scalar(select(func.count()).select_from(MemoryRecord)) == 3

    asyncio.run(run())


@pytest.mark.parametrize("change", ["delete", "exclude", "correct", "supersede"])
def test_transitive_memory_followups_do_not_reintroduce_removed_or_old_facts(change: str) -> None:
    async def run() -> None:
        async with scenario() as context:
            record = await create_memory(
                context, "Atlas customer pilot targets agencies.", scope="organization"
            )
            created = await context.client.post(
                "/api/v1/conversations", json={"workspace_id": str(context.general.id)}
            )
            conversation_id = created.json()["id"]
            path = f"/api/v1/conversations/{conversation_id}/messages"
            context.gateway.reply = "OLD_DIRECT_AGENCY_FACT"
            first = await context.client.post(path, json={"content": "Tell me about Atlas pilot."})
            assert first.status_code == 201
            context.gateway.reply = "OLD_TRANSITIVE_AGENCY_FACT"
            followup = await context.client.post(
                path, json={"content": "Repeat the preceding answer."}
            )
            assert followup.status_code == 201
            metadata = followup.json()["assistant_message"]["content_metadata"]["memory_context"]
            assert metadata["context_characters"] == 0
            assert metadata["direct_reference_count"] == 0
            assert metadata["references"] == [{"id": record["id"], "version": 1}]
            params = {"workspace_id": str(context.general.id)}
            memory_path = f"/api/v1/memories/{record['id']}"
            if change == "delete":
                changed = await context.client.delete(
                    memory_path, params={**params, "expected_version": 1}
                )
                assert changed.status_code == 204
            elif change == "exclude":
                changed = await context.client.patch(
                    memory_path, params=params, json={"expected_version": 1, "status": "excluded"}
                )
                assert changed.status_code == 200
            elif change == "correct":
                changed = await context.client.patch(
                    memory_path,
                    params=params,
                    json={
                        "expected_version": 1,
                        "content": "Atlas pilot targets enterprise teams.",
                        "change_reason": "Explicit correction",
                    },
                )
                assert changed.status_code == 200
            else:
                changed = await context.client.post(
                    f"{memory_path}/supersede",
                    params=params,
                    json={
                        "expected_version": 1,
                        "content": "Atlas pilot targets enterprise teams.",
                        "change_reason": "Explicit supersession",
                    },
                )
                assert changed.status_code == 201
            context.gateway.reply = "Fresh response"
            latest = await context.client.post(path, json={"content": "What do we know now?"})
            assert latest.status_code == 201
            prompt = "\n".join(message.content for message in context.gateway.requests[-1].messages)
            assert "OLD_DIRECT_AGENCY_FACT" not in prompt
            assert "OLD_TRANSITIVE_AGENCY_FACT" not in prompt
            transcript = await context.client.get(
                f"/api/v1/conversations/{conversation_id}/messages"
            )
            assert any(
                message["content"] == "OLD_TRANSITIVE_AGENCY_FACT" for message in transcript.json()
            )

    asyncio.run(run())


def test_memory_context_failure_does_not_call_provider_or_erase_user_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def run() -> None:
        async with scenario() as context:
            created = await context.client.post(
                "/api/v1/conversations", json={"workspace_id": str(context.general.id)}
            )
            conversation_id = created.json()["id"]

            async def fail_search(*args: Any, **kwargs: Any) -> Any:
                raise MemoryError("Internal context detail", status_code=503)

            monkeypatch.setattr(MemoryService, "search", fail_search)
            submitted = await context.client.post(
                f"/api/v1/conversations/{conversation_id}/messages",
                json={"content": "Retain this user message."},
            )
            assert submitted.status_code == 201, submitted.text
            assert submitted.json()["user_message"]["content"] == "Retain this user message."
            assert submitted.json()["assistant_message"]["status"] == "failed"
            assert "temporarily unavailable" in submitted.json()["generation_error"]
            assert "Internal context detail" not in submitted.text
            assert context.gateway.requests == []

    asyncio.run(run())
