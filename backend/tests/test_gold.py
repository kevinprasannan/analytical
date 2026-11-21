"""Gold / USD-INR reference series — CSV conversion, day-wise pivot, loader (docs/07 §4.28).

The conversion and pivot tests are pure; the loader tests need PostgreSQL (``db`` marker)."""

from __future__ import annotations

import csv
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.gold.daily import SORT_KEYS, pivot, series_meta
from app.gold.series import BY_KEY, SERIES, read_series


def _csv(dir_: Path, name: str, header: list[str], rows: list[list]) -> None:
    with open(dir_ / name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def test_single_price_series_becomes_flat_bars_with_am_fallback(tmp_path):
    _csv(
        tmp_path,
        "gold_usd_daily.csv",
        ["date", "usd_am", "usd_pm", "gbp_am", "gbp_pm", "eur_am", "eur_pm"],
        [
            ["1968-01-02", "35.18", "", "", "", "", ""],  # PM missing -> AM used
            ["2026-09-17", "4400", "4368.1", "", "", "", ""],  # PM wins
            ["2026-09-18", "", "", "", "", "", ""],  # nothing usable -> skipped
            ["2026-09-19", "-1", "0", "", "", "", ""],  # non-positive prints dropped
        ],
    )
    bars = read_series(tmp_path, BY_KEY["GOLD-USD-INDEX"])
    assert [b.d for b in bars] == [date(1968, 1, 2), date(2026, 9, 17)]
    assert bars[0].close == 35.18 and bars[1].close == 4368.1
    assert all(b.open == b.high == b.low == b.close and b.volume == 0 for b in bars)


def test_ohlc_series_keeps_real_ranges_and_volume(tmp_path):
    _csv(
        tmp_path,
        "goldbees_daily.csv",
        ["date", "open", "high", "low", "close", "volume", "oi"],
        [
            ["2007-03-19", "100", "102", "99", "101", "5000", ""],
            ["2007-03-20", "101", "", "100", "101", "10", ""],  # incomplete row -> skipped
            ["2007-03-21", "101", "103", "100", "102.5", "", ""],  # no volume -> 0
        ],
    )
    bars = read_series(tmp_path, BY_KEY["GOLDBEES-INDEX"])
    assert [(b.d.day, b.high, b.low, b.volume) for b in bars] == [
        (19, 102, 99, 5000),
        (21, 103, 100, 0),
    ]


def test_bar_ts_is_0915_ist_utc_so_it_joins_astro_dates(tmp_path):
    _csv(
        tmp_path,
        "usdinr_daily.csv",
        ["date", "usdinr", "source"],
        [["2026-09-18", "95.8", "Yahoo"]],
    )
    (bar,) = read_series(tmp_path, BY_KEY["USDINR-INDEX"])
    assert bar.ts == datetime(2026, 9, 18, 3, 45, tzinfo=UTC)  # same as NIFTY's D1 bar-open


def test_usdinr_drops_weekend_prints_but_exchange_saturday_sessions_are_kept(tmp_path):
    _csv(
        tmp_path,
        "usdinr_daily.csv",
        ["date", "usdinr", "source"],
        [["2020-08-02", "74.9", "Y"], ["2020-08-03", "74.8", "Y"], ["2020-08-08", "74.7", "Y"]],
    )  # 08-02 is a Sunday, 08-08 a Saturday
    assert [b.d.day for b in read_series(tmp_path, BY_KEY["USDINR-INDEX"])] == [3]
    hdr = ["date", "open", "high", "low", "close", "volume", "oi"]
    _csv(
        tmp_path, "goldbees_daily.csv", hdr, [["2020-11-14", "100", "101", "99", "100.5", "10", ""]]
    )
    (sat,) = read_series(
        tmp_path, BY_KEY["GOLDBEES-INDEX"]
    )  # 14 Nov 2020 = Diwali muhurat, a Saturday
    assert sat.d.weekday() == 5


def test_every_series_has_a_unique_key_and_provider():
    assert len({s.key for s in SERIES}) == len(SERIES) == 5
    assert (
        len({s.provider for s in SERIES}) == 5
    )  # one provider per instrument (astro SQL ignores it)
    assert all(s.key.endswith("-INDEX") for s in SERIES)  # the astro UI strips "-INDEX" for labels


def test_pivot_computes_change_against_each_series_own_previous_value():
    obs = {
        "usd": {date(2026, 1, 5): 100.0, date(2026, 1, 6): 110.0, date(2026, 1, 8): 99.0},
        "inr": {date(2026, 1, 5): 8000.0, date(2026, 1, 7): 8400.0, date(2026, 1, 8): 8400.0},
    }
    rows = {r["d"]: r for r in pivot(obs)}
    assert rows["2026-01-05"]["usd_chg"] is None  # first observation has no change
    assert rows["2026-01-06"]["usd_chg"] == 10.0
    assert rows["2026-01-06"]["inr"] is None  # a missing value is None, not carried forward
    assert rows["2026-01-07"]["inr_chg"] == 5.0  # 8400 vs 8000, skipping the missing 6th
    assert rows["2026-01-08"]["usd_chg"] == -10.0  # 99 vs the 6th's 110, skipping the missing 7th
    assert rows["2026-01-08"]["inr_chg"] == 0.0
    assert set(pivot({})) == set()


def test_series_meta_reports_unloaded_series_as_empty():
    meta = {m["column"]: m for m in series_meta({"usd": {date(2026, 1, 5): 1.0}})}
    assert meta["usd"]["n"] == 1 and meta["usd"]["first"] == "2026-01-05"
    assert meta["mcx"]["n"] == 0 and meta["mcx"]["first"] is None
    assert meta["usd"]["key"] == "GOLD-USD-INDEX"


def test_sort_keys_cover_every_column_and_its_change():
    assert {"d", "usd", "usd_chg", "inr_chg", "mcx", "goldbees_chg", "usdinr"} <= SORT_KEYS


def _fetch_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "fetch_gold", Path(__file__).resolve().parents[1] / "scripts" / "fetch_gold.py"
    )
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def test_clean_fx_drops_glitch_prints_but_keeps_a_sustained_move():
    fx = _fetch_module().clean_fx

    def series(vals, start=date(2012, 1, 23)):
        out, d = [], start
        for v in vals:
            while d.weekday() >= 5:
                d = d.fromordinal(d.toordinal() + 1)
            out.append([d.isoformat(), v, "Y"])
            d = d.fromordinal(d.toordinal() + 1)
        return out

    # the 2012 shape: alternating 52.49 glitches inside a ~49.4 market
    keep, dropped = fx(series([49.8, 50.0, 52.49, 49.39, 52.49, 49.5, 49.4, 49.3]))
    assert [r[1] for r in dropped] == [52.49, 52.49] and len(keep) == 6
    # a real, sustained 4% step (2013-style) is not touched: the neighbours move with it
    step = series([60.0, 60.1, 60.2, 62.7, 62.8, 62.9, 63.0, 63.1])
    assert fx(step) == (step, [])
    # a 2.3% one-day spike that returns to the old level next day is dropped ...
    keep, dropped = fx(series([83.3, 83.28, 85.19, 83.25, 83.16, 83.2, 83.3]))
    assert [r[1] for r in dropped] == [85.19]
    # ... but a 2.4% jump that does NOT return (a real stress day) is kept
    real = series([45.4, 45.6, 46.7, 46.1, 46.5, 46.4, 46.6])
    assert fx(real)[1] == []
    # weekend prints are removed and nothing is interpolated
    keep, dropped = fx([["2020-08-02", 74.9, "Y"], ["2020-08-03", 74.8, "Y"]])  # Sun, Mon
    assert [r[0] for r in keep] == ["2020-08-03"] and dropped == []


