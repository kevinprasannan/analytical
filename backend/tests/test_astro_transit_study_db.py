"""Planet-transit x market cross-check (docs/13 §5). Needs PostgreSQL."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.astro import backfill as bf
from app.astro.transit_study import (
    run_transit_daylog,
    run_transit_multi_daylog,
    run_transit_periods,
    run_transit_study,
)
from app.astro.vedic import NAKSHATRAS, RASHIS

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


def test_transit_study_shapes_and_partitions(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    res = run_transit_study(session, body="saturn")  # lower-case input accepted
    assert res.body == "SATURN"
    assert res.underlying == "NIFTY-INDEX"
    assert res.n_days == len(closes) - 1  # first bar has no prev_close
    assert res.selected is None  # no filter given
    assert res.selected_days == []  # day-wise list stays empty with no filter too

    # every grouping partitions the same N days
    assert sum(b.n for b in res.by_rashi) == res.n_days
    assert sum(b.n for b in res.by_nakshatra) == res.n_days
    assert sum(b.n for b in res.by_retrograde) == res.n_days
    assert {b.key for b in res.by_retrograde} <= {"Retrograde", "Direct"}


def test_transit_study_selected_matches_real_positions(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # pick a rashi Saturn actually occupied in this window, from the real
    # ephemeris-computed rows, rather than hard-coding a guessed value
    rashi_rows = (
        session.execute(text("select distinct rashi from astro_positions where body = 'SATURN'"))
        .scalars()
        .all()
    )
    assert rashi_rows
    target_rashi = rashi_rows[0]
    expected_n = session.execute(
        text(
            "select count(*) from astro_positions ap "
            "join ohlcv_bars b on b.ts::date = ap.as_of_date "
            "where ap.body = 'SATURN' and ap.rashi = :r"
        ),
        {"r": target_rashi},
    ).scalar_one()

    res = run_transit_study(session, body="SATURN", rashi=target_rashi)
    assert res.selected is not None
    assert res.selected.n == expected_n
    assert res.selected_rashi == target_rashi
    assert res.selected_nakshatra is None

    # day-wise rows (owner 2026-09-20: "day wise ... if i do day wise its
    # should come") must match the aggregate 1:1 and each actually satisfy
    # the filter, not just sum to the right count
    assert len(res.selected_days) == expected_n
    assert all(t.rashi == target_rashi for t in res.selected_days)
    assert [t.d for t in res.selected_days] == sorted(t.d for t in res.selected_days)
    assert all(t.open > 0 for t in res.selected_days)


def test_transit_study_retrograde_filter_matches_real_positions(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    expected_n = session.execute(
        text(
            "select count(*) from astro_positions ap "
            "join ohlcv_bars b on b.ts::date = ap.as_of_date "
            "where ap.body = 'SATURN' and ap.retrograde = true"
        )
    ).scalar_one()

    res = run_transit_study(session, body="SATURN", retrograde=True)
    if expected_n == 0:
        assert res.selected is None
    else:
        assert res.selected is not None
        assert res.selected.n == expected_n
    assert res.selected_retrograde is True
    assert res.selected_rashi is None
    # by_retrograde must partition the same total regardless of the filter
    assert sum(b.n for b in res.by_retrograde) == res.n_days


def test_transit_study_rejects_unknown_body(session):
    with pytest.raises(ValueError):
        run_transit_study(session, body="PLUTO")


def test_transit_study_no_data_raises(session):
    with pytest.raises(ValueError):
        run_transit_study(session, body="SATURN")


def test_transit_daylog_no_filter_returns_every_day(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-20): "i m not able to seen i need day log like planet
    # transit" — unlike `selected`, no filter must still return every day,
    # the same "All days" default `run_daylog` itself uses.
    res = run_transit_daylog(session, body="saturn", limit=500)
    assert res["body"] == "SATURN"
    assert res["total"] == len(closes) - 1
    assert res["filters"] == {}
    assert len(res["items"]) == res["total"]


def test_transit_daylog_filters_sorts_and_paginates(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    rashi_rows = (
        session.execute(text("select distinct rashi from astro_positions where body = 'SATURN'"))
        .scalars()
        .all()
    )
    assert rashi_rows
    target_rashi = rashi_rows[0]
    expected_n = session.execute(
        text(
            "select count(*) from astro_positions ap "
            "join ohlcv_bars b on b.ts::date = ap.as_of_date "
            "where ap.body = 'SATURN' and ap.rashi = :r"
        ),
        {"r": target_rashi},
    ).scalar_one()

    full = run_transit_daylog(session, body="SATURN", rashi=target_rashi, sort="d", limit=500)
    assert full["total"] == expected_n
    assert full["filters"] == {"rashi": target_rashi}
    assert all(r["rashi"] == target_rashi for r in full["items"])
    assert all(r["open"] > 0 for r in full["items"])
    # ascending 'd' sort
    assert [r["d"] for r in full["items"]] == sorted(r["d"] for r in full["items"])

    # pagination: a 1-row page should match the full list's own first row
    if expected_n > 0:
        page = run_transit_daylog(
            session, body="SATURN", rashi=target_rashi, sort="d", limit=1, offset=0
        )
        assert page["total"] == expected_n
        assert len(page["items"]) == 1
        assert page["items"][0] == full["items"][0]


def test_transit_daylog_rejects_bad_sort(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )
    with pytest.raises(ValueError):
        run_transit_daylog(session, body="SATURN", sort="bogus")


def test_transit_daylog_rejects_unknown_body(session):
    with pytest.raises(ValueError):
        run_transit_daylog(session, body="PLUTO")


def test_transit_daylog_no_data_raises(session):
    with pytest.raises(ValueError):
        run_transit_daylog(session, body="SATURN")


def test_transit_multi_no_filters_resolves_both_legs_every_day(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-20): "planet rasi naksathiram retrogate like need to
    # add more filter default any anny like .. example saturn meenam rahu
    # kumbam like" — two legs, neither constrained, must resolve both
    # grahas' actual position every trading day.
    res = run_transit_multi_daylog(
        session, legs=[{"body": "saturn"}, {"body": "rahu"}], sort="d", limit=500
    )
    assert res["total"] == len(closes) - 1  # first bar has no prev_close
    assert res["legs"] == [
        {"body": "SATURN", "rashi": None, "nakshatra": None, "retrograde": None},
        {"body": "RAHU", "rashi": None, "nakshatra": None, "retrograde": None},
    ]
    assert len(res["items"][0]["positions"]) == 2
    assert {p["body"] for p in res["items"][0]["positions"]} == {"SATURN", "RAHU"}


def test_transit_multi_and_intersection_matches_raw_sql(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    saturn_rashi = (
        session.execute(text("select distinct rashi from astro_positions where body='SATURN'"))
        .scalars()
        .first()
    )
    rahu_rashi = (
        session.execute(text("select distinct rashi from astro_positions where body='RAHU'"))
        .scalars()
        .first()
    )
    assert saturn_rashi and rahu_rashi

    expected_n = session.execute(
        text(
            """
            with d1 as (
                select b.ts::date as d, lag(b.close) over (order by b.ts) as prev_close
                from ohlcv_bars b
                where b.timeframe = 'D1'
            )
            select count(*) from d1
            join astro_positions sp on sp.as_of_date = d1.d and sp.body = 'SATURN'
            join astro_positions rp on rp.as_of_date = d1.d and rp.body = 'RAHU'
            where d1.prev_close is not null
              and sp.rashi = :sr and rp.rashi = :rr
            """
        ),
        {"sr": saturn_rashi, "rr": rahu_rashi},
    ).scalar_one()

    res = run_transit_multi_daylog(
        session,
        legs=[{"body": "SATURN", "rashi": saturn_rashi}, {"body": "RAHU", "rashi": rahu_rashi}],
        sort="d",
        limit=500,
    )
    assert res["total"] == expected_n
    for item in res["items"]:
        by_body = {p["body"]: p for p in item["positions"]}
        assert by_body["SATURN"]["rashi"] == saturn_rashi
        assert by_body["RAHU"]["rashi"] == rahu_rashi


def test_transit_multi_rejects_empty_legs(session):
    with pytest.raises(ValueError):
        run_transit_multi_daylog(session, legs=[])


def test_transit_multi_rejects_unknown_body_in_leg(session):
    with pytest.raises(ValueError):
        run_transit_multi_daylog(session, legs=[{"body": "PLUTO"}])


def test_transit_periods_partition_covers_every_day(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-20): "i need aggregate the continuos period like
    # select planet natchatram example planet if select natcharam group by
    # day1 to day70 low high needed" — every day must land in exactly one
    # contiguous nakshatra-stay period, and no two adjacent periods should
    # ever share a nakshatra (that would mean the split logic is wrong).
    res = run_transit_periods(session, body="saturn", limit=500)
    assert res["body"] == "SATURN"
    assert res["total"] == len(res["items"])  # limit big enough to hold everything
    assert sum(item["days"] for item in res["items"]) == len(closes) - 1
    naks = [item["nakshatra"] for item in res["items"]]
    assert all(naks[i] != naks[i + 1] for i in range(len(naks) - 1))
    for item in res["items"]:
        assert item["start"] <= item["end"]
        # every period must hold at least one of direct/retro (owner
        # 2026-09-20: "natchatraim Period Retro oPEN HIGH LOW CLOSE
        # OPEN-CLOSE" — a per-state OHLC pair, not a single pooled figure)
        assert item["direct"] is not None or item["retro"] is not None
        for bucket in (item["direct"], item["retro"]):
            if bucket is not None:
                assert bucket["low"] <= bucket["open"] <= bucket["high"]
                assert bucket["low"] <= bucket["close"] <= bucket["high"]
                # owner (2026-09-20): "two row there but i need second row
                # date period need" — each bucket's own date range must sit
                # inside its parent period's, and be internally ordered.
                assert item["start"] <= bucket["start"] <= bucket["end"] <= item["end"]


def test_transit_periods_ohlc_matches_raw_sql(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    res = run_transit_periods(session, body="SATURN", sort="start", limit=500)
    assert res["items"]
    first = res["items"][0]

    for retro_flag, bucket in ((False, first["direct"]), (True, first["retro"])):
        if bucket is None:
            continue
        row = session.execute(
            text(
                "select min(b.low), max(b.high), min(b.ts::date), max(b.ts::date) "
                "from ohlcv_bars b "
                "join astro_positions ap on ap.as_of_date = b.ts::date and ap.body = 'SATURN' "
                "where b.timeframe = 'D1' and ap.retrograde = :r "
                "and b.ts::date between :s and :e"
            ),
            {"r": retro_flag, "s": first["start"], "e": first["end"]},
        ).one()
        assert round(float(row[0]), 2) == bucket["low"]
        assert round(float(row[1]), 2) == bucket["high"]
        # owner (2026-09-20): "two row there but i need second row date
        # period need" — each bucket's own date range, not the parent
        # period's, so it can genuinely differ (e.g. a mid-stay
        # retrograde loop leaves the direct days on both sides of it).
        assert row[2].isoformat() == bucket["start"]
        assert row[3].isoformat() == bucket["end"]


def test_transit_periods_sort_by_nakshatra_uses_natural_order(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-20): "natchatram order by" — sort by the natural
    # zodiacal nakshatra order (Ashwini..Revati), not alphabetically. The
    # Moon changes nakshatra roughly daily, so this fixture window yields
    # several distinct periods worth actually ordering (unlike Saturn,
    # which barely moves in 20 days).
    order = {name: i for i, name in enumerate(NAKSHATRAS)}

    asc = run_transit_periods(session, body="MOON", sort="nakshatra", limit=500)
    assert len(asc["items"]) > 1
    asc_indices = [order[item["nakshatra"]] for item in asc["items"]]
    assert asc_indices == sorted(asc_indices)

    desc = run_transit_periods(session, body="MOON", sort="-nakshatra", limit=500)
    desc_indices = [order[item["nakshatra"]] for item in desc["items"]]
    assert desc_indices == sorted(desc_indices, reverse=True)


def test_transit_periods_nakshatra_filter_narrows_without_pooling(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-20): "another filter natcharam" — narrow the period
    # list to one nakshatra's own separate historical stays, without
    # collapsing them into a single pooled row.
    unfiltered = run_transit_periods(session, body="MOON", limit=500)
    target = unfiltered["items"][0]["nakshatra"]
    expected = [it for it in unfiltered["items"] if it["nakshatra"] == target]
    assert len(expected) >= 1

    filtered = run_transit_periods(session, body="MOON", nakshatra=target, limit=500)
    assert filtered["total"] == len(expected)
    assert all(it["nakshatra"] == target for it in filtered["items"])
    # still one row per separate stay, not merged into one pooled period
    assert filtered["items"] == expected


def test_transit_periods_group_by_pada_splits_finer_than_nakshatra(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-21): "period also pada wise" — group_by="pada" breaks
    # a period on a pada change too, not just a nakshatra change, so it
    # can only ever split nakshatra-periods into more (or equally many)
    # rows, never fewer.
    by_nak = run_transit_periods(session, body="MOON", group_by="nakshatra", limit=500)
    by_pada = run_transit_periods(session, body="MOON", group_by="pada", limit=500)
    assert by_nak["group_by"] == "nakshatra"
    assert by_pada["group_by"] == "pada"
    assert by_pada["total"] >= by_nak["total"]
    assert sum(it["days"] for it in by_pada["items"]) == sum(it["days"] for it in by_nak["items"])

    # a pada never straddles a rashi boundary, so under pada-wise grouping
    # every period's rashis/padas list is exactly one element long.
    for it in by_pada["items"]:
        assert len(it["rashis"]) == 1
        assert len(it["padas"]) == 1

    # no two *adjacent* pada-wise periods share both the same nakshatra and
    # the same pada (that would mean the split logic missed a real boundary)
    naks = [it["nakshatra"] for it in by_pada["items"]]
    padas = [it["padas"][0] for it in by_pada["items"]]
    assert all(
        not (naks[i] == naks[i + 1] and padas[i] == padas[i + 1]) for i in range(len(naks) - 1)
    )


def test_transit_periods_rejects_bad_group_by(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )
    with pytest.raises(ValueError):
        run_transit_periods(session, body="SATURN", group_by="bogus")


def test_transit_periods_rashi_and_pada_filters(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-20): "add rasi and padam filter" — a period qualifies
    # if it held that rashi/pada on any of its days, since periods are
    # grouped by nakshatra, not rashi/pada.
    unfiltered = run_transit_periods(session, body="MOON", limit=500)
    assert all(it["rashis"] for it in unfiltered["items"])
    assert all(it["padas"] for it in unfiltered["items"])

    target_rashi = unfiltered["items"][0]["rashis"][0]
    expected_rashi = [it for it in unfiltered["items"] if target_rashi in it["rashis"]]
    filtered_rashi = run_transit_periods(session, body="MOON", rashi=target_rashi, limit=500)
    assert filtered_rashi["total"] == len(expected_rashi)
    assert all(target_rashi in it["rashis"] for it in filtered_rashi["items"])

    target_pada = unfiltered["items"][0]["padas"][0]
    expected_pada = [it for it in unfiltered["items"] if target_pada in it["padas"]]
    filtered_pada = run_transit_periods(session, body="MOON", pada=target_pada, limit=500)
    assert filtered_pada["total"] == len(expected_pada)
    assert all(target_pada in it["padas"] for it in filtered_pada["items"])

    combined = run_transit_periods(
        session, body="MOON", rashi=target_rashi, pada=target_pada, limit=500
    )
    assert combined["total"] <= min(len(expected_rashi), len(expected_pada))
    assert all(
        target_rashi in it["rashis"] and target_pada in it["padas"] for it in combined["items"]
    )

    # a rashi/pada that genuinely never occurred just yields zero matches
    # (enum validation is a router-level concern, not this pure function's)
    none_matched = run_transit_periods(session, body="MOON", rashi="Nonexistent-Rashi", limit=500)
    assert none_matched["total"] == 0


def test_transit_periods_sort_by_rashi_and_pada(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-20): "padam and rasi also in group by" — sort by the
    # first entry of each period's already-sorted rashis/padas list
    # (natural zodiacal order for rashi, ascending for pada).
    rashi_order = {name: i for i, name in enumerate(RASHIS)}

    asc = run_transit_periods(session, body="MOON", sort="rashi", limit=500)
    assert len(asc["items"]) > 1
    indices = [rashi_order[it["rashis"][0]] for it in asc["items"]]
    assert indices == sorted(indices)

    desc = run_transit_periods(session, body="MOON", sort="-rashi", limit=500)
    desc_indices = [rashi_order[it["rashis"][0]] for it in desc["items"]]
    assert desc_indices == sorted(desc_indices, reverse=True)

    pada_asc = run_transit_periods(session, body="MOON", sort="pada", limit=500)
    padas = [it["padas"][0] for it in pada_asc["items"]]
    assert padas == sorted(padas)

    pada_desc = run_transit_periods(session, body="MOON", sort="-pada", limit=500)
    padas_desc = [it["padas"][0] for it in pada_desc["items"]]
    assert padas_desc == sorted(padas_desc, reverse=True)


def test_transit_periods_sort_by_open_and_close(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-20): "open close order by" — a period can carry both
    # a direct and a retro OHLC row, so sorting falls back to whichever
    # bucket is present (preferring direct).
    def bucket(item):
        return item["direct"] or item["retro"]

    asc = run_transit_periods(session, body="MOON", sort="open", limit=500)
    opens = [bucket(it)["open"] for it in asc["items"]]
    assert opens == sorted(opens)

    desc = run_transit_periods(session, body="MOON", sort="-close", limit=500)
    closes_desc = [bucket(it)["close"] for it in desc["items"]]
    assert closes_desc == sorted(closes_desc, reverse=True)


def test_transit_periods_sort_by_open_close_and_high_low_deltas(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-20): "open→close and high-low need order by" — sort
    # by the same derived deltas the frontend already renders, not new
    # stored fields; falls back to whichever bucket (direct/retro) exists.
    def bucket(item):
        return item["direct"] or item["retro"]

    asc = run_transit_periods(session, body="MOON", sort="open_close", limit=500)
    deltas = [bucket(it)["close"] - bucket(it)["open"] for it in asc["items"]]
    assert deltas == sorted(deltas)

    desc = run_transit_periods(session, body="MOON", sort="-high_low", limit=500)
    ranges = [bucket(it)["high"] - bucket(it)["low"] for it in desc["items"]]
    assert ranges == sorted(ranges, reverse=True)


def test_transit_periods_sort_by_pct_deltas_normalises_by_open(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )

    # owner (2026-09-20): "add % because 1000 25000 value so many
    # differnce so order by price and % also need" — NIFTY has ranged
    # ~1,000 to ~25,000+ across this dataset, so absolute point deltas
    # from different eras aren't comparable; % normalises by the bucket's
    # own open.
    def bucket(item):
        return item["direct"] or item["retro"]

    asc = run_transit_periods(session, body="MOON", sort="open_close_pct", limit=500)
    pct_deltas = [
        (bucket(it)["close"] - bucket(it)["open"]) / bucket(it)["open"] for it in asc["items"]
    ]
    assert pct_deltas == sorted(pct_deltas)

    desc = run_transit_periods(session, body="MOON", sort="-high_low_pct", limit=500)
    pct_ranges = [
        (bucket(it)["high"] - bucket(it)["low"]) / bucket(it)["open"] for it in desc["items"]
    ]
    assert pct_ranges == sorted(pct_ranges, reverse=True)


def test_transit_periods_rejects_bad_sort(session):
    closes = [100 + i for i in range(20)]
    _seed_nifty_d1(session, closes, date(2024, 1, 1))
    bf.build(
        session,
        start=date(2024, 1, 1),
        end=date(2024, 1, 26),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )
    with pytest.raises(ValueError):
        run_transit_periods(session, body="SATURN", sort="bogus")


def test_transit_periods_rejects_unknown_body(session):
    with pytest.raises(ValueError):
        run_transit_periods(session, body="PLUTO")


def test_transit_periods_no_data_raises(session):
    with pytest.raises(ValueError):
        run_transit_periods(session, body="SATURN")
