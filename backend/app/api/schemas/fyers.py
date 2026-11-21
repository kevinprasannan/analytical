"""Fyers charges / MTF interest / realised P&L reporting (docs/17).
Read-only, descriptive — no order placement, no trading signals.
Charges-by-symbol is an explicit estimate (Fyers' own Charges Report
carries no symbol field); realised P&L reads Fyers' own already-computed
figure directly (owner 2026-10-24 — "add P/L and daya wise and stock
wise", a deliberate reversal of this module's original "Charges and MTF
charges only" scope, recorded as such)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class FyersChargeRow(BaseModel):
    key: str  # ISO date (day) or YYYY-MM (month), per the request's group_by
    brokerage: float
    transaction_charges: float
    gst: float
    ipft: float
    sebi_toc: float
    stamp_duty: float
    stt: float
    total: float
    turnover: float
    days: int  # 1 for a day row, days-with-charges for a month row


class FyersChargesResponse(BaseModel):
    start: str
    end: str
    group_by: str  # day | month
    segment: str  # all | equity | fno — owner: "need a filter equity and FNO"
    items: list[FyersChargeRow] = Field(default_factory=list)
    total_charges: float
    total_turnover: float
    n: int  # rows before grouping (always day-count)


class FyersMtfLedgerRow(BaseModel):
    entry_date: str
    transaction_type: str
    description: str
    credit_amount: float
    debit_amount: float
    running_balance: float
    is_mtf_interest: bool


class FyersMtfInterestResponse(BaseModel):
    start: str
    end: str
    total_interest: float
    n_mtf_entries: int  # every MTF-related ledger row (funding + interest)
    n_interest_entries: int  # the subset actually counted into total_interest
    entries: list[FyersMtfLedgerRow] = Field(default_factory=list)


class FyersMtfFundingDayRow(BaseModel):
    """Owner, pasting a real day-by-day "Funding added / (reversed) /
    Estimated cumulative funding / Daily interest / Cumulative interest"
    table — built from Fyers' own already-posted MTF funding/reversal
    ledger rows (account-wide, not per-symbol: the ledger carries no
    symbol field), not the per-order FIFO interest reconstruction used
    elsewhere. One row per calendar day, every day in range. **Updated
    2026-10-27**: ``slab_rate_pct`` is Fyers' own real published rate for
    that day (no flat user-entered rate any more); ``borrowed_amount`` =
    ``cumulative_funding`` scaled by ``funded_pct`` — the actual
    interest-bearing basis, not the raw ledger balance."""

    entry_date: str
    funding_delta: float  # positive = funding added that day, negative = reversed
    cumulative_funding: float  # the real running funded balance (full ledger amount)
    borrowed_amount: float  # cumulative_funding scaled by funded_pct — the interest basis
    slab_rate_pct: float  # the real Fyers slab rate that applied to borrowed_amount that day
    daily_interest: float
    cumulative_interest: float


class FyersMtfFundingLedgerResponse(BaseModel):
    start: str
    end: str
    funded_pct: float
    real_posted_interest_total: float  # Fyers' own already-charged figure, for context
    items: list[FyersMtfFundingDayRow] = Field(default_factory=list)


class FyersSymbolCharge(BaseModel):
    symbol: str
    trade_count: int
    turnover: float
    total_charges: float  # estimated — see FyersChargesBySymbolResponse.estimated


class FyersChargesBySymbolResponse(BaseModel):
    start: str
    end: str
    segment: str  # all | equity | fno
    estimated: bool  # always true — Fyers' Charges Report has no symbol field
    items: list[FyersSymbolCharge] = Field(default_factory=list)


class FyersPnlRow(BaseModel):
    key: str  # ISO date (group_by=day) or symbol (group_by=symbol)
    realized_pnl: float
    n_closures: int  # positions closed — that day (day) or in the whole range (symbol)


class FyersPnlResponse(BaseModel):
    start: str
    end: str
    group_by: str  # day | symbol
    segment: str  # all | equity | fno
    items: list[FyersPnlRow] = Field(default_factory=list)
    total_realized_pnl: float
    n_closures: int


class FyersPositionRow(BaseModel):
    """Owner — "P&L need equity wise ... need to show exact break even to
    get profit after mtf and charges ... every day count changes p/l and
    broker fee". ``qty``/``buy_avg``/``ltp``/``unrealized_pnl`` are exact,
    read live from Fyers. Everything else here is an explicit *estimate*
    — Fyers exposes neither the exact amount borrowed per MTF position
    nor real-time unposted interest (it posts weekly); see
    ``app.fyers.charges.estimate_position_breakeven``'s own docstring."""

    symbol: str
    qty: int
    buy_avg: float
    ltp: float
    unrealized_pnl: float  # exact
    days_held: int | None  # None if no matching buy trade was found
    estimated_interest: float
    estimated_entry_charges: float
    estimated_exit_charges: float
    breakeven_price: float  # estimated
    pct_move_to_breakeven: float  # estimated; negative = already past breakeven


