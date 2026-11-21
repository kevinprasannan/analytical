"""The gold reference series and their CSV -> daily-bar conversion (pure: no DB, no network)."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
BAR_OPEN_IST = time(9, 15)  # same bar-open convention as every NIFTY D1 bar (docs/03 §2)


@dataclass(frozen=True, slots=True)
class GoldSeries:
    key: str  # instruments.contract_key
    symbol: str
    label: str
    exchange: str
    currency: str
    csv_name: str
    provider: (
        str  # ohlcv_bars.provider — exactly one per instrument (the astro SQL does not filter it)
    )
    kind: str  # price_col:<col> = single price/day (O=H=L=C) | ohlc = real OHLC
    price_col: str | None = None
    fallback_col: str | None = None
    has_volume: bool = False
    weekdays_only: bool = False  # drop Sat/Sun rows (Yahoo's FX series carries weekend prints)


SERIES: tuple[GoldSeries, ...] = (
    GoldSeries(
        "GOLD-USD-INDEX",
        "GOLD-USD",
        "Gold USD/oz (LBMA PM fix)",
        "LBMA",
        "USD",
        "gold_usd_daily.csv",
        "lbma",
        "price",
        price_col="usd_pm",
        fallback_col="usd_am",
    ),
    GoldSeries(
        "GOLD-INR-INDEX",
        "GOLD-INR",
        "Gold INR/10g (LBMA x USDINR, parity)",
        "DERIVED",
        "INR",
        "gold_inr_10g_daily.csv",
        "derived",
        "price",
        price_col="inr_per_10g",
    ),
    GoldSeries(
        "USDINR-INDEX",
        "USDINR",
        "USD/INR",
        "FX",
        "INR",
        "usdinr_daily.csv",
        "fx",
        "price",
        price_col="usdinr",
        weekdays_only=True,
    ),
    GoldSeries(
        "GOLDBEES-INDEX",
        "GOLDBEES",
        "Gold BeES ETF (NSE)",
        "NSE",
        "INR",
        "goldbees_daily.csv",
        "upstox",
        "ohlc",
        has_volume=True,
    ),
    GoldSeries(
        "MCXGOLD-INDEX",
        "MCXGOLD",
        "MCX Gold futures INR/10g (front month)",
        "MCX",
        "INR",
        "mcx_gold_fut_daily.csv",
        "upstox-mcx",
        "ohlc",
        has_volume=True,
    ),
)
BY_KEY = {s.key: s for s in SERIES}


@dataclass(frozen=True, slots=True)
class DayBar:
    d: date
    open: float
    high: float
    low: float
    close: float
    volume: int

    @property
    def ts(self) -> datetime:
        """Bar-open, tz-aware UTC (09:15 IST on the date) — same-date join with astro_positions."""
        return datetime.combine(self.d, BAR_OPEN_IST, tzinfo=IST).astimezone(UTC)


def _num(v: str | None) -> float | None:
    if v is None or v.strip() == "":
        return None
    try:
        x = float(v)
    except ValueError:
        return None
    return x if x == x and x > 0 else None  # drops NaN and non-positive prints


def read_series(csv_dir: Path, spec: GoldSeries) -> list[DayBar]:
    """Daily bars for one series, oldest first, one per date. Rows with no usable price are skipped.

    A single-price series (an LBMA fix, an FX close, a derived parity) becomes O=H=L=C — it has no
    intraday range, which the UI says so — it is not a fabricated bar, it is the one observation."""
    path = csv_dir / spec.csv_name
    out: dict[date, DayBar] = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            d = date.fromisoformat(row["date"])
            if spec.weekdays_only and d.weekday() >= 5:
                continue
            if spec.kind == "price":
                p = _num(row.get(spec.price_col or ""))
                if p is None and spec.fallback_col:
                    p = _num(row.get(spec.fallback_col))
                if p is None:
                    continue
                out[d] = DayBar(d, p, p, p, p, 0)
            else:
                o, h, lo, c = (_num(row.get(k)) for k in ("open", "high", "low", "close"))
                if None in (o, h, lo, c):
                    continue
                vol = _num(row.get("volume"))
                out[d] = DayBar(d, o, h, lo, c, int(vol) if vol else 0)  # type: ignore[arg-type]
    return [out[d] for d in sorted(out)]
