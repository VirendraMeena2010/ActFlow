from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_organization_membership
from app.db import get_db_session
from app.db.models import Organization, OrganizationMembership, User
from app.db.models.invitation import OrganizationInvitation
from app.schemas.organization import (
    AddMemberRequest,
    AuditEventResponse,
    AuditEventsResponse,
    EmployeeCreateRequest,
    EmployeeResponse,
    InvitationAcceptRequest,
    InvitationCreateRequest,
    InvitationResponse,
    MembershipResponse,
    OrganizationAccessResponse,
    OrganizationCreateRequest,
    OrganizationResponse,
    OrganizationUpdateRequest,
    TransferAdminRequest,
    UpdateMemberRoleRequest,
)
from app.services.audit import list_audit_events
from app.services.organization import (
    accept_invitation,
    add_member,
    cancel_invitation,
    create_employee,
    create_invitation,
    create_organization,
    delete_organization,
    get_organization,
    get_organization_access,
    list_invitations,
    list_members,
    list_organizations,
    remove_member,
    transfer_admin,
    update_member_role,
    update_organization,
)

router = APIRouter(tags=["Organizations"])
invitations_router = APIRouter(prefix="/invitations", tags=["Invitations"])


def _org_response(org: Organization) -> OrganizationResponse:
    return OrganizationResponse(
        id=str(org.id), name=org.name, slug=org.slug, status=org.status, timezone=org.timezone
    )


def _membership_response(m: OrganizationMembership) -> MembershipResponse:
    return MembershipResponse(
        id=str(m.id),
        organization_id=str(m.organization_id),
        user_id=str(m.user_id),
        role=m.role,
        status=m.status,
        can_create_workspaces=m.status == "active"
        and m.deleted_at is None
        and (m.role == "admin" or bool(m.can_create_workspaces)),
    )


def _invitation_response(
    inv: OrganizationInvitation, token: str | None = None
) -> InvitationResponse:
    return InvitationResponse(
        id=str(inv.id),
        organization_id=str(inv.organization_id),
        invited_email=inv.invited_email,
        invited_user_id=str(inv.invited_user_id) if inv.invited_user_id else None,
        invited_role=inv.invited_role,
        status=inv.status.value if hasattr(inv.status, "value") else str(inv.status),
        expires_at=inv.expires_at,
        invited_by_user_id=str(inv.invited_by_user_id),
        accepted_by_user_id=str(inv.accepted_by_user_id) if inv.accepted_by_user_id else None,
        accepted_at=inv.accepted_at,
        canceled_at=inv.canceled_at,
        invitation_token=token,
    )


