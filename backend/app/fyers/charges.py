"""Pure charges / MTF-interest analysis over Fyers report rows (docs/17).

No DB, no HTTP — takes already-fetched report rows (as returned by
``client.py``, or already-persisted rows read back from the DB) and parses
them into typed rows, then aggregates. Kept pure so it can be unit-tested
with synthetic rows shaped exactly like Fyers' documented (and, in places,
internally inconsistent) fields, without a live account.

Fyers' docs disagree with their own samples in two places this module has
to handle defensively:
  * dates sometimes come back as an epoch-millisecond int, sometimes as a
    formatted string ("13-Jun-2025 20:05:38" for Trade History);
  * ``transaction_type`` is documented as an int code (ledger) but the
    Ledger Report's own sample shows the string ``"Trading"``.

``is_mtf_*`` detection (``product_type == "MTF"`` on a trade,
``transaction_type`` code 5 / description text on a ledger entry) is the
best reading of the docs available **without** a live account and is
explicitly flagged for a real spot-check once credentials exist (see the
module's own plan doc, docs/17 §verification).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

_MTF_TRANSACTION_TYPE_CODE = 5  # Fyers docs: "MTF (Margin Trading Facility)"

# Owner 2026-10-27, after Fyers' own published MTF-interest rule was pasted
# ("Interest is calculated strictly on the amount borrowed from FYERS, not
# the total trade value"): confirmed live that the Positions API exposes no
# separate borrowed/funded-amount field at all (only buyVal = qty × avg
# price, the full trade value) — so every interest estimate in this module
# had been using the *full* trade value as its basis, not the actual
# borrowed portion. First estimate was the owner's own verbal "70% funded,
# 30% my own amount" — refined the same day against two independent real
# data points: (1) the owner's own real margin breakup for a synced order
# (₹1,72,510 trade value, ₹48,268.30 owner's own margin, ₹1,24,241.70
# borrowed → 72.02%), and (2) Fyers' own MTF calculator worked example
# ("You Pay ₹10,000" / "FYERS Funding ₹27,000" on a ₹37,000 trade →
# 72.97%) — both notably above 70%, both close to each other. Averaged to
# 72.5. Still an estimate — real margin % varies by stock/risk category and
# Fyers exposes no per-position field for it — but materially better
# grounded than either the original 70% guess or the full trade value.
# Percentage-scaled (72.5, not 0.725) — same convention as
# interest_rate_pct, divided by 100 at each point of use, so the two
# user-facing inputs (MTF rate, MTF funded %) stay on one consistent
# display scale throughout.
DEFAULT_MTF_FUNDED_PCT = Decimal("72.5")

# Owner 2026-10-27, pasting Fyers' own support article (the real MTF
# interest-rate slab table: support.fyers.in "what-are-the-interest-
# rates-charges..."): interest is NOT one flat rate — it's a single rate
# for the *whole day*, determined by which slab the account's total
# borrowed amount that day falls into (crossing into a higher slab applies
# that slab's rate to the entire balance, not just the excess). Verbatim
# from the article:
#   up to ₹1,000            -> 0% p.a.
#   ₹1,000.01 - ₹1,00,000   -> 16.49% p.a.
#   ₹1,00,000.01 - ₹10,00,000 -> 15.49% p.a.
#   ₹10,00,000.01 - ₹25,00,000 -> 14.49% p.a.
#   ₹25,00,000.01 and above -> 12.49% p.a.
# Each tuple is (upper threshold inclusive, rate); None = no upper bound.
MTF_INTEREST_SLABS: tuple[tuple[Decimal | None, Decimal], ...] = (
    (Decimal("1000"), Decimal("0")),
    (Decimal("100000"), Decimal("16.49")),
    (Decimal("1000000"), Decimal("15.49")),
    (Decimal("2500000"), Decimal("14.49")),
    (None, Decimal("12.49")),
)


def mtf_slab_rate(borrowed_amount: Decimal) -> Decimal:
    """Fyers' own published MTF interest slab table (see
    ``MTF_INTEREST_SLABS``) — the one annual rate that applies to the
    *whole* ``borrowed_amount`` for that day, not a blended/marginal
    rate. Replaces a flat user-entered rate wherever the real, account-
    wide borrowed balance for a day is actually known (currently only
    ``build_mtf_funding_ledger``, since that's the one model grounded in
    real ledger funding amounts rather than a per-position estimate).

    **Checked against real data and still doesn't fully reconcile**:
    applying this slab table (even combined with the ``funded_pct``
    discount above) to the real funding ledger's own day-by-day balance
    comes within the right order of magnitude of Fyers' own two real
    posted weekly interest figures (₹245.02 for 07-13 Oct, ₹242.23 for
    14-20 Oct) but not an exact match, and the gap doesn't even have a
    consistent sign between the two weeks — most likely a settlement-
    timing effect (interest probably doesn't start accruing the instant
    a trade posts to this ledger) that can't be pinned down from only
    two real weekly data points. Disclosed as a known residual, not
    silently presented as exact."""
    for threshold, rate in MTF_INTEREST_SLABS:
        if threshold is None or borrowed_amount <= threshold:
            return rate
    return MTF_INTEREST_SLABS[-1][1]


class FyersDataError(ValueError):
    """A raw report row could not be parsed — surfaced with the offending row."""


def _dec(v) -> Decimal:
    if v is None or v == "":
        return Decimal("0")
    return Decimal(str(v))


def parse_fyers_date(value) -> date:
    """Accepts an epoch-millisecond int/float, an epoch-second int, or a
    handful of string formats Fyers' own samples use. Raises
    ``FyersDataError`` rather than silently returning a wrong date."""
    if isinstance(value, bool):  # guard: bool is an int subclass
        raise FyersDataError(f"unparseable date: {value!r}")
    if isinstance(value, int | float):
        v = float(value)
        # millisecond epoch values are ~13 digits for dates in this era;
        # second epoch values are ~10 — pick by magnitude rather than assume.
        seconds = v / 1000 if v > 10_000_000_000 else v
        return datetime.fromtimestamp(seconds, tz=UTC).date()
    if isinstance(value, str):
        s = value.strip()
        for fmt in ("%Y-%m-%d", "%d-%b-%Y %H:%M:%S", "%d-%b-%Y"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                continue
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            pass
    raise FyersDataError(f"unparseable date: {value!r}")


def parse_fyers_datetime(value) -> datetime:
    """Same accepted formats as ``parse_fyers_date``, but keeps the
    time-of-day instead of truncating to a bare date — needed wherever
    two of a symbol's own orders can land on the identical calendar date
    (confirmed live: two real NHPC sells both on 2026-10-21, 09:22 and
    09:28) and FIFO/``held_since`` sequencing depends on which one
    actually came first. Falls back to midnight when the source only
    ever carries a date (e.g. the Charges Report's ``trade_date``, which
    never participates in this ordering anyway)."""
    if isinstance(value, bool):
        raise FyersDataError(f"unparseable datetime: {value!r}")
    if isinstance(value, int | float):
        v = float(value)
        seconds = v / 1000 if v > 10_000_000_000 else v
        return datetime.fromtimestamp(seconds, tz=UTC)
    if isinstance(value, str):
        s = value.strip()
        for fmt in ("%d-%b-%Y %H:%M:%S", "%Y-%m-%d", "%d-%b-%Y"):
            try:
                return datetime.strptime(s, fmt)
            except ValueError:
                continue
        try:
            return datetime.combine(date.fromisoformat(s[:10]), datetime.min.time())
        except ValueError:
            pass
    raise FyersDataError(f"unparseable datetime: {value!r}")


@dataclass(frozen=True, slots=True)
class DailyCharge:
    trade_date: date
    segment_type: int
    brokerage: Decimal
    transaction_charges: Decimal
    gst: Decimal
    ipft: Decimal
    sebi_toc: Decimal
    stamp_duty: Decimal
    stt: Decimal
    total: Decimal
    turnover: Decimal


def parse_daily_charge(row: dict, *, segment_type: int = 0) -> DailyCharge:
    return DailyCharge(
        trade_date=parse_fyers_date(row["trade_date"]),
        segment_type=segment_type,
        brokerage=_dec(row.get("brokerage")),
        transaction_charges=_dec(row.get("transaction_charges")),
        gst=_dec(row.get("gst")),
        ipft=_dec(row.get("ipft")),
        sebi_toc=_dec(row.get("sebi_toc")),
        stamp_duty=_dec(row.get("stamp_duty")),
        stt=_dec(row.get("stt")),
        total=_dec(row.get("total")),
        turnover=_dec(row.get("turnover")),
    )


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    entry_date: date
    transaction_type: str  # kept as the raw value, stringified — see module docstring
    description: str
    credit_amount: Decimal
    debit_amount: Decimal
    running_balance: Decimal
    is_mtf: bool
    is_mtf_interest: bool


def is_mtf_ledger_row(transaction_type: object, description: str) -> bool:
    """True if this ledger row looks MTF-related — by the documented numeric
    code (``5``) or, since the docs' own sample returns a free-text category
    like ``"Trading"`` instead of that code, by the ``description`` text.
    Needs a real spot-check against live data (see module docstring)."""
    is_mtf_code = (
        isinstance(transaction_type, int | float)
        and int(transaction_type) == _MTF_TRANSACTION_TYPE_CODE
    )
    if is_mtf_code:
        return True
    text = str(transaction_type).strip().lower()
    if "mtf" in text or "margin" in text:
        return True
    return "mtf" in (description or "").lower()


def is_mtf_interest_row(description: str) -> bool:
    """Stricter than ``is_mtf_ledger_row``: only the interest-charge rows,
    not every MTF-related money movement (e.g. margin extended/repaid)."""
    d = (description or "").lower()
    return "mtf" in d and "interest" in d


def is_mtf_funding_row(description: str) -> bool:
    """Owner, pasting a real day-by-day "Funding added / (reversed)"
    table: only the rows that actually change the account's own
    MTF-funded balance — "MTF funding amount for ..." (credit, new
    margin extended) / "MTF funding amount reversed" (debit, margin
    released back) — confirmed by matching every value in the owner's
    pasted table against these specific real ledger rows. Deliberately
    **excludes** the broader ``is_mtf_ledger_row`` match's "Margin
    Transfer Dr/Cr ... Mrg And M2m" / "... Excess Mrg Released" rows,
    which are internal bookkeeping transfers between the cash and MTF
    segments, not changes to how much is actually funded."""
    return "mtf funding amount" in (description or "").lower()


def is_dp_charge_row(description: str) -> bool:
    """Owner — "Dp charges 14": DP (Depository Participant) charges are a
    real cost on this account — confirmed live in the Ledger Report, not
    the Charges Report at all (``fyers_charges`` has no field for it),
    posted as its own ``"DP transaction charges"`` row on a settlement lag
    (often T+1/T+2 after the actual sell, confirmed by date-correlating
    real rows). Sell-side only by rule (the depository debits shares out
    of the demat only on delivery of a sale, never on a buy)."""
    return "dp transaction charges" in (description or "").lower()


def parse_ledger_entry(row: dict) -> LedgerEntry:
    description = str(row.get("description") or "")
    txn_type = row.get("transaction_type")
    return LedgerEntry(
        entry_date=parse_fyers_date(row["date"]),
        transaction_type=str(txn_type),
        description=description,
        credit_amount=_dec(row.get("credit_amount")),
        debit_amount=_dec(row.get("debit_amount")),
        running_balance=_dec(row.get("running_balance")),
        is_mtf=is_mtf_ledger_row(txn_type, description),
        is_mtf_interest=is_mtf_interest_row(description),
    )


@dataclass(frozen=True, slots=True)
class Trade:
    trade_number: str
    order_number: str
    symbol: str
    side: int
    product_type: str
    traded_qty: int
    trade_price: Decimal
    trade_value: Decimal
    traded_at: date
    segment_type: int  # 1 equity | 2 FNO — from which request fetched it, not decoded
    is_manual: bool = False  # owner-entered, not yet posted by Fyers — see parse_manual_trade_leg


def is_mtf_trade(product_type: str) -> bool:
    return (product_type or "").strip().upper() == "MTF"


def parse_manual_trade_leg(leg: dict, *, symbol: str, segment_type: int, index: int) -> Trade:
    """Owner — "Today sold tata stell not reflecting" / "yes then only
    average will work out": Fyers' own Trade History report lags real
    fills by up to a day (confirmed live — zero rows for a trade that had
    already moved the live Positions qty). Lets the owner enter a trade
    Fyers hasn't posted yet so it still participates in FIFO matching
    (and therefore the open qty / average / unrealised figures) until the
    real sync catches up. ``index`` keeps each manual leg's synthetic
    identity unique within one request."""
    side = 1 if str(leg["side"]).strip().upper() == "BUY" else -1
    qty = int(leg["qty"])
    price = Decimal(str(leg["price"]))
    traded_at = date.fromisoformat(str(leg["traded_at"]))
    synthetic_id = f"MANUAL-{symbol}-{traded_at.isoformat()}-{side}-{qty}-{price}-{index}"
    return Trade(
        trade_number=synthetic_id,
        order_number=synthetic_id,
        symbol=symbol,
        side=side,
        product_type="MTF",
        traded_qty=qty,
        trade_price=price,
        trade_value=price * qty,
        traded_at=traded_at,
        segment_type=segment_type,
        is_manual=True,
    )


def parse_trade(row: dict, *, segment_type: int) -> Trade:
    return Trade(
        trade_number=str(row["tradeNumber"]),
        order_number=str(row.get("orderNumber", "")),
        symbol=str(row["symbol"]),
        side=int(row.get("side", 0)),
        product_type=str(row.get("product_type", "")),
        traded_qty=int(row.get("traded_qty", 0)),
        trade_price=_dec(row.get("trade_price")),
        trade_value=_dec(row.get("trade_value")),
        traded_at=parse_fyers_date(row["orderDateTime"]),
        segment_type=segment_type,
    )


@dataclass(frozen=True, slots=True)
class MonthlyCharge:
    month: str  # YYYY-MM
    days: int
    brokerage: Decimal
    transaction_charges: Decimal
    gst: Decimal
    ipft: Decimal
    sebi_toc: Decimal
    stamp_duty: Decimal
    stt: Decimal
    total: Decimal
    turnover: Decimal


_CHARGE_FIELDS = (
    "brokerage",
    "transaction_charges",
    "gst",
    "ipft",
    "sebi_toc",
    "stamp_duty",
    "stt",
    "total",
    "turnover",
)


def merge_same_date(charges: list[DailyCharge]) -> list[DailyCharge]:
    """Collapse same-``trade_date`` rows into one, summing every charge
    field — needed because ``sync.py`` now stores a separate row per
    ``(trade_date, segment_type)`` (owner — "need a filter equity and
    FNO"), so an unfiltered ("all") read can see two rows for one date
    (one per segment). Without this, a day-grouped response would show
    two rows sharing the identical ``key``, breaking any consumer that
    keys off the date (e.g. the frontend table's React row key). A no-op
    when every row already has a distinct date (any single-segment
    filter, or a date with activity in only one segment)."""
    buckets: dict[date, list[DailyCharge]] = defaultdict(list)
    for c in charges:
        buckets[c.trade_date].append(c)
    out = []
    for trade_date, rows in sorted(buckets.items()):
        if len(rows) == 1:
            out.append(rows[0])
            continue
        sums = {f: sum((getattr(r, f) for r in rows), Decimal("0")) for f in _CHARGE_FIELDS}
        out.append(DailyCharge(trade_date=trade_date, segment_type=0, **sums))
    return out


def aggregate_by_month(charges: list[DailyCharge]) -> list[MonthlyCharge]:
    buckets: dict[str, list[DailyCharge]] = defaultdict(list)
    for c in charges:
        buckets[f"{c.trade_date.year:04d}-{c.trade_date.month:02d}"].append(c)
    out = []
    for month, rows in sorted(buckets.items()):
        sums = {f: sum((getattr(r, f) for r in rows), Decimal("0")) for f in _CHARGE_FIELDS}
        out.append(MonthlyCharge(month=month, days=len(rows), **sums))
    return out


@dataclass(frozen=True, slots=True)
class SymbolCharge:
    symbol: str
    trade_count: int
    turnover: Decimal
    total_charges: Decimal
    estimated: bool = True  # see module docstring / docs/17 — no symbol field on Charges Report


def aggregate_by_symbol(charges: list[DailyCharge], trades: list[Trade]) -> list[SymbolCharge]:
    """**Estimated**, not Fyers' own exact per-symbol figure: the Charges
    Report has no ``symbol`` field (it's day-level only), so each day's
    ``total`` is allocated across that day's trades in proportion to each
    symbol's share of that day's total ``trade_value``. A day with charges
    but no matching trades (or vice versa) contributes nothing to this
    breakdown — it only reallocates charges that can be tied to a trade.
    ``merge_same_date`` first, since an unfiltered ("all") read can carry
    two rows per date (one per segment) — without merging, a plain dict
    comprehension would silently keep only the last one seen, dropping
    the other segment's charges for that date entirely."""
    charge_by_date: dict[date, Decimal] = {c.trade_date: c.total for c in merge_same_date(charges)}
    trades_by_date: dict[date, list[Trade]] = defaultdict(list)
    for t in trades:
        trades_by_date[t.traded_at].append(t)

    symbol_totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    symbol_turnover: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    symbol_counts: dict[str, int] = defaultdict(int)

    for d, day_trades in trades_by_date.items():
        day_charge_total = charge_by_date.get(d)
        day_turnover = sum((t.trade_value for t in day_trades), Decimal("0"))
        for t in day_trades:
            symbol_turnover[t.symbol] += t.trade_value
            symbol_counts[t.symbol] += 1
            if day_charge_total is not None and day_turnover > 0:
                share = t.trade_value / day_turnover
                symbol_totals[t.symbol] += day_charge_total * share

    return sorted(
        (
            SymbolCharge(
                symbol=sym,
                trade_count=symbol_counts[sym],
                turnover=symbol_turnover[sym],
                total_charges=symbol_totals[sym],
            )
            for sym in symbol_turnover
        ),
        key=lambda s: s.total_charges,
        reverse=True,
    )


def mtf_interest_total(entries: list[LedgerEntry]) -> Decimal:
    net = (e.debit_amount - e.credit_amount for e in entries if e.is_mtf_interest)
    return sum(net, Decimal("0"))


# ---------------------------------------------------------------------------
# Owner 2026-10-26, pasting a real day-by-day "Funding added / (reversed) /
# Estimated cumulative funding / Daily interest / Cumulative interest"
# table: a genuinely different, more real-ledger-grounded interest model
# than the per-order FIFO reconstruction above — built entirely from
# Fyers' own already-posted MTF funding/reversal ledger rows (account-
# wide; the ledger carries no per-symbol field at all), not from a
# buy-price-based FIFO estimate. **Updated 2026-10-27** once the owner
# pasted Fyers' own real slab-rate article: now uses ``mtf_slab_rate``
# (the real published table) instead of a flat user-entered rate, and
# ``funded_pct`` (see ``DEFAULT_MTF_FUNDED_PCT``) to scale the raw ledger
# balance down to the actual interest-bearing borrowed amount — both
# real inputs now, not guesses, though the combination still doesn't
# exactly reconcile with Fyers' own real posted interest (see
# ``mtf_slab_rate``'s own docstring for the disclosed residual gap).
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MtfFundingDayRow:
    entry_date: date
    funding_delta: Decimal  # positive = funding added that day, negative = reversed
    cumulative_funding: Decimal  # the real running funded balance (full ledger amount)
    borrowed_amount: Decimal  # cumulative_funding scaled by funded_pct — the interest basis
    slab_rate_pct: Decimal  # the Fyers slab rate that applied to borrowed_amount that day
    daily_interest: Decimal  # that day's own interest, on borrowed_amount at slab_rate_pct
    cumulative_interest: Decimal  # running sum of daily_interest since start


def build_mtf_funding_ledger(
    entries: list[LedgerEntry],
    *,
    start: date,
    end: date,
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> list[MtfFundingDayRow]:
    """One row per **calendar day** in ``[start, end]`` (every day, not
    just days with a funding event), each with: that day's real funding
    delta (``is_mtf_funding_row`` rows only — see that function's own
    docstring on why the broader MTF-ledger match is deliberately not
    used here), the running real cumulative funded balance, the
    *borrowed amount* that balance implies (``funded_pct`` applied —
    see ``DEFAULT_MTF_FUNDED_PCT``'s own docstring for why the raw
    ledger balance isn't the whole interest-bearing amount), the real
    Fyers slab rate that borrowed amount falls into that day (see
    ``mtf_slab_rate``/``MTF_INTEREST_SLABS`` — **not** a flat
    user-entered rate any more), and simple (not compounding) daily
    interest on that basis, accumulated into a running cumulative
    total. Both the basis and the rate genuinely change day to day as
    the real balance changes, so ``cumulative_interest`` has to be an
    actual running sum here — unlike ``interest_accrual_ladder``'s own
    constant-basis/constant-rate case, there is no shortcut closed-form
    for a varying balance and a varying slab.

    Still an estimate overall, even with both real inputs applied — see
    ``mtf_slab_rate``'s own docstring for the residual gap this doesn't
    close (checked against the two real posted weekly interest figures
    available; neither matches exactly, and the gap isn't even a
    consistent over/under across the two weeks)."""
    funding_by_date: dict[date, Decimal] = defaultdict(lambda: Decimal("0"))
    for e in entries:
        if is_mtf_funding_row(e.description):
            funding_by_date[e.entry_date] += e.credit_amount - e.debit_amount

    rows: list[MtfFundingDayRow] = []
    cumulative_funding = Decimal("0")
    cumulative_interest = Decimal("0")
    d = start
    while d <= end:
        delta = funding_by_date.get(d, Decimal("0"))
        cumulative_funding += delta
        borrowed = cumulative_funding * (funded_pct / Decimal("100"))
        rate = mtf_slab_rate(borrowed)
        daily_interest = borrowed * (rate / Decimal("100")) / Decimal("365")
        cumulative_interest += daily_interest
        rows.append(
            MtfFundingDayRow(
                entry_date=d,
                funding_delta=delta,
                cumulative_funding=cumulative_funding,
                borrowed_amount=borrowed,
                slab_rate_pct=rate,
                daily_interest=daily_interest,
                cumulative_interest=cumulative_interest,
            )
        )
        d += timedelta(days=1)
    return rows


# ---------------------------------------------------------------------------
# Realised P&L (owner 2026-10-24 — "add P/L and daya wise and stock wise") —
# a deliberate reversal of this module's original "Charges and MTF charges
# only" scope, recorded as such rather than silently expanded. Fyers' own
# Realised P&L Report does the buy/sell cost-matching (FIFO or otherwise) —
# reimplementing that ourselves would risk getting real money figures wrong,
# so this reads Fyers' own computed number rather than re-deriving it from
# raw trades.
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RealizedPnl:
    close_date: date  # which day was queried — the response has no date field
    symbol: str
    segment_type: int
    segment_name: str | None
    exchange_name: str | None
    buy_qty: int
    buy_rate: Decimal
    sell_qty: int
    sell_rate: Decimal
    realized_pnl: Decimal


def parse_realized_pnl(row: dict, *, close_date: date, segment_type: int) -> RealizedPnl:
    return RealizedPnl(
        close_date=close_date,
        symbol=str(row["symbol_name"]),
        segment_type=segment_type,
        segment_name=row.get("segment_name"),
        exchange_name=row.get("exchange_name"),
        buy_qty=int(row.get("buy_qty", 0)),
        buy_rate=_dec(row.get("buy_rate")),
        sell_qty=int(row.get("sell_qty", 0)),
        sell_rate=_dec(row.get("sell_rate")),
        realized_pnl=_dec(row.get("realized_pnl")),
    )


@dataclass(frozen=True, slots=True)
class DayPnl:
    close_date: date
    realized_pnl: Decimal
    n_closures: int  # positions closed that day, across symbols


@dataclass(frozen=True, slots=True)
class SymbolPnl:
    symbol: str
    realized_pnl: Decimal
    n_closures: int  # across the whole queried range, not just one day


def aggregate_pnl_by_day(rows: list[RealizedPnl]) -> list[DayPnl]:
    buckets: dict[date, list[RealizedPnl]] = defaultdict(list)
    for r in rows:
        buckets[r.close_date].append(r)
    return [
        DayPnl(
            close_date=d,
            realized_pnl=sum((r.realized_pnl for r in rs), Decimal("0")),
            n_closures=len(rs),
        )
        for d, rs in sorted(buckets.items())
    ]


def aggregate_pnl_by_symbol(rows: list[RealizedPnl]) -> list[SymbolPnl]:
    buckets: dict[str, list[RealizedPnl]] = defaultdict(list)
    for r in rows:
        buckets[r.symbol].append(r)
    out = [
        SymbolPnl(
            symbol=sym,
            realized_pnl=sum((r.realized_pnl for r in rs), Decimal("0")),
            n_closures=len(rs),
        )
        for sym, rs in buckets.items()
    ]
    return sorted(out, key=lambda s: s.realized_pnl, reverse=True)


# ---------------------------------------------------------------------------
# Open positions + breakeven estimate (owner 2026-10-24 — "P&L need equity
# wise ... need to show exact break even to get profit after mtf and
# charges because i m using mtf so every day count changes p/l and broker
# fee"). Checked live before building: Fyers' API exposes neither the
# exact amount borrowed per MTF position nor real-time unposted interest
# (interest accrues daily but posts to the ledger weekly) — so a fully
# "exact" breakeven isn't obtainable from the API. What *is* exact (read
# straight from the live Positions call): qty, buyAvg, buyVal, ltp,
# unrealized_profit. The interest/charges additions below are therefore
# clearly-labelled estimates, not Fyers-confirmed figures — owner picked
# a user-editable interest rate (default 16.49% p.a., Fyers' standard
# published non-Prime rate) over a silently-hardcoded one.
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OpenPosition:
    symbol: str
    product_type: str  # "MTF" or otherwise
    qty: int
    buy_avg: Decimal
    buy_val: Decimal
    ltp: Decimal
    unrealized_pnl: Decimal  # exact, from Fyers


def parse_open_position(row: dict) -> OpenPosition:
    return OpenPosition(
        symbol=str(row["symbol"]),
        product_type=str(row.get("productType", "")),
        qty=int(row.get("qty", 0)),
        buy_avg=_dec(row.get("buyAvg")),
        buy_val=_dec(row.get("buyVal")),
        ltp=_dec(row.get("ltp")),
        unrealized_pnl=_dec(row.get("unrealized_profit")),
    )


@dataclass(frozen=True, slots=True)
class PositionBreakeven:
    symbol: str
    qty: int
    buy_avg: Decimal
    ltp: Decimal
    unrealized_pnl: Decimal  # exact
    days_held: int | None  # None if no matching trade found to date it from
    interest_rate_pct: Decimal  # the rate used, echoed back
    funded_pct: Decimal  # the Fyers-funded % of trade value used as the interest basis (70=70%)
    estimated_interest: Decimal  # 0 for a non-MTF position
    estimated_entry_charges: Decimal
    estimated_exit_charges: Decimal
    breakeven_price: Decimal
    pct_move_to_breakeven: Decimal  # (breakeven - ltp) / ltp * 100; negative = already past it


def estimate_position_breakeven(
    position: OpenPosition,
    *,
    days_held: int | None,
    interest_rate_pct: Decimal,
    charge_rate: Decimal,  # this account's own observed total_charges / total_turnover
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> PositionBreakeven:
    """``charge_rate`` is applied to both the entry value (already paid,
    historically) and a hypothetical exit at the current ``ltp`` — the
    account's own observed overall rate, not a guessed constant, but
    still an estimate: Fyers' Charges Report has no per-trade figure to
    read exactly (same limitation ``aggregate_by_symbol`` already works
    around for the Charges-by-symbol screen). Simple (not compounding)
    daily interest, matching Fyers' own documented accrual convention.
    ``funded_pct`` (default 70, i.e. 70% — see ``DEFAULT_MTF_FUNDED_PCT``,
    same percentage scale as ``interest_rate_pct``) scales the trade
    value down to the actual borrowed amount interest is really charged
    on, not the full trade value."""
    entry_charges = position.buy_val * charge_rate
    exit_value = position.qty * position.ltp
    exit_charges = exit_value * charge_rate
    is_mtf = position.product_type.strip().upper() == "MTF"
    if is_mtf and days_held is not None and days_held > 0:
        interest = (
            position.buy_val
            * (funded_pct / Decimal("100"))
            * (interest_rate_pct / Decimal("100"))
            * days_held
            / Decimal("365")
        )
    else:
        interest = Decimal("0")
    total_cost = position.buy_val + entry_charges + interest + exit_charges
    breakeven_price = (total_cost / position.qty) if position.qty else Decimal("0")
    pct_move = (
        ((breakeven_price - position.ltp) / position.ltp * Decimal("100"))
        if position.ltp
        else Decimal("0")
    )
    return PositionBreakeven(
        symbol=position.symbol,
        qty=position.qty,
        buy_avg=position.buy_avg,
        ltp=position.ltp,
        unrealized_pnl=position.unrealized_pnl,
        days_held=days_held,
        interest_rate_pct=interest_rate_pct,
        funded_pct=funded_pct,
        estimated_interest=interest,
        estimated_entry_charges=entry_charges,
        estimated_exit_charges=exit_charges,
        breakeven_price=breakeven_price,
        pct_move_to_breakeven=pct_move,
    )


# ---------------------------------------------------------------------------
# Owner 2026-10-24 — "pAY OFF GRAph AND EXECUTION CHARGES AND INTEREST
# BREAKUP NEEDED", a follow-on to the open-position breakeven work above.
# Disambiguated via AskUserQuestion: the payoff "graph" is a table ladder
# (decision 11 bars charts everywhere outside one narrow astro exception),
# mirroring the option Strategy Builder's own payoff-ladder shape; charges
# break into their real components (not just one lump sum); interest
# breaks into a day-by-day accrual ladder (not just one lump sum).
# ---------------------------------------------------------------------------

_CHARGE_COMPONENT_FIELDS = (
    "brokerage",
    "transaction_charges",
    "gst",
    "ipft",
    "sebi_toc",
    "stamp_duty",
    "stt",
)


@dataclass(frozen=True, slots=True)
class ChargeComponents:
    """A charges breakdown into its real line items — either reallocated
    to one symbol's own (already-posted) entry trades, or the account's
    overall component mix used to approximate a *hypothetical* future
    exit's split (no real Charges Report row can exist yet for a trade
    that hasn't happened)."""

    brokerage: Decimal
    transaction_charges: Decimal
    gst: Decimal
    ipft: Decimal
    sebi_toc: Decimal
    stamp_duty: Decimal
    stt: Decimal
    total: Decimal


def symbol_charge_components(
    charges: list[DailyCharge], trades: list[Trade], symbol: str
) -> ChargeComponents:
    """ "Execution charges breakup" (docs/17): the same day-level
    proportional allocation ``aggregate_by_symbol`` already uses for one
    ``total`` figure, generalised to every real component, for one
    symbol's own trades only. Still an **estimate** — Fyers' Charges
    Report has no symbol field — but every component here is a real,
    already-synced number, just reallocated by that day's trade-value
    share, not guessed."""
    charge_by_date: dict[date, DailyCharge] = {c.trade_date: c for c in merge_same_date(charges)}
    symbol_trades_by_date: dict[date, list[Trade]] = defaultdict(list)
    all_trades_by_date: dict[date, list[Trade]] = defaultdict(list)
    for t in trades:
        all_trades_by_date[t.traded_at].append(t)
        if t.symbol == symbol:
            symbol_trades_by_date[t.traded_at].append(t)

    totals = {f: Decimal("0") for f in _CHARGE_COMPONENT_FIELDS}
    for d, day_trades in symbol_trades_by_date.items():
        day_charge = charge_by_date.get(d)
        if day_charge is None:
            continue
        day_turnover = sum((t.trade_value for t in all_trades_by_date[d]), Decimal("0"))
        if day_turnover <= 0:
            continue
        share = sum((t.trade_value for t in day_trades), Decimal("0")) / day_turnover
        for f in _CHARGE_COMPONENT_FIELDS:
            totals[f] += getattr(day_charge, f) * share

    total = sum(totals.values(), Decimal("0"))
    return ChargeComponents(**totals, total=total)


def component_mix(charges: list[DailyCharge]) -> ChargeComponents:
    """The account's own overall proportion of each charge component
    across every synced charge row — used only to approximate a
    *hypothetical* exit's component split (see ``split_lump_charge``),
    since there is no real Charges Report row for a trade that hasn't
    happened yet."""
    totals = {f: Decimal("0") for f in _CHARGE_COMPONENT_FIELDS}
    for c in merge_same_date(charges):
        for f in _CHARGE_COMPONENT_FIELDS:
            totals[f] += getattr(c, f)
    total = sum(totals.values(), Decimal("0"))
    return ChargeComponents(**totals, total=total)


def split_lump_charge(mix: ChargeComponents, lump: Decimal) -> ChargeComponents:
    """Scales ``component_mix``'s proportions onto a single lump charge
    figure (e.g. a hypothetical exit's estimated total charge) to
    approximate its own component split. Falls back to all-zero if the
    account has no synced charges at all to derive a mix from."""
    if mix.total <= 0:
        zero = {f: Decimal("0") for f in _CHARGE_COMPONENT_FIELDS}
        return ChargeComponents(**zero, total=Decimal("0"))
    scale = lump / mix.total
    scaled = {f: getattr(mix, f) * scale for f in _CHARGE_COMPONENT_FIELDS}
    return ChargeComponents(**scaled, total=lump)


@dataclass(frozen=True, slots=True)
class InterestAccrualRow:
    day: int  # 1-based day count since the earliest matching buy trade
    interest_for_day: Decimal
    cumulative_interest: Decimal
    breakeven_price: Decimal  # what exit price would break even if held exactly this long


def interest_accrual_ladder(
    buy_val: Decimal,
    *,
    days_held: int,
    interest_rate_pct: Decimal,
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
    qty: int = 0,
    entry_charges: Decimal = Decimal("0"),
    exit_charges: Decimal = Decimal("0"),
) -> list[InterestAccrualRow]:
    """ "Interest breakup needed" (docs/17): day-by-day simple MTF
    interest accrual since entry — the exact same per-day rate
    ``estimate_position_breakeven`` already multiplies out to one lump
    sum, shown one row per day with a running total instead, so the
    lump figure's build-up is visible rather than just its final value.
    ``funded_pct`` scales ``buy_val`` down to the actual borrowed amount
    (see ``DEFAULT_MTF_FUNDED_PCT``) — same basis as the lump formula.

    Owner — "horizant day breakeven point day wise [line chart]": the
    breakeven price itself drifts upward day over day purely because more
    interest has accrued — this is that drift, one row per day, same
    table-ladder treatment as the Payoff Ladder (decision 11 bars charts
    outside one narrow astro exception). ``breakeven_price`` for a given
    day = what exit price would exactly cover entry value + entry charges
    + that day's own cumulative interest + exit charges, if ``qty``/
    ``entry_charges``/``exit_charges`` are given (0 qty means the caller
    didn't pass them — rows then carry a breakeven of 0, same as the
    pre-existing callers that only wanted the interest figures)."""
    if days_held <= 0:
        return []
    daily = (
        buy_val
        * (funded_pct / Decimal("100"))
        * (interest_rate_pct / Decimal("100"))
        / Decimal("365")
    )
    # cumulative = daily * day, computed directly rather than accumulated via
    # repeated += — Decimal addition re-rounds at each step, so an
    # accumulated running total can drift from the single-shot lump formula
    # by a (financially meaningless, but needlessly inexact) amount at the
    # 28th significant digit; computing it directly is both simpler and
    # exact.
    rows = []
    for day in range(1, days_held + 1):
        cumulative = daily * day
        breakeven = (
            (buy_val + entry_charges + cumulative + exit_charges) / qty if qty else Decimal("0")
        )
        rows.append(
            InterestAccrualRow(
                day=day,
                interest_for_day=daily,
                cumulative_interest=cumulative,
                breakeven_price=breakeven,
            )
        )
    return rows


@dataclass(frozen=True, slots=True)
class PayoffLadderRow:
    price: Decimal
    exit_value: Decimal
    exit_charges: Decimal
    gross_pnl: Decimal
    net_payoff: Decimal
    is_current: bool
    is_breakeven: bool


def build_payoff_ladder(
    position: OpenPosition,
    *,
    days_held: int | None,
    interest_rate_pct: Decimal,
    charge_rate: Decimal,
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
    steps: int = 11,
    price_range_pct: Decimal = Decimal("0.05"),
) -> list[PayoffLadderRow]:
    """ "Pay off graph ... needed" (docs/17), disambiguated via
    `AskUserQuestion` to a **table ladder** — decision 11 bars charts
    everywhere outside one narrow astro-screen exception — mirroring the
    option Strategy Builder's own payoff-ladder shape: net payoff (gross
    P&L minus entry charges, MTF interest accrued so far, and a
    hypothetical exit's own charges at that price) across a price range
    centred on the current LTP. ``is_breakeven`` flags the row at the
    exact breakeven price (computed identically to
    ``estimate_position_breakeven``); ``is_current`` flags the row at the
    current LTP — both are inserted as their own exact rows, not merely
    approximated by the nearest evenly-spaced one. ``funded_pct`` scales
    the interest basis down to the actual borrowed amount, same as
    ``estimate_position_breakeven``."""
    if position.qty <= 0 or position.ltp <= 0:
        return []
    be = estimate_position_breakeven(
        position,
        days_held=days_held,
        interest_rate_pct=interest_rate_pct,
        charge_rate=charge_rate,
        funded_pct=funded_pct,
    )
    is_mtf = position.product_type.strip().upper() == "MTF"
    interest = (
        position.buy_val
        * (funded_pct / Decimal("100"))
        * (interest_rate_pct / Decimal("100"))
        * days_held
        / Decimal("365")
        if is_mtf and days_held is not None and days_held > 0
        else Decimal("0")
    )
    entry_charges = position.buy_val * charge_rate

    lo = position.ltp * (Decimal("1") - price_range_pct)
    hi = position.ltp * (Decimal("1") + price_range_pct)
    n = max(steps, 2)
    step_size = (hi - lo) / Decimal(n - 1)

    prices = sorted({lo + step_size * i for i in range(n)} | {position.ltp, be.breakeven_price})

    rows = []
    for price in prices:
        exit_value = position.qty * price
        exit_charges = exit_value * charge_rate
        gross_pnl = exit_value - position.buy_val
        net_payoff = gross_pnl - entry_charges - interest - exit_charges
        rows.append(
            PayoffLadderRow(
                price=price,
                exit_value=exit_value,
                exit_charges=exit_charges,
                gross_pnl=gross_pnl,
                net_payoff=net_payoff,
                is_current=(price == position.ltp),
                is_breakeven=(price == be.breakeven_price),
            )
        )
    return rows


# ---------------------------------------------------------------------------
# Owner 2026-10-24 — "I ENTERED DIFFERNT TIME AND UNLOADED DIFFERENT HOW
# ITS CALCULATED ?", then "I WANT TO TELL BUYING AND SELLING mtf LADDER":
# the previous days-held basis (``reports._earliest_buy_date``) was the
# single earliest-ever BUY trade for a symbol — it ignored how much was
# bought at each different time (no quantity weighting) and never reset
# after a full exit and later re-entry. Replaced by walking the symbol's
# own full trade history as a moving-average-cost ledger, one row per
# trade, which fixes both gaps at once and is shown to the owner directly
# as a ladder rather than staying a hidden internal number.
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GroupedOrder:
    """One logical order, collapsed from however many exchange fills it
    was actually executed in."""

    order_number: str
    symbol: str
    side: int  # 1 buy, -1 sell — same convention as Trade.side
    product_type: str
    traded_at: date
    qty: int  # total across every fill
    avg_price: Decimal  # quantity-weighted across every fill
    value: Decimal  # total across every fill
    fill_count: int
    is_manual: bool  # True when every fill in this order is owner-entered, not Fyers-posted


def _order_sort_key(order_number: str) -> float:
    """A same-calendar-date tiebreaker for FIFO/held-since sequencing:
    ``Trade.traded_at`` is date-only (our DB column is ``Date``, never
    ``DateTime`` — the real fill time isn't persisted), so two of a
    symbol's own orders landing on the identical date (confirmed live:
    two real NHPC sells both on 2026-10-21) would otherwise sort in
    whatever arbitrary order the DB happened to return them, silently
    picking the wrong FIFO match. Fyers' own order numbers are observed
    to be chronologically increasing within a day (confirmed against
    real data: ``26102100024603`` at 09:22 sorts before
    ``26102100025828`` at 09:28) — not a documented guarantee, but the
    best tiebreaker available without a schema change. Unparseable
    numbers (e.g. a manually-entered leg's synthetic ``MANUAL-...`` id)
    sort last within their date, consistent with a manual entry being
    the most recent information for that date."""
    try:
        return float(order_number)
    except (TypeError, ValueError):
        return float("inf")


def group_fills_by_order(trades: list[Trade]) -> list[GroupedOrder]:
    """ "I EXECUTED ONE BUT ITS SPILITTED 7" (docs/17): confirmed live
    against real account data that Fyers' Trade History reports one row
    per exchange *fill*, not per order — a single order can be matched in
    several partial fills (seen live: 7 fills sharing one order number,
    same price, within about a minute). Collapses every fill sharing the
    same ``order_number`` into one row: total qty, a quantity-weighted
    average fill price (exact even when fills land at different prices,
    not just when they happen to match like the live example), and the
    earliest fill's own date as the order's date. Orders are returned
    sorted by ``(date, _order_sort_key)`` — see that helper's own
    docstring for why date alone isn't enough."""
    groups: dict[str, list[Trade]] = defaultdict(list)
    for t in trades:
        groups[t.order_number].append(t)

    orders = []
    for order_number, fills in groups.items():
        fills_sorted = sorted(fills, key=lambda f: f.traded_at)
        qty = sum(f.traded_qty for f in fills)
        value = sum((f.trade_value for f in fills), Decimal("0"))
        avg_price = value / qty if qty else Decimal("0")
        first = fills_sorted[0]
        orders.append(
            GroupedOrder(
                order_number=order_number,
                symbol=first.symbol,
                side=first.side,
                product_type=first.product_type,
                traded_at=first.traded_at,
                qty=qty,
                avg_price=avg_price,
                value=value,
                fill_count=len(fills),
                is_manual=all(f.is_manual for f in fills),
            )
        )
    return sorted(orders, key=lambda o: (o.traded_at, _order_sort_key(o.order_number)))


@dataclass(frozen=True, slots=True)
class MtfLadderStep:
    traded_at: date
    side: str  # BUY | SELL
    qty: int
    price: Decimal
    value: Decimal
    fill_count: int  # >1 when one order was executed in several exchange fills
    running_qty: int  # net open qty immediately after this order
    running_avg_cost: Decimal  # moving-average cost per share of running_qty
    running_value: Decimal  # running_qty * running_avg_cost
    held_since: date | None  # start of the *current* continuous holding streak; None if flat


def build_mtf_ladder(trades: list[Trade], symbol: str) -> list[MtfLadderStep]:
    """ "I WANT TO TELL BUYING AND SELLING mtf LADDER" (docs/17): one row
    per **order** (not per raw fill — see ``group_fills_by_order``) for
    this symbol, chronological, reconstructing a moving-average cost
    basis — each buy updates the average using the qty actually bought in
    that order (so buying at genuinely different times/prices is weighted
    correctly, not reduced to a single earliest date); a sell reduces
    ``running_qty`` without changing the average (the standard
    moving-average-cost convention). Grouping fills into orders first does
    not change the final running average or qty at all — a weighted
    average is associative — it only removes the clutter of several
    same-moment, same-price fills appearing as separate ladder steps.
    ``held_since`` is the order date that most recently brought the
    position up from flat (``running_qty == 0``) — it resets to ``None``
    the moment a sell brings the position back to flat, so a later
    re-entry correctly gets its own fresh date rather than inheriting one
    from a fully-closed earlier round-trip."""
    rows: list[MtfLadderStep] = []
    running_qty = 0
    running_avg = Decimal("0")
    held_since: date | None = None
    symbol_orders = sorted(
        (o for o in group_fills_by_order(trades) if o.symbol == symbol),
        key=lambda o: (o.traded_at, _order_sort_key(o.order_number)),
    )
    for t in symbol_orders:
        if t.side == 1:  # buy
            if running_qty <= 0:
                held_since = t.traded_at
                running_qty = 0
                running_avg = Decimal("0")
            new_qty = running_qty + t.qty
            running_avg = (
                (running_qty * running_avg + t.qty * t.avg_price) / new_qty
                if new_qty
                else Decimal("0")
            )
            running_qty = new_qty
            side = "BUY"
        else:  # sell
            running_qty -= t.qty
            side = "SELL"
            if running_qty <= 0:
                running_qty = 0
                running_avg = Decimal("0")
                held_since = None
        rows.append(
            MtfLadderStep(
                traded_at=t.traded_at,
                side=side,
                qty=t.qty,
                price=t.avg_price,
                value=t.value,
                fill_count=t.fill_count,
                running_qty=running_qty,
                running_avg_cost=running_avg,
                running_value=running_qty * running_avg,
                held_since=held_since,
            )
        )
    return rows


def current_holding_since(ladder: list[MtfLadderStep]) -> date | None:
    """The start date of the symbol's own *current* continuous holding
    streak, read off the ladder's last row — ``None`` when flat. Replaces
    "earliest buy ever" as the days-held basis for interest/breakeven."""
    return ladder[-1].held_since if ladder else None


# ---------------------------------------------------------------------------
# Owner 2026-10-26 — pasted a mock table asking for Buy/Sell charges, MTF
# charges, MTF interest, P/L and unrealised all attributed **per order**.
# Resolved via AskUserQuestion: a new dedicated view (not merged into the
# MTF ladder's own columns); "Buy/Sell Charges" = this order's own real
# reallocated charges (not a flat guess); P/L attribution via **FIFO**
# matching against this symbol's own order history — our own
# reconstruction, since Fyers does not expose per-lot FIFO detail.
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OrderPnlRow:
    order_number: str
    traded_at: date
    side: str  # BUY | SELL
    product_type: str
    qty: int
    price: Decimal  # order's own quantity-weighted average fill price
    value: Decimal
    fill_count: int
    charges: Decimal  # this order's own real reallocated charges (total, all components)
    exit_charges_estimate: Decimal  # BUY only: estimate on the MTF-funded share of what's
    # still open (full value for a non-MTF order); else 0
    interest: Decimal  # MTF interest attributable to this order's own lot segment(s) —
    # informational: a closed chunk's interest is shown on BOTH the buy order it came
    # from and the sell order that closed it, so summing this across every row double-
    # counts. Sum `interest_unique_to_this_row` instead for a symbol-level total.
    interest_unique_to_this_row: Decimal  # SELL: same as `interest` (never duplicated
    # elsewhere). BUY: only the still-open portion (the closed portion is already
    # counted on the sell(s) that closed it) — sum this across all rows for the
    # symbol's true total MTF interest with no double-counting.
    realized_pnl: Decimal  # SELL only: FIFO-matched against the oldest open lot(s); else 0
    unrealized_pnl: Decimal  # BUY only: on the qty still open from this order; else 0
    open_qty: int  # BUY only: how much of this order's own qty is still open today
    per_day_interest: Decimal  # BUY only, open_qty > 0: today's own daily interest rate; else 0
    is_manual: bool  # owner-entered (Fyers hasn't posted it yet) — charges always 0 for these
    manual_pair_applied: bool  # this order had an explicit manual_pairs override applied to it
    interest_ladder: tuple[LotInterestDayRow, ...]  # BUY only — see build_lot_interest_ladder


@dataclass(frozen=True, slots=True)
class LotInterestDayRow:
    """One calendar day of ``build_lot_interest_ladder`` — see that
    function's own docstring."""

    day_date: date
    open_qty: int
    borrowed_amount: Decimal
    daily_interest: Decimal
    cumulative_interest: Decimal


def build_lot_interest_ladder(
    buy_order: GroupedOrder,
    closures: list[tuple[date, int]],
    *,
    today: date,
    interest_rate_pct: Decimal,
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> list[LotInterestDayRow]:
    """Owner, pasting a real Order P/L ladder row — "elaborate detail
    button 14 15 16 like MTF brokerage charges ... each day wise mostly
    MTF only days wise and fund borrows": the per-order ``interest``
    figure on ``OrderPnlRow`` is one lump sum; this breaks it into one
    row per **calendar day** this specific buy order's own lot was held,
    each with the quantity still open that day, the fund actually
    borrowed against it (``open_qty * avg_price * funded_pct%``), that
    day's own interest, and a running cumulative total — exactly the
    "day 14, day 15, day 16 ..." shape the owner's own hand-built
    spreadsheet used, but for one specific lot rather than the whole
    account pooled together.

    ``closures`` is this buy order's own list of ``(close_date, qty)``
    events — which sell order(s) closed how much of this lot, and when —
    exactly as ``build_order_pnl_ladder``'s own FIFO walk already
    recorded them. A lot's open quantity only ever steps *down*, on the
    day *after* each closure (the closure's own day still counts as a
    full day of interest for the quantity it closed — the identical
    day-count convention ``lot_interest`` already uses: ``days =
    (end_date - buy_order.traded_at).days`` charges the closing day
    itself, not the day before it).

    Decomposes the lot into the exact same chunks ``build_order_pnl_
    ladder``'s own FIFO walk already priced (one per closure, plus
    whatever's still open through ``today``) and, for each day,
    re-derives that day's cumulative total as a **direct sum of each
    chunk's own ``lot_interest``-shaped formula** — never by adding one
    day's delta onto the previous running total. That isn't a style
    nicety: a repeated ``+=`` across many days re-rounds Decimal's
    28-significant-digit result at every single day (the exact pattern
    ``interest_accrual_ladder`` already documents and avoids the same
    way), and would leave this ladder's own final total a hair off the
    ``OrderPnlRow.interest``/``interest_unique_to_this_row`` figure it's
    supposed to be the breakdown of — confirmed via a golden test that
    checks exact equality, not just closeness, against those fields.
    ``daily_interest`` is then each day's cumulative minus the day
    before's, so it still sums back to the same total exactly.

    One row per day from the day after purchase through whichever is
    sooner: the day this lot's very last unit closed (fully closed,
    nothing held today), or ``today`` (some of it is still open). A
    non-MTF order (e.g. CNC) returns ``[]`` — nothing was ever borrowed
    against it, so there's no interest to break down."""
    if buy_order.product_type.strip().upper() != "MTF":
        return []
    closures_sorted = sorted(closures)
    total_closed = sum(q for _, q in closures_sorted)
    open_remaining = buy_order.qty - total_closed
    # the same chunks (close_date, qty) build_order_pnl_ladder's own FIFO
    # walk already priced via `lot_interest` — the still-open remainder,
    # if any, is just one more chunk whose own "close date" is `today`.
    chunks: list[tuple[date, int]] = list(closures_sorted)
    if open_remaining > 0:
        chunks.append((today, open_remaining))
    if not chunks:
        return []
    end_date = chunks[-1][0]
    if end_date <= buy_order.traded_at:
        return []

    def _chunk_contribution(qty: int, days: int) -> Decimal:
        # same operand order as `lot_interest` (build_order_pnl_ladder's own
        # per-chunk formula) — qty and avg_price multiplied first, then
        # each percentage factor, then days, then the one division by 365
        # last — so a fully-elapsed chunk's contribution here is bit-
        # identical to what `lot_interest` itself would compute for it,
        # not just numerically close.
        if days <= 0:
            return Decimal("0")
        basis = qty * buy_order.avg_price * (funded_pct / Decimal("100"))
        return basis * (interest_rate_pct / Decimal("100")) * days / Decimal("365")

    def _cumulative_as_of(d: date) -> Decimal:
        total = Decimal("0")
        for chunk_end, chunk_qty in chunks:
            days = (min(d, chunk_end) - buy_order.traded_at).days
            total += _chunk_contribution(chunk_qty, days)
        return total

    rows: list[LotInterestDayRow] = []
    prev_cumulative = Decimal("0")
    d = buy_order.traded_at + timedelta(days=1)
    while d <= end_date:
        open_qty = sum(q for chunk_end, q in chunks if chunk_end >= d)
        borrowed = (
            open_qty * buy_order.avg_price * (funded_pct / Decimal("100"))
            if open_qty > 0
            else Decimal("0")
        )
        cumulative = _cumulative_as_of(d)
        rows.append(
            LotInterestDayRow(
                day_date=d,
                open_qty=open_qty,
                borrowed_amount=borrowed,
                daily_interest=cumulative - prev_cumulative,
                cumulative_interest=cumulative,
            )
        )
        prev_cumulative = cumulative
        d += timedelta(days=1)
    return rows


@dataclass(frozen=True, slots=True)
class ManualPair:
    """An explicit override pinning one sell order's lot-match to one
    specific buy order, instead of the oldest-open-lot-first default —
    see ``build_order_pnl_ladder``'s own docstring on how it's applied."""

    buy_order_number: str
    sell_order_number: str
    qty: int | None = None  # None = as much of that lot as this sell needs/has


def parse_manual_pair(d: dict) -> ManualPair:
    qty = d.get("qty")
    return ManualPair(
        buy_order_number=str(d["buy_order_number"]),
        sell_order_number=str(d["sell_order_number"]),
        qty=int(qty) if qty is not None else None,
    )


@dataclass(frozen=True, slots=True)
class AppliedManualPair:
    """Owner — "paired one if qty balance not available need to remove":
    tells the caller exactly how much of each requested ``ManualPair``
    actually matched, so a pin that matched nothing at all (``qty_
    matched == 0`` — its named buy lot was already fully closed by the
    time this sell was reached, whether by an earlier sell, an earlier
    pin on the same sell, or simply never existing) can be told apart
    from one that worked, fully or partially. One entry per input
    ``ManualPair``, same order."""

    buy_order_number: str
    sell_order_number: str
    qty_requested: int | None
    qty_matched: int


def build_order_pnl_ladder(
    all_charges: list[DailyCharge],
    all_trades: list[Trade],
    symbol: str,
    *,
    ltp: Decimal,
    interest_rate_pct: Decimal,
    charge_rate: Decimal,
    today: date,
    manual_pairs: list[ManualPair] | None = None,
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> tuple[list[OrderPnlRow], list[AppliedManualPair]]:
    """FIFO-matches this symbol's own order history (from
    ``group_fills_by_order``) — each sell consumes the oldest still-open
    buy lot(s) first. For a sell, ``realized_pnl`` sums
    ``(sell_price - lot_buy_price) * qty_matched`` across every lot chunk
    it closed; ``interest`` sums MTF interest for each of those chunks,
    accrued from the lot's own buy date to this sell's own date (not the
    whole order's lifetime — a chunk closed early stops accruing then).
    For a buy, ``unrealized_pnl``/``exit_charges_estimate`` cover only the
    qty from *this* order still open today; ``interest`` covers every
    chunk of this order's own lot — both the portions later sold (up to
    their own closure dates) and whatever remains open (up to ``today``).
    ``charges`` (both sides) reallocates this order's own day's real,
    already-posted Charges Report total by this order's own trade-value
    share of that day's total — the same method ``symbol_charge_components``
    already uses, just at order granularity instead of symbol-per-day —
    this one stays on the full trade value, since Fyers' own real
    brokerage/STT/GST are genuinely levied on the whole executed amount
    regardless of how much of it was borrowed.
    Non-MTF orders (e.g. ``CNC``) accrue no interest; every interest
    basis (``interest`` and ``per_day_interest``) is scaled by
    ``funded_pct`` (default 70, i.e. 70% — see ``DEFAULT_MTF_FUNDED_PCT``,
    same percentage scale as ``interest_rate_pct``), not
    the full trade value, since that's the actual amount Fyers charges
    interest on. ``per_day_interest``
    (buy-only, open qty only) is today's own going-forward daily interest
    rate on whatever's still open — the simple one-day slice of the same
    formula ``interest`` accrues cumulatively, useful for seeing the
    ongoing daily cost separately from the historical total.
    ``exit_charges_estimate`` (owner 2026-10-28 — "no need to calculate
    whole amount, calculate 72% of amount in equity also": this column
    is named *MTF* charges, so it gets the same funded-share scoping as
    interest, not the full open value) is ``open_qty * ltp *
    (funded_pct / 100) * charge_rate`` for an MTF order, or the
    unscaled full-value estimate for a non-MTF one, which has no
    borrowed share to scope down to. Owner-entered
    manual legs (``Trade.is_manual`` — a trade Fyers hasn't posted to its
    own Trade History yet, see ``parse_manual_trade_leg``) participate
    fully in the FIFO walk/interest below, but never get a ``charges``
    estimate (there is no real Charges Report row for a trade that
    hasn't been posted) and are excluded from ``value_by_date`` so they
    don't dilute *other*, real orders' own day-value-share calculation.

    ``manual_pairs`` (owner 2026-10-26, pasting the ladder's own real
    output — "i want to pair this 71.07-72.02 to match"): the default
    FIFO walk always consumes the *oldest* still-open buy lot first,
    which doesn't always match how the owner actually thinks of their
    own round trips. Each ``ManualPair`` pins one sell order to one
    specific still-open buy order's lot; when that sell is reached in
    the normal chronological walk, its pinned pair(s) are applied first
    (in the order given, each taking ``qty`` — or the full lot/remaining
    amount when ``qty`` is ``None``) — only *then* does whatever
    quantity (if any) is left on that sell fall through to the regular
    oldest-lot-first FIFO. A pin naming a buy lot that's already fully
    closed by that point (consumed by an earlier sell, or by an earlier
    pin on this same sell) is silently skipped, same defensive
    convention as a sell exceeding all known buy history. This never
    invents a pairing between orders that didn't both really happen —
    both the sell and the buy must already be real (or manual-leg)
    orders in ``all_trades``; it only re-targets which open lot a real
    sell's own realised P&L is attributed to. Rows whose own
    realised/unrealised figure came from at least one manual pin carry
    ``manual_pair_applied=True`` so the frontend can flag them. Returns
    ``(rows, applied_pairs)`` — the second list reports, per input
    ``ManualPair`` in the same order, how much of it actually matched
    (see ``AppliedManualPair``'s own docstring)."""
    orders = [o for o in group_fills_by_order(all_trades) if o.symbol == symbol]

    manual_by_sell: dict[str, list[ManualPair]] = defaultdict(list)
    for p in manual_pairs or []:
        manual_by_sell[p.sell_order_number].append(p)
    matched_qty_by_pair: dict[int, int] = {id(p): 0 for p in (manual_pairs or [])}

    charge_by_date = {c.trade_date: c.total for c in merge_same_date(all_charges)}
    value_by_date: dict[date, Decimal] = defaultdict(lambda: Decimal("0"))
    for t in all_trades:
        if not t.is_manual:
            value_by_date[t.traded_at] += t.trade_value

    def order_charges(o: GroupedOrder) -> Decimal:
        if o.is_manual:
            return Decimal("0")
        day_total = charge_by_date.get(o.traded_at)
        day_value = value_by_date.get(o.traded_at)
        if day_total is None or not day_value:
            return Decimal("0")
        return day_total * (o.value / day_value)

    def lot_interest(buy_order: GroupedOrder, qty: int, end_date: date) -> Decimal:
        if buy_order.product_type.strip().upper() != "MTF":
            return Decimal("0")
        days = (end_date - buy_order.traded_at).days
        if days <= 0:
            return Decimal("0")
        basis = qty * buy_order.avg_price * (funded_pct / Decimal("100"))
        return basis * (interest_rate_pct / Decimal("100")) * days / Decimal("365")

    lots: list[list] = []  # each: [buy_order, remaining_qty]
    interest_by_order: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    # owner, pasting their own hand-built day-by-day reconstruction — found
    # our own reported total ran almost exactly 2x theirs. Root cause:
    # `interest_by_order` deliberately accumulates each closed chunk's
    # interest onto *both* the buy order it came from and the sell order
    # that closed it (so each row, read on its own, tells the whole story
    # of that chunk) — correct for the per-row display, but naively
    # summing `interest` across every row then counts every closed chunk
    # twice. `open_lot_interest_by_order` tracks *only* the portion that
    # has no matching sell yet (a currently-still-open lot) — nothing
    # else ever reports that portion, so it's genuinely unique. Used
    # below to build `interest_unique_to_this_row`, the field a
    # symbol-level total should actually sum.
    open_lot_interest_by_order: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    realized_by_order: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    open_qty_by_order: dict[str, int] = defaultdict(int)
    manually_matched: set[str] = set()
    # owner — "elaborate detail button ... each day wise ... fund
    # borrows": one (close_date, qty) event per chunk closed off this buy
    # order, in the order they actually happened — fed into
    # build_lot_interest_ladder below to reconstruct this specific lot's
    # own day-by-day open quantity.
    closures_by_buy_order: dict[str, list[tuple[date, int]]] = defaultdict(list)

    for o in orders:
        if o.side == 1:  # buy
            lots.append([o, o.qty])
            open_qty_by_order[o.order_number] += o.qty
        else:  # sell
            remaining_to_sell = o.qty

            def _apply_match(
                sell_order: GroupedOrder, buy_order: GroupedOrder, matched: int
            ) -> None:
                realized_by_order[sell_order.order_number] += (
                    sell_order.avg_price - buy_order.avg_price
                ) * matched
                chunk_interest = lot_interest(buy_order, matched, sell_order.traded_at)
                interest_by_order[buy_order.order_number] += chunk_interest
                interest_by_order[sell_order.order_number] += chunk_interest
                open_qty_by_order[buy_order.order_number] -= matched
                closures_by_buy_order[buy_order.order_number].append(
                    (sell_order.traded_at, matched)
                )

            for pair in manual_by_sell.get(o.order_number, []):
                if remaining_to_sell <= 0:
                    break
                idx = next(
                    (
                        i
                        for i, (bo, _q) in enumerate(lots)
                        if bo.order_number == pair.buy_order_number
                    ),
                    None,
                )
                if idx is None:
                    continue  # that lot is already closed, or was never open — skip silently
                buy_order, lot_qty = lots[idx]
                want = lot_qty if pair.qty is None else pair.qty
                matched = min(lot_qty, remaining_to_sell, want)
                if matched <= 0:
                    continue
                _apply_match(o, buy_order, matched)
                lots[idx][1] -= matched
                remaining_to_sell -= matched
                if lots[idx][1] <= 0:
                    lots.pop(idx)
                manually_matched.add(o.order_number)
                manually_matched.add(buy_order.order_number)
                matched_qty_by_pair[id(pair)] += matched

            while remaining_to_sell > 0 and lots:
                buy_order, lot_qty = lots[0]
                matched = min(lot_qty, remaining_to_sell)
                _apply_match(o, buy_order, matched)
                lots[0][1] -= matched
                remaining_to_sell -= matched
                if lots[0][1] <= 0:
                    lots.pop(0)
            # a sell exceeding all known buy history (e.g. a buy made
            # before the synced window) simply matches against nothing
            # further — realistic under partial sync history, not an error.

    unrealized_by_order: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for buy_order, remaining_qty in lots:
        if remaining_qty > 0:
            open_chunk_interest = lot_interest(buy_order, remaining_qty, today)
            interest_by_order[buy_order.order_number] += open_chunk_interest
            open_lot_interest_by_order[buy_order.order_number] += open_chunk_interest
            unrealized_by_order[buy_order.order_number] += (
                ltp - buy_order.avg_price
            ) * remaining_qty

    rows = []
    for o in orders:
        is_buy = o.side == 1
        open_qty = open_qty_by_order.get(o.order_number, 0) if is_buy else 0
        # owner 2026-10-28 — "no need to calculate whole amount, calculate
        # 72% of amount in equity also": this column is named *MTF*
        # charges, so — matching how `interest`/`per_day_interest` below
        # already scope themselves to the MTF-funded share, not the full
        # trade value — the MTF exit-charge estimate now does the same.
        # A non-MTF (e.g. CNC) order has no borrowed share at all, so it
        # keeps the full-value basis; there's nothing to scope down to.
        is_open_buy = is_buy and open_qty > 0
        exit_basis = (
            open_qty * ltp * (funded_pct / Decimal("100"))
            if is_open_buy and o.product_type.strip().upper() == "MTF"
            else (open_qty * ltp if is_open_buy else Decimal("0"))
        )
        exit_est = exit_basis * charge_rate
        per_day = (
            (open_qty * o.avg_price * (funded_pct / Decimal("100")))
            * (interest_rate_pct / Decimal("100"))
            / Decimal("365")
            if is_buy and open_qty > 0 and o.product_type.strip().upper() == "MTF"
            else Decimal("0")
        )
        # a sell row's own `interest` is never duplicated elsewhere (it's
        # exactly the chunks *it* closed); a buy row's is unique only for
        # whatever's still open — the closed portion is already counted
        # on the sell(s) that closed it.
        interest_unique = (
            open_lot_interest_by_order.get(o.order_number, Decimal("0"))
            if is_buy
            else interest_by_order.get(o.order_number, Decimal("0"))
        )
        interest_ladder = (
            tuple(
                build_lot_interest_ladder(
                    o,
                    closures_by_buy_order.get(o.order_number, []),
                    today=today,
                    interest_rate_pct=interest_rate_pct,
                    funded_pct=funded_pct,
                )
            )
            if is_buy
            else ()
        )
        rows.append(
            OrderPnlRow(
                order_number=o.order_number,
                traded_at=o.traded_at,
                side="BUY" if is_buy else "SELL",
                product_type=o.product_type,
                qty=o.qty,
                price=o.avg_price,
                value=o.value,
                fill_count=o.fill_count,
                charges=order_charges(o),
                exit_charges_estimate=exit_est,
                interest=interest_by_order.get(o.order_number, Decimal("0")),
                interest_unique_to_this_row=interest_unique,
                realized_pnl=realized_by_order.get(o.order_number, Decimal("0")),
                unrealized_pnl=(
                    unrealized_by_order.get(o.order_number, Decimal("0"))
                    if is_buy
                    else Decimal("0")
                ),
                open_qty=open_qty,
                per_day_interest=per_day,
                is_manual=o.is_manual,
                manual_pair_applied=o.order_number in manually_matched,
                interest_ladder=interest_ladder,
            )
        )

    applied_pairs = [
        AppliedManualPair(
            buy_order_number=p.buy_order_number,
            sell_order_number=p.sell_order_number,
            qty_requested=p.qty,
            qty_matched=matched_qty_by_pair[id(p)],
        )
        for p in (manual_pairs or [])
    ]
    return rows, applied_pairs


# ---------------------------------------------------------------------------
# Owner — "overall elaborate per stocks & Buy Sell Charges 250 500 1000
# fixed charges and dynamic charges arrive percentage so i can sell part or
# full ... 72.65/72.92 250 250 is it good? i hope both not getting any
# different": every charge figure built so far in this module (``total``,
# ``_observed_charge_rate``) treats a day's whole charge total as one blend
# of "% of turnover." A live DB check of this account's own real segment-1
# (equity) charges rows against its own real order counts (grouped via
# ``group_fills_by_order``) showed that is wrong for ``brokerage``
# specifically: day after day, ``brokerage == 20 * (that day's own distinct
# order count)`` almost exactly (20/20/20/20/20/40/40/60/60 for 1/1/1/1/1/
# 2/2/3/3 orders) — brokerage is charged **per executed order**, not per
# share and not proportional to trade value, while every other component
# (STT/transaction charges/GST/SEBI/stamp duty) genuinely is proportional to
# value by rule and does not care how many orders the same total quantity
# was split across. That means splitting one sell into two separate orders
# (even at two different prices, even seconds apart) costs one *extra*
# per-order brokerage charge versus doing it as a single order of the same
# combined quantity — this is the real, data-grounded answer to "is it good
# / i hope both not getting any different": no, splitting costs a bit more,
# by exactly one order's worth of the fixed fee.
# ---------------------------------------------------------------------------


# Owner, same day — "no need to set one stock its common Buy Sell Partly
# if i sell 100 quantity 1 rupee means 20 20 Chages Dp charges 14 and STT
# will be dybnamic like i need a break up": the collapsed fixed/dynamic
# model above doesn't match how the owner actually thinks about this —
# each real, *named* charge line (brokerage, DP charges, STT, transaction
# charges, GST, stamp duty, SEBI) on its own, not folded into one bucket.
# Checked DP charges against the real account before modelling anything:
# they are **not** in the Charges Report at all — they only ever appear
# in the Ledger Report as their own ``"DP transaction charges"`` row
# (``is_dp_charge_row``), posted on a settlement lag (confirmed real rows
# landing on a different date than the sell they belong to), sell-side
# only by rule. The observed real amounts range ₹14.75–₹84.96 across this
# account's own history and don't reduce to one clean per-order or
# per-scrip-per-day formula from the data available — rather than assert
# a formula we can't confirm, ``dp_observed_*`` surfaces the real range
# and the caller (the UI) takes an explicit, owner-editable DP-charge
# input instead, the same pattern this module already uses for the MTF
# rate/funded-% inputs Fyers doesn't expose a clean field for either.
#
# Also fixed two charges to their real, rule-based side rather than a
# naive symmetric split: **stamp duty is buy-side only** (by rule — the
# depository/exchange only stamps a purchase, never a sale), so its rate
# here is total stamp duty ÷ total *buy*-side turnover (not blended
# turnover, which would understate it); **GST is exactly 18% of
# (brokerage + transaction charges)** — confirmed earlier this session
# against 8 real rows — so it's computed directly from those two, not
# approximated as its own %-of-turnover rate.
GST_RATE_PCT = Decimal("18")


@dataclass(frozen=True, slots=True)
class DpChargeStats:
    """Real observed DP-charge ledger rows — informational only, not a
    derived rate (see the module comment above for why)."""

    count: int
    min: Decimal
    max: Decimal
    mean: Decimal


@dataclass(frozen=True, slots=True)
class ChargeRateModel:
    """This account's own observed charge rate, broken into every real,
    named component Fyers actually charges — ``per_order_fee`` scales
    with the *number of orders* (brokerage); ``*_rate_pct`` fields scale
    with *trade value* (percentage of that leg's own trade value);
    ``dp_observed`` is real data for context only, not auto-applied.
    Derived from this account's own synced history, not a hardcoded
    published rate table (Fyers' exact brokerage plan isn't published
    per-account)."""

    per_order_fee: Decimal
    transaction_charges_rate_pct: Decimal
    stt_rate_pct: Decimal
    stamp_duty_rate_pct: Decimal  # % of BUY-side trade value only
    sebi_toc_rate_pct: Decimal
    ipft_rate_pct: Decimal
    # sum of the rates above (ex. GST, ex. stamp duty's buy-only scope)
    dynamic_rate_pct: Decimal
    dp_observed: DpChargeStats
    sample_orders: int
    sample_turnover: Decimal


def derive_charge_rate_model(
    charges: list[DailyCharge],
    trades: list[Trade],
    ledger_entries: list[LedgerEntry] | None = None,
) -> ChargeRateModel:
    """``per_order_fee`` = total brokerage / total distinct orders, counted
    only on days that actually have a synced charge row (so a trade synced
    ahead of its own charge-report row, a real possibility given the two
    reports come from separate Fyers endpoints, never dilutes the figure).
    Each ``*_rate_pct`` = that component's own total ÷ its own proper
    denominator (total turnover for the symmetric components, buy-side-
    only turnover for stamp duty), as a percentage.

    The turnover denominator is built from the **Trade History**'s own
    ``trade_value`` (live-confirmed 2026-10-30), never from the Charges
    Report's own ``turnover`` column -- that field is unreliable on this
    account, reporting a flat ``0`` on several real trading days while
    brokerage/STT/stamp duty on those same days were genuinely nonzero.
    Trusting it as the denominator silently inflated every derived rate
    (``stt_rate_pct`` alone came out ~2.7x Fyers' own published 0.1%
    delivery/MTF rate). ``buy_turnover`` already used this reliable
    source; ``total_turnover`` now matches it."""
    merged = merge_same_date(charges)
    charge_dates = {c.trade_date for c in merged}
    total_brokerage = sum((c.brokerage for c in merged), Decimal("0"))
    total_transaction = sum((c.transaction_charges for c in merged), Decimal("0"))
    total_stt = sum((c.stt for c in merged), Decimal("0"))
    total_stamp_duty = sum((c.stamp_duty for c in merged), Decimal("0"))
    total_sebi = sum((c.sebi_toc for c in merged), Decimal("0"))
    total_ipft = sum((c.ipft for c in merged), Decimal("0"))
    total_charge = sum((c.total for c in merged), Decimal("0"))
    total_turnover = sum(
        (t.trade_value for t in trades if t.traded_at in charge_dates), Decimal("0")
    )
    buy_turnover = sum(
        (t.trade_value for t in trades if t.side == 1 and t.traded_at in charge_dates), Decimal("0")
    )

    orders_by_day: dict[date, set[str]] = defaultdict(set)
    for t in trades:
        if t.traded_at in charge_dates:
            orders_by_day[t.traded_at].add(t.order_number)
    sample_orders = sum(len(v) for v in orders_by_day.values())

    def _rate(total: Decimal, denom: Decimal) -> Decimal:
        return total / denom * Decimal("100") if denom else Decimal("0")

    per_order_fee = total_brokerage / sample_orders if sample_orders else Decimal("0")
    transaction_rate = _rate(total_transaction, total_turnover)
    stt_rate = _rate(total_stt, total_turnover)
    stamp_duty_rate = _rate(total_stamp_duty, buy_turnover)
    sebi_rate = _rate(total_sebi, total_turnover)
    ipft_rate = _rate(total_ipft, total_turnover)
    dynamic_rate_pct = (
        (total_charge - total_brokerage) / total_turnover * Decimal("100")
        if total_turnover
        else Decimal("0")
    )

    dp_rows = [e.debit_amount for e in (ledger_entries or []) if is_dp_charge_row(e.description)]
    dp_observed = (
        DpChargeStats(
            count=len(dp_rows), min=min(dp_rows), max=max(dp_rows), mean=sum(dp_rows) / len(dp_rows)
        )
        if dp_rows
        else DpChargeStats(count=0, min=Decimal("0"), max=Decimal("0"), mean=Decimal("0"))
    )

    return ChargeRateModel(
        per_order_fee=per_order_fee,
        transaction_charges_rate_pct=transaction_rate,
        stt_rate_pct=stt_rate,
        stamp_duty_rate_pct=stamp_duty_rate,
        sebi_toc_rate_pct=sebi_rate,
        ipft_rate_pct=ipft_rate,
        dynamic_rate_pct=dynamic_rate_pct,
        dp_observed=dp_observed,
        sample_orders=sample_orders,
        sample_turnover=total_turnover,
    )


@dataclass(frozen=True, slots=True)
class OrderSizeEstimate:
    side: str  # "BUY" | "SELL"
    qty: int
    price: Decimal
    trade_value: Decimal
    brokerage: Decimal
    dp_charge: Decimal
    transaction_charges: Decimal
    gst: Decimal
    stt: Decimal
    stamp_duty: Decimal
    sebi_toc: Decimal
    ipft: Decimal
    total_charge: Decimal


def estimate_order_charge(
    qty: int,
    price: Decimal,
    model: ChargeRateModel,
    *,
    side: str = "SELL",
    dp_charge: Decimal = Decimal("0"),
) -> OrderSizeEstimate:
    """One hypothetical order of ``qty`` @ ``price``, charged at this
    account's own observed rate model, broken into every real named
    component. ``dp_charge`` is caller-supplied (see ``DpChargeStats`` —
    no confirmed formula to derive it automatically) and only ever
    applied on a ``SELL``; ``stamp_duty`` only ever applies on a ``BUY``
    (both by rule, not approximation)."""
    side = side.upper()
    trade_value = Decimal(qty) * price
    transaction_charges = trade_value * model.transaction_charges_rate_pct / Decimal("100")
    stt = trade_value * model.stt_rate_pct / Decimal("100")
    stamp_duty = (
        trade_value * model.stamp_duty_rate_pct / Decimal("100") if side == "BUY" else Decimal("0")
    )
    sebi_toc = trade_value * model.sebi_toc_rate_pct / Decimal("100")
    ipft = trade_value * model.ipft_rate_pct / Decimal("100")
    gst = (model.per_order_fee + transaction_charges) * GST_RATE_PCT / Decimal("100")
    applied_dp = dp_charge if side == "SELL" else Decimal("0")
    total_charge = (
        model.per_order_fee
        + applied_dp
        + transaction_charges
        + gst
        + stt
        + stamp_duty
        + sebi_toc
        + ipft
    )
    return OrderSizeEstimate(
        side=side,
        qty=qty,
        price=price,
        trade_value=trade_value,
        brokerage=model.per_order_fee,
        dp_charge=applied_dp,
        transaction_charges=transaction_charges,
        gst=gst,
        stt=stt,
        stamp_duty=stamp_duty,
        sebi_toc=sebi_toc,
        ipft=ipft,
        total_charge=total_charge,
    )
