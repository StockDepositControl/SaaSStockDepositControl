from typing import List

from backend.api.dependencies.auth import RoleChecker, extract_tenant_id
from backend.api.dependencies.services import get_enterprise_service
from backend.app.enterprises.models import (
    Enterprise,
    EnterpriseCreate,
    EnterpriseUpdate,
)
from backend.app.enterprises.services import EnterpriseService
from fastapi import APIRouter, Depends, HTTPException, status

router = APIRouter()

require_admin = RoleChecker(allowed_roles=["administrador"])


@router.get("", response_model=List[Enterprise])
async def list_enterprises(
    claims: dict = Depends(require_admin),
    service: EnterpriseService = Depends(get_enterprise_service),
) -> List[Enterprise]:
    """Retrieve the authenticated administrator's own enterprise."""
    caller_tenant_id = extract_tenant_id(claims)
    enterprise = await service.get_enterprise(caller_tenant_id)
    return [enterprise]


@router.get("/{tenant_id}", response_model=Enterprise)
async def get_enterprise(
    tenant_id: int,
    claims: dict = Depends(require_admin),
    service: EnterpriseService = Depends(get_enterprise_service),
) -> Enterprise:
    """Retrieve an enterprise by tenant_id (restricted to caller's tenant)."""
    caller_tenant_id = extract_tenant_id(claims)
    if tenant_id != caller_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to another tenant's enterprise",
        )
    return await service.get_enterprise(tenant_id)


@router.post("", response_model=Enterprise, status_code=status.HTTP_201_CREATED)
async def create_enterprise(
    data: EnterpriseCreate,
    claims: dict = Depends(require_admin),
    service: EnterpriseService = Depends(get_enterprise_service),
) -> Enterprise:
    """Enterprise provisioning is restricted to the platform bootstrap CLI."""
    extract_tenant_id(claims)
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Enterprise provisioning is restricted to the bootstrap CLI",
    )


@router.put("/{tenant_id}", response_model=Enterprise)
async def update_enterprise(
    tenant_id: int,
    data: EnterpriseUpdate,
    claims: dict = Depends(require_admin),
    service: EnterpriseService = Depends(get_enterprise_service),
) -> Enterprise:
    """Update the caller's own enterprise."""
    caller_tenant_id = extract_tenant_id(claims)
    if tenant_id != caller_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot modify another tenant's enterprise",
        )
    return await service.update_enterprise(tenant_id, data)


@router.delete("/{tenant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_enterprise(
    tenant_id: int,
    claims: dict = Depends(require_admin),
    service: EnterpriseService = Depends(get_enterprise_service),
) -> None:
    """Delete the caller's own enterprise."""
    caller_tenant_id = extract_tenant_id(claims)
    if tenant_id != caller_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot delete another tenant's enterprise",
        )
    await service.delete_enterprise(tenant_id)
