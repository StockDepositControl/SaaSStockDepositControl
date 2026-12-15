from typing import List

from backend.api.dependencies.auth import RoleChecker, extract_tenant_id
from backend.api.dependencies.services import get_user_service
from backend.app.users.models import (
    UserBranchUpdate,
    UserCreateRequest,
    UserResponse,
    UserRoleAssignment,
    UserStatusUpdate,
)
from backend.app.users.services import UserService
from fastapi import APIRouter, Depends, HTTPException, Query, status

router = APIRouter()

# Strictly enforce Role-Based Access Control: exclusive System Administrator only
require_sysadmin = RoleChecker(allowed_roles=["administrador_sistema"])


@router.get(
    "",
    response_model=List[UserResponse],
    status_code=status.HTTP_200_OK,
    summary="List Organization Users",
)
async def list_users(
    include_inactive: bool = Query(
        default=True, description="Whether to include inactive users"
    ),
    claims: dict = Depends(require_sysadmin),
    user_service: UserService = Depends(get_user_service),
) -> List[UserResponse]:
    tenant_id = extract_tenant_id(claims)
    users = await user_service.list_users(
        tenant_id=tenant_id, include_inactive=include_inactive
    )
    return [UserResponse.model_validate(u) for u in users]


@router.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Organization User",
)
async def create_user(
    payload: UserCreateRequest,
    claims: dict = Depends(require_sysadmin),
    user_service: UserService = Depends(get_user_service),
) -> UserResponse:
    tenant_id = extract_tenant_id(claims)
    resolved_branch = (
        payload.branch_id if payload.branch_id is not None else claims.get("branch_id")
    )
    if resolved_branch is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="branch_id is required when administrator has no default branch",
        )
    user = await user_service.create_user(
        tenant_id=tenant_id,
        username=payload.username,
        first_name=payload.first_name,
        last_name=payload.last_name,
        email=payload.email,
        password=payload.password,
        role=payload.role,
        branch_id=int(resolved_branch),
    )
    return UserResponse.model_validate(user)


@router.patch(
    "/{user_id}/status",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Toggle User Active Status",
)
async def update_user_status(
    user_id: int,
    payload: UserStatusUpdate,
    claims: dict = Depends(require_sysadmin),
    user_service: UserService = Depends(get_user_service),
) -> UserResponse:
    tenant_id = extract_tenant_id(claims)
    actor_id = int(claims.get("id_usuario") or claims.get("user_id", 1))
    user = await user_service.update_status(
        tenant_id=tenant_id,
        target_user_id=user_id,
        is_active=payload.is_active,
        actor_user_id=actor_id,
    )
    return UserResponse.model_validate(user)


@router.patch(
    "/{user_id}/branch",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign User Branch",
)
async def update_user_branch(
    user_id: int,
    payload: UserBranchUpdate,
    claims: dict = Depends(require_sysadmin),
    user_service: UserService = Depends(get_user_service),
) -> UserResponse:
    tenant_id = extract_tenant_id(claims)
    user = await user_service.update_branch(
        tenant_id=tenant_id,
        target_user_id=user_id,
        branch_id=payload.branch_id,
    )
    return UserResponse.model_validate(user)


@router.put(
    "/{user_id}/roles",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign User Roles",
)
async def assign_user_roles(
    user_id: int,
    payload: UserRoleAssignment,
    claims: dict = Depends(require_sysadmin),
    user_service: UserService = Depends(get_user_service),
) -> UserResponse:
    tenant_id = extract_tenant_id(claims)
    actor_id = int(claims.get("id_usuario") or claims.get("user_id", 1))
    user = await user_service.assign_roles(
        tenant_id=tenant_id,
        target_user_id=user_id,
        roles=payload.roles,
        actor_user_id=actor_id,
    )
    return UserResponse.model_validate(user)