class FyersPositionsResponse(BaseModel):
    interest_rate_pct: float  # the rate used for this read — user-editable
    funded_pct: float  # the Fyers-funded fraction of trade value used as the interest basis
    observed_charge_rate_pct: float  # this account's own (charges/turnover), for context
    items: list[FyersPositionRow] = Field(default_factory=list)
    n_positions: int


class FyersClosedPositionRow(BaseModel):
    """Owner — "Open positions — breakeven after MTF & charges / add
    closed also": every symbol with synced trade history that Fyers'
    live Positions call no longer reports as open. ``realized_pnl``/
    ``n_closures`` are exact (Fyers' own Realised P&L Report);
    ``total_charges``/``total_interest`` are our own per-order FIFO
    estimate (same basis as the Order P/L ladder); ``net_pnl`` =
    ``realized_pnl - total_charges - total_interest``, the actual
    bottom line. ``pending_sync=True`` means our own FIFO reconstruction
    still shows a nonzero open quantity: either a closing trade that
    hasn't synced yet, or an option that expired/was exercised with no
    explicit closing SELL trade at all — either way
    ``total_charges``/``total_interest`` are a lower bound, not final."""

    symbol: str
    realized_pnl: float  # exact
    n_closures: int
    total_charges: float  # estimated
    total_interest: float  # estimated
    net_pnl: float  # realized_pnl - total_charges - total_interest
    first_traded_at: str
    last_traded_at: str
    n_orders: int
    pending_sync: bool


class FyersClosedPositionsResponse(BaseModel):
    interest_rate_pct: float
    funded_pct: float
    items: list[FyersClosedPositionRow] = Field(default_factory=list)
    n_positions: int


class FyersTradeLogRow(BaseModel):
    """``fill_count`` > 1 means Fyers executed this one order in several
    partial exchange fills (owner — "I EXECUTED ONE BUT ITS SPILITTED
    7", confirmed live against real account data) — ``qty``/``price``
    are already the order's own total / quantity-weighted-average, not
    one fill's own figures."""

    traded_at: str
    symbol: str
    side: str  # BUY | SELL
    product_type: str
    qty: int
    price: float
    value: float
    fill_count: int


class FyersTradeLogResponse(BaseModel):
    """Owner — "I WANT EACH BUY NEED TO SHOW SELL ALSO ... ITS MATCH WITH
    THAT": the order log in order (one row per order, not per exchange
    fill) — not Fyers' own FIFO lot-matching (they don't expose that
    detail), just every order chronologically."""

    start: str
    end: str
    segment: str
    symbol: str | None = None
    items: list[FyersTradeLogRow] = Field(default_factory=list)
    n: int


class FyersChargeComponents(BaseModel):
    """Owner — "EXECUTION CHARGES ... BREAKUP NEEDED": the real line
    items, not one lump sum. ``entry_charges`` reallocates real,
    already-posted Charges Report rows by this symbol's trade-value
    share (same estimation method as "Charges by symbol"); ``exit_charges``
    on the parent response approximates a *hypothetical* future exit's
    split using the account's own overall component mix, since no real
    Charges Report row exists yet for a trade that hasn't happened."""

    brokerage: float
    transaction_charges: float
    gst: float
    ipft: float
    sebi_toc: float
    stamp_duty: float
    stt: float
    total: float


class FyersInterestAccrualRow(BaseModel):
    day: int
    interest_for_day: float
    cumulative_interest: float
    breakeven_price: float  # owner — "day wise breakeven point": what exit price
    # would break even if held exactly this many days


class FyersPayoffLadderRow(BaseModel):
    """Owner — "pAY OFF GRAph ... NEEDED", built as a table ladder, not a
    chart (decision 11)."""

    price: float
    exit_value: float
    exit_charges: float
    gross_pnl: float
    net_payoff: float
    is_current: bool
    is_breakeven: bool


