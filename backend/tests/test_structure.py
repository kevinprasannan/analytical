"""Market structure — swing HH/HL/LH/LL + Change of Character (COC) / Change
of Structure (COS), docs/05 §9h."""

from __future__ import annotations

from analytical_core.structure import scan_structure


def _rise(bars: list[tuple[float, float, float]], lo_h: float, hi_h: float, n: int) -> None:
    step = (hi_h - lo_h) / n
    for i in range(1, n + 1):
        h = lo_h + step * i
        bars.append((h, h - 2, h - 1))


def _fall(bars: list[tuple[float, float, float]], hi_h: float, lo_h: float, n: int) -> None:
    step = (hi_h - lo_h) / n
    for i in range(1, n + 1):
        h = hi_h - step * i
        bars.append((h, h - 2, h - 1))


def _bullish_coc_bearish_cos_bars() -> list[tuple[float, float, float]]:
    """Baseline SL/SH -> HL(94) -> HH(114) [bullish bootstrap] -> close breaks
    below the (by-then-updated) HL(98) -> COC bearish -> LH(101) then LL(73)
    -> COS bearish, confirmed. Hand-verified interactively before writing
    this test (same numbers)."""
    bars: list[tuple[float, float, float]] = [(100, 98, 99)]
    _fall(bars, 100, 90, 4)
    _rise(bars, 90, 104, 4)
    _fall(bars, 104, 96, 4)
    _rise(bars, 96, 114, 5)
    _fall(bars, 114, 100, 5)
    _rise(bars, 100, 103, 3)
    bars += [(99, 85, 86), (90, 82, 84), (92, 83, 87)]
    _rise(bars, 87, 101, 5)
    _fall(bars, 101, 75, 6)
    _rise(bars, 75, 80, 4)
    return bars


def _split(bars):
    return [b[0] for b in bars], [b[1] for b in bars], [b[2] for b in bars]


def test_insufficient_bars_returns_none():
    bars = _bullish_coc_bearish_cos_bars()[:10]
    h, lo, c = _split(bars)
    assert scan_structure(h, lo, c, params={"swing_lookback": 2}) is None


def test_bullish_bootstrap_then_bearish_coc_and_cos():
    bars = _bullish_coc_bearish_cos_bars()
    h, lo, c = _split(bars)
    ts = [f"t{i}" for i in range(len(bars))]
    r = scan_structure(h, lo, c, ts=ts, params={"swing_lookback": 2, "scan_bars": 100})
    assert r is not None
    assert r.bias == "BEARISH"
    assert r.pending_coc is None
    assert r.last_hh == 114.0
    assert r.last_lh == 101.0
    assert r.last_ll == 73.0

    kinds = [(e.kind, e.direction) for e in r.events]
    assert ("COC", "BEARISH") in kinds
    assert ("COS", "BEARISH") in kinds
    # COC fires before COS chronologically (events are most-recent-first)
    coc = next(e for e in r.events if e.kind == "COC")
    cos = next(e for e in r.events if e.kind == "COS")
    assert coc.index < cos.index
    assert coc.ts == "t26"
    assert cos.ts == "t41"


def test_coc_without_confirming_cos_leaves_bias_unchanged_but_pending():
    # same setup, truncated right after the COC bar — no LH/LL have had a
    # chance to confirm yet, so bias must still read the *old* (bullish)
    # structure with the break merely pending.
    bars = _bullish_coc_bearish_cos_bars()[:28]
    h, lo, c = _split(bars)
    r = scan_structure(h, lo, c, params={"swing_lookback": 2, "scan_bars": 100})
    assert r is not None
    assert r.bias == "BULLISH"
    assert r.pending_coc == "BEARISH"
    assert any(e.kind == "COC" and e.direction == "BEARISH" for e in r.events)
    assert not any(e.kind == "COS" for e in r.events)


def test_min_break_atr_mult_suppresses_a_noise_break():
    bars: list[tuple[float, float, float]] = [(100, 98, 99)]
    _fall(bars, 100, 90, 4)
    _rise(bars, 90, 104, 4)
    _fall(bars, 104, 96, 4)
    _rise(bars, 96, 114, 5)
    _fall(bars, 114, 100, 5)
    _rise(bars, 100, 103, 3)
    # a tiny break just below the tracked HL (98) — small enough that a
    # wide ATR gate should treat it as noise, not a real COC
    bars += [(99, 97.5, 97.8), (98, 97.0, 97.5), (99, 97.6, 98.3)]
    h, lo, c = _split(bars)
    p_base = {"swing_lookback": 2, "scan_bars": 100}
    r_off = scan_structure(h, lo, c, params=p_base)
    r_on = scan_structure(h, lo, c, params={**p_base, "min_break_atr_mult": 3.0, "atr_period": 5})
    assert r_off is not None and r_on is not None
    assert r_off.pending_coc == "BEARISH"
    assert r_on.pending_coc is None


