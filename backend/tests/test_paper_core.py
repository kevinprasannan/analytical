"""Pure tests for the paper-trading core (app/paper): charges, ledger, rules, auto-close."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.paper.autoclose import decide_exits
from app.paper.charges import fill_charges, mtf_daily_interest, mtf_interest_between
from app.paper.ledger import capital_used, replay, total_capital_used, unrealized_pnl
from app.paper.model import (
    CloseReason,
    Fill,
    InstrumentInfo,
    OrderRequest,
    Position,
    Product,
    Side,
)
from app.paper.rules import AccountSnapshot, RuleConfig, check_order

IST = ZoneInfo("Asia/Kolkata")
D = Decimal


def _ist(h: int, m: int, day: int = 7) -> datetime:  # 2026-12-07 is a Monday
    return datetime(2026, 12, day, h, m, tzinfo=IST)


# ------------------------------------------------------------------ charges
def test_option_buy_charges_by_hand() -> None:
    # 75 × ₹100 = ₹7,500 premium
    c = fill_charges(Product.OPTION, Side.BUY, 75, D("100"))
    assert c.brokerage == D("20.00")
    assert c.stt == D("0.00")  # options STT is sell-side only
    assert c.exchange == D("2.63")  # 7500 × 0.03503% = 2.627
    assert c.sebi == D("0.01")  # 0.0075
    assert c.stamp_duty == D("0.23")  # 7500 × 0.003% = 0.225
    assert c.ipft == D("0.04")  # 0.0375
    # GST 18% × (20 + 2.62725 + 0.0075 + 0.0375) = 4.0806
    assert c.gst == D("4.08")
    assert c.total == D("26.99")  # 20 + 2.63 + 0.01 + 0.23 + 0.04 + 4.08


def test_option_sell_has_stt_no_stamp() -> None:
    c = fill_charges(Product.OPTION, Side.SELL, 75, D("100"))
    assert c.stt == D("11.25")  # 7500 × 0.15%
    assert c.stamp_duty == D("0")


def test_equity_intraday_brokerage_caps_at_pct() -> None:
    # ₹10,000 value → 0.03% = ₹3 < ₹20
    c = fill_charges(Product.EQ_INTRADAY, Side.BUY, 100, D("100"))
    assert c.brokerage == D("3.00")


def test_delivery_sell_has_dp_charge_buy_does_not() -> None:
    assert fill_charges(Product.EQ_DELIVERY, Side.SELL, 10, D("1000")).dp == D("14.75")
    assert fill_charges(Product.EQ_MTF, Side.BUY, 10, D("1000")).dp == D("0")


def test_fill_charges_rejects_zero_qty() -> None:
    with pytest.raises(ValueError):
        fill_charges(Product.OPTION, Side.BUY, 0, D("1"))


def test_mtf_interest_uses_funded_share_and_slab() -> None:
    # ₹40,000 position → funded 72.5% = ₹29,000 → 16.49% slab → 29000×0.1649/365 per day
    daily = mtf_daily_interest(D("40000"))
    assert daily == D("29000") * D("16.49") / D("100") / D("365")
    assert mtf_interest_between(D("40000"), date(2026, 12, 1), date(2026, 12, 11)) == (
        (daily * 10).quantize(D("0.01"))
    )
    assert mtf_interest_between(D("40000"), date(2026, 12, 5), date(2026, 12, 1)) == D("0.00")


# ------------------------------------------------------------------ ledger
def _f(ts, side, qty, price, sym="X", product=Product.FUTURE, charges="0"):
    return Fill(ts, sym, product, side, qty, D(price), D(charges))


def test_ledger_average_cost_partial_close_and_charges() -> None:
    st = replay(
        [
            _f(_ist(9, 30), Side.BUY, 10, "100", charges="5"),
            _f(_ist(9, 40), Side.BUY, 10, "110", charges="5"),  # avg 105
            _f(_ist(10, 0), Side.SELL, 5, "120", charges="5"),  # +75
        ]
    )
    p = st.positions["X"]
    assert p.net_qty == 15 and p.avg_price == D("105")
    assert st.realized_pnl == D("75") and st.charges == D("15")
    assert unrealized_pnl(p, D("100")) == D("-75")
    assert st.trades_by_day[date(2026, 12, 7)] == 3


def test_ledger_short_and_flip() -> None:
    st = replay(
        [
            _f(_ist(9, 30), Side.SELL, 10, "200"),  # short 10 @200
            _f(_ist(9, 45), Side.BUY, 15, "190"),  # cover 10 (+100), long 5 @190
        ]
    )
    p = st.positions["X"]
    assert st.realized_pnl == D("100")
    assert p.net_qty == 5 and p.avg_price == D("190") and p.opened_at == _ist(9, 45)


def test_ledger_full_close_removes_position_and_reopen_resets_avg() -> None:
    st = replay(
        [
            _f(_ist(9, 30), Side.BUY, 10, "100"),
            _f(_ist(9, 35), Side.SELL, 10, "90"),  # −100, flat
            _f(_ist(9, 50), Side.BUY, 10, "95"),  # fresh avg 95
        ]
    )
    assert st.realized_pnl == D("-100")
    assert st.positions["X"].avg_price == D("95")


def test_capital_used_by_product() -> None:
    assert capital_used(Product.OPTION, 75, D("100")) == D("7500")
    assert capital_used(Product.FUTURE, 75, D("26000")) == D("292500")  # 15% of 1,950,000
    assert capital_used(Product.EQ_INTRADAY, 10, D("1000")) == D("2000")
    assert capital_used(Product.EQ_MTF, 10, D("1000")) == D("2750")  # unfunded 27.5%
    assert capital_used(Product.EQ_DELIVERY, 10, D("1000")) == D("10000")
    pos = {"A": Position("A", Product.OPTION, 75, D("100"), _ist(9, 30), D("0"))}
    assert total_capital_used(pos, {"A": D("120")}) == D("9000")


# ------------------------------------------------------------------ rules
_OPT = InstrumentInfo(
    "NIFTY-OPT-CE",
    Product.OPTION,
    lot_size=75,
    option_type="CE",
    expiry_rank=1,
    strikes_from_atm=2,
)
_EMPTY = AccountSnapshot({}, D("0"), 0, D("0"))


def _opt_buy(**kw) -> OrderRequest:
    base = dict(instrument=_OPT, side=Side.BUY, qty=75, price=D("100"), stop_loss=D("90"))
    base.update(kw)
    return OrderRequest(**base)


def _rules(order, acct=_EMPTY, now=None, cfg=None) -> set[str]:
    return {v.rule for v in check_order(order, acct, cfg or RuleConfig(), now or _ist(10, 0))}


def test_clean_option_buy_is_accepted() -> None:
    assert _rules(_opt_buy(target=D("130"))) == set()


def test_stop_loss_required_and_risk_limit() -> None:
    assert "stop_loss_required" in _rules(_opt_buy(stop_loss=None))
    # risk (100−80)×75 = 1500 > 1000
    assert "max_risk_per_trade" in _rules(_opt_buy(stop_loss=D("80")))
    assert "stop_loss_side" in _rules(_opt_buy(stop_loss=D("105")))
    assert "target_side" in _rules(_opt_buy(target=D("95")))


def test_entry_window_and_weekend() -> None:
    assert "entry_window" in _rules(_opt_buy(), now=_ist(9, 16))
    assert "entry_window" in _rules(_opt_buy(), now=_ist(15, 1))
    assert "entry_window" in _rules(_opt_buy(), now=_ist(10, 0, day=6))  # Sunday
    assert "entry_window" not in _rules(_opt_buy(), now=_ist(9, 20))


def test_daily_loss_trade_count_and_open_position_limits() -> None:
    acct = AccountSnapshot({}, D("-2000"), 5, D("0"))
    r = _rules(_opt_buy(), acct)
    assert {"max_daily_loss", "max_trades_per_day"} <= r
    three = {s: Position(s, Product.OPTION, 75, D("10"), _ist(9, 30), D("0")) for s in "ABC"}
    assert "max_open_positions" in _rules(_opt_buy(), AccountSnapshot(three, D("0"), 0, D("0")))


def test_capital_limit() -> None:
    acct = AccountSnapshot({}, D("0"), 0, D("45000"))
    assert "max_capital_used" in _rules(_opt_buy(), acct)  # 45,000 + 7,500 > 50,000


def test_option_restrictions() -> None:
    far = InstrumentInfo("O", Product.OPTION, lot_size=75, expiry_rank=3, strikes_from_atm=12)
    r = _rules(_opt_buy(instrument=far))
    assert {"option_expiry", "option_strike"} <= r
    assert "option_no_short" in _rules(_opt_buy(side=Side.SELL, stop_loss=D("110")))
    assert "lot_size" in _rules(_opt_buy(qty=50))


def test_exit_is_never_blocked() -> None:
    held = {
        "NIFTY-OPT-CE": Position("NIFTY-OPT-CE", Product.OPTION, 75, D("100"), _ist(9, 30), D("0"))
    }
    acct = AccountSnapshot(held, D("-5000"), 9, D("99999"))
    exit_ = OrderRequest(_OPT, Side.SELL, 75, D("80"))  # no stop, outside window, loss hit
    assert check_order(exit_, acct, RuleConfig(), _ist(15, 25)) == []


def test_future_lot_limit_and_equity_rules() -> None:
    fut = InstrumentInfo("NIFTY-FUT", Product.FUTURE, lot_size=75, expiry_rank=1)
    o = OrderRequest(fut, Side.BUY, 150, D("26000"), stop_loss=D("25995"))
    assert "future_max_lots" in _rules(o)
    stock = InstrumentInfo("NSE:IRCTC-EQ", Product.EQ_DELIVERY)
    big = OrderRequest(stock, Side.BUY, 200, D("450"), stop_loss=D("445"))  # ₹90,000
    assert "equity_max_value" in _rules(big)
    short = OrderRequest(stock, Side.SELL, 10, D("450"), stop_loss=D("455"))
    assert "equity_no_short" in _rules(short)
    intraday = InstrumentInfo("NSE:IRCTC-EQ", Product.EQ_INTRADAY)
    assert "equity_no_short" not in _rules(
        OrderRequest(intraday, Side.SELL, 10, D("450"), stop_loss=D("455"))
    )


def test_rule_config_round_trip() -> None:
    cfg = RuleConfig(max_daily_loss=D("1500"), entry_start=time(9, 30), max_open_positions=2)
    assert RuleConfig.from_dict(cfg.to_dict()) == cfg
    assert RuleConfig.from_dict({"bogus": 1}) == RuleConfig()


# ------------------------------------------------------------------ auto-close
def _pos(qty, sl=None, tgt=None, product=Product.OPTION, sym="X"):
    return Position(sym, product, qty, D("100"), _ist(9, 30), D("0"), stop_loss=sl, target=tgt)


def test_stop_target_and_square_off() -> None:
    sq = time(15, 15)
    long_sl = decide_exits({"X": _pos(75, sl=D("90"))}, {"X": D("89.5")}, _ist(11, 0), sq)
    assert long_sl[0].reason is CloseReason.STOP_LOSS and long_sl[0].side is Side.SELL
    short_tgt = decide_exits({"X": _pos(-75, tgt=D("80"))}, {"X": D("79")}, _ist(11, 0), sq)
    assert short_tgt[0].reason is CloseReason.TARGET and short_tgt[0].side is Side.BUY
    assert decide_exits({"X": _pos(75, sl=D("90"))}, {"X": D("95")}, _ist(11, 0), sq) == []
    so = decide_exits({"X": _pos(75)}, {"X": D("95")}, _ist(15, 15), sq)
    assert so[0].reason is CloseReason.SQUARE_OFF and so[0].qty == 75
    # delivery holdings are not squared off
    held = {"X": _pos(10, product=Product.EQ_DELIVERY)}
    assert decide_exits(held, {"X": D("95")}, _ist(15, 20), sq) == []


def test_stop_wins_when_both_trigger_and_missing_price_skips() -> None:
    p = {"X": _pos(75, sl=D("100"), tgt=D("100"))}
    assert decide_exits(p, {"X": D("100")}, _ist(11, 0), time(15, 15))[0].reason is (
        CloseReason.STOP_LOSS
    )
    assert decide_exits(p, {}, _ist(11, 0), time(15, 15)) == []
