from decimal import Decimal
from typing import List, Optional

from backend.app.movements.domain import TipoAccion
from pydantic import BaseModel, Field, model_validator


class AuditEntryRequest(BaseModel):
    id_sucursal: Optional[int] = Field(
        default=None, ge=1, description="Branch/Store ID"
    )
    id_deposito: Optional[int] = Field(
        default=None, ge=1, description="Warehouse/Deposit ID"
    )
    id_articulo: str = Field(
        ..., min_length=1, description="Article identifier (barcode or code)"
    )
    stock_fisico_contado: Optional[int] = Field(
        default=None, ge=0, description="Physical count observed"
    )
    cantidad_afectada: Optional[int] = Field(
        default=None, ge=0, description="Variance amount (absolute)"
    )
    tipo_accion: Optional[TipoAccion] = Field(
        default=None, description="Action type for variance mode"
    )
    observation: Optional[str] = Field(
        default=None, max_length=500, description="Operator note"
    )

    @model_validator(mode="after")
    def validate_input_mode(self) -> "AuditEntryRequest":
        """
        Enforce input mode: the client must provide EITHER
        stock_fisico_contado (physical count mode) OR both cantidad_afectada
        and tipo_accion (variance mode). Providing neither is invalid.
        """
        has_count = self.stock_fisico_contado is not None
        has_variance = (
            self.cantidad_afectada is not None and self.tipo_accion is not None
        )

        if not has_count and not has_variance:
            raise ValueError(
                "Must provide either 'stock_fisico_contado' (physical count mode) "
                "or both 'cantidad_afectada' and 'tipo_accion' (variance mode)."
            )
        return self


class AuditEntryPublicOut(BaseModel):
    """Non-admin audit response. Structurally omits monto_valorizado (RBAC masking)."""

    client_uuid: str
    id_articulo: str
    stock_real: int
    stock_fisico_contado: Optional[int] = None
    delta_stock: int
    tipo_accion: TipoAccion
    cantidad_afectada: int
    audit_quantity: int
    audit_id: Optional[int] = None


class AuditEntryResult(AuditEntryPublicOut):
    monto_valorizado: Decimal


class AuditBatchInput(BaseModel):
    items: List[AuditEntryRequest]


class AuditBatchPublicOut(BaseModel):
    """Non-admin batch audit response. Structurally omits monto_valorizado."""

    results: List[AuditEntryPublicOut]
    total_processed: int
    duplicates_skipped: int


class AuditBatchResult(BaseModel):
    results: List[AuditEntryResult]
    total_processed: int
    duplicates_skipped: int


class DashboardKPIsPublicOut(BaseModel):
    """Dashboard KPIs for non-admin roles. Contains no financial fields (structural
    RBAC)."""

    total_articulos: int
    auditados: int
    pendientes: int
    porcentaje_avance: int
    discrepancias_alta: int
    discrepancias_baja: int
    sin_accion: int
    out_of_stock_count: int


class DashboardKPIsResponse(DashboardKPIsPublicOut):
    """Dashboard KPIs for administrators, including valorized amounts."""

    monto_valorizado_baja: Optional[Decimal] = None
    monto_valorizado_alta: Optional[Decimal] = None
