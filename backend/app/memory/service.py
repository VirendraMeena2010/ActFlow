from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import perf_counter
from uuid import UUID

import structlog
from sqlalchemy import Text, and_, any_, cast, func, or_, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.db.models import Conversation, MemoryRecord, MemoryVersion, Message, Workspace
from app.memory.embeddings import delete_embedding, generate_embedding, store_embedding
from app.memory.types import MemoryError, MemoryScope, MemoryStatus, MemoryType
from app.schemas.memory import (
    MemoryCreateRequest,
    MemorySearchRequest,
    MemorySupersedeRequest,
    MemoryUpdateRequest,
)
from app.services.access import (
    get_authorized_organization,
    get_authorized_workspace,
    get_authorized_workspace_for_admin,
    require_organization_admin,
)
from app.services.audit import record_audit_event

logger = structlog.get_logger(__name__)


def content_fingerprint(content: str) -> str:
    normalized = " ".join(content.casefold().split())
    return sha256(normalized.encode("utf-8")).hexdigest()


def is_current(record: MemoryRecord, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    return (
        record.status == MemoryStatus.ACTIVE
        and record.deleted_at is None
        and record.valid_from <= now
        and (record.valid_until is None or record.valid_until > now)
    )


def validate_validity(memory_type: str, valid_until: datetime | None, now: datetime) -> None:
    if valid_until is not None:
        if valid_until.tzinfo is None or valid_until <= now:
            raise MemoryError("Memory expiry must be a timezone-aware future date.")
    if memory_type == MemoryType.RECENT_OPERATIONS:
        if valid_until is None or valid_until > now + timedelta(days=14):
            raise MemoryError("Recent Operations requires an explicit expiry within 14 days.")


@dataclass(frozen=True)
class MemoryAccess:
    organization_id: UUID
    user_id: UUID
    role: str
    workspace: Workspace | None = None

    def read_scopes(self, *, include_private: bool = True) -> tuple[MemoryScope, ...]:
        if self.role not in {"admin", "member"}:
            return ()
        scopes = [MemoryScope.ORGANIZATION]
        if self.workspace is not None:
            scopes.append(MemoryScope.WORKSPACE)
        if include_private:
            scopes.append(
                MemoryScope.ADMIN_PRIVATE if self.role == "admin" else MemoryScope.PRIVATE
            )
        return tuple(scopes)

    def can_create(self, scope: MemoryScope) -> bool:
        return scope in self.read_scopes() and (
            scope != MemoryScope.WORKSPACE or self.role == "admin"
        )

    def can_read(self, record: MemoryRecord, *, include_private: bool = True) -> bool:
        if (
            record.organization_id != self.organization_id
            or record.deleted_at is not None
            or record.scope not in self.read_scopes(include_private=include_private)
        ):
            return False
        if record.scope in {MemoryScope.PRIVATE, MemoryScope.ADMIN_PRIVATE}:
            return record.owner_user_id == self.user_id and record.workspace_id is None
        if record.scope == MemoryScope.WORKSPACE:
            return (
                self.workspace is not None
                and record.workspace_id == self.workspace.id
                and record.owner_user_id is None
            )
        return record.workspace_id is None and record.owner_user_id is None

    def can_edit(self, record: MemoryRecord) -> bool:
        if not self.can_read(record) or not self.can_create(MemoryScope(record.scope)):
            return False
        # Workspace knowledge is Admin-managed; organization knowledge keeps creator authority.
        return record.scope == MemoryScope.WORKSPACE or record.created_by == self.user_id


class MemoryService:
    def __init__(self, session: AsyncSession, user_id: UUID):
        self.session = session
        self.user_id = user_id
        self._access: MemoryAccess | None = None

    @asynccontextmanager
    async def _transaction(self, *, write: bool = False) -> AsyncIterator[None]:
        try:
            yield
            if write:
                await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise MemoryError(
                "Memory conflicts with an existing record. Refresh and use an explicit "
                "correction or supersession instead.",
                status_code=409,
                code="memory_conflict",
            ) from exc
        except SQLAlchemyError as exc:
            await self.session.rollback()
            logger.error("memory_database_failure", exception_type=type(exc).__name__)
            raise MemoryError(
                "Memory is temporarily unavailable. Please try again.",
                status_code=503,
                code="memory_unavailable",
            ) from exc
        except BaseException:
            await self.session.rollback()
            raise

    async def _authorize(
        self,
        workspace_id: UUID | None,
        organization_id: UUID | None = None,
        *,
        write: bool = False,
        privacy_cleanup: bool = False,
    ) -> MemoryAccess:
        self._access = None
        workspace = None
        if organization_id is None:
            if workspace_id is None:
                raise MemoryError("An organization or workspace context is required.")
            # The legacy workspace-only contract remains an employee path, never an Admin override.
            workspace = await get_authorized_workspace(
                self.session, workspace_id, self.user_id, lock=write
            )
            organization_id = workspace.organization_id
        organization, membership = await get_authorized_organization(
            self.session, organization_id, self.user_id, lock=write
        )
        if membership.role == "admin":
            await require_organization_admin(
                self.session, organization.id, self.user_id, lock=write
            )
            if workspace_id is not None and workspace is None:
                workspace = await get_authorized_workspace_for_admin(
                    self.session, workspace_id, self.user_id, lock=write
                )
        elif membership.role == "member":
            if workspace_id is None:
                raise MemoryError(
                    "Employee memory requires an authorized workspace.",
                    status_code=403,
                    code="no_access",
                )
            if workspace is None:
                workspace = await get_authorized_workspace(
                    self.session, workspace_id, self.user_id, lock=write
                )
        else:
            raise MemoryError("Memory access is not available.", status_code=403, code="no_access")
        if workspace is not None and (
            workspace.organization_id != organization.id or workspace.deleted_at is not None
        ):
            raise MemoryError("Memory access is not available.", status_code=403, code="no_access")
        if (
            write
            and workspace is not None
            and workspace.status != "active"
            and not (privacy_cleanup and workspace.status == "archived")
        ):
            raise MemoryError(
                "Archived workspaces only permit memory exclusion or deletion.",
                status_code=409,
                code="archived_workspace",
            )
        self._access = MemoryAccess(organization.id, self.user_id, membership.role, workspace)
        return self._access

    def can_edit(self, record: MemoryRecord) -> bool:
        return self._access is not None and self._access.can_edit(record)

    @staticmethod
    def _scope(scope: MemoryScope | str) -> MemoryScope:
        try:
            return MemoryScope(scope)
        except (TypeError, ValueError):
            raise MemoryError("Invalid memory scope.") from None

    def _visibility(
        self, access: MemoryAccess, *, include_private: bool = True
    ) -> ColumnElement[bool]:
        scopes = []
        for scope in access.read_scopes(include_private=include_private):
            if scope in {MemoryScope.PRIVATE, MemoryScope.ADMIN_PRIVATE}:
                condition = and_(
                    MemoryRecord.scope == scope,
                    MemoryRecord.owner_user_id == self.user_id,
                    MemoryRecord.workspace_id.is_(None),
                )
            elif scope == MemoryScope.WORKSPACE and access.workspace is not None:
                condition = and_(
                    MemoryRecord.scope == scope,
                    MemoryRecord.workspace_id == access.workspace.id,
                    MemoryRecord.owner_user_id.is_(None),
                )
            else:
                condition = and_(
                    MemoryRecord.scope == scope,
                    MemoryRecord.workspace_id.is_(None),
                    MemoryRecord.owner_user_id.is_(None),
                )
            scopes.append(condition)
        return and_(
            MemoryRecord.organization_id == access.organization_id,
            MemoryRecord.deleted_at.is_(None),
            or_(False, *scopes),
        )

    @staticmethod
    def _current_filter(now: datetime) -> ColumnElement[bool]:
        return and_(
            MemoryRecord.status == MemoryStatus.ACTIVE,
            MemoryRecord.valid_from <= now,
            or_(MemoryRecord.valid_until.is_(None), MemoryRecord.valid_until > now),
        )

    async def _record(
        self,
        access: MemoryAccess,
        memory_id: UUID,
        *,
        write: bool = False,
        expected_version: int | None = None,
    ) -> MemoryRecord:
        statement = select(MemoryRecord).where(
            MemoryRecord.id == memory_id, self._visibility(access)
        )
        if write:
            statement = statement.with_for_update()
        record = await self.session.scalar(statement)
        if record is None or not access.can_read(record):
            raise MemoryError("Memory not found.", status_code=404, code="memory_not_found")
        if write:
            if not access.can_edit(record):
                raise MemoryError(
                    "You cannot change memory in this scope.", status_code=403, code="no_access"
                )
            if type(expected_version) is not int or expected_version < 1:
                raise MemoryError("A positive integer memory version is required.")
            if record.version_number != expected_version:
                raise MemoryError(
                    "Memory has changed. Refresh before applying this change.",
                    status_code=409,
                    code="stale_memory_version",
                )
        return record

    async def _source(self, access: MemoryAccess, message_id: UUID | None) -> tuple[str, str]:
        if message_id is None:
            return "user_input", str(self.user_id)
        if access.role != "member" or access.workspace is None:
            raise MemoryError(
                "Conversation sources require employee workspace access.",
                status_code=403,
                code="no_access",
            )
        source = await self.session.scalar(
            select(Message.id)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .where(
                Message.id == message_id,
                Message.organization_id == access.organization_id,
                Conversation.organization_id == access.organization_id,
                Conversation.workspace_id == access.workspace.id,
                Conversation.created_by == self.user_id,
                Conversation.deleted_at.is_(None),
                Message.deleted_at.is_(None),
                Message.sender_type == "user",
                Message.sender_id == self.user_id,
                Message.status == "completed",
            )
        )
        if source is None:
            raise MemoryError(
                "The source must be your own completed message in this workspace.",
                status_code=404,
                code="memory_source_not_found",
            )
        return "conversation", str(source)

    def _version(self, record: MemoryRecord, change_type: str, reason: str | None = None) -> None:
        self.session.add(
            MemoryVersion(
                memory_record_id=record.id,
                version_number=record.version_number,
                content_snapshot=record.content,
                summary_snapshot=record.summary,
                change_type=change_type,
                change_reason=reason,
                changed_by=self.user_id,
            )
        )

    async def _audit(self, record: MemoryRecord, action: str) -> None:
        await record_audit_event(
            self.session,
            organization_id=record.organization_id,
            actor_user_id=self.user_id,
            event_type=f"memory.{action}",
            target_type="memory",
            target_id=str(record.id),
            details={
                "scope": record.scope,
                "memory_type": record.memory_type,
                "version_number": record.version_number,
            },
        )

    async def _create_record(
        self,
        access: MemoryAccess,
        payload: MemoryCreateRequest,
        *,
        supersedes_id: UUID | None = None,
    ) -> MemoryRecord:
        scope = self._scope(payload.scope)
        if not access.can_create(scope):
            raise MemoryError(
                "You cannot create memory in this scope.", status_code=403, code="no_access"
            )
        now = datetime.now(UTC)
        validate_validity(payload.memory_type, payload.valid_until, now)
        source_type, source_reference = await self._source(access, payload.source_message_id)
        record = MemoryRecord(
            organization_id=access.organization_id,
            workspace_id=(
                access.workspace.id
                if scope == MemoryScope.WORKSPACE and access.workspace is not None
                else None
            ),
            owner_user_id=(
                self.user_id if scope in {MemoryScope.PRIVATE, MemoryScope.ADMIN_PRIVATE} else None
            ),
            created_by=self.user_id,
            scope=scope,
            memory_type=payload.memory_type,
            content=payload.content,
            content_hash=content_fingerprint(payload.content),
            summary=payload.summary or None,
            fact_key=payload.fact_key,
            source_type=source_type,
            source_reference=source_reference,
            verification_status="user_confirmed",
            status=MemoryStatus.ACTIVE,
            version_number=1,
            valid_from=now,
            valid_until=payload.valid_until,
            supersedes_id=supersedes_id,
        )
        self.session.add(record)
        await self.session.flush()
        self._version(record, "created")
        await self._audit(record, "created")
        return record

    async def create(self, payload: MemoryCreateRequest) -> MemoryRecord:
        async with self._transaction(write=True):
            access = await self._authorize(
                payload.workspace_id, payload.organization_id, write=True
            )
            record = await self._create_record(access, payload)
        await self._refresh_embedding(record)
        return record

    async def _refresh_embedding(self, record: MemoryRecord) -> None:
        """Persist a durable embedding separately from the memory write.

        Embedding generation and storage are best-effort by design: the memory
        record is already committed and authoritative, so a provider outage or a
        missing pgvector extension leaves the record non-indexed for semantic
        retrieval instead of failing the user's write. Only safe failure
        information is logged.
        """
        try:
            vector = await generate_embedding(record.content)
            if vector is None:
                return
            # The embedding write lives in its own savepoint. A failure rolls back
            # only that statement, so unrelated work on the caller's session is
            # never discarded - the previous implementation rolled back the whole
            # session from a post-commit path.
            async with self.session.begin_nested():
                await store_embedding(self.session, record, vector)
            await self.session.commit()
        except Exception as exc:  # noqa: BLE001 - never fail a committed memory write
            # The savepoint is already rolled back by the context manager; no
            # session-wide rollback is attempted here.
            logger.warning(
                "memory_embedding_unavailable",
                exception_type=type(exc).__name__,
                memory_id=str(record.id),
            )


    async def list_memories(
        self,
        workspace_id: UUID | None = None,
        *,
        organization_id: UUID | None = None,
        memory_type: MemoryType | None = None,
        scope: MemoryScope | None = None,
        status: MemoryStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[MemoryRecord], int]:
        if not 1 <= limit <= 100 or offset < 0:
            raise MemoryError("Invalid memory pagination.")
        if scope is not None:
            scope = self._scope(scope)
        async with self._transaction():
            access = await self._authorize(workspace_id, organization_id)
            filters = [self._visibility(access)]
            if memory_type is not None:
                filters.append(MemoryRecord.memory_type == memory_type)
            if scope is not None:
                filters.append(MemoryRecord.scope == scope)
            if status is not None:
                filters.append(MemoryRecord.status == status)
            total = int(
                await self.session.scalar(
                    select(func.count()).select_from(MemoryRecord).where(*filters)
                )
                or 0
            )
            records = await self.session.scalars(
                select(MemoryRecord)
                .where(*filters)
                .order_by(MemoryRecord.updated_at.desc(), MemoryRecord.id)
                .limit(limit)
                .offset(offset)
            )
            return [record for record in records if access.can_read(record)], total

    async def detail(
        self,
        workspace_id: UUID | None,
        memory_id: UUID,
        *,
        organization_id: UUID | None = None,
    ) -> tuple[MemoryRecord, list[MemoryVersion], int]:
        async with self._transaction():
            access = await self._authorize(workspace_id, organization_id)
            record = await self._record(access, memory_id)
            total = int(
                await self.session.scalar(
                    select(func.count())
                    .select_from(MemoryVersion)
                    .where(MemoryVersion.memory_record_id == record.id)
                )
                or 0
            )
            versions = await self.session.scalars(
                select(MemoryVersion)
                .where(MemoryVersion.memory_record_id == record.id)
                .order_by(MemoryVersion.version_number.desc())
                .limit(100)
            )
            return record, list(versions), total

    async def update(
        self,
        workspace_id: UUID | None,
        memory_id: UUID,
        payload: MemoryUpdateRequest,
        *,
        organization_id: UUID | None = None,
    ) -> MemoryRecord:
        async with self._transaction(write=True):
            changes = payload.model_fields_set
            cleanup = payload.status == "excluded" and not changes & {
                "content",
                "summary",
                "valid_until",
            }
            access = await self._authorize(
                workspace_id, organization_id, write=True, privacy_cleanup=cleanup
            )
            record = await self._record(
                access, memory_id, write=True, expected_version=payload.expected_version
            )
            if record.status == MemoryStatus.SUPERSEDED:
                raise MemoryError(
                    "Superseded memories cannot be reactivated or corrected.", status_code=409
                )
            if "valid_until" in changes or payload.status == "active":
                expiry = payload.valid_until if "valid_until" in changes else record.valid_until
                validate_validity(record.memory_type, expiry, datetime.now(UTC))
            if "content" in changes and payload.content is not None:
                record.content = payload.content
                record.content_hash = content_fingerprint(payload.content)
            if "summary" in changes:
                record.summary = payload.summary or None
            if "valid_until" in changes:
                record.valid_until = payload.valid_until
            if payload.status is not None:
                record.status = payload.status
            record.version_number += 1
            await self.session.flush()
            change_type = "corrected" if changes & {"content", "summary"} else "validity_changed"
            if "status" in changes:
                change_type = (
                    "excluded" if record.status == MemoryStatus.EXCLUDED else "reactivated"
                )
            self._version(record, change_type, payload.change_reason)
            await self._audit(record, change_type)
        await self._refresh_embedding(record)
        return record

    async def supersede(
        self,
        workspace_id: UUID | None,
        memory_id: UUID,
        payload: MemorySupersedeRequest,
        *,
        organization_id: UUID | None = None,
    ) -> MemoryRecord:
        async with self._transaction(write=True):
            access = await self._authorize(workspace_id, organization_id, write=True)
            record = await self._record(
                access, memory_id, write=True, expected_version=payload.expected_version
            )
            if record.status == MemoryStatus.SUPERSEDED:
                raise MemoryError("This memory has already been superseded.", status_code=409)
            replacement = MemoryCreateRequest(
                workspace_id=workspace_id,
                organization_id=access.organization_id,
                scope=MemoryScope(record.scope),
                memory_type=MemoryType(record.memory_type),
                content=payload.content,
                summary=payload.summary,
                fact_key=record.fact_key,
                source_message_id=payload.source_message_id,
                valid_until=payload.valid_until,
            )
            record.status = MemoryStatus.SUPERSEDED
            record.version_number += 1
            await self.session.flush()
            self._version(record, "superseded", payload.change_reason)
            await self._audit(record, "superseded")
            replacement_record = await self._create_record(
                access, replacement, supersedes_id=record.id
            )
            # Invalidate the superseded record's embedding in the same
            # transaction that superseded it; retrieval also filters it out by
            # status, so a failure here can never surface stale content.
            await delete_embedding(self.session, record.id)
        await self._refresh_embedding(replacement_record)
        return replacement_record

    async def delete(
        self,
        workspace_id: UUID | None,
        memory_id: UUID,
        expected_version: int,
        *,
        organization_id: UUID | None = None,
    ) -> None:
        async with self._transaction(write=True):
            access = await self._authorize(
                workspace_id, organization_id, write=True, privacy_cleanup=True
            )
            record = await self._record(
                access, memory_id, write=True, expected_version=expected_version
            )
            await self._audit(record, "deleted")
            # The embedding row and the generated search document disappear in the
            # same transaction as the record itself.
            await delete_embedding(self.session, record.id)
            # The generated search document and version snapshots disappear in the same transaction.
            await self.session.delete(record)

    async def search(
        self, payload: MemorySearchRequest, *, include_private: bool = True
    ) -> list[tuple[MemoryRecord, float]]:
        started = perf_counter()
        scope = self._scope(payload.scope) if payload.scope is not None else None
        async with self._transaction():
            access = await self._authorize(payload.workspace_id, payload.organization_id)
            filters = [
                self._visibility(access, include_private=include_private),
                self._current_filter(datetime.now(UTC)),
            ]
            if payload.memory_type is not None:
                filters.append(MemoryRecord.memory_type == payload.memory_type)
            if scope is not None:
                filters.append(MemoryRecord.scope == scope)
            if payload.source_type is not None:
                filters.append(MemoryRecord.source_type == payload.source_type)
            if payload.updated_since is not None:
                filters.append(MemoryRecord.updated_at >= payload.updated_since)
            # Parse plain text before OR-ing stemmed terms; user operators never become SQL.
            parsed = func.plainto_tsquery("english", payload.query)
            query = cast(func.replace(cast(parsed, Text), " & ", " | "), TSQUERY)
            score = func.ts_rank_cd(MemoryRecord.search_document, query, 32)
            lexemes = (
                func.unnest(func.tsvector_to_array(MemoryRecord.search_document))
                .table_valued("lexeme")
                .render_derived()
            )
            query_lexemes = func.tsvector_to_array(func.to_tsvector("english", payload.query))
            matched_terms = (
                select(func.count())
                .select_from(lexemes)
                .where(lexemes.c.lexeme == any_(query_lexemes))
                .correlate(MemoryRecord)
                .scalar_subquery()
            )
            result = await self.session.execute(
                select(MemoryRecord, score, matched_terms)
                .where(*filters, MemoryRecord.search_document.bool_op("@@")(query))
                .order_by(
                    matched_terms.desc(),
                    score.desc(),
                    MemoryRecord.updated_at.desc(),
                    MemoryRecord.id,
                )
                .limit(payload.limit)
            )
            candidates = [
                row
                for row in result.all()
                if access.can_read(row[0], include_private=include_private) and is_current(row[0])
            ]
            best_coverage = max((row[2] for row in candidates), default=0)
            records = []
            seen: set[UUID] = set()
            for record, rank, coverage in candidates:
                if coverage == best_coverage and record.id not in seen:
                    records.append((record, float(rank)))
                    seen.add(record.id)
            logger.info(
                "memory_retrieval_completed",
                organization_id=str(access.organization_id),
                workspace_id=str(access.workspace.id) if access.workspace is not None else None,
                method="lexical",
                result_count=len(records),
                candidate_count=len(candidates),
                matched_terms=best_coverage,
                latency_ms=round((perf_counter() - started) * 1000, 3),
            )
            return records

    async def current_shared_versions(
        self,
        workspace_id: UUID | None,
        memory_ids: set[UUID],
        *,
        organization_id: UUID | None = None,
    ) -> dict[UUID, int]:
        if len(memory_ids) > 500 or any(not isinstance(value, UUID) for value in memory_ids):
            raise MemoryError("Memory references must contain at most 500 valid identifiers.")
        async with self._transaction():
            access = await self._authorize(workspace_id, organization_id)
            if not memory_ids:
                return {}
            result = await self.session.execute(
                select(MemoryRecord.id, MemoryRecord.version_number).where(
                    self._visibility(access, include_private=False),
                    self._current_filter(datetime.now(UTC)),
                    MemoryRecord.id.in_(memory_ids),
                )
            )
            return {row[0]: row[1] for row in result}
