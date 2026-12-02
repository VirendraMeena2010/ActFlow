from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db_session
from app.db.models import OrganizationMembership, User, Workspace
from app.services.access import get_authorized_organization, get_authorized_workspace
from app.services.auth import decode_access_token_claims

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_db_session),
) -> User:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated")
    claims = decode_access_token_claims(credentials.credentials)
    if claims is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token")
    from app.db.models import User as UserModel

    result = await session.execute(select(UserModel).where(UserModel.id == UUID(claims["sub"])))
    user = result.scalar_one_or_none()
    if (
        user is None
        or user.status != "active"
        or user.deleted_at is not None
        or user.token_version != claims["token_version"]
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="user not found")
    return user


async def require_organization_membership(
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationMembership:
    _, membership = await get_authorized_organization(session, organization_id, current_user.id)
    return membership


async def require_workspace_access(
    workspace_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Workspace:
    return await get_authorized_workspace(session, workspace_id, current_user.id)