def test_swings_are_classified_hh_hl_lh_ll_against_the_prior_same_side_swing():
    bars = _bullish_coc_bearish_cos_bars()
    h, lo, c = _split(bars)
    r = scan_structure(h, lo, c, params={"swing_lookback": 2, "scan_bars": 100})
    assert r is not None
    labelled = [s for s in r.swings if s.label is not None]
    assert labelled  # at least one classified swing
    for s in labelled:
        assert s.label in ("HH", "HL", "LH", "LL")
        assert (s.kind == "HIGH") == (s.label in ("HH", "LH"))
        assert (s.kind == "LOW") == (s.label in ("HL", "LL"))


def test_coc_and_cos_do_not_collide_on_the_same_bar():
    # Regression test for a real bug found via live NIFTY data (2026-10-08):
    # a COS firing on bar i could update `bias`/`last_hl` (or `last_lh`), and
    # if the COC-check ran *after* swing-confirmation processing within that
    # same bar, it would immediately see the just-flipped bias together with
    # a stale tracked level (confirmed on an earlier bar) and fire a brand
    # new, contradictory COC on the exact same bar as the COS. The fix moves
    # the COC-check to the top of each bar's processing, using only state as
    # it stood at the end of the *previous* bar.
    #
    # This scenario: bearish bootstrap -> bullish COC (t15) -> an HL confirms
    # (t20, last_hl=95) while `coc_pending` is still BULLISH -> an HH confirms
    # one bar later (t25, fires the COS) whose own close (88) sits *below*
    # that just-tracked HL (95). Pre-fix, the COC-check (running after swing
    # processing, with `coc_pending` now cleared to None) would have fired a
    # second, contradictory bearish COC at t25 alongside the COS.
    bars: list[tuple[float, float, float]] = [
        (100, 98, 99),
        (102, 100, 101),
        (105, 103, 104),
        (108, 106, 107),
        (104, 102, 103),
        (100, 98, 99),
        (96, 90, 93),
        (99, 95, 97),
        (101, 97, 99),
        (104, 100, 102),
        (101, 97, 99),
        (98, 94, 96),
        (93, 88, 90),
        (95, 90, 92),
        (97, 93, 95),
        (108, 104, 107),
        (106, 102, 104),
        (104, 100, 102),
        (99, 95, 97),
        (102, 98, 100),
        (105, 101, 103),
        (108, 104, 106),
        (112, 108, 110),
        (116, 112, 114),
        (110, 90, 92),
        (95, 85, 88),
    ]
    h, lo, c = _split(bars)
    ts = [f"t{i}" for i in range(len(bars))]
    r = scan_structure(
        h, lo, c, ts=ts, params={"swing_lookback": 2, "scan_bars": 100, "max_events": 50}
    )
    assert r is not None

    coc = next(e for e in r.events if e.kind == "COC" and e.direction == "BULLISH")
    cos = next(e for e in r.events if e.kind == "COS" and e.direction == "BULLISH")
    assert coc.ts == "t15"
    assert cos.ts == "t25"
    assert cos.price == 88

    # the discriminating assertion: no two events may share the same bar
    ts_seen = [e.ts for e in r.events]
    assert len(ts_seen) == len(set(ts_seen)), f"same-bar event collision: {r.events}"

    assert r.bias == "BULLISH"
    assert r.pending_coc is None


def test_events_and_swings_are_capped_and_most_recent_first():
    bars = _bullish_coc_bearish_cos_bars()
    h, lo, c = _split(bars)
    r = scan_structure(
        h, lo, c, params={"swing_lookback": 2, "scan_bars": 100, "max_events": 1, "max_swings": 2}
    )
    assert r is not None
    assert len(r.events) <= 1
    assert len(r.swings) <= 2
    idxs = [s.index for s in r.swings]
    assert idxs == sorted(idxs, reverse=True)
