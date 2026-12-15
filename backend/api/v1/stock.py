import os
from typing import Optional, Union

from backend.api.dependencies.auth import RoleChecker, extract_tenant_id
from backend.api.dependencies.services import (
    get_article_search_service,
    get_audit_service,
    get_stock_kpi_service,
    get_work_session_service,
)
from backend.api.v1.schemas.stock import (
    ArticleStockPositionAdminOut,
    ArticleStockPositionPublicOut,
)
from backend.app.articles.services import ArticleSearchService
from backend.app.movements.schemas import (
    AuditBatchInput,
    AuditBatchPublicOut,
    AuditEntryPublicOut,
    AuditEntryRequest,
    DashboardKPIsPublicOut,
    DashboardKPIsResponse,
)
from backend.app.movements.services import AuditService, StockKPIService
from backend.app.work_sessions.services import WorkSessionService
from fastapi import APIRouter, Depends, HTTPException, Query, status

router = APIRouter()

# Read access (stock position, dashboard KPIs) is open to every role
require_audit_roles = RoleChecker(
    allowed_roles=["administrador_sistema", "administrador", "supervisor", "auditor"]
)

# Registering audits is a field operation: administrators are excluded
require_audit_writer_roles = RoleChecker(allowed_roles=["supervisor", "auditor"])


def _default_deposit_id() -> int:
    try:
        val = int(os.getenv("DEFAULT_DEPOSIT_ID", "1"))
        return val if val >= 1 else 1
    except ValueError:
        return 1


def _enforce_branch_scope(
    claims: dict,
    requested_branch_id: Optional[int],
    *,
    require_branch: bool = False,
) -> int:
    """
    Validates that non-admin callers cannot operate on a branch other than their JWT
    branch_id. When require_branch=True (audit writes), fails closed with 403 if
    the caller's JWT has no branch_id instead of falling back to branch 1.
    """
    user_role = str(claims.get("role", "")).lower()
    is_cross_branch_reader = user_role in {"administrador", "administrador_sistema"}
    jwt_branch = claims.get("branch_id")
    jwt_branch_int: Optional[int] = None
    if jwt_branch is not None:
        if isinstance(jwt_branch, bool):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid branch claim",
            )
        try:
            jwt_branch_int = int(jwt_branch)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid branch claim",
            ) from exc

    if require_branch and jwt_branch_int is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Branch assignment is required to register stock audits",
        )

    if not is_cross_branch_reader and jwt_branch_int is not None:
        if requested_branch_id is not None and requested_branch_id != jwt_branch_int:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-branch operation is not permitted",
            )
        return jwt_branch_int

    if not is_cross_branch_reader and requested_branch_id is not None:
        # Non-admin without a branch claim must not pick an arbitrary branch.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-branch operation is not permitted",
        )

    if requested_branch_id is not None:
        return requested_branch_id
    if jwt_branch_int is not None:
        return jwt_branch_int
    return 1


@router.post(
    "/audit",
    response_model=AuditEntryPublicOut,
    status_code=status.HTTP_201_CREATED,
    summary="Register single stock audit entry",
    description=(
        "Registers physical stock audit count or variance and computes theoretical "
        "discrepancy (delta) and voucher classification. Valorized amounts are "
        "structurally omitted for field roles."
    ),
)
async def register_single_audit(
    entry: AuditEntryRequest,
    claims: dict = Depends(require_audit_writer_roles),
    audit_service: AuditService = Depends(get_audit_service),
) -> AuditEntryPublicOut:
    tenant_id = str(extract_tenant_id(claims))
    id_usuario = int(claims.get("id_usuario") or claims.get("user_id", 1))
    resolved_sucursal = _enforce_branch_scope(
        claims, entry.id_sucursal, require_branch=True
    )

    updates = {"id_sucursal": resolved_sucursal}
    if entry.id_deposito is None:
        updates["id_deposito"] = _default_deposit_id()

    effective_entry = entry.model_copy(update=updates)

    result = await audit_service.register_single_audit(
        tenant_id=tenant_id,
        id_usuario=id_usuario,
        entry=effective_entry,
    )
    return result


