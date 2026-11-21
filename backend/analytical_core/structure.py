"""Market structure — swing highs/lows classified HH/HL/LH/LL, and the two
ICT/SMC break events built on top of them: **Change of Character (COC)** and
**Change of Structure (COS)**.

Pure and deterministic. Owner-pasted algorithm (2026-10-07):

    Bullish structure tracks the last Higher Low (HL). A candle **close**
    below that HL is a bearish COC — a warning the trend may be turning,
    not yet a confirmed reversal. If price then goes on to print a Lower
    High (LH) *and* a Lower Low (LL), that's a bearish COS — the
    structural shift is confirmed and the tracked bias flips to BEARISH.
    The bearish case is the mirror: bullish COC on a close above the last
    Lower High (LH), confirmed bearish-to-bullish COS once a Higher Low
    (HL) *and* Higher High (HH) follow.

Deliberately **close-based**, not wick-based (a wick alone proves nothing
about where the market actually wants to trade) — with an optional minimum
break distance (`min_break_atr_mult` × Wilder ATR) to filter noise breaks,
same idea the owner's own notes called out. Implemented as a genuine state
machine (bar-by-bar, swings become "visible" only once fractal-confirmed)
rather than a naive high>prev_high / low<prev_low check, per the owner's
own closing note.

Descriptive: structure bias + COC/COS event history, not a trade signal.
No BUY/SELL, no entry/target/stop.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from analytical_core.indicators._common import wilder_atr

STRUCTURE_VERSION = "0.1.0"

DEFAULTS: dict[str, float] = {
    "swing_lookback": 3,  # fractal strictness each side of a swing (bars)
    "min_break_atr_mult": 0.0,  # 0 = off; e.g. 0.1 requires close beyond level +/- 0.1*ATR
    "atr_period": 14,
    "scan_bars": 300,  # how far back to look (bounds the state-machine replay)
    "max_events": 10,  # cap on returned COC/COS history
    "max_swings": 12,  # cap on returned recent swing points
}


class StructureBias(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"  # no confirmed structure yet (too early in the series)


class SwingKind(StrEnum):
    HIGH = "HIGH"
    LOW = "LOW"


class SwingLabel(StrEnum):
    HH = "HH"  # Higher High
    HL = "HL"  # Higher Low
    LH = "LH"  # Lower High
    LL = "LL"  # Lower Low


class StructureEventKind(StrEnum):
    COC = "COC"  # Change of Character — close-based break of the tracked level
    COS = "COS"  # Change of Structure — the break above is confirmed by HH/HL or LL/LH


@dataclass(frozen=True, slots=True)
class SwingPoint:
    index: int
    kind: str  # HIGH | LOW
    price: float
    ts: str | None
    label: str | None  # HH | LH | HL | LL | None (first swing of its kind — nothing to compare)


@dataclass(frozen=True, slots=True)
class StructureEvent:
    kind: str  # COC | COS
    direction: str  # BULLISH | BEARISH — the bias this event signals (COC) or confirms (COS)
    index: int  # bar index the event fired on
    ts: str | None
    level: float  # the swing level that was broken
    price: float  # the triggering close


@dataclass(frozen=True, slots=True)
class StructureRead:
    bias: str  # confirmed structure bias — only changes on a COS
    pending_coc: str | None  # direction of an unconfirmed COC awaiting its COS, or None
    pending_coc_ts: str | None
    last_hh: float | None
    last_hl: float | None
    last_lh: float | None
    last_ll: float | None
    last_event: StructureEvent | None  # most recent COC or COS (whichever is later)
    events: list[StructureEvent] = field(default_factory=list)  # most-recent-first, capped
    swings: list[SwingPoint] = field(default_factory=list)  # most-recent-first, capped
    last_price: float = 0.0
    last_ts: str | None = None
    bars_scanned: int = 0
    structure_version: str = STRUCTURE_VERSION


def _swings(vals: Sequence[float], k: int, *, high: bool) -> list[int]:
    """Fractal swing indices: ``k`` bars strictly left AND right must all be on
    the losing side of the candidate. Same convention `analytical_core.fvg`
    already uses (not `order_block.py`'s combined-window variant — the two
    pre-existing implementations in this codebase already disagree, there is
    no single shared helper to import)."""
    out: list[int] = []
    n = len(vals)
    for i in range(k, n - k):
        v = vals[i]
        left = vals[i - k : i]
        right = vals[i + 1 : i + 1 + k]
        if high:
            if all(v > x for x in left) and all(v > x for x in right):
                out.append(i)
        elif all(v < x for x in left) and all(v < x for x in right):
            out.append(i)
    return out


def scan_structure(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    *,
    ts: Sequence[str] | None = None,
    params: Mapping[str, float] | None = None,
) -> StructureRead | None:
    """``highs``/``lows``/``closes`` chronological, same length. Replays the
    series bar-by-bar as a state machine: fractal swings become "visible"
    only once confirmed (``swing_lookback`` bars after they occur), each is
    classified HH/HL/LH/LL against the previous swing of the same side, and
    every bar's close is checked against the tracked level for a COC once
    there's something to track. ``None`` when there aren't enough bars for
    even one classified swing of each side."""
    p = {**DEFAULTS, **(params or {})}
    k = int(p["swing_lookback"])
    scan = int(p["scan_bars"])
    atr_period = int(p["atr_period"])
    min_break_atr_mult = float(p["min_break_atr_mult"])
    n = len(closes)
    if n < max(4 * k + 10, 2 * k + 2):
        return None

    start = max(0, n - scan)
    h = list(highs[start:])
    lo = list(lows[start:])
    cl = list(closes[start:])
    t = list(ts[start:]) if ts is not None else None
    m = len(cl)

    atr = (
        wilder_atr(highs, lows, closes, atr_period) if min_break_atr_mult > 0 else None
    )  # on the *full* series — ATR needs real history, not just the replay window

    def _tsat(i: int) -> str | None:
        return t[i] if t is not None and 0 <= i < len(t) else None

    swing_high_idx = sorted(_swings(h, k, high=True))
    swing_low_idx = sorted(_swings(lo, k, high=False))
    # LOWs processed before HIGHs whenever both confirm on the same bar — an
    # arbitrary but *fixed* tie-break (this is a genuine, if rare, case: a
    # low and a high swing centred k bars apart can confirm simultaneously),
    # so the replay is deterministic rather than depending on set-iteration
    # order (the original version did, and gave a different bootstrap/COS
    # result run to run for exactly this edge case).
    confirms_at: dict[int, list[tuple[str, int]]] = {}
    for s in swing_low_idx:
        confirms_at.setdefault(s + k, []).append((SwingKind.LOW.value, s))
    for s in swing_high_idx:
        confirms_at.setdefault(s + k, []).append((SwingKind.HIGH.value, s))

    prev_high_price: float | None = None
    prev_low_price: float | None = None
    last_hh: float | None = None
    last_hl: float | None = None
    last_lh: float | None = None
    last_ll: float | None = None

    bias = StructureBias.NEUTRAL.value
    coc_pending: str | None = None
    coc_index: int | None = None
    coc_ts: str | None = None
    have_opposite_leg = False  # the LH (bearish) / HL (bullish) half of a COS, seen since the COC

    events: list[StructureEvent] = []
    swings_out: list[SwingPoint] = []

    for i in range(m):
        # close-based COC check runs *before* this bar's swing confirmations
        # are processed — using the bias/tracked-level exactly as they stood
        # at the end of the previous bar. Processing swing confirmations
        # first (as an earlier version did) let a COS fire on bar i and
        # immediately contaminate the same bar's COC check with a level that
        # only became "the tracked level" because of that very COS — e.g. a
        # bullish COS confirms, last_hl jumps to the just-confirmed HL, and
        # that HL (itself a lagged, k-bars-old data point) can already sit
        # above this same bar's close, firing a contradictory bearish COC on
        # the identical bar as the bullish COS. A close can only react to
        # information that was actually knowable before this bar closed.
        if coc_pending is None:
            if bias == StructureBias.BULLISH.value and last_hl is not None:
                margin = (min_break_atr_mult * atr) if atr else 0.0
                if cl[i] < last_hl - margin:
                    coc_pending = StructureBias.BEARISH.value
                    coc_index = i
                    coc_ts = _tsat(i)
                    have_opposite_leg = False
                    events.append(
                        StructureEvent(
                            kind=StructureEventKind.COC.value,
                            direction=StructureBias.BEARISH.value,
                            index=i,
                            ts=coc_ts,
                            level=last_hl,
                            price=cl[i],
                        )
                    )
            elif bias == StructureBias.BEARISH.value and last_lh is not None:
                margin = (min_break_atr_mult * atr) if atr else 0.0
                if cl[i] > last_lh + margin:
                    coc_pending = StructureBias.BULLISH.value
                    coc_index = i
                    coc_ts = _tsat(i)
                    have_opposite_leg = False
                    events.append(
                        StructureEvent(
                            kind=StructureEventKind.COC.value,
                            direction=StructureBias.BULLISH.value,
                            index=i,
                            ts=coc_ts,
                            level=last_lh,
                            price=cl[i],
                        )
                    )

        for kind, s in confirms_at.get(i, ()):
            if kind == SwingKind.HIGH.value:
                price = h[s]
                label = None
                if prev_high_price is not None:
                    label = SwingLabel.HH.value if price > prev_high_price else SwingLabel.LH.value
                prev_high_price = price
                if label == SwingLabel.HH.value:
                    last_hh = price
                    if (
                        bias == StructureBias.NEUTRAL.value
                        and last_hl is not None
                        and coc_pending is None
                    ):
                        bias = StructureBias.BULLISH.value  # bootstrap: first HH after an HL
                    if (
                        coc_pending == StructureBias.BULLISH.value
                        and have_opposite_leg
                        and s > (coc_index if coc_index is not None else -1)
                    ):
                        events.append(
                            StructureEvent(
                                kind=StructureEventKind.COS.value,
                                direction=StructureBias.BULLISH.value,
                                index=i,
                                ts=_tsat(i),
                                level=price,
                                price=cl[i],
                            )
                        )
                        bias = StructureBias.BULLISH.value
                        coc_pending = None
                        have_opposite_leg = False
                elif label == SwingLabel.LH.value:
                    last_lh = price
                    if coc_pending == StructureBias.BEARISH.value and s > (
                        coc_index if coc_index is not None else -1
                    ):
                        have_opposite_leg = True
                swings_out.append(
                    SwingPoint(index=start + s, kind=kind, price=price, ts=_tsat(s), label=label)
                )
            else:
                price = lo[s]
                label = None
                if prev_low_price is not None:
                    label = SwingLabel.HL.value if price > prev_low_price else SwingLabel.LL.value
                prev_low_price = price
                if label == SwingLabel.LL.value:
                    last_ll = price
                    if (
                        bias == StructureBias.NEUTRAL.value
                        and last_lh is not None
                        and coc_pending is None
                    ):
                        bias = StructureBias.BEARISH.value  # bootstrap: first LL after an LH
                    if (
                        coc_pending == StructureBias.BEARISH.value
                        and have_opposite_leg
                        and s > (coc_index if coc_index is not None else -1)
                    ):
                        events.append(
                            StructureEvent(
                                kind=StructureEventKind.COS.value,
                                direction=StructureBias.BEARISH.value,
                                index=i,
                                ts=_tsat(i),
                                level=price,
                                price=cl[i],
                            )
                        )
                        bias = StructureBias.BEARISH.value
                        coc_pending = None
                        have_opposite_leg = False
                elif label == SwingLabel.HL.value:
                    last_hl = price
                    if coc_pending == StructureBias.BULLISH.value and s > (
                        coc_index if coc_index is not None else -1
                    ):
                        have_opposite_leg = True
                swings_out.append(
                    SwingPoint(index=start + s, kind=kind, price=price, ts=_tsat(s), label=label)
                )

    events.sort(key=lambda e: e.index, reverse=True)
    swings_out.sort(key=lambda s: s.index, reverse=True)

    return StructureRead(
        bias=bias,
        pending_coc=coc_pending,
        pending_coc_ts=coc_ts if coc_pending else None,
        last_hh=round(last_hh, 4) if last_hh is not None else None,
        last_hl=round(last_hl, 4) if last_hl is not None else None,
        last_lh=round(last_lh, 4) if last_lh is not None else None,
        last_ll=round(last_ll, 4) if last_ll is not None else None,
        last_event=events[0] if events else None,
        events=events[: int(p["max_events"])],
        swings=swings_out[: int(p["max_swings"])],
        last_price=round(cl[-1], 4),
        last_ts=_tsat(m - 1),
        bars_scanned=m,
    )
