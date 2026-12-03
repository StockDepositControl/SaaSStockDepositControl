"""Deterministic Hero SKUs (S1) and offline barcode sheet (S2)."""

import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from backend.adapters.repositories.models import (
    Articulo,
    AuditRecord,
    CodigoBarraArticulo,
    LotePorDeposito,
    StockPorDeposito,
)
from backend.scripts.seed import HERO_ARTICLES, ean13_with_check_digit, run_seed
from sqlalchemy import func, select

BARCODES_HTML = Path(__file__).resolve().parents[3] / "docs" / "demo" / "barcodes.html"

EXPECTED_HEROES = {
    "DEMO-001": ("01", Decimal("2450.00"), 20, "7790001000019"),
    "DEMO-002": ("01", Decimal("3800.00"), 30, "7790001000026"),
    "DEMO-003": ("02", Decimal("8500.00"), 15, "7790001000033"),
    "DEMO-004": ("03", Decimal("11200.00"), 0, "7790001000040"),
}


def _gs1_valid(code: str) -> bool:
    """Independent GS1 modulo-10 check (weights 1,3,1,3... from the left)."""
    if not re.fullmatch(r"\d{13}", code):
        return False
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(code[:12]))
    return (10 - total % 10) % 10 == int(code[12])


async def _seed(db_engines, count=100, **kwargs):
    await run_seed(
        count=count,
        seed_val=123,
        url_articles=db_engines["url_articles"],
        url_users=db_engines["url_users"],
        url_analytics=db_engines["url_analytics"],
        **kwargs,
    )


# --- ean13_with_check_digit -------------------------------------------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("779000100001", "7790001000019"),
        ("779000100002", "7790001000026"),
        ("779000100003", "7790001000033"),
        ("779000100004", "7790001000040"),
        ("400638133393", "4006381333931"),
        ("000000000000", "0000000000000"),
    ],
)
def test_ean13_with_check_digit_appends_gs1_digit(body, expected):
    assert ean13_with_check_digit(body) == expected
    assert _gs1_valid(expected)


@pytest.mark.parametrize("bad", ["", "12345", "7790001000019", "77900010000a"])
def test_ean13_with_check_digit_rejects_non_12_digit_input(bad):
    with pytest.raises(ValueError):
        ean13_with_check_digit(bad)


def test_hero_article_constants_are_valid():
    assert [h["id"] for h in HERO_ARTICLES] == list(EXPECTED_HEROES)
    for hero in HERO_ARTICLES:
        assert _gs1_valid(hero["barcode"])
        assert hero["barcode"] == EXPECTED_HEROES[hero["id"]][3]
        for lot in hero["lots"]:
            assert len(lot[0]) <= 10


# --- run_seed ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_seed_creates_hero_skus_with_exact_attributes(async_sessions, db_engines):
    await _seed(db_engines)
    s = async_sessions["articles"]

    for sku, (fam, price, stock, code) in EXPECTED_HEROES.items():
        padded = sku.ljust(25)
        art = (
            await s.execute(select(Articulo).where(Articulo.id_articulo == padded))
        ).scalar_one()
        assert art.id_familia == fam
        assert Decimal(str(art.pcio_com_siva)) == price

        st = (
            await s.execute(
                select(StockPorDeposito).where(StockPorDeposito.id_articulo == padded)
            )
        ).scalar_one()
        assert int(st.stock_real) == stock

        codes = (
            (
                await s.execute(
                    select(CodigoBarraArticulo.cod_barra).where(
                        CodigoBarraArticulo.id_articulo == padded
                    )
                )
            )
            .scalars()
            .all()
        )
        assert [c.strip() for c in codes] == [code]


@pytest.mark.asyncio
async def test_seed_hero_lots_follow_fefo_scenarios(async_sessions, db_engines):
    await _seed(db_engines)
    s = async_sessions["articles"]
    today = date.today()

    async def lots_for(sku):
        rows = (
            (
                await s.execute(
                    select(LotePorDeposito).where(
                        LotePorDeposito.id_articulo == sku.ljust(25)
                    )
                )
            )
            .scalars()
            .all()
        )
        return sorted(
            (date.fromisoformat(str(r.vencimiento)[:10]), int(r.stock_real))
            for r in rows
        )

    demo1 = await lots_for("DEMO-001")
    assert [d for d, _ in demo1] == [
        today - timedelta(days=45),
        today + timedelta(days=15),
    ]
    assert demo1[1][0] < today + timedelta(days=30)
    assert sum(q for _, q in demo1) == 20

    assert await lots_for("DEMO-002") == [(today + timedelta(days=180), 30)]
    assert await lots_for("DEMO-003") == [(today + timedelta(days=240), 15)]
    assert await lots_for("DEMO-004") == [(today + timedelta(days=180), 0)]


