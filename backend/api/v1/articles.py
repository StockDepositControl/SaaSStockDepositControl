import math
import os
from typing import Any, List, Optional, Union

from backend.api.dependencies.auth import get_current_user_claims
from backend.api.dependencies.services import (
    get_article_catalog_orchestrator,
    get_article_search_service,
    get_work_session_service,
)
from backend.app.articles.models import ArticuloAdminOut, ArticuloPublicOut, Familia
from backend.app.articles.orchestrator import ArticleCatalogOrchestrator
from backend.app.articles.services import ArticleSearchService
from backend.app.work_sessions.services import WorkSessionService
from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

router = APIRouter()


def _default_deposit_id() -> int:
    try:
        val = int(os.getenv("DEFAULT_DEPOSIT_ID", "1"))
        return val if val >= 1 else 1
    except ValueError:
        return 1


def _tenant_id_from_claims(claims: dict) -> int:
    """Returns the numeric tenant_id claim (defaulting to 1 when absent, per spec
    section 4.4). A present but null or non-numeric claim is rejected with 401 so a
    malformed token is never attached to another tenant's data."""
    try:
        return int(claims.get("tenant_id", 1))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid tenant claim",
        )


@router.get(
    "/search",
    response_model=List[Union[ArticuloAdminOut, ArticuloPublicOut]],
    summary="Search articles by ID, barcode, or description",
    description=(
        "Supports exact lookup by Article ID or barcode, and tokenized description "
        "search. Dynamically masks financial data based on user role."
    ),
)
async def search_articles(
    query: str = Query(
        ...,
        min_length=1,
        description="Search query string (Article ID, barcode, or name token)",
    ),
    id_deposito: Optional[int] = Query(
        None, ge=1, description="Deposit/Warehouse ID for stock resolution"
    ),
    claims: dict = Depends(get_current_user_claims),
    orchestrator: ArticleCatalogOrchestrator = Depends(
        get_article_catalog_orchestrator
    ),
    work_session_service: WorkSessionService = Depends(get_work_session_service),
) -> List[Any]:
    """
    Search articles catalog enriched with effective stock.
    """
    tenant_id = _tenant_id_from_claims(claims)
    branch_id = claims.get("branch_id") or 1

    session = await work_session_service.get_or_create_active_session(
        tenant_id=tenant_id, branch_id=branch_id
    )
    results = await orchestrator.search_and_enrich_articles(
        query=query,
        deposit_id=id_deposito if id_deposito is not None else _default_deposit_id(),
        active_session_id=session.session_id,
        tenant_id=tenant_id,
    )

    user_role = claims.get("role", "").lower()
    is_admin = user_role == "administrador"

    if is_admin:
        return [ArticuloAdminOut.model_validate(art) for art in results]
    else:
        return [ArticuloPublicOut.model_validate(art) for art in results]


@router.get(
    "",
    summary="List and filter articles with pagination and stock enrichment",
    description=(
        "Retrieves a paginated list of articles enriched with effective stock levels, "
        "optionally filtered by family, group, or search term."
    ),
)
async def list_articles(
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    id_deposito: Optional[int] = Query(
        None, ge=1, description="Deposit/Warehouse ID for stock resolution"
    ),
    search: Optional[str] = Query(None, description="Search term filter"),
    id_familia: Optional[str] = Query(None, description="Family ID filter"),
    id_grupo: Optional[str] = Query(None, description="Group ID filter"),
    fue_auditado: Optional[bool] = Query(None, description="Filter by audited status"),
    claims: dict = Depends(get_current_user_claims),
    orchestrator: ArticleCatalogOrchestrator = Depends(
        get_article_catalog_orchestrator
    ),
    work_session_service: WorkSessionService = Depends(get_work_session_service),
) -> dict:
    tenant_id = _tenant_id_from_claims(claims)
    branch_id = claims.get("branch_id") or 1

    session = await work_session_service.get_or_create_active_session(
        tenant_id=tenant_id, branch_id=branch_id
    )
    items, total = await orchestrator.get_enriched_catalog(
        page=page,
        limit=limit,
        search=search,
        id_familia=id_familia,
        id_grupo=id_grupo,
        fue_auditado=fue_auditado,
        deposit_id=id_deposito if id_deposito is not None else _default_deposit_id(),
        active_session_id=session.session_id,
        tenant_id=tenant_id,
    )

    user_role = claims.get("role", "").lower()
    is_admin = user_role == "administrador"

    if is_admin:
        mapped_items = [
            ArticuloAdminOut.model_validate(art).model_dump() for art in items
        ]
    else:
        mapped_items = [
            ArticuloPublicOut.model_validate(art).model_dump() for art in items
        ]

    pages = math.ceil(total / limit) if limit else 0

    return {
        "items": mapped_items,
        "total": total,
        "page": page,
        "limit": limit,
        "pages": pages,
    }


@router.get(
    "/families",
    response_model=List[Familia],
    summary="List all product families",
    description="Returns all product families for catalog filtering.",
)
async def list_families(
    claims: dict = Depends(get_current_user_claims),
    search_service: ArticleSearchService = Depends(get_article_search_service),
) -> List[Familia]:
    return await search_service.list_families()


@router.get(
    "/{id_articulo}",
    response_model=Union[ArticuloAdminOut, ArticuloPublicOut],
    summary="Get a single article by ID with effective stock",
    description=(
        "Retrieves a single article enriched with effective stock for the specified "
        "warehouse/deposit."
    ),
)
async def get_article(
    id_articulo: str = Path(..., description="Article code"),
    id_deposito: Optional[int] = Query(
        None, ge=1, description="Deposit/Warehouse ID for stock resolution"
    ),
    claims: dict = Depends(get_current_user_claims),
    orchestrator: ArticleCatalogOrchestrator = Depends(
        get_article_catalog_orchestrator
    ),
    work_session_service: WorkSessionService = Depends(get_work_session_service),
) -> Any:
    tenant_id = _tenant_id_from_claims(claims)
    branch_id = claims.get("branch_id", 1)

    session = await work_session_service.get_or_create_active_session(
        tenant_id=tenant_id, branch_id=branch_id
    )
    article = await orchestrator.get_enriched_article(
        id_articulo=id_articulo,
        deposit_id=id_deposito if id_deposito is not None else _default_deposit_id(),
        active_session_id=session.session_id,
        tenant_id=tenant_id,
    )

    user_role = claims.get("role", "").lower()
    is_admin = user_role == "administrador"

    if is_admin:
        return ArticuloAdminOut.model_validate(article)
    else:
        return ArticuloPublicOut.model_validate(article)