@router.post(
    "/organizations", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED
)
async def create_org(
    payload: OrganizationCreateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationResponse:
    org = await create_organization(
        session,
        name=payload.name,
        slug=payload.slug,
        timezone=payload.timezone,
        admin_id=current_user.id,
    )
    return _org_response(org)


@router.get("/organizations", response_model=list[OrganizationResponse])
async def list_orgs(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[OrganizationResponse]:
    orgs = await list_organizations(session, current_user.id)
    return [_org_response(o) for o in orgs]


@router.get("/organizations/{organization_id}", response_model=OrganizationResponse)
async def get_org(
    organization_id: UUID,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationResponse:
    org = await get_organization(session, organization_id, user_id=membership.user_id)
    return _org_response(org)


@router.patch("/organizations/{organization_id}", response_model=OrganizationResponse)
async def update_org(
    organization_id: UUID,
    payload: OrganizationUpdateRequest,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationResponse:
    org = await get_organization(session, organization_id, user_id=membership.user_id)
    org = await update_organization(
        session,
        organization=org,
        name=payload.name,
        timezone=payload.timezone,
        actor=membership,
    )
    return _org_response(org)


@router.get("/organizations/{organization_id}/members", response_model=list[MembershipResponse])
async def list_org_members(
    organization_id: UUID,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> list[MembershipResponse]:
    members = await list_members(session, organization_id, actor=membership)
    return [_membership_response(m) for m in members]


@router.post(
    "/organizations/{organization_id}/members",
    response_model=MembershipResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_org_member(
    organization_id: UUID,
    payload: AddMemberRequest,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> MembershipResponse:
    m = await add_member(
        session,
        organization_id=organization_id,
        user_id=payload.user_id,
        role=payload.role,
        actor=membership,
    )
    return _membership_response(m)


@router.post(
    "/organizations/{organization_id}/employees",
    response_model=EmployeeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_org_employee(
    organization_id: UUID,
    payload: EmployeeCreateRequest,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> EmployeeResponse:
    user, org_membership, ws_membership = await create_employee(
        session,
        organization_id=organization_id,
        email=payload.email,
        display_name=payload.display_name,
        position=payload.position,
        temporary_password=payload.temporary_password,
        workspace_id=payload.workspace_id,
        actor=membership,
    )
    return EmployeeResponse(
        id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        position=org_membership.position,
        organization_id=str(org_membership.organization_id),
        role=org_membership.role,
        status=org_membership.status,
        workspace_id=str(ws_membership.workspace_id),
        must_change_password=user.must_change_password,
    )


@router.patch(
    "/organizations/{organization_id}/members/{user_id}", response_model=MembershipResponse
)
async def update_org_member_role(
    organization_id: UUID,
    user_id: UUID,
    payload: UpdateMemberRoleRequest,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> MembershipResponse:
    m = await update_member_role(
        session,
        organization_id=organization_id,
        target_user_id=user_id,
        role=payload.role,
        actor=membership,
        can_create_workspaces=payload.can_create_workspaces,
        status_value=payload.status,
    )
    return _membership_response(m)


@router.delete(
    "/organizations/{organization_id}/members/{user_id}", response_model=MembershipResponse
)
async def remove_org_member(
    organization_id: UUID,
    user_id: UUID,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> MembershipResponse:
    m = await remove_member(
        session, organization_id=organization_id, target_user_id=user_id, actor=membership
    )
    return _membership_response(m)


@router.post(
    "/organizations/{organization_id}/members/{user_id}/transfer-ownership",
    response_model=list[MembershipResponse],
    deprecated=True,
)
@router.post(
    "/organizations/{organization_id}/members/{user_id}/transfer-admin",
    response_model=list[MembershipResponse],
)
async def transfer_org_admin(
    organization_id: UUID,
    user_id: UUID,
    payload: TransferAdminRequest | None = Body(default=None),
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> list[MembershipResponse]:
    if payload is not None and payload.target_user_id and payload.target_user_id != user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="target mismatch")
    previous_admin, new_admin = await transfer_admin(
        session, organization_id=organization_id, target_user_id=user_id, actor=membership
    )
    return [_membership_response(previous_admin), _membership_response(new_admin)]


@router.get("/organizations/{organization_id}/invitations", response_model=list[InvitationResponse])
async def list_org_invitations(
    organization_id: UUID,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> list[InvitationResponse]:
    invitations = await list_invitations(session, organization_id=organization_id, actor=membership)
    return [_invitation_response(i) for i in invitations]


@router.post(
    "/organizations/{organization_id}/invitations",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_org_invitation(
    organization_id: UUID,
    payload: InvitationCreateRequest,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> InvitationResponse:
    invitation, raw_token = await create_invitation(
        session,
        organization_id=organization_id,
        invited_email=payload.email,
        invited_role=payload.role,
        actor=membership,
        expires_in_days=payload.expires_in_days,
    )
    return _invitation_response(invitation, token=raw_token)


@router.delete(
    "/organizations/{organization_id}/invitations/{invitation_id}",
    response_model=InvitationResponse,
)
async def cancel_org_invitation(
    organization_id: UUID,
    invitation_id: UUID,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> InvitationResponse:
    invitation = await cancel_invitation(
        session, organization_id=organization_id, invitation_id=invitation_id, actor=membership
    )
    return _invitation_response(invitation)


@invitations_router.post("/accept", response_model=InvitationResponse)
async def accept_org_invitation(
    payload: InvitationAcceptRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> InvitationResponse:
    invitation = await accept_invitation(session, token=payload.token, current_user=current_user)
    return _invitation_response(invitation)


@router.get("/organizations/{organization_id}/access", response_model=OrganizationAccessResponse)
async def organization_access(
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationAccessResponse:
    return OrganizationAccessResponse(
        **await get_organization_access(session, organization_id, current_user.id)
    )


@router.get("/organizations/{organization_id}/audit-events", response_model=AuditEventsResponse)
async def organization_audit_events(
    organization_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> AuditEventsResponse:
    events, total = await list_audit_events(
        session,
        organization_id=organization_id,
        user_id=membership.user_id,
        limit=limit,
        offset=offset,
    )
    return AuditEventsResponse(
        items=[
            AuditEventResponse(
                id=str(event.id),
                organization_id=str(event.organization_id) if event.organization_id else None,
                actor_user_id=str(event.actor_user_id) if event.actor_user_id else None,
                event_type=event.event_type,
                target_type=event.target_type,
                target_id=event.target_id,
                details=event.details,
                created_at=event.created_at,
            )
            for event in events
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.delete("/organizations/{organization_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_org(
    organization_id: UUID,
    membership: OrganizationMembership = Depends(require_organization_membership),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    await delete_organization(session, organization_id, actor=membership)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
