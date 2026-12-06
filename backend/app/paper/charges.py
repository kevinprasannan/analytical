"""Fyers-style charges for paper fills (pure).

One ``ProductRates`` row per product. Every ``*_pct`` is a percentage of that leg's trade
value (for options: of the premium value). Defaults follow Fyers' / NSE's published rate
card as understood on 2026-12-06 and are **meant to be checked against a real contract
note** and edited (``docs/18`` §4) — they are not authoritative.

GST = 18% × (brokerage + exchange transaction + SEBI fee + IPFT), the rule confirmed on the
owner's real Fyers charge rows (``docs/17``). Stamp duty is buy-side only; STT side depends
on the product; DP charge is per sell order of a delivery / MTF holding.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.fyers.charges import DEFAULT_MTF_FUNDED_PCT, mtf_slab_rate
from app.paper.model import ChargeBreakdown, Product, Side

_P = Decimal("0.01")
_HUNDRED = Decimal("100")
GST_PCT = Decimal("18")


@dataclass(frozen=True, slots=True)
class ProductRates:
    brokerage_flat: Decimal  # ₹ per order cap
    brokerage_pct: Decimal | None  # % of value; brokerage = min(flat, pct·value) when set
    stt_buy_pct: Decimal
    stt_sell_pct: Decimal
    exchange_pct: Decimal
    sebi_pct: Decimal
    stamp_buy_pct: Decimal
    ipft_pct: Decimal
    dp_per_sell: Decimal = Decimal("0")


_SEBI = Decimal("0.0001")  # ₹10 / crore

DEFAULT_RATES: dict[Product, ProductRates] = {
    Product.OPTION: ProductRates(
        brokerage_flat=Decimal("20"),
        brokerage_pct=None,
        stt_buy_pct=Decimal("0"),
        stt_sell_pct=Decimal("0.15"),
        exchange_pct=Decimal("0.03503"),
        sebi_pct=_SEBI,
        stamp_buy_pct=Decimal("0.003"),
        ipft_pct=Decimal("0.0005"),
    ),
    Product.FUTURE: ProductRates(
        brokerage_flat=Decimal("20"),
        brokerage_pct=None,
        stt_buy_pct=Decimal("0"),
        stt_sell_pct=Decimal("0.05"),
        exchange_pct=Decimal("0.00173"),
        sebi_pct=_SEBI,
        stamp_buy_pct=Decimal("0.002"),
        ipft_pct=Decimal("0.00001"),
    ),
    Product.EQ_INTRADAY: ProductRates(
        brokerage_flat=Decimal("20"),
        brokerage_pct=Decimal("0.03"),
        stt_buy_pct=Decimal("0"),
        stt_sell_pct=Decimal("0.025"),
        exchange_pct=Decimal("0.00297"),
        sebi_pct=_SEBI,
        stamp_buy_pct=Decimal("0.003"),
        ipft_pct=Decimal("0.00001"),
    ),
    Product.EQ_DELIVERY: ProductRates(
        brokerage_flat=Decimal("20"),
        brokerage_pct=Decimal("0.3"),
        stt_buy_pct=Decimal("0.1"),
        stt_sell_pct=Decimal("0.1"),
        exchange_pct=Decimal("0.00297"),
        sebi_pct=_SEBI,
        stamp_buy_pct=Decimal("0.015"),
        ipft_pct=Decimal("0.00001"),
        dp_per_sell=Decimal("14.75"),  # owner's real observed minimum DP charge (docs/17)
    ),
}
DEFAULT_RATES[Product.EQ_MTF] = replace(DEFAULT_RATES[Product.EQ_DELIVERY])


def _pct(value: Decimal, pct: Decimal) -> Decimal:
    return value * pct / _HUNDRED


def _r(x: Decimal) -> Decimal:
    return x.quantize(_P, rounding=ROUND_HALF_UP)


def fill_charges(
    product: Product,
    side: Side,
    qty: int,
    price: Decimal,
    rates: dict[Product, ProductRates] | None = None,
) -> ChargeBreakdown:
    """Charges for one executed paper order. Each component rounded to paise."""
    if qty <= 0:
        raise ValueError("qty must be positive")
    r = (rates or DEFAULT_RATES)[product]
    value = price * qty
    brokerage = r.brokerage_flat
    if r.brokerage_pct is not None:
        brokerage = min(brokerage, _pct(value, r.brokerage_pct))
    stt = _pct(value, r.stt_buy_pct if side is Side.BUY else r.stt_sell_pct)
    exchange = _pct(value, r.exchange_pct)
    sebi = _pct(value, r.sebi_pct)
    stamp = _pct(value, r.stamp_buy_pct) if side is Side.BUY else Decimal("0")
    ipft = _pct(value, r.ipft_pct)
    gst = _pct(brokerage + exchange + sebi + ipft, GST_PCT)
    dp = r.dp_per_sell if side is Side.SELL else Decimal("0")
    return ChargeBreakdown(
        brokerage=_r(brokerage),
        stt=_r(stt),
        exchange=_r(exchange),
        sebi=_r(sebi),
        stamp_duty=_r(stamp),
        ipft=_r(ipft),
        gst=_r(gst),
        dp=_r(dp),
    )


def mtf_daily_interest(
    position_value: Decimal, funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT
) -> Decimal:
    """One calendar day of MTF interest on a held position: the funded share of its value at
    Fyers' real slab rate (``app.fyers.charges.mtf_slab_rate``), simple interest / 365."""
    borrowed = position_value * funded_pct / _HUNDRED
    return borrowed * mtf_slab_rate(borrowed) / _HUNDRED / Decimal("365")


def mtf_interest_between(
    position_value: Decimal,
    start: date,
    end: date,
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> Decimal:
    """MTF interest for holding from ``start`` (buy date) to ``end``: calendar days held,
    counted the way the real ladder does (``end − start``)."""
    days = max((end - start).days, 0)
    return _r(mtf_daily_interest(position_value, funded_pct) * days)
