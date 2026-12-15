from backend.api.dependencies.auth import extract_tenant_id, get_current_user_claims
from backend.api.dependencies.services import get_auth_service
from backend.app.users.models import (
    ProfileCredentialsUpdateRequest,
    ProfileCredentialsUpdateResponse,
    UserProfileResponse,
)
from backend.app.users.services import AuthService
from fastapi import APIRouter, Depends, HTTPException, status

router = APIRouter()


def _extract_user_id(claims: dict) -> int:
    raw = claims.get("user_id")
    if raw is None:
        raw = claims.get("id_usuario")
    if raw is None or isinstance(raw, bool):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid user_id claim",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid user_id claim",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


@router.get(
    "",
    response_model=UserProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Authenticated User Profile",
)
async def get_my_profile(
    claims: dict = Depends(get_current_user_claims),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserProfileResponse:
    tenant_id = extract_tenant_id(claims)
    user_id = _extract_user_id(claims)
    user = await auth_service.get_profile(tenant_id=tenant_id, user_id=user_id)
    return UserProfileResponse.model_validate(user)


@router.patch(
    "/credentials",
    response_model=ProfileCredentialsUpdateResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Own Login Credentials",
)
async def update_my_credentials(
    payload: ProfileCredentialsUpdateRequest,
    claims: dict = Depends(get_current_user_claims),
    auth_service: AuthService = Depends(get_auth_service),
) -> ProfileCredentialsUpdateResponse:
    tenant_id = extract_tenant_id(claims)
    user_id = _extract_user_id(claims)
    updated_user, token = await auth_service.update_profile_credentials(
        tenant_id=tenant_id,
        user_id=user_id,
        current_password=payload.current_password,
        new_username=payload.username,
        new_password=payload.new_password,
    )
    return ProfileCredentialsUpdateResponse(
        profile=UserProfileResponse.model_validate(updated_user),
        access_token=token.access_token,
        token_type=token.token_type,
    )
