"""``app.paper.service`` end to end against PostgreSQL (docs/18) — fake price feed, no broker."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from analytical_core.enums import InstrumentSegment, InstrumentType, OptionType
from app.config import get_settings
from app.db import models as m
from app.paper import service as svc
from app.paper.model import CloseReason, Product, Side

pytestmark = pytest.mark.db

IST = ZoneInfo("Asia/Kolkata")
D = Decimal
EXPIRY = date(2026, 12, 8)
MON_10 = datetime(2026, 12, 7, 10, 0, tzinfo=IST)


@pytest.fixture()
def session(migrated_engine):
    with Session(migrated_engine) as s:
        yield s


def _inst(s: Session, key: str, **kw) -> int:
    i = m.Instrument(contract_key=key, symbol="NIFTY", **kw)
    s.add(i)
    s.flush()
    s.add(
        m.ProviderInstrumentMap(
            instrument_id=i.id, provider=get_settings().active_provider, provider_symbol=f"P|{key}"
        )
    )
    s.flush()
    return i.id


@pytest.fixture()
def chain(session: Session) -> dict[str, str]:
    idx = _inst(
        session,
        "NIFTY-INDEX",
        segment=InstrumentSegment.INDEX,
        instrument_type=InstrumentType.INDEX,
        is_tracked=True,
    )
    keys = {}
    for k in (25700, 25800, 25900):
        key = f"NIFTY-OPT-2026-12-08-{k}-CE"
        _inst(
            session,
            key,
            segment=InstrumentSegment.OPT,
            instrument_type=InstrumentType.OPTION,
            is_tracked=True,
            underlying_id=idx,
            expiry_date=EXPIRY,
            strike_price=D(k),
            option_type=OptionType.CE,
            lot_size=75,
        )
        keys[k] = key
    session.commit()
    return keys


class Feed:
    def __init__(self, prices: dict[str, Decimal]):
        self.prices = prices

    def __call__(self, syms):
        return {s: self.prices[s] for s in syms if s in self.prices}


def _feed(chain, opt_px: str = "100") -> Feed:
    return Feed({"P|NIFTY-INDEX": D("25810"), f"P|{chain[25800]}": D(opt_px)})


def test_buy_fills_with_slippage_charges_and_levels(session, chain) -> None:
    feed = _feed(chain)
    res = svc.place_order(
        session,
        symbol=chain[25800],
        product=Product.OPTION,
        side=Side.BUY,
        qty=75,
        stop_loss=D("92"),
        target=D("120"),
        now=MON_10,
        price_fn=feed,
    )
    assert res.accepted, res.violations
    assert res.order.fill_price == D("100.05")  # 100 × 1.0005, on the 0.05 tick
    fill = session.execute(select(m.PaperFill)).scalar_one()
    assert fill.charges > 0 and "gst" in fill.charge_breakdown
    pos = svc.positions_view(session, now=MON_10, price_fn=feed)[0]
    assert pos["net_qty"] == 75 and pos["stop_loss"] == D("92") and pos["target"] == D("120")
    assert pos["unrealized_pnl"] == (D("100") - D("100.05")) * 75
    summary = svc.account_summary(session, now=MON_10, price_fn=feed)
    assert summary["open_positions"] == 1 and summary["entries_today"] == 1


def test_rule_breach_is_stored_as_rejected_without_a_fill(session, chain) -> None:
    res = svc.place_order(
        session,
        symbol=chain[25800],
        product=Product.OPTION,
        side=Side.BUY,
        qty=75,
        now=MON_10,
        price_fn=_feed(chain),
    )
    assert not res.accepted
    assert {v.rule for v in res.violations} == {"stop_loss_required"}
    assert res.order.status == "REJECTED" and res.order.violations
    assert session.execute(select(m.PaperFill)).first() is None


def test_weekend_entry_rejected(session, chain) -> None:
    sunday = datetime(2026, 12, 6, 10, 0, tzinfo=IST)
    res = svc.place_order(
        session,
        symbol=chain[25800],
        product=Product.OPTION,
        side=Side.BUY,
        qty=75,
        stop_loss=D("92"),
        now=sunday,
        price_fn=_feed(chain),
    )
    assert "entry_window" in {v.rule for v in res.violations}


def test_autoclose_on_stop_then_stats(session, chain) -> None:
    svc.place_order(
        session,
        symbol=chain[25800],
        product=Product.OPTION,
        side=Side.BUY,
        qty=75,
        stop_loss=D("92"),
        now=MON_10,
        price_fn=_feed(chain),
    )
    later = datetime(2026, 12, 7, 11, 0, tzinfo=IST)
    out = svc.run_autoclose(session, now=later, price_fn=_feed(chain, "91"))
    assert len(out) == 1 and out[0].accepted and out[0].order.source == "STOP_LOSS"
    assert svc.positions_view(session, now=later, price_fn=_feed(chain, "91")) == []
    assert session.execute(select(m.PaperPositionLevel)).first() is None
    st = svc.stats(session)
    assert st["closed_trades"] == 1 and st["losses"] == 1
    # sold at 91 × (1 − 0.05%) = 90.95 vs 100.05 entry
    assert st["gross_realized"] == (D("90.95") - D("100.05")) * 75


def test_square_off_closes_intraday_and_nothing_outside_session(session, chain) -> None:
    svc.place_order(
        session,
        symbol=chain[25800],
        product=Product.OPTION,
        side=Side.BUY,
        qty=75,
        stop_loss=D("92"),
        now=MON_10,
        price_fn=_feed(chain),
    )
    after_close = datetime(2026, 12, 7, 15, 45, tzinfo=IST)
    assert svc.run_autoclose(session, now=after_close, price_fn=_feed(chain, "105")) == []
    sq = datetime(2026, 12, 7, 15, 15, tzinfo=IST)
    out = svc.run_autoclose(session, now=sq, price_fn=_feed(chain, "105"))
    assert out[0].order.source == CloseReason.SQUARE_OFF.value


def test_manual_close_always_allowed(session, chain) -> None:
    svc.place_order(
        session,
        symbol=chain[25800],
        product=Product.OPTION,
        side=Side.BUY,
        qty=75,
        stop_loss=D("92"),
        now=MON_10,
        price_fn=_feed(chain),
    )
    svc.update_rules(session, {"max_daily_loss": "1"})  # loss limit already exceeded
    late = datetime(2026, 12, 7, 15, 10, tzinfo=IST)  # after the entry window
    res = svc.close_position(session, chain[25800], now=late, price_fn=_feed(chain, "95"))
    assert res is not None and res.accepted


def test_far_strike_rejected_by_atm_rule(session, chain) -> None:
    svc.update_rules(session, {"option_max_strikes_from_atm": 0})
    res = svc.place_order(
        session,
        symbol=chain[25900],
        product=Product.OPTION,
        side=Side.BUY,
        qty=75,
        stop_loss=D("1"),
        now=MON_10,
        price_fn=Feed({"P|NIFTY-INDEX": D("25810"), f"P|{chain[25900]}": D("10")}),
    )
    assert "option_strike" in {v.rule for v in res.violations}


def test_daily_loss_kill_switch_closes_everything(session, chain) -> None:
    svc.update_rules(
        session,
        {"max_daily_loss": "500", "count_open_risk": False, "max_risk_per_trade": "100000"},
    )
    for k in (25800, 25900):
        r = svc.place_order(
            session,
            symbol=chain[k],
            product=Product.OPTION,
            side=Side.BUY,
            qty=75,
            stop_loss=D("1"),
            now=MON_10,
            price_fn=Feed({"P|NIFTY-INDEX": D("25810"), f"P|{chain[k]}": D("20")}),
        )
        assert r.accepted, r.violations
    later = datetime(2026, 12, 7, 11, 0, tzinfo=IST)
    down = Feed(
        {"P|NIFTY-INDEX": D("25700"), f"P|{chain[25800]}": D("15"), f"P|{chain[25900]}": D("15")}
    )
    out = svc.run_autoclose(session, now=later, price_fn=down)  # 2 × 75 × ≈ −5 ≈ −750
    assert len(out) == 2 and {o.order.source for o in out} == {CloseReason.DAILY_LOSS.value}
    assert svc.positions_view(session, now=later, price_fn=down) == []
