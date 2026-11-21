"""DB-backed Fyers reports tests (docs/17) — ``open_positions_report`` /
``trade_log_report``. Needs PostgreSQL (``db`` marker), same fixture shape as
``tests/test_gold.py``."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.db import models as m
from app.fyers.reports import (
    _observed_charge_rate,
    closed_positions_report,
    open_positions_report,
    order_pnl_ladder_report,
    position_detail_report,
    trade_log_report,
)


@pytest.fixture()
def session(migrated_engine):
    with Session(migrated_engine) as s:
        yield s


class _FakeClient:
    """Duck-types ``FyersReportsClient`` — ``open_positions_report`` only
    ever calls ``.positions()``."""

    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def positions(self) -> list[dict]:
        return self._rows


def _seed_trades(session: Session) -> None:
    session.add_all(
        [
            m.FyersTrade(
                trade_number="T1",
                order_number="O1",
                symbol="NSE:TATASTEEL-EQ",
                segment_type=1,
                side=1,  # buy
                product_type="MTF",
                traded_qty=500,
                trade_price=Decimal("176.5"),
                trade_value=Decimal("88250"),
                traded_at=date(2026, 10, 1),
            ),
            m.FyersTrade(
                trade_number="T2",
                order_number="O2",
                symbol="NSE:TATASTEEL-EQ",
                segment_type=1,
                side=-1,  # sell
                product_type="MTF",
                traded_qty=200,
                trade_price=Decimal("179.0"),
                trade_value=Decimal("35800"),
                traded_at=date(2026, 10, 5),
            ),
            m.FyersTrade(
                trade_number="T3",
                order_number="O3",
                symbol="NSE:HDFCBANK-EQ",
                segment_type=1,
                side=1,
                product_type="CNC",
                traded_qty=10,
                trade_price=Decimal("1650"),
                trade_value=Decimal("16500"),
                traded_at=date(2026, 10, 3),
            ),
        ]
    )
    session.add(
        m.FyersCharge(
            trade_date=date(2026, 10, 1),
            segment_type=1,
            brokerage=Decimal("0"),
            transaction_charges=Decimal("0"),
            gst=Decimal("0"),
            ipft=Decimal("0"),
            sebi_toc=Decimal("0"),
            stamp_duty=Decimal("0"),
            stt=Decimal("0"),
            total=Decimal("104.75"),
            turnover=Decimal("104750"),
        )
    )
    session.commit()


@pytest.mark.db
def test_observed_charge_rate_is_total_over_turnover(session):
    _seed_trades(session)
    # The seeded charge row's own `turnover` (104750) deliberately does not
    # match any real trade sum -- modelling the real, live-observed bug
    # where Fyers' Charges Report `turnover` field is unreliable. The fix:
    # the denominator is the Trade History's own trade_value, restricted to
    # dates with a synced charge row -- here only 2026-10-01 (T1, 88250);
    # T2/T3 fall on dates with no matching charge row and are excluded.
    rate = _observed_charge_rate(session)
    assert rate == Decimal("104.75") / Decimal("88250")


@pytest.mark.db
def test_observed_charge_rate_is_zero_with_nothing_synced(session):
    assert _observed_charge_rate(session) == Decimal("0")


@pytest.mark.db
def test_open_positions_report_computes_days_held_and_breakeven_from_synced_trades(session):
    _seed_trades(session)
    client = _FakeClient(
        [
            {
                "symbol": "NSE:TATASTEEL-EQ",
                "productType": "MTF",
                "qty": 300,
                "buyAvg": 176.5,
                "buyVal": 52950,
                "ltp": 178.2,
                "unrealized_profit": 510,
            },
            {  # a flat (closed) leg must be excluded
                "symbol": "NSE:ZEROQTY-EQ",
                "productType": "MTF",
                "qty": 0,
                "buyAvg": 0,
                "buyVal": 0,
                "ltp": 0,
                "unrealized_profit": 0,
            },
        ]
    )
    out = open_positions_report(session, client, interest_rate_pct=Decimal("16.49"))
    assert out["n_positions"] == 1
    row = out["items"][0]
    assert row["symbol"] == "NSE:TATASTEEL-EQ"
    assert row["qty"] == 300
    assert row["unrealized_pnl"] == 510.0  # exact, passed straight through
    # days_held is derived from the current holding streak's own start
    # (the MTF ladder's `held_since`), not a fixed/guessed value — this
    # seed data never goes flat, so that start is 2026-10-01
    assert row["days_held"] is not None and row["days_held"] > 0
    assert row["breakeven_price"] > 0
    assert out["interest_rate_pct"] == 16.49
    assert out["observed_charge_rate_pct"] == pytest.approx(
        float(Decimal("104.75") / Decimal("104750") * 100)
    )


@pytest.mark.db
def test_open_positions_report_with_no_matching_trade_has_no_days_held(session):
    client = _FakeClient(
        [
            {
                "symbol": "NSE:NEWSYMBOL-EQ",
                "productType": "MTF",
                "qty": 100,
                "buyAvg": 50,
                "buyVal": 5000,
                "ltp": 51,
                "unrealized_profit": 100,
            }
        ]
    )
    out = open_positions_report(session, client, interest_rate_pct=Decimal("16.49"))
    row = out["items"][0]
    assert row["days_held"] is None
    assert row["estimated_interest"] == 0.0  # can't be computed without a date to count from


@pytest.mark.db
def test_trade_log_report_is_chronological_and_filterable(session):
    _seed_trades(session)
    out = trade_log_report(session, start=date(2026, 9, 1), end=date(2026, 10, 31))
    assert out["n"] == 3
    assert [i["traded_at"] for i in out["items"]] == ["2026-10-01", "2026-10-03", "2026-10-05"]
    assert out["items"][0]["side"] == "BUY"
    assert out["items"][2]["side"] == "SELL"

    by_symbol = trade_log_report(
        session, start=date(2026, 9, 1), end=date(2026, 10, 31), symbol="NSE:TATASTEEL-EQ"
    )
    assert by_symbol["n"] == 2
    assert {i["symbol"] for i in by_symbol["items"]} == {"NSE:TATASTEEL-EQ"}

    by_segment = trade_log_report(
        session, start=date(2026, 9, 1), end=date(2026, 10, 31), segment="fno"
    )
    assert by_segment["n"] == 0  # every seeded trade is segment_type=1 (equity)


@pytest.mark.db
def test_position_detail_report_returns_none_when_not_an_open_position(session):
    client = _FakeClient([])
    assert position_detail_report(session, client, symbol="NSE:NOPE-EQ") is None


@pytest.mark.db
def test_position_detail_report_builds_the_full_breakdown_from_seeded_data(session):
    _seed_trades(session)
    client = _FakeClient(
        [
            {
                "symbol": "NSE:TATASTEEL-EQ",
                "productType": "MTF",
                "qty": 300,
                "buyAvg": 176.5,
                "buyVal": 52950,
                "ltp": 178.2,
                "unrealized_profit": 510,
            }
        ]
    )
    out = position_detail_report(
        session, client, symbol="NSE:TATASTEEL-EQ", interest_rate_pct=Decimal("16.49")
    )
    assert out is not None
    assert out["symbol"] == "NSE:TATASTEEL-EQ"
    assert out["days_held"] is not None and out["days_held"] > 0

    # the only seeded charge day (2026-10-01) has exactly one trade, the
    # TATASTEEL buy itself — so its real-component share of that day is
    # 100%, and entry_charges.total should equal the full day's charge
    # total exactly, independently cross-checked against the raw seeded
    # figure rather than trusting the function's own output.
    assert out["entry_charges"]["total"] == pytest.approx(104.75)
    assert out["entry_charges"]["brokerage"] >= 0

    # exit side is an approximate split of a hypothetical future exit's
    # lump charge, scaled from the account's own (single-day) component
    # mix — non-zero since that mix itself is non-zero.
    assert out["exit_charges"]["total"] > 0

    assert len(out["interest_ladder"]) == out["days_held"]
    if out["interest_ladder"]:
        assert out["interest_ladder"][-1]["cumulative_interest"] == pytest.approx(
            out["interest_total"]
        )

    assert len(out["payoff_ladder"]) > 0
    assert sum(1 for r in out["payoff_ladder"] if r["is_current"]) == 1
    assert sum(1 for r in out["payoff_ladder"] if r["is_breakeven"]) == 1
    # owner — "I WANT TO TELL BUYING AND SELLING mtf LADDER": every synced
    # trade for this symbol is returned as its own ladder row
    assert len(out["mtf_ladder"]) == 2  # the seeded buy + sell
    assert out["mtf_ladder"][0]["side"] == "BUY"
    assert out["mtf_ladder"][-1]["held_since"] is not None  # never went flat


@pytest.mark.db
def test_days_held_uses_the_current_holding_streak_not_the_earliest_ever_buy(session):
    # the exact gap the owner flagged: a full round-trip followed by a
    # later, unrelated re-entry must NOT make days_held count from the
    # original, long-closed entry.
    today = datetime.now(tz=UTC).date()
    old_entry = today - timedelta(days=200)
    old_exit = today - timedelta(days=190)
    real_entry = today - timedelta(days=3)
    session.add_all(
        [
            m.FyersTrade(
                trade_number="R1",
                order_number="O1",
                symbol="NSE:ROUNDTRIP-EQ",
                segment_type=1,
                side=1,
                product_type="MTF",
                traded_qty=100,
                trade_price=Decimal("170"),
                trade_value=Decimal("17000"),
                traded_at=old_entry,
            ),
            m.FyersTrade(
                trade_number="R2",
                order_number="O2",
                symbol="NSE:ROUNDTRIP-EQ",
                segment_type=1,
                side=-1,
                product_type="MTF",
                traded_qty=100,
                trade_price=Decimal("175"),
                trade_value=Decimal("17500"),
                traded_at=old_exit,
            ),
            m.FyersTrade(
                trade_number="R3",
                order_number="O3",
                symbol="NSE:ROUNDTRIP-EQ",
                segment_type=1,
                side=1,
                product_type="MTF",
                traded_qty=50,
                trade_price=Decimal("200"),
                trade_value=Decimal("10000"),
                traded_at=real_entry,
            ),
        ]
    )
    session.commit()
    client = _FakeClient(
        [
            {
                "symbol": "NSE:ROUNDTRIP-EQ",
                "productType": "MTF",
                "qty": 50,
                "buyAvg": 200,
                "buyVal": 10000,
                "ltp": 205,
                "unrealized_profit": 250,
            }
        ]
    )
    out = open_positions_report(session, client, interest_rate_pct=Decimal("16.49"))
    row = out["items"][0]
    # must be ~3 days (since the re-entry), not ~200 (since the long-closed
    # original entry)
    assert row["days_held"] == 3

    detail = position_detail_report(session, client, symbol="NSE:ROUNDTRIP-EQ")
    assert detail["days_held"] == 3
    assert len(detail["mtf_ladder"]) == 3
    assert detail["mtf_ladder"][1]["held_since"] is None  # flat right after the full exit
    assert detail["mtf_ladder"][2]["held_since"] == real_entry.isoformat()


@pytest.mark.db
def test_split_fills_collapse_into_one_order_end_to_end(session):
    # owner — "I EXECUTED ONE BUT ITS SPILITTED 7": seed the exact live
    # shape (one order, several exchange fills sharing one order number,
    # same day/price) and confirm both the trade log and the MTF ladder
    # collapse them back into a single order row.
    session.add_all(
        [
            m.FyersTrade(
                trade_number="F1",
                order_number="SPLIT-ORDER-1",
                symbol="NSE:SPLITFILL-EQ",
                segment_type=1,
                side=1,
                product_type="MTF",
                traded_qty=400,
                trade_price=Decimal("100"),
                trade_value=Decimal("40000"),
                traded_at=date(2026, 10, 8),
            ),
            m.FyersTrade(
                trade_number="F2",
                order_number="SPLIT-ORDER-1",
                symbol="NSE:SPLITFILL-EQ",
                segment_type=1,
                side=1,
                product_type="MTF",
                traded_qty=600,
                trade_price=Decimal("100"),
                trade_value=Decimal("60000"),
                traded_at=date(2026, 10, 8),
            ),
        ]
    )
    session.commit()

    log = trade_log_report(session, start=date(2026, 10, 1), end=date(2026, 10, 31))
    assert log["n"] == 1  # one order, not two fills
    row = log["items"][0]
    assert row["qty"] == 1000
    assert row["price"] == 100.0
    assert row["fill_count"] == 2

    client = _FakeClient(
        [
            {
                "symbol": "NSE:SPLITFILL-EQ",
                "productType": "MTF",
                "qty": 1000,
                "buyAvg": 100,
                "buyVal": 100000,
                "ltp": 101,
                "unrealized_profit": 1000,
            }
        ]
    )
    detail = position_detail_report(session, client, symbol="NSE:SPLITFILL-EQ")
    assert len(detail["mtf_ladder"]) == 1
    assert detail["mtf_ladder"][0]["fill_count"] == 2
    assert detail["mtf_ladder"][0]["running_qty"] == 1000


@pytest.mark.db
def test_order_pnl_ladder_report_returns_none_when_never_traded(session):
    # a symbol with no synced trade history at all, open or closed.
    client = _FakeClient([])
    assert order_pnl_ladder_report(session, client, symbol="NSE:NOPE-EQ") is None


@pytest.mark.db
def test_order_pnl_ladder_report_works_for_a_closed_symbol_using_last_trade_price(session):
    # owner — "WHEN CLICK EQUITY IT NEED TO ELABORATE LIKE OPEN POSITION":
    # a fully-closed symbol (no live Positions row) must still resolve —
    # falling back to its own last synced trade price for "ltp" rather
    # than returning None, same as closed_positions_report already does.
    session.add_all(
        [
            m.FyersTrade(
                trade_number="C1",
                order_number="CO1",
                symbol="NSE:CLOSEDPNL-EQ",
                segment_type=1,
                side=1,
                product_type="MTF",
                traded_qty=100,
                trade_price=Decimal("50"),
                trade_value=Decimal("5000"),
                traded_at=date(2026, 10, 1),
            ),
            m.FyersTrade(
                trade_number="C2",
                order_number="CO2",
                symbol="NSE:CLOSEDPNL-EQ",
                segment_type=1,
                side=-1,
                product_type="MTF",
                traded_qty=100,
                trade_price=Decimal("55"),
                trade_value=Decimal("5500"),
                traded_at=date(2026, 10, 5),
            ),
        ]
    )
    session.commit()
    # empty Positions call — this symbol is not currently open.
    client = _FakeClient([])
    out = order_pnl_ladder_report(session, client, symbol="NSE:CLOSEDPNL-EQ")
    assert out is not None
    assert out["ltp"] == 55.0  # the last synced trade's own price
    by_order = {r["order_number"]: r for r in out["items"]}
    assert by_order["CO1"]["open_qty"] == 0
    assert by_order["CO2"]["realized_pnl"] == pytest.approx((55 - 50) * 100)


@pytest.mark.db
def test_order_pnl_ladder_report_fifo_matches_against_seeded_orders(session):
    # owner, pasting a mock table: Buy/Sell charges / MTF charges / MTF
    # interest / P/L / unrealised, per order. Seed two buy lots and one
    # sell that partially closes the first and fully closes into the
    # second, same shape as the pure golden test, end to end through the
    # DB-backed report.
    session.add_all(
        [
            m.FyersTrade(
                trade_number="P1",
                order_number="PO1",
                symbol="NSE:ORDERPNL-EQ",
                segment_type=1,
                side=1,
                product_type="MTF",
                traded_qty=100,
                trade_price=Decimal("100"),
                trade_value=Decimal("10000"),
                traded_at=date(2026, 10, 1),
            ),
            m.FyersTrade(
                trade_number="P2",
                order_number="PO2",
                symbol="NSE:ORDERPNL-EQ",
                segment_type=1,
                side=-1,
                product_type="MTF",
                traded_qty=60,
                trade_price=Decimal("110"),
                trade_value=Decimal("6600"),
                traded_at=date(2026, 10, 5),
            ),
        ]
    )
    session.commit()
    client = _FakeClient(
        [
            {
                "symbol": "NSE:ORDERPNL-EQ",
                "productType": "MTF",
                "qty": 40,
                "buyAvg": 100,
                "buyVal": 4000,
                "ltp": 115,
                "unrealized_profit": 600,
            }
        ]
    )
    out = order_pnl_ladder_report(session, client, symbol="NSE:ORDERPNL-EQ")
    assert out is not None
    assert out["ltp"] == 115.0
    by_order = {r["order_number"]: r for r in out["items"]}
    buy_row, sell_row = by_order["PO1"], by_order["PO2"]

    assert buy_row["open_qty"] == 40  # 100 bought - 60 sold
    assert buy_row["unrealized_pnl"] == pytest.approx((115 - 100) * 40)
    assert sell_row["realized_pnl"] == pytest.approx((110 - 100) * 60)
    assert sell_row["open_qty"] == 0
    assert sell_row["unrealized_pnl"] == 0.0
    assert buy_row["is_manual"] is False


@pytest.mark.db
def test_order_pnl_ladder_report_merges_in_a_manual_trade_not_yet_synced(session):
    # owner — "Today sold tata stell not reflecting" / "yes then only
    # average will work out": Fyers' own Trade History lags real fills by
    # up to a day; a manual leg must still FIFO-match against the real
    # synced buy, close it out, and never get a charges estimate.
    session.add(
        m.FyersTrade(
            trade_number="M1",
            order_number="MO1",
            symbol="NSE:MANUALEG-EQ",
            segment_type=1,
            side=1,
            product_type="MTF",
            traded_qty=500,
            trade_price=Decimal("71.07"),
            trade_value=Decimal("35535"),
            traded_at=date(2026, 10, 19),
        )
    )
    session.commit()
    client = _FakeClient(
        [
            {
                "symbol": "NSE:MANUALEG-EQ",
                "productType": "MTF",
                "qty": 500,
                "buyAvg": 71.07,
                "buyVal": 35535,
                "ltp": 70.62,
                "unrealized_profit": -225,
            }
        ]
    )
    out = order_pnl_ladder_report(
        session,
        client,
        symbol="NSE:MANUALEG-EQ",
        manual_trades=[{"traded_at": "2026-10-26", "side": "SELL", "qty": 500, "price": "70.62"}],
    )
    assert out is not None
    real_row = next(r for r in out["items"] if not r["is_manual"])
    manual_row = next(r for r in out["items"] if r["is_manual"])

    assert real_row["open_qty"] == 0  # fully matched by the manual sell
    assert manual_row["realized_pnl"] == pytest.approx((70.62 - 71.07) * 500)
    assert manual_row["charges"] == 0.0


@pytest.mark.db
def test_closed_positions_report_total_interest_does_not_double_count(session):
    # owner, pasting their own hand-built day-by-day reconstruction —
    # "whats the issue": our own reported total_interest ran almost
    # exactly 2x theirs. Root cause confirmed and fixed in
    # build_order_pnl_ladder: a closed chunk's interest is shown on
    # both its buy and sell row (informational), so naively summing
    # `interest` across every row double-counted every closed chunk.
    # Two lots, fully closed by one sell — the real-world shape that
    # exposed it live on NHPC.
    session.add_all(
        [
            m.FyersTrade(
                trade_number="D1",
                order_number="DO1",
                symbol="NSE:DBLCOUNT-EQ",
                segment_type=1,
                side=1,
                product_type="MTF",
                traded_qty=100,
                trade_price=Decimal("100"),
                trade_value=Decimal("10000"),
                traded_at=date(2026, 10, 1),
            ),
            m.FyersTrade(
                trade_number="D2",
                order_number="DO2",
                symbol="NSE:DBLCOUNT-EQ",
                segment_type=1,
                side=1,
                product_type="MTF",
                traded_qty=100,
                trade_price=Decimal("120"),
                trade_value=Decimal("12000"),
                traded_at=date(2026, 10, 5),
            ),
            m.FyersTrade(
                trade_number="D3",
                order_number="DO3",
                symbol="NSE:DBLCOUNT-EQ",
                segment_type=1,
                side=-1,
                product_type="MTF",
                traded_qty=200,
                trade_price=Decimal("130"),
                trade_value=Decimal("26000"),
                traded_at=date(2026, 10, 10),
            ),
        ]
    )
    session.commit()
    # empty live Positions call — this symbol is not currently open.
    client = _FakeClient([])
    out = closed_positions_report(session, client, funded_pct=Decimal("100"))
    item = next(i for i in out["items"] if i["symbol"] == "NSE:DBLCOUNT-EQ")

    detail = order_pnl_ladder_report(session, client, symbol="NSE:DBLCOUNT-EQ")
    rows = detail["items"]
    # independently recompute both the (buggy) naive sum and the correct
    # unique-share sum directly from the ladder's own rows, not a
    # hand-picked expected number — the real fix is that these two
    # differ by exactly 2x for a fully-closed symbol, and the report
    # must report the smaller (correct) one.
    naive_doubled_sum = sum(r["interest"] for r in rows)
    correct_sum = sum(r["interest_unique_to_this_row"] for r in rows)
    assert correct_sum == pytest.approx(naive_doubled_sum / 2)
    assert item["total_interest"] == pytest.approx(correct_sum)
