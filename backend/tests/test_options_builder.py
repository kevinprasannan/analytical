"""Manual option-strategy builder — payoff, booked legs, flat per-trade charges
(docs/05 §11.7). Pure; no database."""

from __future__ import annotations

import pytest

from analytical_core.options import (
    BuilderConfig,
    BuilderLegInput,
    build_payoff,
    payoff_to_dict,
)

LOT = 75
CFG = BuilderConfig(lot_size=LOT, charge_per_trade=50.0, ladder_step=50.0)
SPOT = 23_200.0


def _leg(opt, strike, side, entry, *, lots=1, exit_price=None, ltp=None, opening_charge=True):
    return BuilderLegInput(
        option_type=opt,
        strike=strike,
        side=side,
        lots=lots,
        entry_price=entry,
        exit_price=exit_price,
        opening_charge=opening_charge,
        ltp_now=ltp,
    )


def _condor(**kw):
    return [
        _leg("CE", 23_400, "SELL", 100, **kw),
        _leg("CE", 23_500, "BUY", 60, **kw),
        _leg("PE", 23_000, "SELL", 90, **kw),
        _leg("PE", 22_900, "BUY", 50, **kw),
    ]


def test_iron_condor_golden_numbers():
    p = build_payoff(_condor(), spot=SPOT, config=CFG)
    # credit = (100 - 60 + 90 - 50) * 75 = 6000 ; 4 opening trades = 200
    assert p.net_premium_open == 6000.0
    assert p.open_trades == 4 and p.close_trades == 0
    assert p.charges_paid == 200.0
    assert p.max_profit == 5800.0  # 6000 - 200
    assert p.max_loss == -1700.0  # (100 wing - 80 credit) * 75 + 200
    assert not p.unbounded_profit and not p.unbounded_loss
    # 5800 / 75 = 77.33 points of room either side of the short strikes
    assert p.breakevens == (22_922.67, 23_477.33)


def test_charges_count_every_trade_including_reopened_strike():
    # book the 23400 CE short at 60 (was 100), then re-open the SAME strike at 80:
    # rows: booked(open+close = 2 trades) + fresh open (1 trade) = 3 x 50 = 150
    legs = [
        _leg("CE", 23_400, "SELL", 100, exit_price=60),
        _leg("CE", 23_400, "SELL", 80, ltp=75),
    ]
    p = build_payoff(legs, spot=SPOT, config=CFG)
    assert p.open_trades == 2 and p.close_trades == 1
    assert p.charges_paid == 150.0
    assert p.legs[0].charges == 100.0 and p.legs[1].charges == 50.0
    assert p.realized_pnl == 3000.0  # (100 - 60) * 75, short leg gains as premium falls
    assert p.exit_charges_if_closed_now == 50.0  # only the one open leg


def test_net_now_and_if_closed_now():
    legs = [_leg("CE", 23_400, "SELL", 100, ltp=90)]
    p = build_payoff(legs, spot=SPOT, config=CFG)
    assert p.unrealized_pnl == 750.0  # (100 - 90) * 75
    assert p.net_now == 700.0  # minus the 50 opening charge
    assert p.net_if_closed_now == 650.0  # minus a further 50 to square off


def test_net_now_none_when_an_open_leg_has_no_ltp():
    p = build_payoff([_leg("CE", 23_400, "SELL", 100)], spot=SPOT, config=CFG)
    assert p.unrealized_pnl is None and p.net_now is None and p.net_if_closed_now is None
    assert any("no live LTP" in c for c in p.caveats)


def test_naked_short_call_is_unbounded_loss():
    p = build_payoff([_leg("CE", 23_400, "SELL", 100)], spot=SPOT, config=CFG)
    assert p.unbounded_loss and p.max_loss is None
    assert p.max_profit == 7450.0  # 100 * 75 - 50 charge
    assert p.breakevens == (23_499.33,)  # 23400 + 7450/75


def test_long_call_is_unbounded_profit():
    p = build_payoff([_leg("CE", 23_400, "BUY", 100)], spot=SPOT, config=CFG)
    assert p.unbounded_profit and p.max_profit is None
    assert p.max_loss == -7550.0  # 100 * 75 + 50


def test_booked_realized_pnl_shifts_the_whole_payoff():
    open_only = build_payoff([_leg("CE", 23_400, "SELL", 100)], spot=SPOT, config=CFG)
    with_booked = build_payoff(
        [_leg("CE", 23_400, "SELL", 100), _leg("PE", 23_000, "BUY", 80, exit_price=120)],
        spot=SPOT,
        config=CFG,
    )
    # booked long put: +40 pts * 75 = +3000, minus 2 trades (100) => +2900 net shift
    assert with_booked.realized_pnl == 3000.0
    shift = with_booked.max_profit - open_only.max_profit
    assert shift == pytest.approx(3000.0 - 100.0)
    # ...and every ladder row moves by the same amount
    a = {r.spot: r.pnl for r in open_only.ladder}
    for r in with_booked.ladder:
        if r.spot in a:
            assert r.pnl - a[r.spot] == pytest.approx(2900.0)


