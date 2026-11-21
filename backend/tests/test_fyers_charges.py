"""Pure Fyers charges/MTF analysis (docs/17). No DB, no HTTP — synthetic rows
shaped exactly like Fyers' documented (and, in two places, internally
inconsistent) report fields."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.fyers.charges import (
    DEFAULT_MTF_FUNDED_PCT,
    GST_RATE_PCT,
    AppliedManualPair,
    FyersDataError,
    GroupedOrder,
    LedgerEntry,
    OpenPosition,
    Trade,
    aggregate_by_month,
    aggregate_by_symbol,
    aggregate_pnl_by_day,
    aggregate_pnl_by_symbol,
    build_lot_interest_ladder,
    build_mtf_funding_ledger,
    build_mtf_ladder,
    build_order_pnl_ladder,
    build_payoff_ladder,
    component_mix,
    current_holding_since,
    derive_charge_rate_model,
    estimate_order_charge,
    estimate_position_breakeven,
    group_fills_by_order,
    interest_accrual_ladder,
    is_mtf_funding_row,
    is_mtf_interest_row,
    is_mtf_ledger_row,
    is_mtf_trade,
    merge_same_date,
    mtf_interest_total,
    mtf_slab_rate,
    parse_daily_charge,
    parse_fyers_date,
    parse_ledger_entry,
    parse_manual_pair,
    parse_manual_trade_leg,
    parse_open_position,
    parse_realized_pnl,
    parse_trade,
    split_lump_charge,
    symbol_charge_components,
)

# --- parse_fyers_date — the documented epoch-ms/string inconsistency ----


def test_parse_fyers_date_epoch_milliseconds():
    # 1779840000000 ms -> 2026-05-27 (the docs' own ledger sample value;
    # verified via datetime.fromtimestamp, not assumed)
    assert parse_fyers_date(1779840000000) == date(2026, 5, 27)


def test_parse_fyers_date_epoch_seconds_by_magnitude():
    # same instant, in seconds rather than milliseconds
    assert parse_fyers_date(1779840000) == date(2026, 5, 27)


def test_parse_fyers_date_iso_string():
    assert parse_fyers_date("2026-10-24") == date(2026, 10, 24)


def test_parse_fyers_date_trade_history_formatted_string():
    # the Trade History sample returns this format despite the doc table
    # claiming an int epoch field
    assert parse_fyers_date("13-Jun-2025 20:05:38") == date(2025, 6, 13)


def test_parse_fyers_date_rejects_bool_and_garbage():
    with pytest.raises(FyersDataError):
        parse_fyers_date(True)
    with pytest.raises(FyersDataError):
        parse_fyers_date("not a date")
    with pytest.raises(FyersDataError):
        parse_fyers_date(None)


# --- DailyCharge -------------------------------------------------------


def test_parse_daily_charge_matches_the_documented_fields():
    row = {
        "trade_date": "2026-10-20",
        "brokerage": 12.5,
        "transaction_charges": 1.1,
        "gst": 2.43,
        "ipft": 0.05,
        "sebi_toc": 0.01,
        "stamp_duty": 3.0,
        "stt": 5.0,
        "total": 24.09,
        "turnover": 50000,
    }
    c = parse_daily_charge(row, segment_type=1)
    assert c.trade_date == date(2026, 10, 20)
    assert c.segment_type == 1
    assert c.brokerage == Decimal("12.5")
    assert c.total == Decimal("24.09")
    assert c.turnover == Decimal("50000")


def test_parse_daily_charge_defaults_missing_fields_to_zero():
    c = parse_daily_charge({"trade_date": "2026-10-20"})
    assert c.brokerage == c.gst == c.total == Decimal("0")


# --- MTF detection — the thing this whole feature exists for -----------


@pytest.mark.parametrize(
    ("txn_type", "description", "expected"),
    [
        (5, "", True),  # the documented numeric code
        ("5", "", False),  # string "5" is NOT the int code 5 by this check
        ("Trading", "Executed trades for the day", False),
        ("MTF", "margin funding applied", True),
        ("Trading", "MTF interest debited for the month", True),
        ("JV", "unrelated adjustment", False),
    ],
)
def test_is_mtf_ledger_row(txn_type, description, expected):
    assert is_mtf_ledger_row(txn_type, description) is expected


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("MTF interest charged for October", True),
        ("MTF margin utilised", False),  # MTF-related but not interest wording
        ("Regular trading charges", False),
        ("", False),
    ],
)
def test_is_mtf_interest_row(description, expected):
    assert is_mtf_interest_row(description) is expected


@pytest.mark.parametrize(
    ("product_type", "expected"),
    [("MTF", True), ("mtf", True), (" MTF ", True), ("CNC", False), ("", False)],
)
def test_is_mtf_trade(product_type, expected):
    assert is_mtf_trade(product_type) is expected


def test_parse_ledger_entry_derives_both_mtf_flags():
    row = {
        "date": "2026-10-20",
        "transaction_type": 5,
        "description": "MTF interest for September",
        "credit_amount": 0,
        "debit_amount": 45.5,
        "running_balance": 1000.25,
    }
    e = parse_ledger_entry(row)
    assert e.entry_date == date(2026, 10, 20)
    assert e.is_mtf is True
    assert e.is_mtf_interest is True
    assert e.debit_amount == Decimal("45.5")


def test_parse_trade_reads_documented_fields():
    row = {
        "tradeNumber": "100388805",
        "orderNumber": "25061300346219",
        "symbol": "NSE:SBIN-EQ",
        "side": 1,
        "product_type": "MTF",
        "traded_qty": 10,
        "trade_price": 500.0,
        "trade_value": 5000.0,
        "orderDateTime": "13-Jun-2025 20:05:38",
    }
    t = parse_trade(row, segment_type=1)
    assert t.trade_number == "100388805"
    assert t.symbol == "NSE:SBIN-EQ"
    assert t.traded_at == date(2025, 6, 13)
    assert is_mtf_trade(t.product_type) is True
    assert t.segment_type == 1


# --- merge_same_date — the equity/FNO split's own follow-on fix --------


def test_merge_same_date_sums_two_segment_rows_sharing_a_date():
    # found live 2026-10-24: a day with both equity and FNO activity stores
    # two FyersCharge rows sharing one trade_date (one per segment) — an
    # unfiltered ("all") read must not show them as two same-keyed rows.
    rows = [
        parse_daily_charge(
            {"trade_date": "2026-10-08", "brokerage": 20, "total": 229.05, "turnover": 0},
            segment_type=1,
        ),
        parse_daily_charge(
            {"trade_date": "2026-10-08", "brokerage": 280, "total": 340.9, "turnover": 4882},
            segment_type=2,
        ),
        parse_daily_charge(
            {"trade_date": "2026-10-09", "brokerage": 20, "total": 113.86, "turnover": 86950},
            segment_type=1,
        ),
    ]
    out = {c.trade_date: c for c in merge_same_date(rows)}
    assert len(out) == 2
    merged = out[date(2026, 10, 8)]
    assert merged.brokerage == Decimal("300")
    assert merged.total == Decimal("569.95")
    assert merged.turnover == Decimal("4882")
    assert merged.segment_type == 0
    # the single-row date passes through unchanged, same object
    assert out[date(2026, 10, 9)].brokerage == Decimal("20")


def test_merge_same_date_is_a_no_op_for_distinct_dates():
    rows = [
        parse_daily_charge({"trade_date": "2026-10-01", "total": 10}),
        parse_daily_charge({"trade_date": "2026-10-02", "total": 20}),
    ]
    out = merge_same_date(rows)
    assert len(out) == 2
    assert {c.trade_date for c in out} == {date(2026, 10, 1), date(2026, 10, 2)}


def test_merge_same_date_empty_input():
    assert merge_same_date([]) == []


# --- aggregate_by_month -------------------------------------------------


def test_aggregate_by_month_sums_every_field_and_counts_days():
    rows = [
        parse_daily_charge(
            {"trade_date": "2026-10-01", "brokerage": 10, "total": 10, "turnover": 1000}
        ),
        parse_daily_charge(
            {"trade_date": "2026-10-15", "brokerage": 20, "total": 20, "turnover": 2000}
        ),
        parse_daily_charge(
            {"trade_date": "2026-11-02", "brokerage": 5, "total": 5, "turnover": 500}
        ),
    ]
    out = {m.month: m for m in aggregate_by_month(rows)}
    assert set(out) == {"2026-10", "2026-11"}
    assert out["2026-10"].days == 2
    assert out["2026-10"].brokerage == Decimal("30")
    assert out["2026-10"].total == Decimal("30")
    assert out["2026-10"].turnover == Decimal("3000")
    assert out["2026-11"].days == 1
    assert out["2026-11"].brokerage == Decimal("5")


def test_aggregate_by_month_empty_input():
    assert aggregate_by_month([]) == []


# --- aggregate_by_symbol — the estimated allocation ---------------------


def test_aggregate_by_symbol_allocates_proportionally_by_trade_value():
    # one day, total charges 30; two symbols trading 7500 and 2500 (3:1) ->
    # 22.5 / 7.5 by hand.
    charges = [parse_daily_charge({"trade_date": "2026-10-20", "total": 30, "turnover": 10000})]
    trades = [
        parse_trade(
            {
                "tradeNumber": "1",
                "symbol": "NSE:A-EQ",
                "side": 1,
                "product_type": "CNC",
                "traded_qty": 1,
                "trade_price": 7500,
                "trade_value": 7500,
                "orderDateTime": "2026-10-20",
            },
            segment_type=1,
        ),
        parse_trade(
            {
                "tradeNumber": "2",
                "symbol": "NSE:B-EQ",
                "side": 1,
                "product_type": "MTF",
                "traded_qty": 1,
                "trade_price": 2500,
                "trade_value": 2500,
                "orderDateTime": "2026-10-20",
            },
            segment_type=1,
        ),
    ]
    out = aggregate_by_symbol(charges, trades)
    by_symbol = {s.symbol: s for s in out}
    assert by_symbol["NSE:A-EQ"].total_charges == Decimal("22.5")
    assert by_symbol["NSE:B-EQ"].total_charges == Decimal("7.5")
    assert all(s.estimated for s in out)
    # sorted descending by total_charges
    assert [s.symbol for s in out] == ["NSE:A-EQ", "NSE:B-EQ"]


def test_aggregate_by_symbol_trade_with_no_matching_charge_day_gets_zero():
    trades = [
        parse_trade(
            {
                "tradeNumber": "1",
                "symbol": "NSE:A-EQ",
                "side": 1,
                "product_type": "CNC",
                "traded_qty": 1,
                "trade_price": 100,
                "trade_value": 100,
                "orderDateTime": "2026-10-20",
            },
            segment_type=1,
        )
    ]
    out = aggregate_by_symbol([], trades)
    assert len(out) == 1
    assert out[0].symbol == "NSE:A-EQ"
    assert out[0].total_charges == Decimal("0")
    assert out[0].turnover == Decimal("100")


def test_aggregate_by_symbol_empty_input():
    assert aggregate_by_symbol([], []) == []


# --- mtf_interest_total --------------------------------------------------


def test_mtf_interest_total_nets_debit_minus_credit_interest_rows_only():
    entries = [
        parse_ledger_entry(
            {
                "date": "2026-10-01",
                "transaction_type": 5,
                "description": "MTF interest",
                "credit_amount": 0,
                "debit_amount": 40,
                "running_balance": 1000,
            }
        ),
        parse_ledger_entry(
            {
                "date": "2026-10-05",
                "transaction_type": 5,
                "description": "MTF interest reversal",
                "credit_amount": 10,
                "debit_amount": 0,
                "running_balance": 1010,
            }
        ),
        parse_ledger_entry(
            {
                "date": "2026-10-10",
                "transaction_type": 5,
                "description": "MTF margin utilised",
                "credit_amount": 0,
                "debit_amount": 500,
                "running_balance": 510,
            }
        ),
    ]
    # only the two "interest" rows count: 40 debit - 10 credit = 30; the
    # margin-utilised row is MTF but not interest, excluded entirely.
    assert mtf_interest_total(entries) == Decimal("30")


def test_mtf_interest_total_empty_input():
    assert mtf_interest_total([]) == Decimal("0")


# --- Realised P&L (owner — "add P/L and daya wise and stock wise") -----


def test_parse_realized_pnl_reads_the_documented_fields():
    # Fyers' own docs sample
    row = {
        "buy_qty": 10,
        "buy_rate": 252.5,
        "exch_id": 10,
        "exchange_name": "NSE",
        "is_symbol_active": True,
        "realized_pnl": 38.5,
        "symbol_name": "NSE:SILVERBEES-EQ",
        "seg_id": 10,
        "segment_name": "NSE_CASH",
        "sell_qty": 10,
        "sell_rate": 256.35,
    }
    p = parse_realized_pnl(row, close_date=date(2026, 10, 20), segment_type=1)
    assert p.close_date == date(2026, 10, 20)
    assert p.symbol == "NSE:SILVERBEES-EQ"
    assert p.segment_type == 1
    assert p.segment_name == "NSE_CASH"
    assert p.exchange_name == "NSE"
    assert p.buy_qty == 10 and p.sell_qty == 10
    assert p.realized_pnl == Decimal("38.5")


def test_aggregate_pnl_by_day_sums_across_symbols_same_day():
    rows = [
        parse_realized_pnl(
            {"symbol_name": "A", "realized_pnl": 100}, close_date=date(2026, 10, 8), segment_type=1
        ),
        parse_realized_pnl(
            {"symbol_name": "B", "realized_pnl": -40}, close_date=date(2026, 10, 8), segment_type=2
        ),
        parse_realized_pnl(
            {"symbol_name": "A", "realized_pnl": 20}, close_date=date(2026, 10, 9), segment_type=1
        ),
    ]
    out = {d.close_date: d for d in aggregate_pnl_by_day(rows)}
    assert out[date(2026, 10, 8)].realized_pnl == Decimal("60")
    assert out[date(2026, 10, 8)].n_closures == 2
    assert out[date(2026, 10, 9)].realized_pnl == Decimal("20")
    assert out[date(2026, 10, 9)].n_closures == 1


def test_aggregate_pnl_by_symbol_sums_across_days_sorted_descending():
    rows = [
        parse_realized_pnl(
            {"symbol_name": "A", "realized_pnl": 100}, close_date=date(2026, 10, 8), segment_type=1
        ),
        parse_realized_pnl(
            {"symbol_name": "A", "realized_pnl": -30}, close_date=date(2026, 10, 9), segment_type=1
        ),
        parse_realized_pnl(
            {"symbol_name": "B", "realized_pnl": 500}, close_date=date(2026, 10, 8), segment_type=2
        ),
    ]
    out = aggregate_pnl_by_symbol(rows)
    assert [s.symbol for s in out] == ["B", "A"]  # 500 > 70, descending
    by_symbol = {s.symbol: s for s in out}
    assert by_symbol["A"].realized_pnl == Decimal("70")
    assert by_symbol["A"].n_closures == 2
    assert by_symbol["B"].realized_pnl == Decimal("500")
    assert by_symbol["B"].n_closures == 1


def test_aggregate_pnl_empty_input():
    assert aggregate_pnl_by_day([]) == []
    assert aggregate_pnl_by_symbol([]) == []


# --- parse_open_position / estimate_position_breakeven — owner 2026-10-24:
# "P&L need equity wise ... need to show exact break even to get profit
# after mtf and charges ... every day count changes p/l and broker fee" ---


def test_parse_open_position_reads_documented_live_fields():
    row = {
        "symbol": "NSE:TATASTEEL-EQ",
        "productType": "MTF",
        "qty": 500,
        "buyAvg": 176.5,
        "buyVal": 88250,
        "ltp": 178.2,
        "unrealized_profit": 850,
    }
    p = parse_open_position(row)
    assert p.symbol == "NSE:TATASTEEL-EQ"
    assert p.product_type == "MTF"
    assert p.qty == 500
    assert p.buy_avg == Decimal("176.5")
    assert p.buy_val == Decimal("88250")
    assert p.ltp == Decimal("178.2")
    assert p.unrealized_pnl == Decimal("850")


def _mtf_position() -> OpenPosition:
    return OpenPosition(
        symbol="NSE:TATASTEEL-EQ",
        product_type="MTF",
        qty=500,
        buy_avg=Decimal("176.5"),
        buy_val=Decimal("88250"),
        ltp=Decimal("178.2"),
        unrealized_pnl=Decimal("850"),
    )


def test_estimate_position_breakeven_mtf_includes_interest_and_both_charges():
    be = estimate_position_breakeven(
        _mtf_position(),
        days_held=10,
        interest_rate_pct=Decimal("16.49"),
        charge_rate=Decimal("0.001"),
        funded_pct=Decimal("100"),
    )
    # hand-verified: entry 88.25, exit 89.1, interest 88250*0.1649*10/365
    assert be.estimated_entry_charges == Decimal("88.250")
    assert be.estimated_exit_charges == Decimal("89.1000")
    assert round(be.estimated_interest, 4) == Decimal("398.6966")
    assert round(be.breakeven_price, 4) == Decimal("177.6521")
    # breakeven sits above ltp (178.2) by this move -> negative "to breakeven" pct
    assert round(be.pct_move_to_breakeven, 4) == Decimal("-0.3075")
    assert be.days_held == 10
    assert be.unrealized_pnl == Decimal("850")  # passed through, exact


def test_estimate_position_breakeven_non_mtf_has_no_interest():
    cash_position = OpenPosition(
        symbol="NSE:TATASTEEL-EQ",
        product_type="CNC",
        qty=500,
        buy_avg=Decimal("176.5"),
        buy_val=Decimal("88250"),
        ltp=Decimal("178.2"),
        unrealized_pnl=Decimal("850"),
    )
    be = estimate_position_breakeven(
        cash_position,
        days_held=10,
        interest_rate_pct=Decimal("16.49"),
        charge_rate=Decimal("0.001"),
        funded_pct=Decimal("100"),
    )
    assert be.estimated_interest == Decimal("0")


def test_estimate_position_breakeven_mtf_with_no_days_held_skips_interest():
    # a freshly-opened position with no matching buy trade found to date it
    # from: interest can't be computed, so it's treated as zero rather than
    # guessed.
    be = estimate_position_breakeven(
        _mtf_position(),
        days_held=None,
        interest_rate_pct=Decimal("16.49"),
        charge_rate=Decimal("0.001"),
        funded_pct=Decimal("100"),
    )
    assert be.estimated_interest == Decimal("0")
    assert be.days_held is None


def test_estimate_position_breakeven_zero_qty_does_not_divide_by_zero():
    zero_position = OpenPosition(
        symbol="X",
        product_type="MTF",
        qty=0,
        buy_avg=Decimal("0"),
        buy_val=Decimal("0"),
        ltp=Decimal("100"),
        unrealized_pnl=Decimal("0"),
    )
    be = estimate_position_breakeven(
        zero_position,
        days_held=5,
        interest_rate_pct=Decimal("16.49"),
        charge_rate=Decimal("0.001"),
        funded_pct=Decimal("100"),
    )
    assert be.breakeven_price == Decimal("0")


# --- symbol_charge_components / component_mix / split_lump_charge — owner
# 2026-10-24: "EXECUTION CHARGES ... BREAKUP NEEDED" --------------------


def _charge_row(trade_date: str, **overrides) -> dict:
    row = {
        "trade_date": trade_date,
        "brokerage": "10",
        "transaction_charges": "5",
        "gst": "2",
        "ipft": "1",
        "sebi_toc": "1",
        "stamp_duty": "1",
        "stt": "10",
        "total": "30",
        "turnover": "10000",
    }
    row.update(overrides)
    return row


def _trade_row(symbol: str, trade_value: str, **overrides) -> dict:
    row = {
        "tradeNumber": f"T-{symbol}-{trade_value}",
        "orderNumber": "O1",
        "symbol": symbol,
        "side": 1,
        "product_type": "MTF",
        "traded_qty": 1,
        "trade_price": trade_value,
        "trade_value": trade_value,
        "orderDateTime": "2026-10-01",
    }
    row.update(overrides)
    return row


def test_symbol_charge_components_reallocates_real_components_by_value_share():
    charges = [parse_daily_charge(_charge_row("2026-10-01"), segment_type=1)]
    trades = [
        parse_trade(_trade_row("A", "6000"), segment_type=1),
        parse_trade(_trade_row("B", "4000"), segment_type=1),
    ]
    a = symbol_charge_components(charges, trades, "A")
    b = symbol_charge_components(charges, trades, "B")
    # A's share of that day's turnover is 6000/10000 = 0.6
    assert a.brokerage == Decimal("6")
    assert a.stt == Decimal("6")
    assert a.total == Decimal("18")
    # B's share is 0.4
    assert b.brokerage == Decimal("4")
    assert b.total == Decimal("12")
    # the two symbols' totals reconstruct the real day total exactly
    assert a.total + b.total == Decimal("30")


def test_symbol_charge_components_no_matching_day_is_all_zero():
    charges = [parse_daily_charge(_charge_row("2026-10-01"), segment_type=1)]
    trades = [parse_trade(_trade_row("A", "6000", orderDateTime="2026-10-02"), segment_type=1)]
    out = symbol_charge_components(charges, trades, "A")
    assert out.total == Decimal("0")


def test_component_mix_sums_each_field_across_merged_charges():
    charges = [
        parse_daily_charge(_charge_row("2026-10-01"), segment_type=1),
        parse_daily_charge(_charge_row("2026-10-02", brokerage="20", total="40"), segment_type=1),
    ]
    mix = component_mix(charges)
    assert mix.brokerage == Decimal("30")  # 10 + 20
    assert mix.total == Decimal("70")  # 30 + 40


def test_split_lump_charge_scales_proportionally_and_matches_lump_total():
    from app.fyers.charges import ChargeComponents

    mix = ChargeComponents(
        brokerage=Decimal("10"),
        transaction_charges=Decimal("0"),
        gst=Decimal("0"),
        ipft=Decimal("0"),
        sebi_toc=Decimal("0"),
        stamp_duty=Decimal("0"),
        stt=Decimal("20"),
        total=Decimal("30"),
    )
    out = split_lump_charge(mix, Decimal("15"))
    assert out.brokerage == Decimal("5")  # 10 * (15/30)
    assert out.stt == Decimal("10")  # 20 * (15/30)
    assert out.total == Decimal("15")  # exactly the lump, not the mix's own total


def test_split_lump_charge_zero_mix_returns_all_zero():
    from app.fyers.charges import ChargeComponents

    zero_mix = ChargeComponents(
        brokerage=Decimal("0"),
        transaction_charges=Decimal("0"),
        gst=Decimal("0"),
        ipft=Decimal("0"),
        sebi_toc=Decimal("0"),
        stamp_duty=Decimal("0"),
        stt=Decimal("0"),
        total=Decimal("0"),
    )
    out = split_lump_charge(zero_mix, Decimal("50"))
    assert out.total == Decimal("0")
    assert out.brokerage == Decimal("0")


# --- interest_accrual_ladder — owner: "INTEREST BREAKUP NEEDED" --------


def test_interest_accrual_ladder_matches_the_lump_formula_and_increases_daily():
    buy_val = Decimal("100000")
    rate = Decimal("16.49")
    days = 10
    ladder = interest_accrual_ladder(
        buy_val,
        days_held=days,
        interest_rate_pct=rate,
        funded_pct=Decimal("100"),
    )
    assert len(ladder) == days
    daily = buy_val * (rate / Decimal("100")) / Decimal("365")
    assert ladder[0].interest_for_day == daily
    assert ladder[-1].cumulative_interest == daily * days
    # the same total the lump estimate_position_breakeven formula produces
    lump = buy_val * (rate / Decimal("100")) * days / Decimal("365")
    assert ladder[-1].cumulative_interest == lump
    # strictly increasing cumulative total
    for i in range(1, len(ladder)):
        assert ladder[i].cumulative_interest > ladder[i - 1].cumulative_interest
        assert ladder[i].day == ladder[i - 1].day + 1


def test_interest_accrual_ladder_breakeven_price_drifts_up_with_cumulative_interest():
    # owner — "horizant day breakeven point day wise [line chart]": the
    # breakeven itself should rise day over day purely from accruing
    # interest, holding qty/entry/exit charges fixed.
    buy_val = Decimal("100000")
    qty = 1000
    rate = Decimal("16.49")
    entry_charges = Decimal("150")
    exit_charges = Decimal("160")
    ladder = interest_accrual_ladder(
        buy_val,
        days_held=5,
        interest_rate_pct=rate,
        funded_pct=Decimal("100"),
        qty=qty,
        entry_charges=entry_charges,
        exit_charges=exit_charges,
    )
    assert len(ladder) == 5
    for row in ladder:
        expected = (buy_val + entry_charges + row.cumulative_interest + exit_charges) / qty
        assert row.breakeven_price == expected
    # strictly increasing — more interest accrued each day -> higher breakeven
    for i in range(1, len(ladder)):
        assert ladder[i].breakeven_price > ladder[i - 1].breakeven_price


def test_interest_accrual_ladder_breakeven_price_is_zero_without_qty():
    # pre-existing callers that only ever wanted the interest figures
    # (qty defaults to 0) keep getting 0, not a crash.
    ladder = interest_accrual_ladder(
        Decimal("100000"), days_held=3, interest_rate_pct=Decimal("16.49")
    )
    assert all(row.breakeven_price == Decimal("0") for row in ladder)


def test_interest_accrual_ladder_zero_or_negative_days_is_empty():
    assert (
        interest_accrual_ladder(
            Decimal("100000"),
            days_held=0,
            interest_rate_pct=Decimal("16.49"),
            funded_pct=Decimal("100"),
        )
        == []
    )
    assert (
        interest_accrual_ladder(
            Decimal("100000"),
            days_held=-1,
            interest_rate_pct=Decimal("16.49"),
            funded_pct=Decimal("100"),
        )
        == []
    )


# --- build_payoff_ladder — owner: "pAY OFF GRAph ... NEEDED" -----------


def test_build_payoff_ladder_rows_are_internally_consistent():
    position = _mtf_position()  # qty 500, buy_avg 176.5, buy_val 88250, ltp 178.2
    days_held = 10
    rate = Decimal("16.49")
    charge_rate = Decimal("0.001")
    ladder = build_payoff_ladder(
        position,
        days_held=days_held,
        interest_rate_pct=rate,
        charge_rate=charge_rate,
        steps=5,
        funded_pct=Decimal("100"),
    )
    assert len(ladder) >= 5
    entry_charges = position.buy_val * charge_rate
    interest = position.buy_val * (rate / Decimal("100")) * days_held / Decimal("365")
    for row in ladder:
        assert row.exit_value == position.qty * row.price
        assert row.exit_charges == row.exit_value * charge_rate
        assert row.gross_pnl == row.exit_value - position.buy_val
        assert row.net_payoff == row.gross_pnl - entry_charges - interest - row.exit_charges


def test_build_payoff_ladder_includes_current_and_breakeven_rows_exactly():
    position = _mtf_position()
    days_held = 10
    rate = Decimal("16.49")
    charge_rate = Decimal("0.001")
    be = estimate_position_breakeven(
        position,
        days_held=days_held,
        interest_rate_pct=rate,
        charge_rate=charge_rate,
        funded_pct=Decimal("100"),
    )
    ladder = build_payoff_ladder(
        position,
        days_held=days_held,
        interest_rate_pct=rate,
        charge_rate=charge_rate,
        steps=5,
        funded_pct=Decimal("100"),
    )
    current_rows = [r for r in ladder if r.is_current]
    be_rows = [r for r in ladder if r.is_breakeven]
    assert len(current_rows) == 1 and current_rows[0].price == position.ltp
    assert len(be_rows) == 1 and be_rows[0].price == be.breakeven_price


def test_build_payoff_ladder_sorted_ascending_by_price():
    position = _mtf_position()
    ladder = build_payoff_ladder(
        position,
        days_held=10,
        interest_rate_pct=Decimal("16.49"),
        charge_rate=Decimal("0.001"),
        steps=7,
        funded_pct=Decimal("100"),
    )
    prices = [r.price for r in ladder]
    assert prices == sorted(prices)


def test_build_payoff_ladder_empty_for_non_positive_qty_or_ltp():
    zero_qty = OpenPosition(
        symbol="X",
        product_type="MTF",
        qty=0,
        buy_avg=Decimal("0"),
        buy_val=Decimal("0"),
        ltp=Decimal("100"),
        unrealized_pnl=Decimal("0"),
    )
    assert (
        build_payoff_ladder(
            zero_qty,
            days_held=5,
            interest_rate_pct=Decimal("16.49"),
            charge_rate=Decimal("0.001"),
            funded_pct=Decimal("100"),
        )
        == []
    )


# --- build_mtf_ladder / current_holding_since — owner: "I ENTERED
# DIFFERNT TIME AND UNLOADED DIFFERENT HOW ITS CALCULATED ?" then "I WANT
# TO TELL BUYING AND SELLING mtf LADDER" ---------------------------------


def _t(
    symbol: str, side: int, qty: int, price: str, traded_at: str, order_number: str | None = None
) -> Trade:
    p = Decimal(price)
    # a distinct order number per call by default, so each is its own
    # logical order unless a test explicitly shares one to simulate
    # several exchange fills of a single order
    default_order = f"O-{symbol}-{traded_at}-{side}-{qty}-{price}"
    return Trade(
        trade_number=f"T-{symbol}-{traded_at}-{side}-{qty}-{price}",
        order_number=order_number or default_order,
        symbol=symbol,
        side=side,
        product_type="MTF",
        traded_qty=qty,
        trade_price=p,
        trade_value=p * qty,
        traded_at=date.fromisoformat(traded_at),
        segment_type=1,
    )


def test_build_mtf_ladder_weights_multiple_buys_by_their_own_quantity():
    trades = [
        _t("A", 1, 100, "170", "2026-10-01"),
        _t("A", 1, 100, "180", "2026-10-08"),
    ]
    ladder = build_mtf_ladder(trades, "A")
    assert len(ladder) == 2
    assert ladder[0].running_qty == 100
    assert ladder[0].running_avg_cost == Decimal("170")
    # (100*170 + 100*180) / 200 = 175 — quantity-weighted, not the plain
    # earliest-buy price and not a simple two-entry average mistake either
    assert ladder[1].running_qty == 200
    assert ladder[1].running_avg_cost == Decimal("175")
    # held_since is set on the first buy from flat and carried forward,
    # not reset by the second buy
    assert ladder[0].held_since == date(2026, 10, 1)
    assert ladder[1].held_since == date(2026, 10, 1)


def test_build_mtf_ladder_sell_reduces_qty_without_changing_average_cost():
    trades = [
        _t("A", 1, 100, "170", "2026-10-01"),
        _t("A", -1, 40, "190", "2026-10-05"),
    ]
    ladder = build_mtf_ladder(trades, "A")
    assert ladder[1].running_qty == 60
    assert ladder[1].running_avg_cost == Decimal("170")  # unchanged by the sell
    assert ladder[1].held_since == date(2026, 10, 1)  # still holding, unchanged


def test_build_mtf_ladder_resets_held_since_after_a_full_exit_and_reentry():
    # the exact gap the owner flagged: a full round-trip followed by a
    # later, unrelated re-entry must NOT inherit the first entry's date.
    trades = [
        _t("A", 1, 100, "170", "2026-09-01"),  # opens
        _t("A", -1, 100, "175", "2026-09-10"),  # fully closes -> flat
        _t("A", 1, 50, "200", "2026-10-20"),  # re-enters
    ]
    ladder = build_mtf_ladder(trades, "A")
    assert ladder[1].running_qty == 0
    assert ladder[1].held_since is None
    assert ladder[2].running_qty == 50
    assert ladder[2].running_avg_cost == Decimal("200")
    assert ladder[2].held_since == date(2026, 10, 20)  # not 2026-09-01


def test_build_mtf_ladder_only_includes_the_requested_symbol():
    trades = [
        _t("A", 1, 100, "170", "2026-10-01"),
        _t("B", 1, 50, "50", "2026-10-02"),
    ]
    ladder = build_mtf_ladder(trades, "A")
    assert len(ladder) == 1
    assert ladder[0].qty == 100  # the "A" trade only, not "B"'s


def test_current_holding_since_reads_the_last_rows_held_since():
    trades = [
        _t("A", 1, 100, "170", "2026-09-01"),
        _t("A", -1, 100, "175", "2026-09-10"),
        _t("A", 1, 50, "200", "2026-10-20"),
    ]
    assert current_holding_since(build_mtf_ladder(trades, "A")) == date(2026, 10, 20)


def test_current_holding_since_none_when_flat_or_empty():
    flat_trades = [
        _t("A", 1, 100, "170", "2026-09-01"),
        _t("A", -1, 100, "175", "2026-09-10"),
    ]
    assert current_holding_since(build_mtf_ladder(flat_trades, "A")) is None
    assert current_holding_since([]) is None


# --- group_fills_by_order / build_mtf_ladder's own use of it — owner:
# "I EXECUTED ONE BUT ITS SPILITTED 7" --------------------------------


def test_group_fills_by_order_collapses_same_order_fills_with_weighted_average():
    # the exact live shape confirmed against the real account: one order,
    # several partial fills, same price here but the weighting must still
    # hold even if they didn't match.
    fills = [
        _t("A", 1, 400, "172.51", "2026-10-08", order_number="ORD1"),
        _t("A", 1, 300, "172.51", "2026-10-08", order_number="ORD1"),
        _t("A", 1, 300, "172.51", "2026-10-08", order_number="ORD1"),
    ]
    orders = group_fills_by_order(fills)
    assert len(orders) == 1
    o = orders[0]
    assert o.qty == 1000
    assert o.avg_price == Decimal("172.51")
    assert o.fill_count == 3
    assert o.value == Decimal("172510")


def test_group_fills_by_order_weights_differing_fill_prices_correctly():
    fills = [
        _t("A", 1, 100, "170", "2026-10-08", order_number="ORD1"),
        _t("A", 1, 100, "180", "2026-10-08", order_number="ORD1"),
    ]
    orders = group_fills_by_order(fills)
    assert len(orders) == 1
    # (100*170 + 100*180) / 200 = 175
    assert orders[0].avg_price == Decimal("175")
    assert orders[0].qty == 200


def test_group_fills_by_order_keeps_distinct_orders_separate():
    fills = [
        _t("A", 1, 100, "170", "2026-10-01", order_number="ORD1"),
        _t("A", 1, 100, "180", "2026-10-08", order_number="ORD2"),
    ]
    orders = group_fills_by_order(fills)
    assert len(orders) == 2
    assert all(o.fill_count == 1 for o in orders)


def test_group_fills_by_order_passes_through_a_single_fill_order_unchanged():
    fills = [_t("A", 1, 100, "170", "2026-10-01", order_number="ORD1")]
    orders = group_fills_by_order(fills)
    assert len(orders) == 1
    assert orders[0].qty == 100
    assert orders[0].avg_price == Decimal("170")
    assert orders[0].fill_count == 1


def test_build_mtf_ladder_collapses_split_fills_into_one_order_row():
    # the live-confirmed scenario: one order for 1000 shares, executed in
    # 7 exchange fills, all the same price and day — must appear as ONE
    # ladder row, not seven.
    fills = [
        _t("A", 1, 408, "172.51", "2026-10-08", order_number="ORD1"),
        _t("A", 1, 80, "172.51", "2026-10-08", order_number="ORD1"),
        _t("A", 1, 150, "172.51", "2026-10-08", order_number="ORD1"),
        _t("A", 1, 9, "172.51", "2026-10-08", order_number="ORD1"),
        _t("A", 1, 23, "172.51", "2026-10-08", order_number="ORD1"),
        _t("A", 1, 309, "172.51", "2026-10-08", order_number="ORD1"),
        _t("A", 1, 21, "172.51", "2026-10-08", order_number="ORD1"),
    ]
    ladder = build_mtf_ladder(fills, "A")
    assert len(ladder) == 1
    assert ladder[0].qty == 1000
    assert ladder[0].fill_count == 7
    assert ladder[0].running_qty == 1000
    assert ladder[0].running_avg_cost == Decimal("172.51")


def test_build_mtf_ladder_fill_count_is_one_for_an_unsplit_order():
    ladder = build_mtf_ladder([_t("A", 1, 100, "170", "2026-10-01")], "A")
    assert ladder[0].fill_count == 1


# --- build_order_pnl_ladder — owner, pasting a mock table: "Buy/Sell
# Charges / MTF Charges / MTF interest / P/L / Un Relaized" per order,
# resolved via AskUserQuestion to FIFO matching + this order's own real
# reallocated charges ------------------------------------------------


def test_build_order_pnl_ladder_fifo_matches_two_lots_against_one_sell():
    # O1: BUY 100 @ 100 (2026-10-01); O2: BUY 100 @ 120 (2026-10-05);
    # O3: SELL 150 @ 130 (2026-10-10) — FIFO consumes all of O1 (100) then
    # 50 of O2, leaving O2 with 50 still open.
    trades = [
        _t("A", 1, 100, "100", "2026-10-01", order_number="O1"),
        _t("A", 1, 100, "120", "2026-10-05", order_number="O2"),
        _t("A", -1, 150, "130", "2026-10-10", order_number="O3"),
    ]
    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("140"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("100"),
    )
    by_order = {r.order_number: r for r in rows}
    o1, o2, o3 = by_order["O1"], by_order["O2"], by_order["O3"]

    # O1 fully closed: no open qty, no unrealised, all its 100 units
    # were matched into O3's sell
    assert o1.open_qty == 0
    assert o1.unrealized_pnl == Decimal("0")
    assert o1.exit_charges_estimate == Decimal("0")

    # O2 has 50 still open: unrealised on just that 50, not the original 100
    assert o2.open_qty == 50
    assert o2.unrealized_pnl == (Decimal("140") - Decimal("120")) * 50  # 1000

    # O3's realised P/L sums both FIFO chunks: (130-100)*100 + (130-120)*50
    assert o3.realized_pnl == Decimal("100") * (Decimal("130") - Decimal("100")) + Decimal("50") * (
        Decimal("130") - Decimal("120")
    )
    assert o3.realized_pnl == Decimal("3500")

    # interest: O1's one chunk (100 units, 9 days, held 2026-10-01->10-10);
    # O2's two chunks — 50 closed after 5 days, 50 still open after 15 days
    rate = Decimal("10") / Decimal("100")
    o1_expected_interest = (Decimal("100") * Decimal("100")) * rate * Decimal("9") / Decimal("365")
    o2_closed_interest = (Decimal("50") * Decimal("120")) * rate * Decimal("5") / Decimal("365")
    o2_open_interest = (Decimal("50") * Decimal("120")) * rate * Decimal("15") / Decimal("365")
    assert o1.interest == o1_expected_interest
    assert o2.interest == o2_closed_interest + o2_open_interest
    # the sell row shows the interest cost of the funding it closed out —
    # the same two chunks, as an informational duplicate, not summed into
    # any account-wide total
    #
    # owner, pasting their own hand-built reconstruction — "whats the
    # issue": `interest_unique_to_this_row` is each row's own non-
    # overlapping share — O1 (fully closed) contributes nothing unique
    # (its whole chunk is already captured by O3's sell row); O2's
    # unique share is only its still-open 50 units, not the closed 50
    # already captured by O3; O3 (a sell) is always its own full
    # `interest`, never duplicated elsewhere. Summing this field across
    # all three rows gives the symbol's true total interest cost with
    # no double-counting — exactly O1's + O2's own full lot interest.
    assert o1.interest_unique_to_this_row == Decimal("0")
    assert o2.interest_unique_to_this_row == o2_open_interest
    assert o3.interest_unique_to_this_row == o3.interest
    true_total = (
        o1.interest_unique_to_this_row
        + o2.interest_unique_to_this_row
        + o3.interest_unique_to_this_row
    )
    assert true_total == o1_expected_interest + o2.interest
    assert o3.interest == o1_expected_interest + o2_closed_interest

    # owner, pasting a real Order P/L ladder row — "elaborate detail
    # button 14 15 16 like MTF brokerage charges ... each day wise ...
    # fund borrows": `interest_ladder` breaks each BUY row's own `interest`
    # lump sum into one row per calendar day. O1 is fully closed after
    # exactly 9 days (2026-10-01 -> 2026-10-10), all of it open the whole
    # time (nothing partially closed it along the way).
    o1_ladder = o1.interest_ladder
    assert len(o1_ladder) == 9
    assert o1_ladder[0].day_date == date(2026, 10, 2)
    assert o1_ladder[-1].day_date == date(2026, 10, 10)
    assert all(r.open_qty == 100 for r in o1_ladder)
    assert o1_ladder[-1].cumulative_interest == o1.interest

    # O2's own 100 units step down to 50 the day *after* O3 closes 50 of
    # them (2026-10-10) — its own open qty is still the full 100 on the
    # closure day itself, same day-count convention `lot_interest` already
    # uses — then 50 for the rest of the way through `today` (2026-10-20).
    o2_ladder = o2.interest_ladder
    assert len(o2_ladder) == 15  # 2026-10-06 .. 2026-10-20
    assert o2_ladder[0].day_date == date(2026, 10, 6)
    assert o2_ladder[-1].day_date == date(2026, 10, 20)
    assert [r.open_qty for r in o2_ladder[:5]] == [100] * 5  # 10-06..10-10
    assert [r.open_qty for r in o2_ladder[5:]] == [50] * 10  # 10-11..10-20
    assert o2_ladder[-1].cumulative_interest == o2.interest

    # O3 is a SELL — it has no lot of its own to break down day by day
    assert o3.interest_ladder == ()


# --- build_lot_interest_ladder — owner, pasting a real Order P/L ladder
# row: "elaborate detail button 14 15 16 like MTF brokerage charges ...
# each day wise ... fund borrows" --------------------------------------


def _buy_order(qty: int, price: str, traded_at: str, product: str = "MTF") -> GroupedOrder:
    return GroupedOrder(
        order_number="B1",
        symbol="A",
        side=1,
        product_type=product,
        traded_at=date.fromisoformat(traded_at),
        qty=qty,
        avg_price=Decimal(price),
        value=Decimal(price) * qty,
        fill_count=1,
        is_manual=False,
    )


def test_build_lot_interest_ladder_non_mtf_order_is_empty():
    rows = build_lot_interest_ladder(
        _buy_order(100, "100", "2026-10-01", product="CNC"),
        [],
        today=date(2026, 10, 20),
        interest_rate_pct=Decimal("16.49"),
        funded_pct=Decimal("100"),
    )
    assert rows == []


def test_build_lot_interest_ladder_fully_open_runs_through_today():
    rows = build_lot_interest_ladder(
        _buy_order(100, "100", "2026-10-01"),
        [],
        today=date(2026, 10, 5),
        interest_rate_pct=Decimal("10"),
        funded_pct=Decimal("100"),
    )
    assert [r.day_date for r in rows] == [
        date(2026, 10, 2),
        date(2026, 10, 3),
        date(2026, 10, 4),
        date(2026, 10, 5),
    ]
    assert all(r.open_qty == 100 for r in rows)
    # 100 * 10% / 365 per day — simple daily interest, not compounding
    daily = Decimal("100") * Decimal("100") * Decimal("0.10") / Decimal("365")
    assert rows[0].daily_interest == daily
    assert rows[-1].cumulative_interest == daily * 4


def test_build_lot_interest_ladder_bought_and_closed_same_day_is_empty():
    rows = build_lot_interest_ladder(
        _buy_order(100, "100", "2026-10-01"),
        [(date(2026, 10, 1), 100)],
        today=date(2026, 10, 20),
        interest_rate_pct=Decimal("10"),
        funded_pct=Decimal("100"),
    )
    assert rows == []


def test_build_lot_interest_ladder_multiple_partial_closures_step_down_in_order():
    # 1000 bought on day 0; 500 closed on day 5; the remaining 500 closed
    # on day 8 — qty should step 1000 -> 500 -> 0 the day *after* each
    # closure, never early and never late.
    rows = build_lot_interest_ladder(
        _buy_order(1000, "100", "2026-10-01"),
        [(date(2026, 10, 9), 500), (date(2026, 10, 6), 500)],  # given out of order
        today=date(2026, 10, 20),
        interest_rate_pct=Decimal("10"),
        funded_pct=Decimal("100"),
    )
    by_date = {r.day_date: r.open_qty for r in rows}
    assert by_date[date(2026, 10, 5)] == 1000
    assert by_date[date(2026, 10, 6)] == 1000  # the closure day itself still counts in full
    assert by_date[date(2026, 10, 7)] == 500
    assert by_date[date(2026, 10, 9)] == 500
    assert rows[-1].day_date == date(2026, 10, 9)  # fully closed — stops there, not at `today`
    assert len(rows) == 8  # 2026-10-02 .. 2026-10-09


def test_build_order_pnl_ladder_charges_use_this_orders_own_day_value_share():
    charges = [
        parse_daily_charge(_charge_row("2026-10-01", total="100"), segment_type=1),
    ]
    trades = [
        _t("A", 1, 600, "10", "2026-10-01", order_number="O1"),  # value 6000
        _t("B", 1, 400, "10", "2026-10-01", order_number="O2"),  # value 4000, other symbol
    ]
    rows, _ = build_order_pnl_ladder(
        charges,
        trades,
        "A",
        ltp=Decimal("10"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("100"),
    )
    # A's order gets 6000/10000 = 60% of that day's real 100 total charge
    assert rows[0].charges == Decimal("60")


def test_build_order_pnl_ladder_non_mtf_product_accrues_no_interest():
    trades = [
        parse_trade(
            {
                "tradeNumber": "T1",
                "orderNumber": "O1",
                "symbol": "A",
                "side": 1,
                "product_type": "CNC",
                "traded_qty": 100,
                "trade_price": "100",
                "trade_value": "10000",
                "orderDateTime": "2026-10-01",
            },
            segment_type=1,
        )
    ]
    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("120"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("100"),
    )
    assert rows[0].interest == Decimal("0")
    assert rows[0].unrealized_pnl == Decimal("2000")  # still gets unrealised P/L


def test_build_order_pnl_ladder_sell_exceeding_known_buy_history_does_not_crash():
    trades = [_t("A", -1, 50, "100", "2026-10-01", order_number="O1")]
    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("100"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("100"),
    )
    assert rows[0].realized_pnl == Decimal("0")  # nothing to match against


def test_build_order_pnl_ladder_exit_charges_estimate_uses_open_qty_and_ltp():
    trades = [_t("A", 1, 100, "100", "2026-10-01", order_number="O1")]
    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("150"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0.01"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("100"),
    )
    assert rows[0].exit_charges_estimate == Decimal("100") * Decimal("150") * Decimal("0.01")


def test_build_order_pnl_ladder_exit_charges_estimate_scales_by_funded_pct_for_mtf():
    # owner 2026-10-28 — "no need to calculate whole amount, calculate
    # 72% of amount in equity also": this column is named *MTF* charges,
    # so it scopes to the MTF-funded share, same as interest already does.
    trades = [_t("A", 1, 100, "100", "2026-10-01", order_number="O1")]
    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("150"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0.01"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("72.5"),
    )
    assert rows[0].exit_charges_estimate == Decimal("100") * Decimal("150") * Decimal(
        "0.725"
    ) * Decimal("0.01")


def test_build_order_pnl_ladder_exit_charges_estimate_stays_full_value_for_non_mtf():
    # a CNC (non-MTF) order has no borrowed share at all, so its exit
    # estimate keeps the full-value basis regardless of funded_pct.
    cnc_trade = Trade(
        trade_number="T-cnc",
        order_number="O-cnc",
        symbol="A",
        side=1,
        product_type="CNC",
        traded_qty=100,
        trade_price=Decimal("100"),
        trade_value=Decimal("10000"),
        traded_at=date(2026, 10, 1),
        segment_type=1,
    )
    rows, _ = build_order_pnl_ladder(
        [],
        [cnc_trade],
        "A",
        ltp=Decimal("150"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0.01"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("72.5"),
    )
    assert rows[0].exit_charges_estimate == Decimal("100") * Decimal("150") * Decimal("0.01")


def test_build_order_pnl_ladder_per_day_interest_is_a_one_day_slice():
    # owner — pasted a mock with a "Per day intetest" column: today's own
    # going-forward daily rate on the still-open qty, separate from the
    # cumulative `interest` total.
    trades = [_t("A", 1, 100, "100", "2026-10-01", order_number="O1")]
    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("150"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("100"),
    )
    expected = (Decimal("100") * Decimal("100")) * (Decimal("10") / Decimal("100")) / Decimal("365")
    assert rows[0].per_day_interest == expected
    # a fully-closed buy (nothing open) has no ongoing daily cost
    closed_trades = [
        _t("A", 1, 100, "100", "2026-10-01", order_number="O1"),
        _t("A", -1, 100, "110", "2026-10-05", order_number="O2"),
    ]
    closed_rows, _ = build_order_pnl_ladder(
        [],
        closed_trades,
        "A",
        ltp=Decimal("150"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("100"),
    )
    by_order = {r.order_number: r for r in closed_rows}
    assert by_order["O1"].per_day_interest == Decimal("0")
    assert by_order["O2"].per_day_interest == Decimal("0")  # sell rows never get one


def test_build_order_pnl_ladder_per_day_interest_zero_for_non_mtf():
    trades = [
        parse_trade(
            {
                "tradeNumber": "T1",
                "orderNumber": "O1",
                "symbol": "A",
                "side": 1,
                "product_type": "CNC",
                "traded_qty": 100,
                "trade_price": "100",
                "trade_value": "10000",
                "orderDateTime": "2026-10-01",
            },
            segment_type=1,
        )
    ]
    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("150"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("100"),
    )
    assert rows[0].per_day_interest == Decimal("0")


# --- parse_manual_trade_leg / manual trades in build_order_pnl_ladder —
# owner: "Today sold tata stell not reflecting" then "yes then only
# average will work out" (Fyers' Trade History lags real fills) --------


def test_parse_manual_trade_leg_builds_a_synthetic_mtf_trade():
    leg = {"traded_at": "2026-10-26", "side": "SELL", "qty": 500, "price": "70.62"}
    t = parse_manual_trade_leg(leg, symbol="NSE:NHPC-EQ", segment_type=1, index=0)
    assert t.symbol == "NSE:NHPC-EQ"
    assert t.side == -1
    assert t.traded_qty == 500
    assert t.trade_price == Decimal("70.62")
    assert t.trade_value == Decimal("70.62") * 500
    assert t.traded_at == date(2026, 10, 26)
    assert t.product_type == "MTF"
    assert t.is_manual is True


def test_parse_manual_trade_leg_side_is_case_insensitive():
    buy = parse_manual_trade_leg(
        {"traded_at": "2026-10-01", "side": "buy", "qty": 1, "price": "1"},
        symbol="A",
        segment_type=1,
        index=0,
    )
    assert buy.side == 1
    sell = parse_manual_trade_leg(
        {"traded_at": "2026-10-01", "side": "sell", "qty": 1, "price": "1"},
        symbol="A",
        segment_type=1,
        index=1,
    )
    assert sell.side == -1


def test_build_order_pnl_ladder_manual_leg_participates_in_fifo_matching():
    real_buy = _t("A", 1, 500, "71.07", "2026-10-19", order_number="REAL1")
    manual_sell = parse_manual_trade_leg(
        {"traded_at": "2026-10-26", "side": "SELL", "qty": 500, "price": "70.62"},
        symbol="A",
        segment_type=1,
        index=0,
    )
    rows, _ = build_order_pnl_ladder(
        [],
        [real_buy, manual_sell],
        "A",
        ltp=Decimal("70.62"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0.001"),
        today=date(2026, 10, 26),
        funded_pct=Decimal("100"),
    )
    by_order = {r.order_number: r for r in rows}
    real_row = by_order["REAL1"]
    manual_row = next(r for r in rows if r.is_manual)

    assert real_row.open_qty == 0  # fully matched by the manual sell
    assert manual_row.realized_pnl == (Decimal("70.62") - Decimal("71.07")) * 500
    assert manual_row.is_manual is True
    assert manual_row.charges == Decimal("0")  # no real Charges Report row for it yet


def test_build_order_pnl_ladder_manual_leg_does_not_dilute_real_orders_charge_share():
    charges = [parse_daily_charge(_charge_row("2026-10-08", total="100"), segment_type=1)]
    # real order A: value 6000 on 2026-10-08 (the only REAL trade that day)
    real_order = _t("A", 1, 600, "10", "2026-10-08", order_number="REAL1")
    # a huge manual leg dropped on the SAME day for a different symbol
    # must not inflate that day's value_by_date and dilute A's own share
    manual_leg = parse_manual_trade_leg(
        {"traded_at": "2026-10-08", "side": "BUY", "qty": 999999, "price": "1"},
        symbol="B",
        segment_type=1,
        index=0,
    )
    rows, _ = build_order_pnl_ladder(
        charges,
        [real_order, manual_leg],
        "A",
        ltp=Decimal("10"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 20),
        funded_pct=Decimal("100"),
    )
    real_row = next(r for r in rows if not r.is_manual)
    assert real_row.charges == Decimal("100")  # still the full day total, undiluted


# --- same-calendar-date order sequencing — a real bug found live (two
# real NHPC sells both landed on 2026-10-21; traded_at is date-only, our
# DB column is Date not DateTime, so nothing preserves which one was
# actually first) -------------------------------------------------------


def test_group_fills_by_order_breaks_same_date_ties_by_order_number():
    first_order = _t("A", -1, 1000, "72.02", "2026-10-21", order_number="26102100024603")
    second_order = _t("A", -1, 500, "72.65", "2026-10-21", order_number="26102100025828")
    # passed in reverse to prove the fix doesn't just rely on input order
    orders = group_fills_by_order([second_order, first_order])
    assert [o.order_number for o in orders] == ["26102100024603", "26102100025828"]


def test_group_fills_by_order_manual_order_sorts_last_within_its_date():
    real = _t("A", 1, 100, "70", "2026-10-26", order_number="26102600099999")
    manual = parse_manual_trade_leg(
        {"traded_at": "2026-10-26", "side": "SELL", "qty": 100, "price": "71"},
        symbol="A",
        segment_type=1,
        index=0,
    )
    orders = group_fills_by_order([manual, real])
    assert [o.is_manual for o in orders] == [False, True]


def test_build_order_pnl_ladder_same_date_orders_fifo_match_by_chronological_order_number():
    # real-data-shaped regression (NHPC, 2026-10-21): two sells on the
    # SAME date must FIFO in their real chronological order (by
    # order_number), not whatever order they happen to appear in the
    # input list.
    buy1 = _t("A", 1, 1000, "73.15", "2026-10-14", order_number="26101400323355")
    buy2 = _t("A", 1, 1000, "71.07", "2026-10-19", order_number="26101900134264")
    sell_first = _t("A", -1, 1000, "72.02", "2026-10-21", order_number="26102100024603")
    sell_second = _t("A", -1, 500, "72.65", "2026-10-21", order_number="26102100025828")
    # deliberately pass the two same-day sells in reverse order
    trades = [buy1, buy2, sell_second, sell_first]
    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("70"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 26),
        funded_pct=Decimal("100"),
    )
    by_order = {r.order_number: r for r in rows}
    # sell_first (72.02) must close the OLDEST lot (73.15) -> a loss
    assert by_order["26102100024603"].realized_pnl == (Decimal("72.02") - Decimal("73.15")) * 1000
    # sell_second (72.65) must close part of the NEXT lot (71.07) -> a profit
    assert by_order["26102100025828"].realized_pnl == (Decimal("72.65") - Decimal("71.07")) * 500


# --- manual_pairs override — owner, pasting the ladder's own real NHPC
# output: "i want to pair this 71.07-72.02 to match" ----------------------


def test_parse_manual_pair_coerces_order_numbers_to_strings_and_qty_to_int_or_none():
    p = parse_manual_pair({"buy_order_number": 123, "sell_order_number": 456, "qty": "500"})
    assert p.buy_order_number == "123"
    assert p.sell_order_number == "456"
    assert p.qty == 500
    p2 = parse_manual_pair({"buy_order_number": "A", "sell_order_number": "B"})
    assert p2.qty is None


def test_build_order_pnl_ladder_manual_pair_overrides_which_lot_a_sell_closes():
    # the owner's own real NHPC shape: two open buy lots (73.15 older,
    # 71.07 newer), then two same-day sells. Default FIFO closes 72.02
    # against the OLDER 73.15 lot; the owner wants 72.02 pinned to the
    # NEWER 71.07 lot instead.
    buy1 = _t("A", 1, 1000, "73.15", "2026-10-14", order_number="BUY_73_15")
    buy2 = _t("A", 1, 1000, "71.07", "2026-10-19", order_number="BUY_71_07")
    sell1 = _t("A", -1, 1000, "72.02", "2026-10-21", order_number="SELL_72_02")
    sell2 = _t("A", -1, 500, "72.65", "2026-10-21", order_number="SELL_72_65")
    trades = [buy1, buy2, sell1, sell2]

    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("70"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 26),
        manual_pairs=[
            parse_manual_pair({"buy_order_number": "BUY_71_07", "sell_order_number": "SELL_72_02"})
        ],
        funded_pct=Decimal("100"),
    )
    by_order = {r.order_number: r for r in rows}

    # pinned pair: SELL_72_02 fully closes BUY_71_07 (1000 == 1000), a profit
    assert by_order["SELL_72_02"].realized_pnl == (Decimal("72.02") - Decimal("71.07")) * 1000
    assert by_order["BUY_71_07"].open_qty == 0
    assert by_order["SELL_72_02"].manual_pair_applied is True
    assert by_order["BUY_71_07"].manual_pair_applied is True

    # BUY_71_07's lot is now fully spoken for, so SELL_72_65 falls through
    # to ordinary FIFO against the only lot left open: BUY_73_15
    assert by_order["SELL_72_65"].realized_pnl == (Decimal("72.65") - Decimal("73.15")) * 500
    assert by_order["SELL_72_65"].manual_pair_applied is False
    assert by_order["BUY_73_15"].open_qty == 500  # 1000 - 500 matched to SELL_72_65
    assert by_order["BUY_73_15"].manual_pair_applied is False


def test_build_order_pnl_ladder_manual_pair_partial_qty_leaves_remainder_to_fifo():
    buy1 = _t("A", 1, 1000, "73.15", "2026-10-14", order_number="BUY_73_15")
    buy2 = _t("A", 1, 1000, "71.07", "2026-10-19", order_number="BUY_71_07")
    sell1 = _t("A", -1, 1000, "72.02", "2026-10-21", order_number="SELL_72_02")
    trades = [buy1, buy2, sell1]

    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("70"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 26),
        manual_pairs=[
            parse_manual_pair(
                {"buy_order_number": "BUY_71_07", "sell_order_number": "SELL_72_02", "qty": 600}
            )
        ],
        funded_pct=Decimal("100"),
    )
    by_order = {r.order_number: r for r in rows}

    # 600 pinned to BUY_71_07, the remaining 400 of the sell falls through
    # to FIFO against the oldest lot, BUY_73_15
    expected = (Decimal("72.02") - Decimal("71.07")) * 600 + (
        Decimal("72.02") - Decimal("73.15")
    ) * 400
    assert by_order["SELL_72_02"].realized_pnl == expected
    assert by_order["BUY_71_07"].open_qty == 400  # 1000 - 600
    assert by_order["BUY_73_15"].open_qty == 600  # 1000 - 400


def test_build_order_pnl_ladder_manual_pair_naming_an_unknown_buy_order_is_skipped():
    # a pin naming a buy order that doesn't exist (or is already fully
    # closed) falls straight through to ordinary FIFO, same as if no
    # manual_pairs had been given at all — not an error.
    buy1 = _t("A", 1, 1000, "100", "2026-10-01", order_number="BUY1")
    sell1 = _t("A", -1, 1000, "110", "2026-10-10", order_number="SELL1")
    trades = [buy1, sell1]

    rows, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("100"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 26),
        manual_pairs=[
            parse_manual_pair({"buy_order_number": "DOES_NOT_EXIST", "sell_order_number": "SELL1"})
        ],
        funded_pct=Decimal("100"),
    )
    by_order = {r.order_number: r for r in rows}
    assert by_order["SELL1"].realized_pnl == (Decimal("110") - Decimal("100")) * 1000
    assert by_order["SELL1"].manual_pair_applied is False
    assert by_order["BUY1"].manual_pair_applied is False


def test_build_order_pnl_ladder_manual_pair_applied_is_false_by_default():
    rows, _ = build_order_pnl_ladder(
        [],
        [
            _t("A", 1, 100, "100", "2026-10-01", order_number="B1"),
            _t("A", -1, 100, "110", "2026-10-05", order_number="S1"),
        ],
        "A",
        ltp=Decimal("100"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 10),
        funded_pct=Decimal("100"),
    )
    assert all(r.manual_pair_applied is False for r in rows)


def test_build_order_pnl_ladder_applied_pairs_reports_qty_matched_in_input_order():
    buy1 = _t("A", 1, 1000, "73.15", "2026-10-14", order_number="BUY_73_15")
    buy2 = _t("A", 1, 1000, "71.07", "2026-10-19", order_number="BUY_71_07")
    sell1 = _t("A", -1, 1000, "72.02", "2026-10-21", order_number="SELL_72_02")
    trades = [buy1, buy2, sell1]

    pair_full = parse_manual_pair(
        {"buy_order_number": "BUY_71_07", "sell_order_number": "SELL_72_02"}
    )
    pair_unknown = parse_manual_pair(
        {"buy_order_number": "DOES_NOT_EXIST", "sell_order_number": "SELL_72_02"}
    )
    _, applied = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("70"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 26),
        manual_pairs=[pair_full, pair_unknown],
        funded_pct=Decimal("100"),
    )
    assert len(applied) == 2
    # same order as the input list
    assert applied[0] == AppliedManualPair(
        buy_order_number="BUY_71_07",
        sell_order_number="SELL_72_02",
        qty_requested=None,
        qty_matched=1000,
    )
    # the sell's whole qty was already consumed by the first pair, so the
    # second (naming an unknown buy) reports zero matched, not an error
    assert applied[1] == AppliedManualPair(
        buy_order_number="DOES_NOT_EXIST",
        sell_order_number="SELL_72_02",
        qty_requested=None,
        qty_matched=0,
    )


def test_build_order_pnl_ladder_applied_pairs_reports_partial_qty_matched():
    buy1 = _t("A", 1, 100, "100", "2026-10-01", order_number="BUY1")
    sell1 = _t("A", -1, 100, "110", "2026-10-10", order_number="SELL1")
    trades = [buy1, sell1]

    # ask for more than the lot/sell actually has (50) -> matched is capped,
    # not the requested amount
    pair = parse_manual_pair({"buy_order_number": "BUY1", "sell_order_number": "SELL1", "qty": 999})
    _, applied = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("100"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 26),
        manual_pairs=[pair],
        funded_pct=Decimal("100"),
    )
    assert applied[0].qty_requested == 999
    assert applied[0].qty_matched == 100


# --- MTF-funded basis — owner 2026-10-27, pasting Fyers' own "interest is
# calculated on the amount borrowed, not the total trade value" rule, then
# confirming the real split: Fyers funds 70%, the owner's own margin is the
# remaining 30% ("actual value 70% 30% my own amount") -------------------


def test_default_mtf_funded_pct_is_0725():
    assert DEFAULT_MTF_FUNDED_PCT == Decimal("72.5")


def test_estimate_position_breakeven_default_funded_pct_scales_interest_by_070():
    full = estimate_position_breakeven(
        _mtf_position(),
        days_held=10,
        interest_rate_pct=Decimal("16.49"),
        charge_rate=Decimal("0.001"),
        funded_pct=Decimal("100"),
    )
    default = estimate_position_breakeven(
        _mtf_position(),
        days_held=10,
        interest_rate_pct=Decimal("16.49"),
        charge_rate=Decimal("0.001"),
    )
    assert default.funded_pct == DEFAULT_MTF_FUNDED_PCT
    assert round(default.estimated_interest, 8) == round(
        full.estimated_interest * Decimal("0.725"), 8
    )


def test_interest_accrual_ladder_default_funded_pct_scales_daily_interest_by_070():
    full = interest_accrual_ladder(
        Decimal("100000"),
        days_held=5,
        interest_rate_pct=Decimal("16.49"),
        funded_pct=Decimal("100"),
    )
    default = interest_accrual_ladder(
        Decimal("100000"), days_held=5, interest_rate_pct=Decimal("16.49")
    )
    assert round(default[0].interest_for_day, 8) == round(
        full[0].interest_for_day * Decimal("0.725"), 8
    )


def test_build_payoff_ladder_default_funded_pct_scales_interest_by_070():
    # charge_rate=0 isolates interest alone in net_payoff = gross_pnl -
    # entry_charges(=0) - interest - exit_charges(=0 at charge_rate 0)
    full = build_payoff_ladder(
        _mtf_position(),
        days_held=10,
        interest_rate_pct=Decimal("16.49"),
        charge_rate=Decimal("0"),
        funded_pct=Decimal("100"),
    )
    default = build_payoff_ladder(
        _mtf_position(), days_held=10, interest_rate_pct=Decimal("16.49"), charge_rate=Decimal("0")
    )
    full_row = next(r for r in full if r.is_current)
    default_row = next(r for r in default if r.is_current)
    full_interest = full_row.gross_pnl - full_row.net_payoff
    default_interest = default_row.gross_pnl - default_row.net_payoff
    assert full_interest > Decimal("0")
    assert round(default_interest, 8) == round(full_interest * Decimal("0.725"), 8)


def test_build_order_pnl_ladder_default_funded_pct_scales_interest_by_070():
    trades = [
        _t("A", 1, 1000, "73.15", "2026-10-14", order_number="B1"),
        _t("A", -1, 1000, "72.02", "2026-10-21", order_number="S1"),
    ]
    full, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("70"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 26),
        funded_pct=Decimal("100"),
    )
    default, _ = build_order_pnl_ladder(
        [],
        trades,
        "A",
        ltp=Decimal("70"),
        interest_rate_pct=Decimal("10"),
        charge_rate=Decimal("0"),
        today=date(2026, 10, 26),
    )
    full_buy = next(r for r in full if r.order_number == "B1")
    default_buy = next(r for r in default if r.order_number == "B1")
    assert round(default_buy.interest, 8) == round(full_buy.interest * Decimal("0.725"), 8)


# --- is_mtf_funding_row / build_mtf_funding_ledger — owner, pasting a
# real day-by-day "Funding added / (reversed) / Estimated cumulative
# funding / Daily interest / Cumulative interest" table ------------------


def test_is_mtf_funding_row_matches_only_the_real_funding_amount_rows():
    assert is_mtf_funding_row("MTF funding amount for 08/10/2026") is True
    assert is_mtf_funding_row("MTF funding amount reversed") is True
    # the broader is_mtf_ledger_row match's own internal-transfer rows
    # must NOT count as a funding change
    assert is_mtf_funding_row("Margin Transfer Dr In Nsecash Cr In Mtf - Mrg And M2m") is False
    assert (
        is_mtf_funding_row("Margin Transfer Dr In Mtf Cr In Nsecash - Excess Mrg Released") is False
    )
    assert is_mtf_funding_row("MTF interest for period : 07/10/2026 to 13/10/2026") is False
    assert is_mtf_funding_row("") is False


def _le(entry_date: str, description: str, *, credit: str = "0", debit: str = "0") -> LedgerEntry:
    return LedgerEntry(
        entry_date=date.fromisoformat(entry_date),
        transaction_type="5",
        description=description,
        credit_amount=Decimal(credit),
        debit_amount=Decimal(debit),
        running_balance=Decimal("0"),
        is_mtf=True,
        is_mtf_interest="interest" in description.lower(),
    )


def test_build_mtf_funding_ledger_matches_real_ledger_rows_with_slabs_and_funded_pct():
    # the exact real ledger rows this feature was built from — both the
    # funding rows that should count and the noise rows (margin
    # transfers, interest postings) that must be ignored. Updated
    # 2026-10-27 once Fyers' own real slab-rate article was pasted:
    # daily_interest/cumulative_interest are no longer a flat-16.49%-on-
    # full-value estimate (that was never real ground truth to begin
    # with — see the owner's own real posted interest entries below,
    # which this slab+funded_pct model still doesn't reconcile exactly
    # either, a disclosed residual, not a bug) — expected values here
    # are the new formula's own exact output, independently recomputed
    # via a standalone script before writing this test, not guessed.
    entries = [
        _le("2026-10-08", "Margin Transfer Dr In Nsecash Cr In Mtf - Mrg And M2m", debit="48268.3"),
        _le("2026-10-09", "MTF funding amount for 08/10/2026", credit="172510.0"),
        _le(
            "2026-10-09",
            "Margin Transfer Dr In Mtf Cr In Nsecash - Excess Mrg Released",
            credit="24142.78",
        ),
        _le("2026-10-12", "MTF funding amount reversed", debit="86255.0"),
        _le(
            "2026-10-13",
            "MTF interest for period : 07/10/2026 to 13/10/2026",
            debit="245.02",
        ),
        _le("2026-10-15", "MTF funding amount for 14/10/2026", credit="73150.0"),
        _le("2026-10-16", "MTF funding amount reversed", debit="43127.5"),
        _le("2026-10-21", "MTF funding amount for 19/10/2026", credit="71070.0"),
        _le("2026-10-22", "MTF funding amount reversed", debit="108165.0"),
        _le("2026-10-23", "MTF funding amount for 22/10/2026", credit="115366.25"),
        _le("2026-10-26", "MTF funding amount for 23/10/2026", credit="120562.50"),
    ]
    rows = build_mtf_funding_ledger(
        entries, start=date(2026, 10, 8), end=date(2026, 10, 26), funded_pct=Decimal("72.5")
    )
    by_date = {r.entry_date: r for r in rows}
    assert len(rows) == 19  # every calendar day 08-Oct..26-Oct, not just funding days

    # cumulative_funding (the raw ledger balance) is an exact sum of
    # real, unambiguous numbers, independent of funded_pct/slabs.
    funding_checks = {
        date(2026, 10, 8): Decimal("0.00"),
        date(2026, 10, 9): Decimal("172510.00"),
        date(2026, 10, 12): Decimal("86255.00"),
        date(2026, 10, 16): Decimal("116277.50"),
        date(2026, 10, 23): Decimal("194548.75"),
        date(2026, 10, 26): Decimal("315111.25"),
    }
    for d, cum_funding in funding_checks.items():
        assert round(by_date[d].cumulative_funding, 2) == cum_funding, d

    # borrowed_amount = cumulative_funding * 0.725, and slab_rate_pct is
    # whichever Fyers tier that borrowed amount falls into — both are
    # genuinely below/above the 100,000 threshold at different points in
    # this real range, exercising both the 16.49% and 15.49% tiers.
    checks = {
        date(2026, 10, 9): ("125069.75", "15.49", "53.07754596", "53.07754596"),
        date(2026, 10, 12): ("62534.88", "16.49", "28.25205723", "187.48469510"),
        date(2026, 10, 16): ("84301.19", "16.49", "38.08565978", "331.11989402"),
        date(2026, 10, 23): ("141047.84", "15.49", "59.85838629", "626.89916176"),
        date(2026, 10, 26): ("228455.66", "15.49", "96.95282508", "843.56875942"),
    }
    for d, (borrowed, slab, daily, cum) in checks.items():
        row = by_date[d]
        assert round(row.borrowed_amount, 2) == Decimal(borrowed), d
        assert row.slab_rate_pct == Decimal(slab), d
        assert round(row.daily_interest, 8) == Decimal(daily), d
        assert round(row.cumulative_interest, 8) == Decimal(cum), d

    # disclosed, not hidden: even this real-slab + real-margin-fraction
    # model doesn't reconcile with Fyers' own two real posted weekly
    # interest entries (245.02 for 07-13 Oct, 242.23 for 14-20 Oct) —
    # checked by hand via an independent script; the gap is a genuine,
    # unexplained residual (likely a settlement-timing effect), not
    # something this test should assert equality against.


def test_build_mtf_funding_ledger_default_funded_pct_is_0725():
    entries = [_le("2026-10-01", "MTF funding amount for 01/10/2026", credit="200000")]
    rows = build_mtf_funding_ledger(entries, start=date(2026, 10, 1), end=date(2026, 10, 1))
    assert rows[0].borrowed_amount == Decimal("200000") * Decimal("0.725")


def test_mtf_slab_rate_matches_fyers_published_thresholds():
    # verbatim from support.fyers.in's own MTF interest-rate article
    assert mtf_slab_rate(Decimal("500")) == Decimal("0")
    assert mtf_slab_rate(Decimal("1000")) == Decimal("0")  # boundary is inclusive
    assert mtf_slab_rate(Decimal("1000.01")) == Decimal("16.49")
    assert mtf_slab_rate(Decimal("100000")) == Decimal("16.49")
    assert mtf_slab_rate(Decimal("100000.01")) == Decimal("15.49")
    assert mtf_slab_rate(Decimal("1000000")) == Decimal("15.49")
    assert mtf_slab_rate(Decimal("1000000.01")) == Decimal("14.49")
    assert mtf_slab_rate(Decimal("2500000")) == Decimal("14.49")
    assert mtf_slab_rate(Decimal("2500000.01")) == Decimal("12.49")
    assert mtf_slab_rate(Decimal("50000000")) == Decimal("12.49")


def test_build_mtf_funding_ledger_ignores_days_with_no_matching_entries():
    rows = build_mtf_funding_ledger([], start=date(2026, 10, 1), end=date(2026, 10, 3))
    assert len(rows) == 3
    assert all(r.cumulative_funding == Decimal("0") for r in rows)
    assert all(r.daily_interest == Decimal("0") for r in rows)


# --- derive_charge_rate_model / estimate_order_charge --------------------
# owner 2026-10-30: "overall elaborate per stocks & Buy Sell Charges 250
# 500 1000 fixed charges and dynamic charges arrive percentage so i can
# sell part or full i can decide because 72.65/72.92 250 250 is it good?
# i hope both not getting any different" then, same day: "no need to set
# one stock its common Buy Sell Partly if i sell 100 quantity 1 rupee
# means 20 20 Chages Dp charges 14 and STT will be dybnamic like i need a
# break up" ----------------------------------------------------------------


def _order_trade(symbol: str, order_number: str, trade_date: str, qty: int, price: str) -> dict:
    return _trade_row(
        symbol,
        str(Decimal(price) * qty),
        orderNumber=order_number,
        tradeNumber=f"T-{order_number}",
        traded_qty=qty,
        trade_price=price,
        orderDateTime=trade_date,
    )


def _buy_order_trade(symbol: str, order_number: str, trade_date: str, qty: int, price: str) -> dict:
    row = _order_trade(symbol, order_number, trade_date, qty, price)
    row["side"] = 1
    return row


def _sell_order_trade(
    symbol: str, order_number: str, trade_date: str, qty: int, price: str
) -> dict:
    row = _order_trade(symbol, order_number, trade_date, qty, price)
    row["side"] = -1
    return row


def test_derive_charge_rate_model_recovers_the_real_per_order_brokerage_rate():
    # Shaped exactly like this account's own real synced NHPC/TATASTEEL
    # segment-1 rows (live-checked 2026-10-30): brokerage == 20 * that
    # day's own distinct order count, almost exactly, across 1/1/2/2/3
    # orders/day.
    charges = [
        parse_daily_charge(
            _charge_row("2026-10-08", brokerage="20", total="113.86", turnover="86950"),
            segment_type=1,
        ),
        parse_daily_charge(
            _charge_row("2026-10-15", brokerage="20", total="69.24", turnover="44037.5"),
            segment_type=1,
        ),
        parse_daily_charge(
            _charge_row("2026-10-21", brokerage="40", total="159.26", turnover="108345"),
            segment_type=1,
        ),
        parse_daily_charge(
            _charge_row("2026-10-22", brokerage="40", total="183.52", turnover="0"), segment_type=1
        ),
        parse_daily_charge(
            _charge_row("2026-10-23", brokerage="60", total="214.31", turnover="0"), segment_type=1
        ),
    ]
    trades = [
        parse_trade(_order_trade("NSE:NHPC-EQ", "O1", "2026-10-08", 1000, "86.95"), segment_type=1),
        parse_trade(_order_trade("NSE:NHPC-EQ", "O2", "2026-10-15", 500, "88.075"), segment_type=1),
        parse_trade(
            _order_trade("NSE:NHPC-EQ", "O3a", "2026-10-21", 500, "108.345"), segment_type=1
        ),
        parse_trade(
            _order_trade("NSE:NHPC-EQ", "O3b", "2026-10-21", 500, "108.345"), segment_type=1
        ),
        parse_trade(_order_trade("NSE:NHPC-EQ", "O4a", "2026-10-22", 100, "10"), segment_type=1),
        parse_trade(_order_trade("NSE:NHPC-EQ", "O4b", "2026-10-22", 100, "10"), segment_type=1),
        parse_trade(_order_trade("NSE:NHPC-EQ", "O5a", "2026-10-23", 100, "10"), segment_type=1),
        parse_trade(_order_trade("NSE:NHPC-EQ", "O5b", "2026-10-23", 100, "10"), segment_type=1),
        parse_trade(_order_trade("NSE:NHPC-EQ", "O5c", "2026-10-23", 100, "10"), segment_type=1),
    ]
    model = derive_charge_rate_model(charges, trades)
    assert model.sample_orders == 1 + 1 + 2 + 2 + 3
    assert model.per_order_fee == Decimal("180") / Decimal("9")  # (20+20+40+40+60)/9 == 20 exactly
    assert model.per_order_fee == Decimal("20")
    # turnover comes from the Trade History's own trade_value (real:
    # 86950+44037.5+108345+2000+3000 = 244332.5), not the Charges Report's
    # own flaky `turnover` column (which is literally "0" on two of these
    # five real-shaped days above, even though those days had real brokerage).
    assert model.sample_turnover == Decimal("244332.5")


def test_derive_charge_rate_model_turnover_comes_from_trades_not_the_flaky_report_field():
    # Fyers' own Charges Report `turnover` field is unreliable -- live-
    # observed on this account (2026-10-30) as a flat 0 on several real
    # trading days while that same day's brokerage/STT/stamp duty were
    # genuinely nonzero. Trusting it as the *_rate_pct denominator
    # silently inflated every derived rate (stt_rate_pct alone came out
    # 0.268% vs. Fyers' own published 0.1% delivery/MTF rate -- a ~2.7x
    # overstatement). The fix: derive turnover from the Trade History's
    # own `trade_value`, the same reliable source `buy_turnover` already
    # used.
    charges = [
        parse_daily_charge(
            _charge_row("2026-10-08", brokerage="20", stt="173", total="229.05", turnover="0"),
            segment_type=1,
        ),
    ]
    trades = [
        parse_trade(
            _order_trade("NSE:NHPC-EQ", "O1", "2026-10-08", 1000, "172.51"), segment_type=1
        ),
    ]
    model = derive_charge_rate_model(charges, trades)
    # the real trade value (1000 * 172.51 = 172510), not the report's own "0"
    assert model.sample_turnover == Decimal("172510")
    assert model.stt_rate_pct == Decimal("173") / Decimal("172510") * Decimal("100")


def test_derive_charge_rate_model_ignores_trades_with_no_matching_charge_day():
    charges = [parse_daily_charge(_charge_row("2026-10-08", brokerage="20"), segment_type=1)]
    trades = [
        parse_trade(_order_trade("NSE:NHPC-EQ", "O1", "2026-10-08", 100, "70"), segment_type=1),
        # a trade synced ahead of its own charge-report row must not
        # dilute the per-order fee (it would otherwise read 20/2 = 10).
        parse_trade(_order_trade("NSE:NHPC-EQ", "O2", "2026-10-09", 100, "70"), segment_type=1),
    ]
    model = derive_charge_rate_model(charges, trades)
    assert model.sample_orders == 1
    assert model.per_order_fee == Decimal("20")


def test_derive_charge_rate_model_is_zero_with_no_data():
    model = derive_charge_rate_model([], [])
    assert model.per_order_fee == Decimal("0")
    assert model.dynamic_rate_pct == Decimal("0")
    assert model.transaction_charges_rate_pct == Decimal("0")
    assert model.stt_rate_pct == Decimal("0")
    assert model.stamp_duty_rate_pct == Decimal("0")
    assert model.sample_orders == 0
    assert model.dp_observed.count == 0
    assert model.dp_observed.mean == Decimal("0")


def test_derive_charge_rate_model_each_component_gets_its_own_rate():
    charges = [
        parse_daily_charge(
            _charge_row(
                "2026-10-08",
                brokerage="20",
                transaction_charges="5",
                gst="4.5",
                stt="100",
                stamp_duty="15",
                sebi_toc="0.1",
                ipft="0.05",
                total="144.65",
                turnover="100000",
            ),
            segment_type=1,
        )
    ]
    trades = [
        parse_trade(
            _buy_order_trade("NSE:NHPC-EQ", "O1", "2026-10-08", 500, "100"), segment_type=1
        ),  # buy turnover 50000
        parse_trade(
            _sell_order_trade("NSE:NHPC-EQ", "O2", "2026-10-08", 500, "100"), segment_type=1
        ),  # sell turnover 50000
    ]
    model = derive_charge_rate_model(charges, trades)
    assert model.transaction_charges_rate_pct == Decimal("5") / Decimal("100000") * 100
    assert model.stt_rate_pct == Decimal("100") / Decimal("100000") * 100
    # stamp duty divides by BUY-side turnover only (50000), not the full
    # 100000 -- the real rule: stamp duty is only ever charged on a buy.
    assert model.stamp_duty_rate_pct == Decimal("15") / Decimal("50000") * 100
    assert model.sebi_toc_rate_pct == Decimal("0.1") / Decimal("100000") * 100
    assert model.ipft_rate_pct == Decimal("0.05") / Decimal("100000") * 100


def test_derive_charge_rate_model_dp_observed_from_real_ledger_rows():
    charges = [parse_daily_charge(_charge_row("2026-10-08", brokerage="20"), segment_type=1)]
    trades = [
        parse_trade(_order_trade("NSE:NHPC-EQ", "O1", "2026-10-08", 100, "70"), segment_type=1)
    ]
    ledger = [
        _le("2026-10-12", "DP transaction charges", debit="28.32"),
        _le("2026-10-13", "DP transaction charges", debit="14.75"),
        _le("2026-10-22", "DP transaction charges", debit="84.96"),
        _le("2026-10-13", "MTF interest for period : xx", debit="245.02"),  # not a DP row, ignored
    ]
    model = derive_charge_rate_model(charges, trades, ledger)
    assert model.dp_observed.count == 3
    assert model.dp_observed.min == Decimal("14.75")
    assert model.dp_observed.max == Decimal("84.96")
    assert model.dp_observed.mean == (Decimal("28.32") + Decimal("14.75") + Decimal("84.96")) / 3


def test_estimate_order_charge_breaks_out_every_named_component():
    charges = [
        parse_daily_charge(
            _charge_row(
                "2026-10-08",
                brokerage="20",
                transaction_charges="3",
                stt="100",
                stamp_duty="15",
                sebi_toc="0.1",
                ipft="0.05",
                total="138.15",
                turnover="100000",
            ),
            segment_type=1,
        )
    ]
    trades = [
        parse_trade(
            _buy_order_trade("NSE:NHPC-EQ", "O1", "2026-10-08", 500, "100"), segment_type=1
        ),
        parse_trade(
            _sell_order_trade("NSE:NHPC-EQ", "O2", "2026-10-08", 500, "100"), segment_type=1
        ),
    ]
    model = derive_charge_rate_model(charges, trades)

    sell = estimate_order_charge(
        250, Decimal("72.65"), model, side="SELL", dp_charge=Decimal("14.75")
    )
    assert sell.side == "SELL"
    assert sell.brokerage == model.per_order_fee
    assert sell.dp_charge == Decimal("14.75")  # DP applies on a sell
    assert sell.stamp_duty == Decimal("0")  # never on a sell
    assert sell.transaction_charges == sell.trade_value * model.transaction_charges_rate_pct / 100
    assert sell.stt == sell.trade_value * model.stt_rate_pct / 100
    # GST = 18% of (brokerage + transaction charges) -- confirmed real
    # formula, not its own rate.
    assert sell.gst == (sell.brokerage + sell.transaction_charges) * Decimal("18") / 100
    assert sell.total_charge == (
        sell.brokerage
        + sell.dp_charge
        + sell.transaction_charges
        + sell.gst
        + sell.stt
        + sell.stamp_duty
        + sell.sebi_toc
        + sell.ipft
    )

    buy = estimate_order_charge(
        250, Decimal("72.65"), model, side="BUY", dp_charge=Decimal("14.75")
    )
    assert buy.dp_charge == Decimal("0")  # never on a buy, even if a dp_charge is passed
    assert buy.stamp_duty == buy.trade_value * model.stamp_duty_rate_pct / 100  # only on a buy


def test_splitting_a_sell_into_two_orders_costs_one_extra_fixed_fee_plus_gst_on_it_plus_one_extra_dp_charge():
    # The owner's own real scenario: sell 250 @ 72.65 and 250 @ 72.92 --
    # as two separate orders, vs the same combined 500 qty / value as one
    # order. Brokerage AND DP charges are both modelled per order (the
    # owner introduced them together -- "20 20 ... Dp charges 14" -- as
    # two of the same kind of per-transaction fee), so both double when
    # split. GST is computed as 18% of (brokerage + transaction charges)
    # -- since brokerage is itself fixed-per-order, an extra order also
    # means an extra 18% of that brokerage in GST, which is *not* purely
    # value-proportional the way the other components are. The true extra
    # cost of splitting is therefore brokerage x 1.18, not brokerage alone
    # -- a more accurate number than the simpler "fixed vs dynamic" model
    # this feature started from.
    charges = [
        parse_daily_charge(
            _charge_row("2026-10-08", brokerage="20", total="120", turnover="100000"),
            segment_type=1,
        )
    ]
    trades = [
        parse_trade(_order_trade("NSE:NHPC-EQ", "O1", "2026-10-08", 1000, "100"), segment_type=1)
    ]
    model = derive_charge_rate_model(charges, trades)
    dp = Decimal("14.75")

    leg_a = estimate_order_charge(250, Decimal("72.65"), model, side="SELL", dp_charge=dp)
    leg_b = estimate_order_charge(250, Decimal("72.92"), model, side="SELL", dp_charge=dp)
    as_separate_orders = leg_a.total_charge + leg_b.total_charge

    combined_qty = 500
    combined_value = leg_a.trade_value + leg_b.trade_value
    combined_avg_price = combined_value / combined_qty
    as_one_order = estimate_order_charge(
        combined_qty, combined_avg_price, model, side="SELL", dp_charge=dp
    ).total_charge

    extra_cost_of_splitting = as_separate_orders - as_one_order
    assert (
        extra_cost_of_splitting
        == model.per_order_fee * (Decimal("1") + GST_RATE_PCT / Decimal("100")) + dp
    )
    # every value-proportional component is exactly additive on its own --
    # no hidden difference there, the extra cost above is purely the
    # second brokerage charge plus the GST on it plus the second DP charge.
    assert (
        leg_a.stt + leg_b.stt
        == estimate_order_charge(
            combined_qty, combined_avg_price, model, side="SELL", dp_charge=dp
        ).stt
    )