# -- loader (PostgreSQL) -------------------------------------------------------------------------


@pytest.fixture()
def session(migrated_engine):
    with Session(migrated_engine) as s:
        yield s


def _write_all(dir_: Path) -> None:
    _csv(
        dir_,
        "gold_usd_daily.csv",
        ["date", "usd_am", "usd_pm", "gbp_am", "gbp_pm", "eur_am", "eur_pm"],
        [
            ["2026-09-16", "4300", "4310", "", "", "", ""],
            ["2026-09-17", "4400", "4368.1", "", "", "", ""],
        ],
    )
    _csv(
        dir_,
        "gold_inr_10g_daily.csv",
        ["date", "usd_per_oz_pm", "usdinr", "inr_per_10g"],
        [["2026-09-17", "4368.1", "95.8", "134538.17"]],
    )
    _csv(dir_, "usdinr_daily.csv", ["date", "usdinr", "source"], [["2026-09-17", "95.8", "Yahoo"]])
    hdr = ["date", "open", "high", "low", "close", "volume", "oi"]
    _csv(
        dir_, "goldbees_daily.csv", hdr, [["2026-09-17", "126", "127", "125", "126.5", "1000", ""]]
    )
    _csv(
        dir_,
        "mcx_gold_fut_daily.csv",
        hdr + ["contract"],
        [["2026-09-17", "1", "2", "1", "154000", "5", "9", "GOLD FUT"]],
    )


@pytest.mark.db
def test_loader_is_idempotent_reference_only_and_reversible(session, tmp_path):
    from app.db import models as md
    from app.gold.loader import load, remove

    _write_all(tmp_path)
    first = load(session, tmp_path, before=date(2026, 9, 21))
    assert first["GOLD-USD-INDEX"] == 2 and first["MCXGOLD-INDEX"] == 1
    assert (
        load(session, tmp_path, before=date(2026, 9, 21)) == first
    )  # re-run = same rows, no dupes
    n_bars = session.scalar(select(func.count()).select_from(md.OhlcvBar))
    assert n_bars == 2 + 1 + 1 + 1 + 1

    inst = session.scalars(
        select(md.Instrument).where(md.Instrument.contract_key.in_(BY_KEY))
    ).all()
    assert len(inst) == 5
    assert all(not i.is_tracked and not i.is_active for i in inst)  # the worker never sees them
    assert {i.currency for i in inst} == {"USD", "INR"}

    remove(session)
    assert session.scalar(select(func.count()).select_from(md.OhlcvBar)) == 0
    assert session.scalars(select(md.Instrument)).all() == []


@pytest.mark.db
def test_loader_never_stores_a_day_that_is_still_forming(session, tmp_path):
    from app.db import models as md
    from app.gold.loader import load

    _write_all(tmp_path)
    load(session, tmp_path, before=date(2026, 9, 17))  # 17th is "today" -> excluded
    assert session.scalar(select(func.count()).select_from(md.OhlcvBar)) == 1  # only USD 16th


@pytest.mark.db
def test_gold_daily_reads_what_was_loaded(session, tmp_path):
    from app.gold.daily import gold_daily
    from app.gold.loader import load

    _write_all(tmp_path)
    load(session, tmp_path, before=date(2026, 9, 21))
    out = gold_daily(session, sort="d")
    assert out["total"] == 2 and [r["d"] for r in out["items"]] == ["2026-09-16", "2026-09-17"]
    assert out["items"][1]["usd_chg"] == pytest.approx((4368.1 / 4310 - 1) * 100, abs=1e-3)
    assert out["items"][1]["mcx"] == 154000.0
    assert {m["column"]: m["n"] for m in out["series"]}["goldbees"] == 1
    with pytest.raises(ValueError):
        gold_daily(session, sort="bogus")
