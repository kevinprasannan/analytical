"""Moon nakshatra-lord day log (docs/13 §5.1b). Needs PostgreSQL.

Owner — "new astro screen Moon ,Moon Nakatram ,Moon natchatiram lord ,moon
natchiran lord current pace and market that day value in that moon
natchiram retro also need and power like neesam utcham".
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.astro import backfill as bf
from app.astro.moon_lord import run_moon_lord_daylog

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


def test_moon_lord_daylog_no_filter_returns_every_day(session):
    _seed(session)
    res = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    assert res["total"] > 0
    assert res["filters"] == {}
    assert len(res["items"]) == res["total"]
    for row in res["items"]:
        assert row["lord"] in (
            "SUN",
            "MOON",
            "MARS",
            "MERCURY",
            "JUPITER",
            "VENUS",
            "SATURN",
            "RAHU",
            "KETU",
        )
        assert row["moon_rashi"] and row["moon_nakshatra"] and row["lord_rashi"]


def test_moon_lord_matches_a_raw_self_join(session):
    """Cross-check the resolved lord_rashi/lord_retrograde/lord_dignity for
    a specific day against a raw, independently-written self-join query —
    not just structurally present, but actually the *right* lord's row."""
    _seed(session)
    res = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    for row in res["items"][:5]:
        raw = (
            session.execute(
                text(
                    "select moon.nakshatra_lord as lord, lord.rashi, lord.retrograde, "
                    "lord.dignity "
                    "from astro_positions moon "
                    "join astro_positions lord "
                    "  on lord.as_of_date = moon.as_of_date and lord.body = moon.nakshatra_lord "
                    "where moon.as_of_date = :d and moon.body = 'MOON'"
                ),
                {"d": row["d"]},
            )
            .mappings()
            .one()
        )
        assert row["lord"] == raw["lord"]
        assert row["lord_rashi"] == raw["rashi"]
        assert row["lord_retrograde"] == raw["retrograde"]
        assert row["lord_dignity"] == (raw["dignity"] or None)


def test_moon_lord_house_lord_matches_a_raw_self_join(session):
    """The rashi (sign) lord of the Moon's own rashi — a distinct concept
    from `lord` (its nakshatra lord) — cross-checked against a raw,
    independently-written CASE + self-join, not the same expression the
    implementation itself uses."""
    _seed(session)
    res = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    for row in res["items"][:5]:
        raw = (
            session.execute(
                text(
                    "select case moon.rashi_index "
                    "  when 0 then 'MARS' when 1 then 'VENUS' when 2 then 'MERCURY' "
                    "  when 3 then 'MOON' when 4 then 'SUN' when 5 then 'MERCURY' "
                    "  when 6 then 'VENUS' when 7 then 'MARS' when 8 then 'JUPITER' "
                    "  when 9 then 'SATURN' when 10 then 'SATURN' when 11 then 'JUPITER' "
                    "end as house_lord, hlord.rashi "
                    "from astro_positions moon "
                    "join astro_positions hlord on hlord.as_of_date = moon.as_of_date "
                    "  and hlord.body = case moon.rashi_index "
                    "    when 0 then 'MARS' when 1 then 'VENUS' when 2 then 'MERCURY' "
                    "    when 3 then 'MOON' when 4 then 'SUN' when 5 then 'MERCURY' "
                    "    when 6 then 'VENUS' when 7 then 'MARS' when 8 then 'JUPITER' "
                    "    when 9 then 'SATURN' when 10 then 'SATURN' when 11 then 'JUPITER' "
                    "  end "
                    "where moon.as_of_date = :d and moon.body = 'MOON'"
                ),
                {"d": row["d"]},
            )
            .mappings()
            .one()
        )
        assert row["house_lord"] == raw["house_lord"]
        assert row["house_lord_rashi"] == raw["rashi"]


def test_moon_lord_sub_lord_matches_a_raw_self_join(session):
    """One level deeper (owner — "add lord naksathira and naksathira lord
    place and house"): the lord's own nakshatra, and that nakshatra's own
    ruling graha + place + house — cross-checked against a raw,
    independently-written triple self-join, not the module's own query."""
    _seed(session)
    res = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    for row in res["items"][:5]:
        raw = (
            session.execute(
                text(
                    "select lord.nakshatra as lord_nakshatra, "
                    "  lord.nakshatra_lord as sub_lord, "
                    "  sl.rashi as sub_lord_rashi, sl.rashi_index as sub_lord_rashi_index, "
                    "  lord.rashi_index as lord_rashi_index "
                    "from astro_positions moon "
                    "join astro_positions lord on lord.as_of_date = moon.as_of_date "
                    "  and lord.body = moon.nakshatra_lord "
                    "join astro_positions sl on sl.as_of_date = moon.as_of_date "
                    "  and sl.body = lord.nakshatra_lord "
                    "where moon.as_of_date = :d and moon.body = 'MOON'"
                ),
                {"d": row["d"]},
            )
            .mappings()
            .one()
        )
        assert row["lord_nakshatra"] == raw["lord_nakshatra"]
        assert row["sub_lord"] == raw["sub_lord"]
        assert row["sub_lord_rashi"] == raw["sub_lord_rashi"]
        expected_relation = ((raw["sub_lord_rashi_index"] - raw["lord_rashi_index"]) % 12) + 1
        assert row["sub_relation"] == expected_relation