class FyersMtfLadderStep(BaseModel):
    """Owner — "I ENTERED DIFFERNT TIME AND UNLOADED DIFFERENT HOW ITS
    CALCULATED ?" then "I WANT TO TELL BUYING AND SELLING mtf LADDER":
    one row per **order** for this symbol, chronological, with a running
    moving-average cost and the open qty immediately after that order.
    ``held_since`` is the order date that started the *current*
    continuous holding streak (``None`` once a sell brings the position
    back to flat) — this, not the single earliest-ever buy, is now the
    basis for ``days_held``/interest above. ``fill_count`` > 1 means
    Fyers executed this order in several partial exchange fills (owner —
    "I EXECUTED ONE BUT ITS SPILITTED 7") — ``qty``/``price`` are already
    the order's own total / quantity-weighted-average."""

    traded_at: str
    side: str  # BUY | SELL
    qty: int
    price: float
    value: float
    fill_count: int
    running_qty: int
    running_avg_cost: float
    running_value: float
    held_since: str | None


class FyersPositionDetailResponse(BaseModel):
    symbol: str
    qty: int
    buy_avg: float
    buy_val: float
    ltp: float
    unrealized_pnl: float  # exact
    days_held: int | None
    interest_rate_pct: float
    funded_pct: float  # the Fyers-funded % of trade value used as the interest basis
    breakeven_price: float  # estimated
    pct_move_to_breakeven: float  # estimated
    entry_charges: FyersChargeComponents  # estimated, reallocated real components
    exit_charges: FyersChargeComponents  # approximate — this account's own typical mix
    interest_total: float  # estimated; matches sum of interest_ladder
    interest_ladder: list[FyersInterestAccrualRow] = Field(default_factory=list)
    payoff_ladder: list[FyersPayoffLadderRow] = Field(default_factory=list)
    mtf_ladder: list[FyersMtfLadderStep] = Field(default_factory=list)


class FyersLotInterestDayRow(BaseModel):
    """Owner, pasting a real Order P/L ladder row — "elaborate detail
    button 14 15 16 like MTF brokerage charges ... each day wise ...
    fund borrows": one calendar day of a specific BUY order's own lot
    being held — its own quantity still open that day (steps down the
    day *after* each sell that closed part of it), the fund actually
    borrowed against that quantity, that day's own interest, and a
    running cumulative total. Empty on a SELL row, or a non-MTF order."""

    day_date: str
    open_qty: int
    borrowed_amount: float
    daily_interest: float
    cumulative_interest: float


class FyersOrderPnlRow(BaseModel):
    """One row per order, FIFO-matched against this symbol's own order
    history (our own reconstruction — Fyers does not expose per-lot FIFO
    detail). ``charges`` is this order's own real reallocated charge
    total (same day-proportional method as "Charges by symbol", at order
    granularity). ``exit_charges_estimate``/``unrealized_pnl``/
    ``open_qty`` are BUY-only, covering only the qty from *this* order
    still open today (``0``/blank once fully sold). ``realized_pnl`` is
    SELL-only, the sum of ``(sell_price - lot_buy_price) * qty`` across
    every lot chunk this sell closed. ``interest`` covers every chunk of
    an order's own lot, each accrued only for as long as it was actually
    outstanding — stopped early at a later sell's own date rather than
    the order's whole lifetime; shown on a sell row too, as the interest
    cost of the funding that enabled it. ``per_day_interest`` (BUY-only,
    open qty only) is today's own going-forward daily interest rate on
    whatever's still open — a one-day slice, separate from the
    cumulative ``interest`` total. ``interest_unique_to_this_row``
    (owner 2026-10-28, pasting their own hand-built reconstruction — our
    own total ran ~2x theirs): since a closed chunk's ``interest`` is
    shown on *both* the buy and sell row that chunk touched (by design,
    for per-row context), summing ``interest`` across every row double-
    counts — this field is each row's own non-overlapping share (a
    sell's own interest in full; a buy's only still-open portion) —
    sum *this* field, not ``interest``, for a correct symbol-level
    total."""

    order_number: str
    traded_at: str
    side: str  # BUY | SELL
    product_type: str
    qty: int
    price: float
    value: float
    fill_count: int
    charges: float
    exit_charges_estimate: float
    interest: float
    interest_unique_to_this_row: float
    realized_pnl: float
    unrealized_pnl: float
    open_qty: int
    per_day_interest: float
    is_manual: bool  # owner-entered (Fyers hasn't posted it yet); charges always 0
    manual_pair_applied: bool  # this order's match came (at least partly) from a manual_pairs pin
    interest_ladder: list[FyersLotInterestDayRow] = Field(default_factory=list)  # BUY only


class FyersAppliedManualPair(BaseModel):
    """Owner — "paired one if qty balance not available need to remove":
    one entry per input ``manual_pairs`` item, same order, reporting
    exactly how much of it actually matched. ``qty_matched == 0`` means
    the pin did nothing — its named buy lot was already fully closed by
    the time this sell was reached (an earlier sell, an earlier pin on
    the same sell, or the buy order simply doesn't exist) — the caller
    should treat that pin as stale and offer to remove it."""

    buy_order_number: str
    sell_order_number: str
    qty_requested: int | None
    qty_matched: int