@pytest.mark.asyncio
async def test_seed_preserves_count_and_fiscal_mix_with_heroes(
    async_sessions, db_engines
):
    await _seed(db_engines, count=100)
    s = async_sessions["articles"]
    total = (await s.execute(select(func.count(Articulo.id_articulo)))).scalar()
    meds = (
        await s.execute(
            select(func.count(Articulo.id_articulo)).where(Articulo.id_familia == "01")
        )
    ).scalar()
    barcodes = (
        await s.execute(
            select(func.count(func.distinct(CodigoBarraArticulo.cod_barra)))
        )
    ).scalar()
    assert total == 100
    assert meds == 50
    assert barcodes == 100


@pytest.mark.asyncio
async def test_seed_heroes_start_unaudited(async_sessions, db_engines):
    # High rates make random sampling hit every non-hero article.
    await _seed(db_engines, count=20, shrinkage_rate=1.0, goods_received_rate=1.0)
    s = async_sessions["analytics"]
    audited = (await s.execute(select(AuditRecord.article_code))).scalars().all()
    assert audited, "expected random audit records to be seeded"
    assert not {c.strip() for c in audited} & set(EXPECTED_HEROES)


@pytest.mark.asyncio
async def test_seed_heroes_excluded_from_ghost_items(async_sessions, db_engines):
    await _seed(db_engines, count=20, ghost_rate=1.0)
    s = async_sessions["articles"]
    for sku, (_, _, stock, _) in EXPECTED_HEROES.items():
        st = (
            await s.execute(
                select(StockPorDeposito.stock_real).where(
                    StockPorDeposito.id_articulo == sku.ljust(25)
                )
            )
        ).scalar_one()
        assert int(st) == stock


# --- docs/demo/barcodes.html -------------------------------------------------

_L = ["0001101", "0011001", "0010011", "0111101", "0100011",
      "0110001", "0101111", "0111011", "0110111", "0001011"]  # fmt: skip
_G = ["0100111", "0110011", "0011011", "0100001", "0011101",
      "0111001", "0000101", "0010001", "0001001", "0010111"]  # fmt: skip
_R = ["1110010", "1100110", "1101100", "1000010", "1011100",
      "1001110", "1010000", "1000100", "1001000", "1110100"]  # fmt: skip
_PARITY = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG",
           "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"]  # fmt: skip


def _ean13_modules(code: str) -> str:
    """Reference 95-module EAN-13 bit pattern (1 = bar)."""
    parity = _PARITY[int(code[0])]
    left = "".join(
        (_L if p == "L" else _G)[int(d)] for p, d in zip(parity, code[1:7], strict=True)
    )
    right = "".join(_R[int(d)] for d in code[7:])
    return "101" + left + "01010" + right + "101"


def _svg_modules(svg: str) -> str:
    """Rebuild the module pattern from <rect x=.. width=..> bars (1 unit/module)."""
    bits = ["0"] * 95
    for x, w in re.findall(r'<rect[^>]*\bx="(\d+)"[^>]*\bwidth="(\d+)"', svg):
        for i in range(int(x) - 10, int(x) - 10 + int(w)):  # 10-module quiet zone
            bits[i] = "1"
    return "".join(bits)


def test_barcode_sheet_is_offline_and_renders_valid_ean13_svgs():
    html = BARCODES_HTML.read_text(encoding="utf-8")

    assert not re.search(r"https?://", html), "sheet must not reference the network"

    svgs = re.findall(r'<svg[^>]*data-ean="(\d{13})"[^>]*>(.*?)</svg>', html, re.S)
    assert [code for code, _ in svgs] == [h[3] for h in EXPECTED_HEROES.values()]
    for code, body in svgs:
        assert _gs1_valid(code)
        assert _svg_modules(body) == _ean13_modules(code), code


def test_barcode_sheet_cards_show_product_details_and_demo_actions():
    html = BARCODES_HTML.read_text(encoding="utf-8")
    for hero in HERO_ARTICLES:
        assert hero["id"] in html
        assert hero["name"] in html
    actions = ("Baja 17", "Exacto 30", "Alta 18", "Sin Stock")
    for snippet in ("IVA 21%", "IVA 0%", *actions):
        assert snippet in html
