"""Market structure — swing HH/HL/LH/LL + Change of Character (COC) / Change
of Structure (COS) (docs/07 §4.25, docs/05 §9h).

For 5m / 15m / 30m / 1h / 4h / 1D (30m folded from 5m, 4h folded from 1h —
neither is a native timeframe). Computed on read, not persisted, not
scored — descriptive, no BUY/SELL.
"""

from __future__ import annotations

from pydantic import BaseModel


class StructureEvent(BaseModel):
    kind: str  # COC | COS
    direction: str  # BULLISH | BEARISH — the bias this event signals (COC) or confirms (COS)
    ts: str | None = None
    level: float  # the swing level that was broken
    price: float  # the triggering close


class StructureSwing(BaseModel):
    kind: str  # HIGH | LOW
    price: float
    ts: str | None = None
    label: str | None = None  # HH | LH | HL | LL | null (first swing of its side)


class StructureRead(BaseModel):
    bias: str  # BULLISH | BEARISH | NEUTRAL — confirmed structure, only changes on a COS
    pending_coc: str | None = None  # direction of an unconfirmed COC awaiting its COS
    pending_coc_ts: str | None = None
    last_hh: float | None = None
    last_hl: float | None = None
    last_lh: float | None = None
    last_ll: float | None = None
    last_event: StructureEvent | None = None
    events: list[StructureEvent] = []  # most-recent-first, capped
    swings: list[StructureSwing] = []  # most-recent-first, capped
    last_price: float
    last_ts: str | None = None
    bars_scanned: int


class StructureColumn(BaseModel):
    timeframe: str  # M5 | M15 | M30 | H1 | H4 | D1
    status: str  # OK | INSUFFICIENT_DATA | NOT_APPLICABLE
    as_of_ts: str | None = None
    reason: str | None = None
    read: StructureRead | None = None


class StructureGridResponse(BaseModel):
    instrument_id: int
    contract_key: str
    instrument_type: str
    generated_at: str
    columns: list[StructureColumn]
    structure_version: str