class FyersOrderPnlLadderResponse(BaseModel):
    symbol: str
    ltp: float  # exact, live
    interest_rate_pct: float
    funded_pct: float  # the Fyers-funded % of trade value used as the interest basis
    observed_charge_rate_pct: float
    applied_manual_pairs: list[FyersAppliedManualPair] = Field(default_factory=list)
    items: list[FyersOrderPnlRow] = Field(default_factory=list)


class FyersManualTradeLeg(BaseModel):
    """Owner — "Today sold tata stell not reflecting" then "yes then
    only average will work out": Fyers' own Trade History report lags
    real fills by up to a day (confirmed live). A leg entered here
    participates in FIFO matching for *this one read only* — nothing is
    persisted, so it must be re-supplied on every request until the real
    sync catches up and it's safe to stop sending it."""

    traded_at: str  # YYYY-MM-DD
    side: str  # BUY | SELL
    qty: int
    price: float


class FyersManualPair(BaseModel):
    """Owner, pasting the ladder's own real output — "i want to pair this
    71.07-72.02 to match": overrides the default oldest-lot-first FIFO
    match for one sell order, pinning it to a specific buy order's lot
    instead. ``qty`` of ``None`` means "as much of that lot as this sell
    needs/has". Not persisted — re-supplied on every request, same as
    ``manual_trades``."""

    buy_order_number: str
    sell_order_number: str
    qty: int | None = None


class FyersOrderPnlLadderRequest(BaseModel):
    symbol: str
    interest_rate_pct: float = 16.49
    funded_pct: float = 72.5  # owner 2026-10-27 — ~72.5% average of two real examples, not 70%
    manual_trades: list[FyersManualTradeLeg] = Field(default_factory=list)
    manual_pairs: list[FyersManualPair] = Field(default_factory=list)


class FyersAuthLoginUrlResponse(BaseModel):
    """Owner — "can u display link fyers url instead of error mssage":
    every Fyers panel's error display should offer a direct login link
    the instant the token's expired, rather than just printing the raw
    "token is EXPIRED" text. ``client_id`` is a public identifier (it's
    already visible in this very URL), never the app secret — safe to
    serve to the frontend."""

    url: str


class FyersAuthExchangeRequest(BaseModel):
    """Owner, after three consecutive real "invalid auth code" rejections
    on a manual copy-paste login — Fyers' one-time auth code is almost
    certainly consumed well inside the ~minute a human needs to copy a URL
    out of a browser and paste it into chat. ``auth_code`` accepts either
    the bare code or the full redirected URL (``?auth_code=...``), same
    acceptance as the CLI's own ``--code``/stdin path
    (``oauth.code_from_redirect``)."""

    auth_code: str


class FyersAuthExchangeResponse(BaseModel):
    issued_at: str
    expires_at: str | None
    auth_state: str


class FyersDpChargeStats(BaseModel):
    """Real observed DP-charge ledger rows — informational, not a derived
    rate (Fyers posts DP charges on a settlement lag and the amounts
    don't reduce to one clean per-order/per-scrip formula from this
    account's own history alone — see ``charges.py``'s module comment).
    The frontend takes an owner-editable DP-charge input instead."""

    count: int
    min: float
    max: float
    mean: float


class FyersChargeRateModelResponse(BaseModel):
    """Owner — "no need to set one stock its common Buy Sell Partly if i
    sell 100 quantity 1 rupee means 20 20 Chages Dp charges 14 and STT
    will be dybnamic like i need a break up": this account's own observed
    charge rate, broken into every real named component Fyers charges —
    not scoped to a symbol (the fee structure is the same for every
    equity symbol in a segment). ``per_order_fee`` is brokerage, charged
    per order; every ``*_rate_pct`` is a %-of-trade-value rate for that
    one component; ``stamp_duty_rate_pct`` is %-of-**buy**-side value
    only (by rule); ``gst_rate_pct`` is applied as 18% of (brokerage +
    transaction charges), not its own rate. No qty/price/ladder — every
    estimate is computed client-side from this one model via
    ``estimateFyersOrderCharge`` (mirrors ``charges.estimate_order_charge``
    exactly)."""

    segment_type: int
    per_order_fee: float
    transaction_charges_rate_pct: float
    stt_rate_pct: float
    stamp_duty_rate_pct: float
    sebi_toc_rate_pct: float
    ipft_rate_pct: float
    dynamic_rate_pct: float
    gst_rate_pct: float
    dp_observed: FyersDpChargeStats
    sample_orders: int
    sample_turnover: float
