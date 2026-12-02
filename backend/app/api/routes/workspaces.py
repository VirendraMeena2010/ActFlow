from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_organization_membership, require_workspace_access
from app.db import get_db_session
from app.db.models import OrganizationMembership, User, Workspace, WorkspaceMembership
from app.schemas.organization import (
    WorkspaceCreateRequest,
    WorkspaceMembershipAssignRequest,
    WorkspaceMembershipResponse,
    WorkspaceResponse,
    WorkspaceUpdateRequest,
)
from app.services.access import get_authorized_organization, get_authorized_workspace_for_admin
from app.services.organization import (
    create_workspace,
    list_workspaces,
    update_workspace,
)
from app.services.workspace_membership import (
    assign_workspace_membership,
    list_workspace_memberships,
    reassign_workspace_membership,
    remove_workspace_membership,
)
from app.services.workspace_membership import (
    list_user_workspace_memberships as list_user_ws_memberships,
)

router = APIRouter(tags=["Workspaces"])


def _ws_response(ws: Workspace) -> WorkspaceResponse:
    return WorkspaceResponse(
        id=str(ws.id),
        organization_id=str(ws.organization_id),
        workspace_type=ws.workspace_type,
        name=ws.name,
        status=ws.status,
        timezone=ws.timezone,
        created_by=str(ws.created_by) if ws.created_by else None,
    )


@router.post(
    "/organizations/{organization_id}/workspaces",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_org_workspace(
    organization_id: UUID,
    payload: WorkspaceCreateRequest,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> WorkspaceResponse:
    ws = await create_workspace(
        session,
        organization_id=organization_id,
        workspace_type=payload.workspace_type,
        name=payload.name,
        timezone=payload.timezone,
        created_by=current_user.id,
    )
    return _ws_response(ws)


@router.get("/organizations/{organization_id}/workspaces", response_model=list[WorkspaceResponse])
async def list_org_workspaces(
    organization_id: UUID,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> list[WorkspaceResponse]:
    workspaces = await list_workspaces(session, organization_id, user_id=membership.user_id)
    return [_ws_response(w) for w in workspaces]


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace_detail(
    workspace_id: UUID,
    workspace: Workspace = Depends(require_workspace_access),
) -> WorkspaceResponse:
    return _ws_response(workspace)


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceResponse)
async def update_workspace_detail(
    workspace_id: UUID,
    payload: WorkspaceUpdateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> WorkspaceResponse:
    workspace = await get_authorized_workspace_for_admin(session, workspace_id, current_user.id)
    _, membership = await get_authorized_organization(
        session, workspace.organization_id, current_user.id
    )
    workspace = await update_workspace(
        session,
        workspace=workspace,
        name=payload.name,
        status_value=payload.status,
        timezone=payload.timezone,
        actor=membership,
    )
    return _ws_response(workspace)


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}", response_model=WorkspaceResponse
)
async def admin_workspace_metadata(
    organization_id: UUID,
    workspace_id: UUID,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> WorkspaceResponse:
    workspace = await get_authorized_workspace_for_admin(session, workspace_id, membership.user_id)
    if workspace.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workspace not found")
    return _ws_response(workspace)


def _workspace_membership_response(m: WorkspaceMembership) -> WorkspaceMembershipResponse:
    return WorkspaceMembershipResponse(
        id=str(m.id),
        organization_id=str(m.organization_id),
        workspace_id=str(m.workspace_id),
        user_id=str(m.user_id),
        role=m.role,
        status=m.status,
        assigned_at=m.assigned_at,
        assigned_by=str(m.assigned_by) if m.assigned_by else None,
    )


@router.post(
    "/organizations/{organization_id}/workspaces/{workspace_id}/members",
    response_model=WorkspaceMembershipResponse,
    status_code=status.HTTP_201_CREATED,
)
async def assign_workspace_member(
    organization_id: UUID,
    workspace_id: UUID,
    payload: WorkspaceMembershipAssignRequest,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> WorkspaceMembershipResponse:
    ws_membership = await assign_workspace_membership(
        session,
        organization_id=organization_id,
        workspace_id=workspace_id,
        user_id=payload.user_id,
        role=payload.role,
        actor=membership,
    )
    return _workspace_membership_response(ws_membership)


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/members",
    response_model=list[WorkspaceMembershipResponse],
)
async def list_workspace_members(
    organization_id: UUID,
    workspace_id: UUID,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> list[WorkspaceMembershipResponse]:
    memberships = await list_workspace_memberships(
        session, organization_id=organization_id, workspace_id=workspace_id, actor=membership
    )
    return [_workspace_membership_response(m) for m in memberships]


@router.patch(
    "/organizations/{organization_id}/workspaces/{workspace_id}/members/{user_id}",
    response_model=WorkspaceMembershipResponse,
)
async def reassign_workspace_member(
    organization_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> WorkspaceMembershipResponse:
    ws_membership = await reassign_workspace_membership(
        session,
        organization_id=organization_id,
        workspace_id=workspace_id,
        user_id=user_id,
        actor=membership,
    )
    return _workspace_membership_response(ws_membership)


@router.delete(
    "/organizations/{organization_id}/workspaces/{workspace_id}/members/{user_id}",
    response_model=WorkspaceMembershipResponse,
)
async def remove_workspace_member(
    organization_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> WorkspaceMembershipResponse:
    ws_membership = await remove_workspace_membership(
        session,
        organization_id=organization_id,
        workspace_id=workspace_id,
        user_id=user_id,
        actor=membership,
    )
    return _workspace_membership_response(ws_membership)


@router.get(
    "/organizations/{organization_id}/users/{user_id}/workspace-memberships",
    response_model=list[WorkspaceMembershipResponse],
)
async def list_user_ws_memberships_route(
    organization_id: UUID,
    user_id: UUID,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> list[WorkspaceMembershipResponse]:
    memberships = await list_user_ws_memberships(
        session, organization_id=organization_id, user_id=user_id, actor=membership
    )
    return [_workspace_membership_response(m) for m in memberships]
