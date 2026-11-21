"""Manual option-strategy builder — payoff with booked legs and per-trade charges
(docs/05 §11.7).

**Owner-authorised 2026-09-21** — an extension of the bounded option-strategy
exception (decision 15 / hard rule 7): the user assembles their own legs
(``BUY`` / ``SELL``), and this module returns the position's payoff. Every
payload carries :data:`DISCLAIMER`; nothing here places or suggests an order.

Each leg is one **ledger row**: an opening trade, plus — when ``exit_price`` is
set — a closing ("booked") trade. Adjusting a position is therefore just more
rows: book the old leg (sets its ``exit_price``), open a new one. Re-opening a
strike you already booked is a *new* row and so a new opening trade.

Charges are a flat ``charge_per_trade`` (default ₹50) per executed trade,
independent of lots: one for every opening order and one for every closing
order. A leg still open at expiry settles at intrinsic value and costs no
closing trade; ``exit_charges_if_closed_now`` shows what squaring everything
off today would add.

Money is in rupees (points × ``lot_size`` × lots). Pure and deterministic: legs
+ spot + config in, a :class:`Payoff` out. No IO, no charts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from analytical_core.options.strategy import _lognormal_cdf
from analytical_core.versioning import ALGO_VERSION

BUILDER_VERSION = "0.1.0"

DISCLAIMER = (
    "Payoff of the legs you entered, computed at expiry (intrinsic settlement). "
    "Not investment advice, not a recommendation, not an order. Charges are only "
    "the flat per-trade amount you set — brokerage slabs, STT, GST, exchange fees, "
    "slippage and margin are not modelled."
)

_EPS = 1e-9


def _r(v: float, nd: int = 2) -> float:
    """round(), but never -0.0 (a flat leg must read 0, not -0)."""
    return round(v, nd) + 0.0


@dataclass(frozen=True, slots=True)
class BuilderLegInput:
    option_type: str  # CE | PE
    strike: float
    side: str  # BUY | SELL
    lots: int
    entry_price: float  # premium the leg was opened at
    exit_price: float | None = None  # set => booked (closed)
    # False for the remainder left open by a partial exit: it was opened by the same
    # order as the lots that were booked, so it carries no opening charge of its own.
    opening_charge: bool = True
    ltp_now: float | None = None  # open legs: current premium, for mark-to-market


@dataclass(frozen=True, slots=True)
class BuilderConfig:
    lot_size: int
    charge_per_trade: float = 50.0
    ladder_step: float = 50.0  # index points between ladder rows
    pad_steps: int = 6  # steps of ladder beyond the outermost strike / spot
    max_ladder_rows: int = 160


@dataclass(frozen=True, slots=True)
class LegResult:
    index: int  # position in the input list
    option_type: str
    strike: float
    side: str
    lots: int
    qty: int  # lots x lot_size
    status: str  # OPEN | BOOKED
    entry_price: float
    exit_price: float | None
    ltp_now: float | None
    premium: float  # rupees at entry: + credit received (SELL) / - debit paid (BUY)
    realized_pnl: float | None  # BOOKED only, before charges
    unrealized_pnl: float | None  # OPEN only, at ltp_now, before charges
    charges: float  # opening trade + closing trade (if booked)


@dataclass(frozen=True, slots=True)
class LadderRow:
    spot: float
    pnl: float  # net at expiry: realized + open legs at settlement - all charges paid
    pnl_gross: float  # the same before charges
    pct_from_spot: float | None
    tags: tuple[str, ...]  # spot | strike | breakeven


@dataclass(frozen=True, slots=True)
class Payoff:
    lot_size: int
    charge_per_trade: float
    legs: tuple[LegResult, ...]
    open_legs: int
    booked_legs: int
    open_trades: int  # one per leg that carries an opening charge
    close_trades: int  # one per booked leg
    charges_paid: float
    realized_pnl: float  # booked legs, before charges
    unrealized_pnl: float | None  # open legs at LTP; None if any lacks an LTP
    net_now: float | None  # realized + unrealized - charges_paid
    exit_charges_if_closed_now: float  # charge x open legs
    net_if_closed_now: float | None  # net_now - exit charges
    net_premium_open: float  # rupees, open legs at entry: + credit / - debit
    breakevens: tuple[float, ...]
    max_profit: float | None  # rupees net at expiry; None => unbounded
    max_loss: float | None  # rupees net at expiry (negative); None => unbounded
    unbounded_profit: bool
    unbounded_loss: bool
    pop: float | None
    pop_basis: str  # LOGNORMAL_IV | NONE
    ladder: tuple[LadderRow, ...]
    caveats: tuple[str, ...]
    disclaimer: str = DISCLAIMER
    builder_version: str = BUILDER_VERSION
    algo_version: str = field(default=ALGO_VERSION)


def _sign(side: str) -> float:
    return 1.0 if side == "BUY" else -1.0


def _intrinsic(option_type: str, strike: float, s: float) -> float:
    return max(0.0, s - strike) if option_type == "CE" else max(0.0, strike - s)


def _validate(legs: list[BuilderLegInput], config: BuilderConfig) -> None:
    if not legs:
        raise ValueError("at least one leg is required")
    if config.lot_size <= 0:
        raise ValueError("lot_size must be positive")
    if config.charge_per_trade < 0:
        raise ValueError("charge_per_trade must be >= 0")
    if config.ladder_step <= 0:
        raise ValueError("ladder_step must be positive")
    for i, lg in enumerate(legs):
        if lg.option_type not in ("CE", "PE"):
            raise ValueError(f"leg {i}: option_type must be CE or PE")
        if lg.side not in ("BUY", "SELL"):
            raise ValueError(f"leg {i}: side must be BUY or SELL")
        if lg.lots < 1:
            raise ValueError(f"leg {i}: lots must be >= 1")
        if lg.strike <= 0:
            raise ValueError(f"leg {i}: strike must be positive")
        if lg.entry_price < 0 or (lg.exit_price is not None and lg.exit_price < 0):
            raise ValueError(f"leg {i}: prices must be >= 0")


def _segments(xs: list[float], ys: list[float]):
    for i in range(len(xs) - 1):
        yield xs[i], ys[i], xs[i + 1], ys[i + 1]


def _pos_prob(cdf, a: float, b: float, ya: float, yb: float) -> float:
    """Probability mass on [a, b] where a linear payoff going ya -> yb is > 0."""
    if ya > 0 and yb > 0:
        return cdf(b) - cdf(a)
    if ya <= 0 and yb <= 0:
        return 0.0
    root = a + (b - a) * ya / (ya - yb)
    return cdf(b) - cdf(root) if yb > 0 else cdf(root) - cdf(a)


def build_payoff(
    legs: list[BuilderLegInput],
    *,
    spot: float,
    config: BuilderConfig,
    atm_iv: float | None = None,
    t_years: float = 0.0,
    risk_free_rate: float = 0.0,
) -> Payoff:
    """Payoff of a hand-built position. Raises ``ValueError`` on invalid input."""
    _validate(legs, config)
    lot = config.lot_size
    charge = config.charge_per_trade

    results: list[LegResult] = []
    realized = 0.0
    unrealized = 0.0
    unrealized_known = True
    net_premium_open = 0.0
    for i, lg in enumerate(legs):
        sgn = _sign(lg.side)
        qty = lg.lots * lot
        booked = lg.exit_price is not None
        premium = -sgn * lg.entry_price * qty
        real = unreal = None
        if booked:
            real = (lg.exit_price - lg.entry_price) * sgn * qty  # type: ignore[operator]
            realized += real
        else:
            net_premium_open += premium
            if lg.ltp_now is None:
                unrealized_known = False
            else:
                unreal = (lg.ltp_now - lg.entry_price) * sgn * qty
                unrealized += unreal
        results.append(
            LegResult(
                index=i,
                option_type=lg.option_type,
                strike=lg.strike,
                side=lg.side,
                lots=lg.lots,
                qty=qty,
                status="BOOKED" if booked else "OPEN",
                entry_price=lg.entry_price,
                exit_price=lg.exit_price,
                ltp_now=None if booked else lg.ltp_now,
                premium=_r(premium, 2),
                realized_pnl=None if real is None else _r(real, 2),
                unrealized_pnl=None if unreal is None else _r(unreal, 2),
                charges=_r(charge * ((1 if lg.opening_charge else 0) + (1 if booked else 0)), 2),
            )
        )

    open_in = [lg for lg in legs if lg.exit_price is None]
    n_open, n_booked = len(open_in), len(legs) - len(open_in)
    open_trades, close_trades = sum(1 for lg in legs if lg.opening_charge), n_booked
    charges_paid = charge * (open_trades + close_trades)
    unreal_total = unrealized if unrealized_known else None
    net_now = None if unreal_total is None else realized + unreal_total - charges_paid
    exit_charges = charge * n_open
    net_if_closed = None if net_now is None else net_now - exit_charges

    base = realized - charges_paid  # constant part of the payoff

    def net_at(s: float) -> float:
        total = base
        for lg in open_in:
            total += (
                _sign(lg.side)
                * lg.lots
                * lot
                * (_intrinsic(lg.option_type, lg.strike, s) - lg.entry_price)
            )
        return total

    strikes = sorted({lg.strike for lg in open_in})
    xs = [0.0, *strikes]
    ys = [net_at(x) for x in xs]
    right_slope = sum(_sign(lg.side) * lg.lots * lot for lg in open_in if lg.option_type == "CE")
    unbounded_profit = right_slope > _EPS
    unbounded_loss = right_slope < -_EPS

    # breakevens: zero crossings of the piecewise-linear net payoff
    bes: set[float] = set()
    if n_open:
        for a, ya, b, yb in _segments(xs, ys):
            if ya * yb < 0:
                bes.add(_r(a + (b - a) * ya / (ya - yb), 2))
            elif abs(yb) <= _EPS and abs(ya) > _EPS:
                bes.add(_r(b, 2))
        xl, yl = xs[-1], ys[-1]
        if abs(right_slope) > _EPS:
            root = xl - yl / right_slope
            if root > xl + _EPS:
                bes.add(_r(root, 2))
    breakevens = tuple(sorted(bes))

    max_profit = None if unbounded_profit else _r(max(ys), 2)
    max_loss = None if unbounded_loss else _r(min(ys), 2)

    # probability of profit at expiry (lognormal on the ATM IV)
    pop: float | None = None
    pop_basis = "NONE"
    if n_open and atm_iv and atm_iv > 0 and t_years > 0 and spot > 0:

        def cdf(x: float) -> float:
            return _lognormal_cdf(x, spot, atm_iv, t_years, risk_free_rate)

        p = 0.0
        for a, ya, b, yb in _segments(xs, ys):
            p += _pos_prob(cdf, a, b, ya, yb)
        xl, yl = xs[-1], ys[-1]
        if abs(right_slope) <= _EPS:
            p += (1.0 - cdf(xl)) if yl > 0 else 0.0
        elif right_slope > 0:
            root = xl if yl > 0 else xl - yl / right_slope
            p += 1.0 - cdf(root)
        elif yl > 0:
            p += cdf(xl - yl / right_slope) - cdf(xl)
        pop, pop_basis = _r(min(1.0, max(0.0, p)), 4), "LOGNORMAL_IV"

    ladder = _ladder(open_in, net_at, base_charges=charges_paid, spot=spot, config=config)
    ladder = _tag(ladder, strikes=strikes, bes=breakevens, charges_paid=charges_paid, spot=spot)

    caveats: list[str] = [
        f"Charges: flat {charge:g} per executed trade — {open_trades} opening + "
        f"{close_trades} closing = {charges_paid:g} paid so far; re-opening a strike "
        "you booked counts as a new opening trade.",
        "Open legs are assumed to be on the selected expiry and to settle at "
        "intrinsic value; exiting earlier adds a closing trade per leg.",
    ]
    if unbounded_loss:
        caveats.append("Loss is unbounded to the upside (net short calls beyond the longs).")
    if unbounded_profit:
        caveats.append("Profit is unbounded to the upside (net long calls).")
    if unreal_total is None and n_open:
        caveats.append("Current P&L unavailable: an open leg has no live LTP.")
    if n_open == 0:
        caveats.append("Every leg is booked — the position is flat; the P&L is fully realised.")

    return Payoff(
        lot_size=lot,
        charge_per_trade=charge,
        legs=tuple(results),
        open_legs=n_open,
        booked_legs=n_booked,
        open_trades=open_trades,
        close_trades=close_trades,
        charges_paid=_r(charges_paid, 2),
        realized_pnl=_r(realized, 2),
        unrealized_pnl=None if unreal_total is None else _r(unreal_total, 2),
        net_now=None if net_now is None else _r(net_now, 2),
        exit_charges_if_closed_now=_r(exit_charges, 2),
        net_if_closed_now=None if net_if_closed is None else _r(net_if_closed, 2),
        net_premium_open=_r(net_premium_open, 2),
        breakevens=breakevens,
        max_profit=max_profit,
        max_loss=max_loss,
        unbounded_profit=unbounded_profit,
        unbounded_loss=unbounded_loss,
        pop=pop,
        pop_basis=pop_basis,
        ladder=ladder,
        caveats=tuple(caveats),
    )


def _ladder(open_in, net_at, *, base_charges: float, spot: float, config: BuilderConfig):
    if not open_in:
        return ()
    step = config.ladder_step
    strikes = [lg.strike for lg in open_in]
    lo = min([*strikes, spot]) - config.pad_steps * step
    hi = max([*strikes, spot]) + config.pad_steps * step
    lo = max(0.0, math.floor(lo / step) * step)
    hi = math.ceil(hi / step) * step
    n = int(_r((hi - lo) / step)) + 1
    stride = max(1, math.ceil(n / config.max_ladder_rows))
    pts = {_r(lo + i * step * stride, 2) for i in range(math.ceil(n / stride) + 1)}
    pts = {p for p in pts if lo - _EPS <= p <= hi + _EPS}
    pts.update(_r(k, 2) for k in strikes)
    pts.add(_r(spot, 2))
    rows = []
    for s in sorted(pts):
        net = net_at(s)
        rows.append(
            LadderRow(
                spot=s,
                pnl=_r(net, 2),
                pnl_gross=_r(net + base_charges, 2),
                pct_from_spot=_r((s / spot - 1.0) * 100.0, 3) if spot > 0 else None,
                tags=(),
            )
        )
    return tuple(rows)


def _tag(
    ladder: tuple[LadderRow, ...],
    *,
    strikes: list[float],
    bes: tuple[float, ...],
    charges_paid: float,
    spot: float,
):
    if not ladder:
        return ladder
    spot_row = min(ladder, key=lambda r: abs(r.spot - spot))
    strike_set = {_r(k, 2) for k in strikes}
    be_set = set(bes)
    out = []
    for r in ladder:
        tags: list[str] = []
        if r is spot_row:
            tags.append("spot")
        if r.spot in strike_set:
            tags.append("strike")
        if r.spot in be_set:
            tags.append("breakeven")
        out.append(LadderRow(r.spot, r.pnl, r.pnl_gross, r.pct_from_spot, tuple(tags)))
    # breakevens are interpolated — give each its own row so it is visible
    have = {r.spot for r in out}
    lo, hi = out[0].spot, out[-1].spot
    for be in bes:
        if be not in have and lo <= be <= hi:
            pct = _r((be / spot - 1.0) * 100.0, 3) if spot > 0 else None
            out.append(LadderRow(be, 0.0, _r(charges_paid, 2), pct, ("breakeven",)))
    out.sort(key=lambda r: r.spot)
    return tuple(out)


def payoff_to_dict(p: Payoff) -> dict:
    return {
        "lot_size": p.lot_size,
        "charge_per_trade": p.charge_per_trade,
        "legs": [
            {
                "index": lg.index,
                "option_type": lg.option_type,
                "strike": lg.strike,
                "side": lg.side,
                "lots": lg.lots,
                "qty": lg.qty,
                "status": lg.status,
                "entry_price": lg.entry_price,
                "exit_price": lg.exit_price,
                "ltp_now": lg.ltp_now,
                "premium": lg.premium,
                "realized_pnl": lg.realized_pnl,
                "unrealized_pnl": lg.unrealized_pnl,
                "charges": lg.charges,
            }
            for lg in p.legs
        ],
        "open_legs": p.open_legs,
        "booked_legs": p.booked_legs,
        "open_trades": p.open_trades,
        "close_trades": p.close_trades,
        "charges_paid": p.charges_paid,
        "realized_pnl": p.realized_pnl,
        "unrealized_pnl": p.unrealized_pnl,
        "net_now": p.net_now,
        "exit_charges_if_closed_now": p.exit_charges_if_closed_now,
        "net_if_closed_now": p.net_if_closed_now,
        "net_premium_open": p.net_premium_open,
        "breakevens": list(p.breakevens),
        "max_profit": p.max_profit,
        "max_loss": p.max_loss,
        "unbounded_profit": p.unbounded_profit,
        "unbounded_loss": p.unbounded_loss,
        "pop": p.pop,
        "pop_basis": p.pop_basis,
        "ladder": [
            {
                "spot": r.spot,
                "pnl": r.pnl,
                "pnl_gross": r.pnl_gross,
                "pct_from_spot": r.pct_from_spot,
                "tags": list(r.tags),
            }
            for r in p.ladder
        ],
        "caveats": list(p.caveats),
        "disclaimer": p.disclaimer,
        "builder_version": p.builder_version,
        "algo_version": p.algo_version,
    }