def test_moon_lord_sub_relation_one_means_sub_lord_shares_lords_rashi(session):
    """Definitional, not frequentist: unlike `relation` (the fast-moving Moon
    guarantees several rashi changes even in a short window), `lord`/`sub_lord`
    can both be slow movers, so a coincidental rashi match isn't guaranteed in
    any particular seeded window — only asserted when it actually occurs."""
    _seed(session)
    res = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    for r in res["items"]:
        if r["sub_relation"] == 1:
            assert r["sub_lord_rashi"] == r["lord_rashi"]


def test_moon_lord_lagna_matches_a_raw_join_to_astro_days(session):
    """Lagna (owner — "moon naksatra lord add lagna/lagna releation on green
    color/Moon relation black color"): the Lagna isn't a graha, so it comes
    from `astro_days` (a different table) rather than another
    `astro_positions` self-join — cross-checked accordingly."""
    _seed(session)
    res = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    for row in res["items"][:5]:
        raw = (
            session.execute(
                text(
                    "select ad.lagna_rashi, ad.lagna_rashi_index, lord.rashi_index as lord_rashi_index "
                    "from astro_days ad "
                    "join astro_positions moon on moon.as_of_date = ad.as_of_date and moon.body = 'MOON' "
                    "join astro_positions lord on lord.as_of_date = moon.as_of_date "
                    "  and lord.body = moon.nakshatra_lord "
                    "where ad.as_of_date = :d"
                ),
                {"d": row["d"]},
            )
            .mappings()
            .one()
        )
        assert row["lagna_rashi"] == raw["lagna_rashi"]
        expected_relation = ((raw["lord_rashi_index"] - raw["lagna_rashi_index"]) % 12) + 1
        assert row["lagna_relation"] == expected_relation


def test_moon_lord_lagna_relation_one_means_lord_shares_lagnas_rashi(session):
    _seed(session)
    res = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    for r in res["items"]:
        if r["lagna_relation"] == 1:
            assert r["lord_rashi"] == r["lagna_rashi"]


def test_moon_lord_filter_by_lord_is_a_strict_subset(session):
    _seed(session)
    full = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    lords = {r["lord"] for r in full["items"]}
    one = next(iter(lords))
    filtered = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", lord=one, limit=100)
    assert filtered["total"] > 0
    assert filtered["total"] <= full["total"]
    assert all(r["lord"] == one for r in filtered["items"])
    full_days = {r["d"] for r in full["items"] if r["lord"] == one}
    assert {r["d"] for r in filtered["items"]} == full_days


def test_moon_lord_sort_and_paginate(session):
    _seed(session)
    asc = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", sort="ret", limit=3)
    rets = [r["ret"] for r in asc["items"]]
    assert rets == sorted(rets)
    # one-row page matches the full list's own first row (catches an off-by-one)
    full = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", sort="ret", limit=100)
    assert asc["items"][0] == full["items"][0]


def test_moon_lord_relation_matches_a_manual_house_count(session):
    """owner — "add relation moon is 1 moon lor place no in that": cross-
    check the resolved `relation` for real days against the same formula
    applied by hand in the test (not the module's own helper — a real
    independent recomputation), sourced from a raw SQL self-join."""
    _seed(session)
    res = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", limit=100)
    for row in res["items"][:8]:
        raw = (
            session.execute(
                text(
                    "select moon.rashi_index as mi, lord.rashi_index as li "
                    "from astro_positions moon "
                    "join astro_positions lord "
                    "  on lord.as_of_date = moon.as_of_date and lord.body = moon.nakshatra_lord "
                    "where moon.as_of_date = :d and moon.body = 'MOON'"
                ),
                {"d": row["d"]},
            )
            .mappings()
            .one()
        )
        expected = ((raw["li"] - raw["mi"]) % 12) + 1
        assert row["relation"] == expected
        assert 1 <= row["relation"] <= 12


def test_moon_lord_relation_one_means_lord_shares_moons_rashi(session):
    """A definitional check independent of the formula itself: house 1 from
    the Moon *is* the Moon's own rashi, so relation=1 rows must have the
    lord sitting in that same rashi."""
    _seed(session)
    res = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", relation=1, limit=100)
    assert res["total"] > 0
    for row in res["items"]:
        assert row["moon_rashi"] == row["lord_rashi"]
        assert row["relation"] == 1


def test_moon_lord_sort_by_relation(session):
    _seed(session)
    asc = run_moon_lord_daylog(session, underlying="NIFTY-INDEX", sort="relation", limit=200)
    rels = [r["relation"] for r in asc["items"]]
    assert rels == sorted(rels)


def test_moon_lord_relation_out_of_range_is_rejected(session):
    _seed(session)
    with pytest.raises(ValueError):
        run_moon_lord_daylog(session, underlying="NIFTY-INDEX", relation=13)
    with pytest.raises(ValueError):
        run_moon_lord_daylog(session, underlying="NIFTY-INDEX", relation=0)


def test_moon_lord_unknown_lord_is_rejected(session):
    _seed(session)
    with pytest.raises(ValueError):
        run_moon_lord_daylog(session, underlying="NIFTY-INDEX", lord="PLUTO")


def test_moon_lord_unknown_dignity_is_rejected(session):
    _seed(session)
    with pytest.raises(ValueError):
        run_moon_lord_daylog(session, underlying="NIFTY-INDEX", lord_dignity="cursed")


def test_moon_lord_bad_sort_is_rejected(session):
    _seed(session)
    with pytest.raises(ValueError):
        run_moon_lord_daylog(session, underlying="NIFTY-INDEX", sort="bogus")


def test_moon_lord_no_data_is_rejected(session):
    with pytest.raises(ValueError):
        run_moon_lord_daylog(session, underlying="NIFTY-INDEX")
