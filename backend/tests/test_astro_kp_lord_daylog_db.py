"""KP lord day log (docs/13 §5.6.1). Needs PostgreSQL.

Owner — "in kp lord day wise needed not need time ? like day log": a
day-wise companion to the minute-by-minute KP session timeline, one row
per trading day at the fixed 09:00 IST snapshot, no start/end/level picker.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.astro import backfill as bf
from app.astro.dasha import kp_chain
from app.astro.kp_timeline import run_kp_lord_daylog

pytestmark = pytest.mark.db
IST = timezone(timedelta(hours=5, minutes=30))


@pytest.fixture()
def session(migrated_engine):
    with Session(migrated_engine) as s:
        yield s


def _seed_nifty_d1(session: Session, closes: list[float], start: date) -> None:
    session.execute(
        text(
            "INSERT INTO instruments (id,contract_key,symbol,segment,instrument_type,"
            "is_active,is_tracked) VALUES (1,'NIFTY-INDEX','NIFTY','INDEX','INDEX',true,true)"
        )
    )
    d = start
    for c in closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        ts = datetime(d.year, d.month, d.day, tzinfo=IST) + timedelta(hours=3, minutes=45)
        session.execute(
            text(
                "INSERT INTO ohlcv_bars (instrument_id,timeframe,ts,open,high,low,close,"
                "volume,provider,is_final) VALUES "
                "(1,'D1',:ts,:o,:h,:l,:c,0,'test',true)"
            ),
            {"ts": ts, "o": c, "h": c * 1.01, "l": c * 0.99, "c": c},
        )
        d += timedelta(days=1)
    session.commit()


def _seed(session: Session, n_days: int = 25, start: date = date(2024, 1, 1)) -> None:
    closes = [100 + i for i in range(n_days)]
    _seed_nifty_d1(session, closes, start)
    bf.build(
        session,
        start=start,
        end=start + timedelta(days=n_days + 10),
        latitude=19.07609,
        longitude=72.877426,
    )


def test_kp_lord_daylog_no_filter_returns_every_day(session):
    _seed(session)
    res = run_kp_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    assert res["total"] > 0
    assert res["filters"] == {}
    assert len(res["items"]) == res["total"]
    for row in res["items"]:
        for chain in (row["moon"], row["lagna"]):
            assert chain["sign_lord"]
            assert chain["star_lord"]
            assert chain["sub_lord"]
            assert chain["sub_sub_lord"]


def test_kp_lord_daylog_chains_match_a_raw_join_and_pure_kp_chain(session):
    """Cross-checked against a raw, independently-written join to
    astro_positions/astro_days + the module's own pure `kp_chain()` fed by
    those raw longitudes — not the module's own query."""
    _seed(session)
    res = run_kp_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    for row in res["items"][:5]:
        raw = (
            session.execute(
                text(
                    "select moon.longitude as moon_longitude, ad.lagna_longitude "
                    "from astro_positions moon "
                    "join astro_days ad on ad.as_of_date = moon.as_of_date "
                    "where moon.as_of_date = :d and moon.body = 'MOON'"
                ),
                {"d": row["d"]},
            )
            .mappings()
            .one()
        )
        expected_moon = kp_chain(float(raw["moon_longitude"]))
        expected_lagna = kp_chain(float(raw["lagna_longitude"]))
        assert row["moon"]["sign_lord"] == expected_moon["sign_lord"]
        assert row["moon"]["star_lord"] == expected_moon["star_lord"]
        assert row["moon"]["sub_lord"] == expected_moon["sub_lord"]
        assert row["moon"]["sub_sub_lord"] == expected_moon["sub_sub_lord"]
        assert row["lagna"]["sign_lord"] == expected_lagna["sign_lord"]
        assert row["lagna"]["star_lord"] == expected_lagna["star_lord"]
        assert row["lagna"]["sub_lord"] == expected_lagna["sub_lord"]
        assert row["lagna"]["sub_sub_lord"] == expected_lagna["sub_sub_lord"]


def test_kp_lord_daylog_relation_matches_a_raw_house_count(session):
    """Relation for every chain lord (owner — "add kp lord day log put
    releation lagna and moon based", widened same day — "Lagna Sign star
    sub syb relation needed ... i need moon based all the ... lagna based
    all the relation"): each of sign/star/sub/sub-sub lord's own house
    counted with that same point's own rashi as house 1 — cross-checked
    against a raw, independently-written lookup of each lord's own rashi
    that day, not the module's own query."""
    _seed(session)
    res = run_kp_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    for row in res["items"][:5]:
        base = (
            session.execute(
                text(
                    "select moon.rashi_index as moon_rashi_index, "
                    "ad.lagna_rashi_index as lagna_rashi_index "
                    "from astro_positions moon "
                    "join astro_days ad on ad.as_of_date = moon.as_of_date "
                    "where moon.as_of_date = :d and moon.body = 'MOON'"
                ),
                {"d": row["d"]},
            )
            .mappings()
            .one()
        )

        for point, base_idx in (
            (row["moon"], int(base["moon_rashi_index"])),
            (row["lagna"], int(base["lagna_rashi_index"])),
        ):
            for lord_key in ("sign_lord", "star_lord", "sub_lord", "sub_sub_lord"):
                lord_rashi = session.execute(
                    text(
                        "select rashi_index from astro_positions "
                        "where as_of_date = :d and body = :body"
                    ),
                    {"d": row["d"], "body": point[lord_key]},
                ).scalar_one()
                expected = ((int(lord_rashi) - base_idx) % 12) + 1
                relation_key = f"{lord_key}_relation"
                assert point[relation_key] == expected
                assert 1 <= point[relation_key] <= 12


def test_kp_lord_daylog_sort_and_paginate(session):
    _seed(session)
    full = run_kp_lord_daylog(session, underlying="NIFTY-INDEX", sort="d", limit=100)
    days = [r["d"] for r in full["items"]]
    assert days == sorted(days)

    one = run_kp_lord_daylog(session, underlying="NIFTY-INDEX", sort="d", limit=1, offset=0)
    assert one["items"][0]["d"] == full["items"][0]["d"]


def test_kp_lord_daylog_date_range_filter(session):
    _seed(session)
    full = run_kp_lord_daylog(session, underlying="NIFTY-INDEX", sort="d", limit=100)
    mid = full["items"][len(full["items"]) // 2]["d"]
    narrowed = run_kp_lord_daylog(
        session, underlying="NIFTY-INDEX", start=date.fromisoformat(mid), sort="d", limit=100
    )
    assert narrowed["total"] > 0
    assert narrowed["total"] < full["total"]
    assert all(r["d"] >= mid for r in narrowed["items"])


def test_kp_lord_daylog_bad_sort_is_rejected(session):
    _seed(session)
    with pytest.raises(ValueError, match="sort"):
        run_kp_lord_daylog(session, underlying="NIFTY-INDEX", sort="nope")


def test_kp_lord_daylog_no_data_is_rejected(session):
    with pytest.raises(ValueError):
        run_kp_lord_daylog(session, underlying="NIFTY-INDEX")
