"""Gold / USD-INR day-wise reference table (docs/07 §4.28). Read-only, descriptive."""

from __future__ import annotations

from pydantic import BaseModel, Field


class GoldSeriesMeta(BaseModel):
    column: str  # usd | usdinr | inr | goldbees | mcx
    key: str  # instruments.contract_key — usable as the Astro `underlying`
    label: str
    currency: str
    n: int  # daily observations loaded (0 => the series has not been loaded)
    first: str | None = None
    last: str | None = None


class GoldDayRow(BaseModel):
    d: str  # ISO date
    usd: float | None = None  # LBMA PM fix, USD per troy oz (AM fix if no PM)
    usd_chg: float | None = None  # % vs the previous observation of the same series
    usdinr: float | None = None
    usdinr_chg: float | None = None
    inr: float | None = None  # INR per 10 g, international parity (ex duty / GST)
    inr_chg: float | None = None
    goldbees: float | None = None  # NSE Gold BeES close, INR
    goldbees_chg: float | None = None
    mcx: float | None = None  # MCX GOLD front-month close, INR per 10 g
    mcx_chg: float | None = None


class GoldDailyResponse(BaseModel):
    first: str | None = None
    last: str | None = None
    total: int  # dates in range, before pagination
    limit: int
    offset: int
    sort: str
    series: list[GoldSeriesMeta] = Field(default_factory=list)
    items: list[GoldDayRow] = Field(default_factory=list)
