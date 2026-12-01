from typing import List

from backend.api.dependencies.auth import RoleChecker, extract_tenant_id
from backend.api.dependencies.services import get_branch_service
from backend.app.branches.models import Branch, BranchCreate, BranchUpdate
from backend.app.branches.services import BranchService
from fastapi import APIRouter, Depends, HTTPException, status

router = APIRouter()

require_admin = RoleChecker(allowed_roles=["administrador"])


@router.get("/{branch_id}", response_model=Branch)
async def get_branch(
    branch_id: int,
    claims: dict = Depends(require_admin),
    service: BranchService = Depends(get_branch_service),
) -> Branch:
    """Retrieve a branch by id_branch (restricted to caller's tenant)."""
    caller_tenant_id = extract_tenant_id(claims)
    branch = await service.get_branch(branch_id)
    if branch.tenant_id != caller_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to another tenant's branch",
        )
    return branch


@router.get("/tenant/{tenant_id}", response_model=List[Branch])
async def list_branches_by_tenant(
    tenant_id: int,
    claims: dict = Depends(require_admin),
    service: BranchService = Depends(get_branch_service),
) -> List[Branch]:
    """List all branches belonging to the caller's enterprise."""
    caller_tenant_id = extract_tenant_id(claims)
    if tenant_id != caller_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to another tenant's branches",
        )
    return await service.list_branches_by_tenant(tenant_id)


@router.post("", response_model=Branch, status_code=status.HTTP_201_CREATED)
async def create_branch(
    data: BranchCreate,
    claims: dict = Depends(require_admin),
    service: BranchService = Depends(get_branch_service),
) -> Branch:
    """Create a new branch under the caller's enterprise."""
    caller_tenant_id = extract_tenant_id(claims)
    if data.tenant_id != caller_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot create a branch for another tenant",
        )
    return await service.create_branch(data)


@router.put("/{branch_id}", response_model=Branch)
async def update_branch(
    branch_id: int,
    data: BranchUpdate,
    claims: dict = Depends(require_admin),
    service: BranchService = Depends(get_branch_service),
) -> Branch:
    """Update an existing branch belonging to the caller's enterprise."""
    caller_tenant_id = extract_tenant_id(claims)
    existing = await service.get_branch(branch_id)
    if existing.tenant_id != caller_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot modify another tenant's branch",
        )
    return await service.update_branch(branch_id, data)


@router.delete("/{branch_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_branch(
    branch_id: int,
    claims: dict = Depends(require_admin),
    service: BranchService = Depends(get_branch_service),
) -> None:
    """Delete a branch belonging to the caller's enterprise."""
    caller_tenant_id = extract_tenant_id(claims)
    existing = await service.get_branch(branch_id)
    if existing.tenant_id != caller_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot delete another tenant's branch",
        )
    await service.delete_branch(branch_id)