def test_all_booked_is_flat_and_has_no_ladder():
    p = build_payoff(_condor(exit_price=None)[:1], spot=SPOT, config=CFG)
    assert p.ladder  # sanity: an open leg does produce a ladder
    closed = build_payoff([_leg("CE", 23_400, "SELL", 100, exit_price=40)], spot=SPOT, config=CFG)
    assert closed.open_legs == 0 and closed.ladder == () and closed.breakevens == ()
    assert closed.realized_pnl == 4500.0
    assert closed.charges_paid == 100.0
    assert closed.pop is None
    assert closed.max_profit == closed.max_loss == 4400.0


def test_ladder_matches_direct_expiry_math_and_tags():
    p = build_payoff(_condor(), spot=SPOT, config=CFG)
    spots = [r.spot for r in p.ladder]
    assert spots == sorted(spots)
    by = {r.spot: r for r in p.ladder}
    # inside both short strikes every option expires worthless: full credit less charges
    assert by[23_200.0].pnl == 5800.0
    assert "spot" in by[23_200.0].tags
    # pinned exactly on a short strike: still worthless
    assert by[23_400.0].pnl == 5800.0 and "strike" in by[23_400.0].tags
    # beyond the long wing the loss is capped
    assert by[23_600.0].pnl == -1700.0
    # breakevens get their own rows, at zero
    for be in p.breakevens:
        assert by[be].pnl == 0.0 and "breakeven" in by[be].tags
    # gross = net + the 200 of charges
    assert by[23_200.0].pnl_gross == 6000.0


def test_pop_is_a_probability_and_falls_with_a_tighter_condor():
    wide = build_payoff(
        _condor(), spot=SPOT, config=CFG, atm_iv=0.14, t_years=7 / 365, risk_free_rate=0.06
    )
    tight = build_payoff(
        [
            _leg("CE", 23_250, "SELL", 100),
            _leg("CE", 23_350, "BUY", 60),
            _leg("PE", 23_150, "SELL", 90),
            _leg("PE", 23_050, "BUY", 50),
        ],
        spot=SPOT,
        config=CFG,
        atm_iv=0.14,
        t_years=7 / 365,
        risk_free_rate=0.06,
    )
    assert wide.pop_basis == "LOGNORMAL_IV"
    assert 0.0 < tight.pop < wide.pop < 1.0
    assert build_payoff(_condor(), spot=SPOT, config=CFG).pop is None  # no IV -> no PoP


def test_zero_charge_removes_charges_entirely():
    cfg = BuilderConfig(lot_size=LOT, charge_per_trade=0.0)
    p = build_payoff(_condor(), spot=SPOT, config=cfg)
    assert p.charges_paid == 0.0 and p.max_profit == 6000.0


def test_lots_scale_quantity():
    p = build_payoff([_leg("CE", 23_400, "SELL", 100, lots=3)], spot=SPOT, config=CFG)
    assert p.legs[0].qty == 3 * LOT
    assert p.net_premium_open == 100 * 3 * LOT
    assert p.charges_paid == 50.0  # flat per trade, not per lot


@pytest.mark.parametrize(
    "bad",
    [
        [],
        [_leg("XX", 23_400, "SELL", 100)],
        [_leg("CE", 23_400, "HOLD", 100)],
        [_leg("CE", 23_400, "SELL", 100, lots=0)],
        [_leg("CE", -1, "SELL", 100)],
        [_leg("CE", 23_400, "SELL", -5)],
    ],
)
def test_invalid_input_is_rejected(bad):
    with pytest.raises(ValueError):
        build_payoff(bad, spot=SPOT, config=CFG)


def test_payoff_to_dict_is_json_shaped():
    d = payoff_to_dict(build_payoff(_condor(), spot=SPOT, config=CFG))
    assert d["breakevens"] == [22_922.67, 23_477.33]
    assert d["disclaimer"] and d["ladder"][0].keys() >= {"spot", "pnl", "pnl_gross", "tags"}
    assert [lg["status"] for lg in d["legs"]] == ["OPEN"] * 4


def test_partial_exit_splits_a_leg_without_a_second_opening_charge():
    # SELL 3 lots of 23400 CE @100, then exit 1 lot @60. The UI models that as a booked
    # 1-lot row plus a 2-lot remainder that carries no opening charge of its own:
    # real trades = 1 opening order + 1 partial closing order = 2 x 50.
    legs = [
        _leg("CE", 23_400, "SELL", 100, lots=1, exit_price=60),
        _leg("CE", 23_400, "SELL", 100, lots=2, ltp=90, opening_charge=False),
    ]
    p = build_payoff(legs, spot=SPOT, config=CFG)
    assert p.open_trades == 1 and p.close_trades == 1
    assert p.charges_paid == 100.0
    assert p.legs[0].charges == 100.0 and p.legs[1].charges == 0.0
    assert p.realized_pnl == 3000.0  # 1 lot: (100 - 60) x 75
    assert p.unrealized_pnl == 1500.0  # 2 lots: (100 - 90) x 150
    assert p.net_now == 3000.0 + 1500.0 - 100.0
    assert p.exit_charges_if_closed_now == 50.0  # one closing order for the remainder
    # closing the remainder later costs only a closing trade
    later = [legs[0], _leg("CE", 23_400, "SELL", 100, lots=2, exit_price=90, opening_charge=False)]
    assert build_payoff(later, spot=SPOT, config=CFG).charges_paid == 150.0