@router.get(
    "/position",
    response_model=Union[ArticleStockPositionAdminOut, ArticleStockPositionPublicOut],
    status_code=status.HTTP_200_OK,
    summary="Fetch Article Stock Position",
    description=(
        "Retrieves article catalog metadata alongside its current stock position "
        "scoped to a specific deposit."
    ),
)
async def get_article_stock_position(
    id_articulo: str = Query(..., description="Article Identifier"),
    id_sucursal: Optional[int] = Query(None, description="Branch/Store ID"),
    id_deposito: Optional[int] = Query(None, description="Warehouse/Deposit ID"),
    claims: dict = Depends(require_audit_roles),
    search_service: ArticleSearchService = Depends(get_article_search_service),
    audit_service: AuditService = Depends(get_audit_service),
) -> Union[ArticleStockPositionAdminOut, ArticleStockPositionPublicOut]:
    tenant_id_int = extract_tenant_id(claims)
    user_role = claims.get("role", "").lower()
    is_admin = user_role == "administrador"

    resolved_sucursal = _enforce_branch_scope(claims, id_sucursal)
    resolved_deposito = (
        id_deposito if id_deposito is not None else _default_deposit_id()
    )

    # 1. Fetch Article Metadata
    article = await search_service.get_article_by_id(id_articulo)

    # 2. Fetch Stock Position scoped to active session when work_session_service exists
    session_id = None
    ws_service = getattr(audit_service, "work_session_service", None)
    if ws_service is not None and hasattr(ws_service, "get_or_create_active_session"):
        active_session = await ws_service.get_or_create_active_session(
            tenant_id=str(tenant_id_int),
            branch_id=resolved_sucursal,
        )
        if active_session is not None:
            session_id = active_session.session_id

    if session_id is not None:
        stock_pos = await audit_service.stock_lookup_service.get_effective_stock(
            tenant_id=tenant_id_int,
            id_sucursal=resolved_sucursal,
            id_deposito=resolved_deposito,
            id_articulo=id_articulo,
            session_id=session_id,
        )
    else:
        stock_pos = await audit_service.stock_lookup_service.get_effective_stock(
            tenant_id=tenant_id_int,
            id_sucursal=resolved_sucursal,
            id_deposito=resolved_deposito,
            id_articulo=id_articulo,
        )

    # 3. Combine Data
    stock_real = stock_pos.stock_real if stock_pos else 0

    base_data = {
        "des_articulo": article.des_articulo,
        "presentacion": article.presentacion,
        "des_marca": article.des_marca,
        "des_familia": article.des_familia,
        "des_grupo": article.des_grupo,
        "id_sucursal": resolved_sucursal,
        "id_deposito": resolved_deposito,
        "stock_real": stock_real,
    }

    if is_admin:
        base_data["pcio_com_siva"] = article.pcio_com_siva
        return ArticleStockPositionAdminOut(**base_data)
    else:
        return ArticleStockPositionPublicOut(**base_data)


@router.post(
    "/audit/batch",
    response_model=AuditBatchPublicOut,
    status_code=status.HTTP_200_OK,
    summary="Register batch stock audit entries (offline sync)",
    description=(
        "Processes queued audit records transmitted during reconnection flush. "
        "Valorized amounts are structurally omitted for field roles."
    ),
)
async def register_batch_audit(
    batch: AuditBatchInput,
    claims: dict = Depends(require_audit_writer_roles),
    audit_service: AuditService = Depends(get_audit_service),
) -> AuditBatchPublicOut:
    tenant_id = str(extract_tenant_id(claims))
    id_usuario = int(claims.get("user_id") or claims.get("id_usuario", 1))

    # Atomically validate branch scope for every item before processing any record
    normalized_items = []
    for item in batch.items:
        resolved_sucursal = _enforce_branch_scope(
            claims, item.id_sucursal, require_branch=True
        )
        updates = {"id_sucursal": resolved_sucursal}
        if item.id_deposito is None:
            updates["id_deposito"] = _default_deposit_id()
        normalized_items.append(item.model_copy(update=updates))

    effective_batch = AuditBatchInput(items=normalized_items)

    result = await audit_service.register_batch_audit(
        tenant_id=tenant_id,
        id_usuario=id_usuario,
        batch=effective_batch,
    )
    return result


@router.get(
    "/kpis",
    response_model=None,
    status_code=status.HTTP_200_OK,
    summary="Get aggregated stock and audit KPIs for dashboard",
    description=(
        "Returns database-aggregated dashboard KPIs for the active work session. "
        "Valorized amounts are included only for administrators."
    ),
    responses={200: {"model": Union[DashboardKPIsResponse, DashboardKPIsPublicOut]}},
)
async def get_dashboard_kpis(
    id_deposito: Optional[int] = Query(None, ge=1, description="Warehouse ID"),
    claims: dict = Depends(require_audit_roles),
    service: StockKPIService = Depends(get_stock_kpi_service),
    work_session_service: WorkSessionService = Depends(get_work_session_service),
) -> Union[DashboardKPIsResponse, DashboardKPIsPublicOut]:
    tenant_id = str(extract_tenant_id(claims))
    branch_id = claims.get("branch_id") or 1
    resolved_deposito = (
        id_deposito if id_deposito is not None else _default_deposit_id()
    )
    session = await work_session_service.get_or_create_active_session(
        tenant_id=tenant_id, branch_id=branch_id
    )
    is_admin = claims.get("role", "").lower() == "administrador"

    return await service.get_dashboard_kpis(
        tenant_id=tenant_id,
        branch_id=branch_id,
        deposit_id=resolved_deposito,
        session_id=session.session_id,
        is_admin=is_admin,
    )
