from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import (
    AuthServiceDep,
    ClientAddress,
    CurrentUser,
    DeviceId,
    OptionalDeviceId,
    auth_rate_limit,
)
from app.auth.service import to_profile
from app.schemas.auth import (
    AuthSession,
    GuestClaimResult,
    LoginRequest,
    RefreshTokenRequest,
    RegisterRequest,
    UserProfile,
)
from app.schemas.common import ErrorResponse

router = APIRouter(prefix="/auth", tags=["auth"])

_DESCRIPTIONS = {
    401: "UNAUTHORIZED | INVALID_CREDENTIALS",
    409: "EMAIL_TAKEN",
    422: "VALIDATION_ERROR",
    429: "TOO_MANY_REQUESTS",
}


def _errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    return {s: {"model": ErrorResponse, "description": _DESCRIPTIONS[s]} for s in statuses}


@router.post(
    "/register",
    response_model=AuthSession,
    status_code=201,
    summary="Create an account; guest data of X-Device-Id moves to it",
    responses=_errors(409, 422, 429),
    dependencies=[Depends(auth_rate_limit)],
)
async def register(
    body: RegisterRequest,
    service: AuthServiceDep,
    client: ClientAddress,
    device_id: OptionalDeviceId = None,
) -> AuthSession:
    return await service.register(body, client=client, device_id=device_id)


@router.post(
    "/login",
    response_model=AuthSession,
    summary="Sign in; guest data of X-Device-Id moves to the account",
    responses=_errors(401, 422, 429),
    dependencies=[Depends(auth_rate_limit)],
)
async def login(
    body: LoginRequest,
    service: AuthServiceDep,
    client: ClientAddress,
    device_id: OptionalDeviceId = None,
) -> AuthSession:
    return await service.login(body, client=client, device_id=device_id)


@router.post(
    "/refresh",
    response_model=AuthSession,
    summary="Exchange a refresh token for a new pair (the old one is used up)",
    description="Presenting a used-up token again ends the session.",
    responses=_errors(401, 422, 429),
)
async def refresh(body: RefreshTokenRequest, service: AuthServiceDep) -> AuthSession:
    return await service.refresh(body.refresh_token)


@router.post(
    "/logout",
    status_code=204,
    summary="End the session of a refresh token (idempotent)",
    responses=_errors(422, 429),
)
async def logout(body: RefreshTokenRequest, service: AuthServiceDep) -> None:
    await service.logout(body.refresh_token)


@router.get(
    "/me",
    response_model=UserProfile,
    summary="The signed-in account",
    responses=_errors(401, 429),
)
async def me(user: CurrentUser) -> UserProfile:
    return to_profile(user)


@router.post(
    "/claim-guest",
    response_model=GuestClaimResult,
    summary="Move the guest data of X-Device-Id to the account (idempotent)",
    responses=_errors(401, 422, 429),
)
async def claim_guest(
    user: CurrentUser, device_id: DeviceId, service: AuthServiceDep
) -> GuestClaimResult:
    return await service.claim_guest(user, device_id)
