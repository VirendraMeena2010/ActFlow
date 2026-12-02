from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db_session
from app.db.models import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.auth import (
    AuthError,
    AuthRateLimiter,
    authenticate_user,
    change_password,
    create_access_token,
    register_user,
    revoke_access_tokens,
)

router = APIRouter(prefix="/auth", tags=["Auth"])
auth_rate_limiter = AuthRateLimiter()


def _throttle(request: Request, operation: str, email: str) -> None:
    client_host = request.client.host if request.client is not None else "unknown"
    retry_after = auth_rate_limiter.check(operation, client_host, email)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="too many authentication attempts",
            headers={"Retry-After": str(retry_after)},
        )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest, request: Request, session: AsyncSession = Depends(get_db_session)
) -> TokenResponse:
    _throttle(request, "register", str(payload.email))
    try:
        user = await register_user(session, payload.email, payload.password, payload.display_name)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None
    return TokenResponse(
        access_token=create_access_token(str(user.id), token_version=user.token_version)
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest, request: Request, session: AsyncSession = Depends(get_db_session)
) -> TokenResponse:
    _throttle(request, "login", str(payload.email))
    try:
        user = await authenticate_user(session, payload.email, payload.password)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    return TokenResponse(
        access_token=create_access_token(str(user.id), token_version=user.token_version),
        must_change_password=user.must_change_password,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    try:
        await revoke_access_tokens(session, current_user.id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None


@router.post("/change-password", status_code=status.HTTP_200_OK)
async def change_user_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    try:
        await change_password(
            session,
            user_id=current_user.id,
            current_password=payload.current_password,
            new_password=payload.new_password,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse(
        id=str(current_user.id), email=current_user.email, display_name=current_user.display_name
    )
