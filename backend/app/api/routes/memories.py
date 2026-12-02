from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db_session
from app.db.models import MemoryRecord, User
from app.memory.service import MemoryService, is_current
from app.memory.types import MemoryScope, MemoryStatus, MemoryType
from app.schemas.memory import (
    MemoryCreateRequest,
    MemoryDetailResponse,
    MemoryListResponse,
    MemoryResponse,
    MemorySearchRequest,
    MemorySearchResponse,
    MemorySupersedeRequest,
    MemoryUpdateRequest,
    MemoryVersionResponse,
    ScoredMemoryResponse,
)

router = APIRouter(prefix="/memories", tags=["Memory"])


def memory_response(record: MemoryRecord, service: MemoryService) -> MemoryResponse:
    values = {
        name: getattr(record, name)
        for name in MemoryResponse.model_fields
        if name not in {"can_edit", "is_current"}
    }
    return MemoryResponse.model_validate(
        {
            **values,
            "can_edit": service.can_edit(record),
            "is_current": is_current(record, datetime.now(UTC)),
        }
    )


def memory_service(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MemoryService:
    return MemoryService(session, current_user.id)


@router.post("", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryCreateRequest, service: MemoryService = Depends(memory_service)
) -> MemoryResponse:
    return memory_response(await service.create(payload), service)


@router.get("", response_model=MemoryListResponse)
async def list_memories(
    workspace_id: UUID | None = None,
    organization_id: UUID | None = None,
    memory_type: MemoryType | None = None,
    scope: MemoryScope | None = None,
    status: MemoryStatus | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: MemoryService = Depends(memory_service),
) -> MemoryListResponse:
    records, total = await service.list_memories(
        workspace_id,
        organization_id=organization_id,
        memory_type=memory_type,
        scope=scope,
        status=status,
        limit=limit,
        offset=offset,
    )
    return MemoryListResponse(
        items=[memory_response(record, service) for record in records],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/search", response_model=MemorySearchResponse)
async def search_memories(
    payload: MemorySearchRequest, service: MemoryService = Depends(memory_service)
) -> MemorySearchResponse:
    records = await service.search(payload)
    return MemorySearchResponse(
        items=[
            ScoredMemoryResponse(memory=memory_response(record, service), score=score)
            for record, score in records
        ]
    )


@router.get("/{memory_id}", response_model=MemoryDetailResponse)
async def get_memory(
    memory_id: UUID,
    workspace_id: UUID | None = None,
    organization_id: UUID | None = None,
    service: MemoryService = Depends(memory_service),
) -> MemoryDetailResponse:
    record, versions, total = await service.detail(
        workspace_id, memory_id, organization_id=organization_id
    )
    return MemoryDetailResponse(
        **memory_response(record, service).model_dump(),
        versions=[MemoryVersionResponse.model_validate(version) for version in versions],
        versions_total=total,
    )


@router.patch("/{memory_id}", response_model=MemoryResponse)
async def update_memory(
    memory_id: UUID,
    payload: MemoryUpdateRequest,
    workspace_id: UUID | None = None,
    organization_id: UUID | None = None,
    service: MemoryService = Depends(memory_service),
) -> MemoryResponse:
    return memory_response(
        await service.update(workspace_id, memory_id, payload, organization_id=organization_id),
        service,
    )


@router.post(
    "/{memory_id}/supersede", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED
)
async def supersede_memory(
    memory_id: UUID,
    payload: MemorySupersedeRequest,
    workspace_id: UUID | None = None,
    organization_id: UUID | None = None,
    service: MemoryService = Depends(memory_service),
) -> MemoryResponse:
    return memory_response(
        await service.supersede(workspace_id, memory_id, payload, organization_id=organization_id),
        service,
    )


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: UUID,
    expected_version: int = Query(ge=1),
    workspace_id: UUID | None = None,
    organization_id: UUID | None = None,
    service: MemoryService = Depends(memory_service),
) -> Response:
    await service.delete(workspace_id, memory_id, expected_version, organization_id=organization_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
