"""Fyers-style charges for paper fills (pure).

One ``ProductRates`` row per product. Every ``*_pct`` is a percentage of that leg's trade
value (for options: of the premium value). Defaults follow Fyers' / NSE's published rate
card as understood on 2026-12-06 and are **meant to be checked against a real contract
note** and edited (``docs/18`` §4) — they are not authoritative.

GST = 18% × (brokerage + exchange transaction + SEBI fee + IPFT), the rule confirmed on the
owner's real Fyers charge rows (``docs/17``).

Checked 2026-12-06 against the owner's 23 real Fyers charge days (``docs/18`` §4): Fyers
shows no IPFT (0 here), SENSEX (BSE) options carry 0.0415% exchange charge, and an MTF /
delivery buy and sell of the same stock on the same day is charged as **intraday** for the
squared-off quantity (:func:`fill_charges_same_day`). Stamp duty is buy-side only; STT side depends
on the product; DP charge is per sell order of a delivery / MTF holding.
"""

from __future__ import annotations

from collections.abc import Sequence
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
    #: exchange transaction % on BSE (SENSEX contracts) when it differs from ``exchange_pct``
    exchange_pct_bse: Decimal | None = None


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
        ipft_pct=Decimal("0"),
        exchange_pct_bse=Decimal("0.0415"),  # owner's real SENSEX option rows, 4 days
    ),
    Product.FUTURE: ProductRates(
        brokerage_flat=Decimal("20"),
        brokerage_pct=None,
        stt_buy_pct=Decimal("0"),
        stt_sell_pct=Decimal("0.05"),
        exchange_pct=Decimal("0.00173"),
        sebi_pct=_SEBI,
        stamp_buy_pct=Decimal("0.002"),
        ipft_pct=Decimal("0"),
    ),
    Product.EQ_INTRADAY: ProductRates(
        brokerage_flat=Decimal("20"),
        brokerage_pct=Decimal("0.03"),
        stt_buy_pct=Decimal("0"),
        stt_sell_pct=Decimal("0.025"),
        exchange_pct=Decimal("0.00297"),
        sebi_pct=_SEBI,
        stamp_buy_pct=Decimal("0.003"),
        ipft_pct=Decimal("0"),
    ),
    Product.EQ_DELIVERY: ProductRates(
        brokerage_flat=Decimal("20"),
        brokerage_pct=Decimal("0.3"),
        stt_buy_pct=Decimal("0.1"),
        stt_sell_pct=Decimal("0.1"),
        exchange_pct=Decimal("0.00297"),
        sebi_pct=_SEBI,
        stamp_buy_pct=Decimal("0.015"),
        ipft_pct=Decimal("0"),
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
    exchange: str = "NSE",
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
    ex_pct = r.exchange_pct_bse if exchange == "BSE" and r.exchange_pct_bse else r.exchange_pct
    exchange_chg = _pct(value, ex_pct)
    sebi = _pct(value, r.sebi_pct)
    stamp = _pct(value, r.stamp_buy_pct) if side is Side.BUY else Decimal("0")
    ipft = _pct(value, r.ipft_pct)
    gst = _pct(brokerage + exchange_chg + sebi + ipft, GST_PCT)
    dp = r.dp_per_sell if side is Side.SELL else Decimal("0")
    return ChargeBreakdown(
        brokerage=_r(brokerage),
        stt=_r(stt),
        exchange=_r(exchange_chg),
        sebi=_r(sebi),
        stamp_duty=_r(stamp),
        ipft=_r(ipft),
        gst=_r(gst),
        dp=_r(dp),
    )


_ZERO_CB = ChargeBreakdown(*(Decimal("0"),) * 8)
_CARRY = (Product.EQ_DELIVERY, Product.EQ_MTF)


def exchange_of(symbol: str) -> str:
    """Exchange a paper symbol trades on: SENSEX / BANKEX contracts are BSE, the rest NSE."""
    return "BSE" if symbol.upper().startswith(("SENSEX", "BANKEX")) else "NSE"


def fill_charges_same_day(
    product: Product,
    side: Side,
    qty: int,
    price: Decimal,
    *,
    intraday_qty: int,
    opposite_price: Decimal | None,
    completed_opposite: Sequence[tuple[int, Decimal]] = (),
    rates: dict[Product, ProductRates] | None = None,
) -> ChargeBreakdown:
    """Charges for a delivery / MTF order where ``intraday_qty`` of it squares off a
    same-day opposite trade in the same stock — charged as intraday, the way Fyers does.

    * the squared-off quantity of *this* order: intraday STT / stamp, no DP;
    * the rest: normal delivery / MTF rates (DP on a sell if any delivery qty is left);
    * brokerage once per order: intraday rule if the whole order is squared off, else the
      product's own rule. ``completed_opposite`` lists the earlier opposite orders
      ``(qty, price)`` that *this* order fully squares off: their brokerage is re-charged
      at the intraday rule (credited here), as on the owner's real 20-Nov-2026 day; an
      earlier order only partly squared keeps its own (26-Oct-2026 NHPC);
    * the earlier opposite leg was charged delivery STT / stamp on ``intraday_qty`` at
      ``opposite_price``; the difference to intraday rates is credited back here.

    Any other product, or ``intraday_qty <= 0``, is plain :func:`fill_charges`.
    """
    if product not in _CARRY or intraday_qty <= 0:
        return fill_charges(product, side, qty, price, rates)
    iq = min(intraday_qty, qty)
    rest = qty - iq
    intr = fill_charges(Product.EQ_INTRADAY, side, iq, price, rates)
    deliv = fill_charges(product, side, rest, price, rates) if rest else _ZERO_CB
    brokerage = (
        intr.brokerage if rest == 0 else fill_charges(product, side, qty, price, rates).brokerage
    )
    stt = intr.stt + deliv.stt
    stamp = intr.stamp_duty + deliv.stamp_duty
    if opposite_price is not None:
        opp = Side.SELL if side is Side.BUY else Side.BUY
        was = fill_charges(product, opp, iq, opposite_price, rates)
        now_ = fill_charges(Product.EQ_INTRADAY, opp, iq, opposite_price, rates)
        stt += now_.stt - was.stt
        stamp += now_.stamp_duty - was.stamp_duty
    opp_side = Side.SELL if side is Side.BUY else Side.BUY
    for oq, opx in completed_opposite:
        brokerage += (
            fill_charges(Product.EQ_INTRADAY, opp_side, oq, opx, rates).brokerage
            - fill_charges(product, opp_side, oq, opx, rates).brokerage
        )
    exchange_chg = intr.exchange + deliv.exchange
    sebi = intr.sebi + deliv.sebi
    ipft = intr.ipft + deliv.ipft
    return ChargeBreakdown(
        brokerage=brokerage,
        stt=stt,
        exchange=exchange_chg,
        sebi=sebi,
        stamp_duty=stamp,
        ipft=ipft,
        gst=_r(_pct(brokerage + exchange_chg + sebi + ipft, GST_PCT)),
        dp=deliv.dp,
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
