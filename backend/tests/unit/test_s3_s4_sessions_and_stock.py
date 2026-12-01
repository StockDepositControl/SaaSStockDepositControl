from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from backend.adapters.repositories.audit_repository import SQLAlchemyAuditRepository
from backend.adapters.repositories.models.analytics import (
    ActionType,
    BaseAnalytics,
    RecordTenant,
)
from backend.adapters.repositories.models.analytics import (
    AuditRecord as AuditRecordORM,
)
from backend.adapters.repositories.models.analytics import (
    WorkSession as WorkSessionORM,
)
from backend.adapters.repositories.work_session_repository import (
    SQLAlchemyWorkSessionRepository,
)
from backend.app.articles.models import Articulo
from backend.app.movements.domain import StockPorDeposito
from backend.app.movements.schemas import AuditEntryRequest
from backend.app.movements.services import AuditService, StockLookupService
from backend.app.work_sessions.models import WorkSessionCreate
from backend.app.work_sessions.services import WorkSessionService
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest_asyncio.fixture
async def analytics_session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(BaseAnalytics.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        session.add(
            RecordTenant(
                tenant_id=1, tenant_name="Farmacia Piloto", pharmacy_code="FARM-001"
            )
        )
        await session.commit()
    yield factory
    await engine.dispose()


@pytest.mark.asyncio
async def test_s4_work_session_uses_local_timezone_stored_in_utc(
    analytics_session_factory, monkeypatch
):
    monkeypatch.setenv("APP_TIMEZONE", "America/Argentina/Buenos_Aires")
    repo = SQLAlchemyWorkSessionRepository(session_factory=analytics_session_factory)
    service = WorkSessionService(repository=repo)

    # 20:30 local on 2026-12-01 (UTC-3)
    t1 = datetime(2026, 12, 1, 23, 30, 0, tzinfo=timezone.utc)
    # 22:30 local on 2026-12-01 (UTC-3) — next UTC date, SAME local date
    t2 = datetime(2026, 12, 2, 1, 30, 0, tzinfo=timezone.utc)
    # 00:05 local on 2026-12-02 (UTC-3) — NEW local date
    t3 = datetime(2026, 12, 2, 3, 5, 0, tzinfo=timezone.utc)

    s1 = await service.get_or_create_active_session(
        tenant_id="1", branch_id=1, current_dt=t1
    )
    s2 = await service.get_or_create_active_session(
        tenant_id="1", branch_id=1, current_dt=t2
    )
    s3 = await service.get_or_create_active_session(
        tenant_id="1", branch_id=1, current_dt=t3
    )

    assert s1.session_id == s2.session_id
    assert s1.opened_at == datetime(2026, 12, 1, 3, 0, 0)
    assert s1.closed_at == datetime(2026, 12, 2, 2, 59, 59)
    assert s3.session_id != s1.session_id
    assert s3.opened_at == datetime(2026, 12, 2, 3, 0, 0)


@pytest.mark.asyncio
async def test_s3_effective_stock_ignores_prior_day_audit_and_isolates_deposits(
    analytics_session_factory, monkeypatch
):
    monkeypatch.setenv("APP_TIMEZONE", "America/Argentina/Buenos_Aires")
    ws_repo = SQLAlchemyWorkSessionRepository(session_factory=analytics_session_factory)
    ws_service = WorkSessionService(repository=ws_repo)
    audit_repo = SQLAlchemyAuditRepository(session_factory=analytics_session_factory)

    # Seed yesterday's OPEN session and an audit for A1 in Deposit 1 (audit_quantity=10)
    async with analytics_session_factory() as session:
        yesterday_ws = WorkSessionORM(
            tenant_id=1,
            branch_id=1,
            opened_at=datetime(2026, 11, 30, 3, 0, 0),
            closed_at=datetime(2026, 12, 1, 2, 59, 59, 999999),
            status="OPEN",
        )
        session.add(yesterday_ws)
        await session.flush()
        session.add(
            AuditRecordORM(
                tenant_id=1,
                session_id=yesterday_ws.session_id,
                branch_id=1,
                warehouse_id=1,
                article_code="A1",
                action_type=ActionType.REMOVAL,
                affected_amount=5,
                audit_quantity=10,
                applied_unit_cost=Decimal("100.00"),
                applied_vat_rate=Decimal("0.00"),
                valorized_amount=Decimal("500.00"),
                user_id=1,
                scan_timestamp=datetime(2026, 11, 30, 15, 0, 0),
                client_uuid="yesterday-uuid-1",
            )
        )
        await session.commit()
        yesterday_session_id = yesterday_ws.session_id

    # ERP db_articles now has stock_real = 60
    stock_repo = AsyncMock()
    stock_repo.get_stock_position.return_value = StockPorDeposito(
        id_empresa=1, id_sucursal=1, id_deposito=1, id_articulo="A1", stock_real=60
    )
    article_repo = AsyncMock()
    article_repo.get_by_id.return_value = Articulo(
        id_articulo="A1",
        des_articulo="Ibuprofeno",
        id_marca=1,
        des_marca="Lab",
        id_familia="01",
        des_familia="Medicamentos",
        id_grupo="01",
        des_grupo="Analg",
        pcio_com_siva=Decimal("100.00"),
    )

    lookup = StockLookupService(
        stock_repository=stock_repo, audit_repository=audit_repo
    )
    audit_service = AuditService(
        article_repository=article_repo,
        audit_repository=audit_repo,
        stock_lookup_service=lookup,
        work_session_service=ws_service,
    )

    # Register an audit TODAY before any dashboard/catalog call
    result = await audit_service.register_single_audit(
        tenant_id="1",
        id_usuario=1,
        entry=AuditEntryRequest(
            id_articulo="A1",
            id_sucursal=1,
            id_deposito=1,
            stock_fisico_contado=58,
        ),
    )

    # Must have computed delta against 60 (from db_articles), NOT 10 (yesterday)
    assert result.stock_real == 60
    assert result.delta_stock == -2

    # Must have created a NEW today session, NOT attached to yesterday's session
    today_session = await ws_service.get_or_create_active_session("1", 1)
    assert today_session.session_id != yesterday_session_id

    # Deposit isolation: A1 was audited in Deposit 1, so Deposit 2 must return {}
    dep2_audits = await audit_repo.get_latest_audits_for_articles(
        session_id=today_session.session_id,
        article_ids=["A1"],
        deposit_id=2,
    )
    assert dep2_audits == {}
    dep1_audits = await audit_repo.get_latest_audits_for_articles(
        session_id=today_session.session_id,
        article_ids=["A1"],
        deposit_id=1,
    )
    assert dep1_audits == {"A1": 58}


@pytest.mark.asyncio
async def test_s4_last_local_second_stays_in_same_session(
    analytics_session_factory, monkeypatch
):
    monkeypatch.setenv("APP_TIMEZONE", "America/Argentina/Buenos_Aires")
    repo = SQLAlchemyWorkSessionRepository(session_factory=analytics_session_factory)
    service = WorkSessionService(repository=repo)

    s1 = await service.get_or_create_active_session(
        tenant_id="1",
        branch_id=1,
        current_dt=datetime(2026, 12, 1, 23, 30, 0, tzinfo=timezone.utc),
    )
    # 23:59:59.900 local on 2026-12-01: sub-second part must not escape the window
    s_last = await service.get_or_create_active_session(
        tenant_id="1",
        branch_id=1,
        current_dt=datetime(2026, 12, 2, 2, 59, 59, 900000, tzinfo=timezone.utc),
    )

    assert s_last.session_id == s1.session_id
    assert s_last.closed_at == datetime(2026, 12, 2, 2, 59, 59)


class _CommitConflictFactory:
    """Wraps a session factory so the first commit raises IntegrityError,
    simulating a concurrent request that inserted the same session first."""

    def __init__(self, inner):
        self.inner = inner
        self.raised = False

    def __call__(self):
        db_session = self.inner()
        if not self.raised:

            async def conflicting_commit():
                self.raised = True
                raise IntegrityError("INSERT", {}, Exception("duplicate"))

            db_session.commit = conflicting_commit
        return db_session


def _dec1_session_create() -> WorkSessionCreate:
    return WorkSessionCreate(
        tenant_id="1",
        branch_id=1,
        opened_at=datetime(2026, 12, 1, 3, 0, 0),
        closed_at=datetime(2026, 12, 2, 2, 59, 59),
        status="OPEN",
    )


@pytest.mark.asyncio
async def test_create_session_integrity_error_returns_existing_session(
    analytics_session_factory,
):
    async with analytics_session_factory() as session:
        existing = WorkSessionORM(
            tenant_id=1,
            branch_id=1,
            opened_at=datetime(2026, 12, 1, 3, 0, 0),
            closed_at=datetime(2026, 12, 2, 2, 59, 59),
            status="OPEN",
        )
        session.add(existing)
        await session.commit()
        existing_id = existing.session_id

    repo = SQLAlchemyWorkSessionRepository(
        session_factory=_CommitConflictFactory(analytics_session_factory)
    )
    result = await repo.create_session(_dec1_session_create())

    assert result.session_id == existing_id


@pytest.mark.asyncio
async def test_create_session_integrity_error_without_winner_is_reraised(
    analytics_session_factory,
):
    repo = SQLAlchemyWorkSessionRepository(
        session_factory=_CommitConflictFactory(analytics_session_factory)
    )

    with pytest.raises(IntegrityError):
        await repo.create_session(_dec1_session_create())
