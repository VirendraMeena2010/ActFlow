"""API routes for Google OAuth integration management.

Endpoints:
- GET /api/v1/integrations/google/authorize - Get OAuth authorization URL
- GET /api/v1/integrations/google/callback - OAuth callback handler
- GET /api/v1/integrations/google/status - Connection status
- POST /api/v1/integrations/google/disconnect - Disconnect Google account
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db_session
from app.db.models import User
from app.infrastructure.redis import RedisClient
from app.integrations.google_oauth import OAuthAuthorizeUrl
from app.integrations.service import IntegrationError, IntegrationService

router = APIRouter(prefix="/integrations/google", tags=["Integrations - Google"])


def integration_service(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> IntegrationService:
    redis: RedisClient = request.app.state.redis_client
    return IntegrationService(session, current_user.id, redis=redis)


@router.get("/authorize", response_model=OAuthAuthorizeUrl)
async def authorize_google(
    organization_id: UUID = Query(...),
    redirect_uri: str = Query(..., description="OAuth redirect URI"),
    service: IntegrationService = Depends(integration_service),
) -> OAuthAuthorizeUrl:
    """Get the Google OAuth authorization URL with CSRF state protection.

    The state token is generated server-side, stored in Redis with a TTL,
    and returned to the client. It is verified and consumed in the callback.
    """
    try:
        return await service.get_authorization_url(redirect_uri, organization_id)
    except IntegrationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"message": str(exc), "code": exc.code},
        ) from exc


@router.get("/callback")
async def google_oauth_callback(
    organization_id: UUID = Query(...),
    code: str = Query(..., min_length=1, max_length=4096, description="OAuth authorization code"),
    state: str = Query(..., min_length=16, max_length=256, description="CSRF state token"),
    redirect_uri: str = Query(..., min_length=1, max_length=2048, description="OAuth redirect URI"),
    service: IntegrationService = Depends(integration_service),
) -> dict[str, str]:
    """Handle the Google OAuth callback and store the integration.

    Verifies the OAuth state token (CSRF protection + replay prevention)
    before exchanging the code for tokens.
    """
    try:
        integration = await service.handle_oauth_callback(
            code, state, redirect_uri, organization_id
        )
        return {
            "status": "connected",
            "integration_id": str(integration.id),
            "google_email": integration.google_email,
        }
    except IntegrationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"message": str(exc), "code": exc.code},
        ) from exc


@router.get("/status")
async def integration_status(
    organization_id: UUID = Query(...),
    service: IntegrationService = Depends(integration_service),
) -> dict[str, object]:
    """Get the current Google integration connection status."""
    try:
        return await service.get_connection_status(organization_id)
    except IntegrationError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail={"message": str(exc), "code": exc.code}
        ) from None


@router.post("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_google(
    organization_id: UUID = Query(...),
    service: IntegrationService = Depends(integration_service),
) -> None:
    """Disconnect the user's Google account and revoke tokens."""
    try:
        await service.disconnect(organization_id)
    except IntegrationError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail={"message": str(exc), "code": exc.code}
        ) from None
