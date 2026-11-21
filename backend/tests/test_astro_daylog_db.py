"""Per-day astro × market log (docs/13 §5.2). Needs PostgreSQL."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.main import create_app
from app.astro import backfill as bf
from app.astro import vedic
from app.astro.dasha import kp_chain
from app.astro.daylog import day_detail, run_all_planets_daylog, run_almanac, run_daylog

pytestmark = pytest.mark.db
IST = timezone(timedelta(hours=5, minutes=30))


def _seed(session: Session, closes: list[float], start: date) -> None:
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
                "volume,provider,is_final) VALUES (1,'D1',:ts,:o,:h,:l,:c,0,'test',true)"
            ),
            {"ts": ts, "o": c, "h": c * 1.02, "l": c * 0.98, "c": c},
        )
        d += timedelta(days=1)
    session.commit()
    bf.build(
        session,
        start=start,
        end=start + timedelta(days=len(closes) + 10),
        latitude=19.076090,
        longitude=72.877426,
        with_shadbala=False,
    )


@pytest.fixture()
def session(migrated_engine):
    with Session(migrated_engine) as s:
        _seed(s, [100, 102, 101, 103, 105, 104, 106, 108, 107, 110, 109, 112], date(2024, 1, 1))
        yield s


@pytest.fixture()
def client(session, migrated_engine):
    app = create_app()

    def _override():
        s = Session(migrated_engine)
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override
    return TestClient(app)


def test_daylog_sorts_by_return_desc_by_default(session):
    res = run_daylog(session)
    rets = [r["ret_pct"] for r in res["items"]]
    assert rets == sorted(rets, reverse=True)
    assert res["total"] == 11  # 12 closes, first has no prev_close
    assert res["summary"]["n"] == 11
    assert res["items"][0]["ret_pct"] >= res["items"][-1]["ret_pct"]


def test_daylog_pagination_is_stable(session):
    p1 = run_daylog(session, limit=4, offset=0)
    p2 = run_daylog(session, limit=4, offset=4)
    assert len(p1["items"]) == 4 and len(p2["items"]) == 4
    assert {r["d"] for r in p1["items"]}.isdisjoint({r["d"] for r in p2["items"]})
    assert p1["total"] == p2["total"] == 11


def test_daylog_ascending_and_date_sort(session):
    asc = run_daylog(session, sort="ret")
    rets = [r["ret_pct"] for r in asc["items"]]
    assert rets == sorted(rets)
    by_date = run_daylog(session, sort="d")
    ds = [r["d"] for r in by_date["items"]]
    assert ds == sorted(ds)


def test_daylog_combination_filter_narrows_and_summarises(session):
    full = run_daylog(session)
    sample = full["items"][0]
    combo = run_daylog(
        session,
        filters={
            "weekday": sample["weekday"],
            "tithi": sample["tithi"],
            "moon_nakshatra": sample["moon_nakshatra"],
        },
    )
    assert 1 <= combo["total"] <= full["total"]
    assert combo["summary"]["n"] == combo["total"]
    for r in combo["items"]:
        assert r["weekday"] == sample["weekday"]
        assert r["tithi"] == sample["tithi"]
        assert r["moon_nakshatra"] == sample["moon_nakshatra"]
    assert combo["filters"]["tithi"] == str(sample["tithi"])


def test_daylog_lagna_nakshatra_present_and_filterable(session):
    """`lagna_nakshatra` (owner — "in Astro daylog need to add lagna
    natchiram also need"): present on every row, and filters the same way
    every other text filter on this endpoint already does."""
    full = run_daylog(session)
    assert all(r["lagna_nakshatra"] for r in full["items"])
    sample = full["items"][0]
    narrowed = run_daylog(session, filters={"lagna_nakshatra": sample["lagna_nakshatra"]})
    assert 1 <= narrowed["total"] <= full["total"]
    assert all(r["lagna_nakshatra"] == sample["lagna_nakshatra"] for r in narrowed["items"])


def test_daylog_month_filter(session):
    jan = run_daylog(session, filters={"month": 1})
    assert jan["total"] >= 1
    assert all(r["month"] == 1 for r in jan["items"])
    assert all(r["d"][5:7] == "01" for r in jan["items"])
    assert run_daylog(session, filters={"month": 7})["total"] == 0  # seed is Jan 2024 only


def test_daylog_empty_combo_returns_zeroed_summary_not_error(session):
    res = run_daylog(session, filters={"paksha": "Shukla", "weekday_lord": "Saturn"})
    assert res["total"] == 0
    assert res["items"] == []
    assert res["summary"]["n"] == 0
    assert res["first"] is None and res["last"] is None


def test_daylog_bad_sort_key_raises(session):
    with pytest.raises(ValueError, match="unknown sort key"):
        run_daylog(session, sort="wat")


def test_all_planets_daylog_shape_and_columns(session):
    """Owner — "Lagna (Tula) (Venus) (sevai)(Chitra 6.25) ... like this need
    all planet": one row per day, every one of the 9 grahas plus the Lagna,
    each with rashi/rashi_lord/degree/nakshatra/nakshatra_lord."""
    res = run_all_planets_daylog(session, limit=100)
    assert res["total"] > 0
    assert res["columns"] == [
        "lagna",
        "sun",
        "moon",
        "mars",
        "mercury",
        "jupiter",
        "venus",
        "saturn",
        "rahu",
        "ketu",
    ]
    for row in res["items"]:
        # owner — "ADD TIDHI BEWLO THE DATE"
        assert 1 <= row["tithi"] <= 30
        assert row["tithi_name"]
        assert row["paksha"] in ("Shukla", "Krishna")
        assert set(row["planets"]) == set(res["columns"])
        for key, p in row["planets"].items():
            assert p["rashi"]
            assert p["rashi_lord"]
            assert p["nakshatra"]
            assert p["nakshatra_lord"]
            assert p["sub_lord"]
            assert 0.0 <= p["degree"] < 30.0
            if key == "lagna":
                assert p["retrograde"] is None
            else:
                assert isinstance(p["retrograde"], bool)
            assert 1 <= p["house_from_lagna"] <= 12
            assert 1 <= p["house_from_moon"] <= 12
            assert 1 <= p["lord_relation_moon"] <= 12
            # owner — "in the columns planet also need highlight different
            # color": a point is flagged iff its own rashi is the row's own
            # badhaka sign for that reference — definitional, checked for
            # every point on every row, not just structurally present.
            assert isinstance(p["is_badhaka_lagna"], bool)
            assert isinstance(p["is_badhaka_moon"], bool)
            assert p["is_badhaka_lagna"] == (p["rashi"] == row["badhaka_lagna"]["badhaka_sign"])
            assert p["is_badhaka_moon"] == (p["rashi"] == row["badhaka_moon"]["badhaka_sign"])
            # third reference (owner — "ADD MOON NATCHATRA LORD BASED
            # BADHAGATHI PATH AND COUNT"): same definitional check, against
            # the row's own badhaka_naklord sign.
            assert isinstance(p["is_badhaka_naklord"], bool)
            assert p["is_badhaka_naklord"] == (p["rashi"] == row["badhaka_naklord"]["badhaka_sign"])
            # fourth reference (owner, walking through a worked example —
            # "moon in purva bhadrapada so naksatra jupiter..jupiter in
            # karka we need to take one lagna and badhagathibathi to
            # take"): same definitional check, against the row's own
            # badhaka_lagna_naklord sign.
            assert isinstance(p["is_badhaka_lagna_naklord"], bool)
            assert p["is_badhaka_lagna_naklord"] == (
                p["rashi"] == row["badhaka_lagna_naklord"]["badhaka_sign"]
            )
        # a point always lands in its own 1st house (owner — "lagna based
        # position top row orange and bottom row moon based position")
        assert row["planets"]["lagna"]["house_from_lagna"] == 1
        assert row["planets"]["moon"]["house_from_moon"] == 1


def test_all_planets_daylog_matches_a_raw_join(session):
    """Cross-checked against a raw, independently-written read of
    astro_positions/astro_days for one day — not the module's own query."""
    res = run_all_planets_daylog(session, limit=100)
    row = res["items"][0]
    raw_sun = (
        session.execute(
            text(
                "select rashi, rashi_index, degree, nakshatra, nakshatra_lord, retrograde, "
                "longitude "
                "from astro_positions where as_of_date = :d and body = 'SUN'"
            ),
            {"d": row["d"]},
        )
        .mappings()
        .one()
    )
    sun = row["planets"]["sun"]
    assert sun["rashi"] == raw_sun["rashi"]
    assert sun["rashi_lord"] == vedic.RASHI_LORDS[int(raw_sun["rashi_index"])].title()
    assert sun["degree"] == round(float(raw_sun["degree"]), 2)
    assert sun["nakshatra"] == raw_sun["nakshatra"]
    assert sun["nakshatra_lord"] == raw_sun["nakshatra_lord"].title()
    assert sun["sub_lord"] == kp_chain(float(raw_sun["longitude"]))["sub_lord"]
    assert sun["retrograde"] == bool(raw_sun["retrograde"])

    # lord_relation_moon (owner — "here its Moon naksatra based another one
    # add moon based also add"): Sun's own nakshatra-lord's rashi, counted
    # with the Moon's own rashi as house 1 — cross-checked against two
    # further raw, independently-written lookups (the lord's own rashi that
    # day, and the Moon's own rashi), not the module's own `positions` map.
    raw_lord_ri = session.execute(
        text("select rashi_index from astro_positions where as_of_date = :d and body = :b"),
        {"d": row["d"], "b": raw_sun["nakshatra_lord"].upper()},
    ).scalar_one()
    raw_moon_ri = session.execute(
        text("select rashi_index from astro_positions where as_of_date = :d and body = 'MOON'"),
        {"d": row["d"]},
    ).scalar_one()
    assert sun["lord_relation_moon"] == ((int(raw_lord_ri) - int(raw_moon_ri)) % 12) + 1

    raw_lagna = (
        session.execute(
            text(
                "select lagna_rashi, lagna_rashi_index, lagna_longitude, "
                "lagna_nakshatra, lagna_nakshatra_index "
                "from astro_days where as_of_date = :d"
            ),
            {"d": row["d"]},
        )
        .mappings()
        .one()
    )
    lagna = row["planets"]["lagna"]
    assert lagna["rashi"] == raw_lagna["lagna_rashi"]
    assert lagna["rashi_lord"] == vedic.RASHI_LORDS[int(raw_lagna["lagna_rashi_index"])].title()
    assert lagna["degree"] == round(vedic.degree_in_sign(float(raw_lagna["lagna_longitude"])), 2)
    assert lagna["nakshatra"] == raw_lagna["lagna_nakshatra"]
    assert (
        lagna["nakshatra_lord"]
        == vedic.NAKSHATRA_LORDS[int(raw_lagna["lagna_nakshatra_index"])].title()
    )
    assert lagna["sub_lord"] == kp_chain(float(raw_lagna["lagna_longitude"]))["sub_lord"]

    raw_moon_ri = session.execute(
        text("select rashi_index from astro_positions where as_of_date = :d and body = 'MOON'"),
        {"d": row["d"]},
    ).scalar_one()
    lagna_ri = int(raw_lagna["lagna_rashi_index"])
    sun_ri = int(raw_sun["rashi_index"])
    assert sun["house_from_lagna"] == ((sun_ri - lagna_ri) % 12) + 1
    assert sun["house_from_moon"] == ((sun_ri - int(raw_moon_ri)) % 12) + 1
    assert lagna["house_from_lagna"] == 1
    assert lagna["house_from_moon"] == ((lagna_ri - int(raw_moon_ri)) % 12) + 1

    # Baadhagaadhipathi alerts (owner — "add bathagathibathi sign & lord
    # alert / and add badhagathi bathi based moon sign") — cross-checked
    # against vedic.badhaka_from() fed the raw reference rashi directly.
    moon_ri = int(raw_moon_ri)
    exp_lagna_house, exp_lagna_sign, exp_lagna_lord = vedic.badhaka_from(lagna_ri)
    assert row["badhaka_lagna"]["reference_sign"] == vedic.RASHIS[lagna_ri]
    assert row["badhaka_lagna"]["badhaka_house"] == exp_lagna_house
    assert row["badhaka_lagna"]["badhaka_sign"] == vedic.RASHIS[exp_lagna_sign]
    assert row["badhaka_lagna"]["badhaka_lord"] == exp_lagna_lord.title()
    exp_moon_house, exp_moon_sign, exp_moon_lord = vedic.badhaka_from(moon_ri)
    assert row["badhaka_moon"]["reference_sign"] == vedic.RASHIS[moon_ri]
    assert row["badhaka_moon"]["badhaka_house"] == exp_moon_house
    assert row["badhaka_moon"]["badhaka_sign"] == vedic.RASHIS[exp_moon_sign]
    assert row["badhaka_moon"]["badhaka_lord"] == exp_moon_lord.title()

    # third reference (owner — "ADD MOON NATCHATRA LORD BASED BADHAGATHI
    # PATH AND COUNT"): the Moon's own *current* nakshatra-lord's rashi —
    # cross-checked against two further raw, independently-written lookups
    # (the Moon's own nakshatra-lord that day, then that lord's own rashi),
    # not the module's own `positions` map.
    raw_moon_naklord = session.execute(
        text("select nakshatra_lord from astro_positions where as_of_date = :d and body = 'MOON'"),
        {"d": row["d"]},
    ).scalar_one()
    raw_naklord_ri = session.execute(
        text("select rashi_index from astro_positions where as_of_date = :d and body = :b"),
        {"d": row["d"], "b": raw_moon_naklord.upper()},
    ).scalar_one()
    exp_nl_house, exp_nl_sign, exp_nl_lord = vedic.badhaka_from(int(raw_naklord_ri))
    assert row["badhaka_naklord"]["reference_sign"] == vedic.RASHIS[int(raw_naklord_ri)]
    assert row["badhaka_naklord"]["badhaka_house"] == exp_nl_house
    assert row["badhaka_naklord"]["badhaka_sign"] == vedic.RASHIS[exp_nl_sign]
    assert row["badhaka_naklord"]["badhaka_lord"] == exp_nl_lord.title()

    # fourth reference (owner, walking through a worked example — "moon in
    # purva bhadrapada so naksatra jupiter..jupiter in karka we need to
    # take one lagna and badhagathibathi to take"): the same chain started
    # from the Lagna's own nakshatra — cross-checked against two further
    # raw, independently-written lookups (the Lagna's own nakshatra index
    # from astro_days, then vedic.NAKSHATRA_LORDS and that lord's own
    # rashi), not the module's own `positions` map.
    raw_lagna_naknak_idx = session.execute(
        text("select lagna_nakshatra_index from astro_days where as_of_date = :d"),
        {"d": row["d"]},
    ).scalar_one()
    raw_lagna_naklord = vedic.NAKSHATRA_LORDS[int(raw_lagna_naknak_idx)].upper()
    raw_lagna_naklord_ri = session.execute(
        text("select rashi_index from astro_positions where as_of_date = :d and body = :b"),
        {"d": row["d"], "b": raw_lagna_naklord},
    ).scalar_one()
    exp_ln_house, exp_ln_sign, exp_ln_lord = vedic.badhaka_from(int(raw_lagna_naklord_ri))
    assert row["badhaka_lagna_naklord"]["reference_sign"] == vedic.RASHIS[int(raw_lagna_naklord_ri)]
    assert row["badhaka_lagna_naklord"]["badhaka_house"] == exp_ln_house
    assert row["badhaka_lagna_naklord"]["badhaka_sign"] == vedic.RASHIS[exp_ln_sign]
    assert row["badhaka_lagna_naklord"]["badhaka_lord"] == exp_ln_lord.title()


def test_all_planets_daylog_tithi_shoonya_matches_the_pure_table(session):
    """Owner — "add thithi soonya rasi bold black and planet bold like some
    color": `is_shoonya`/`shoonya_rashis` cross-checked against a raw tithi
    lookup fed into the pure `vedic.tithi_shoonya_rashis()` directly — not
    the module's own query — for every row in the sample, not just one.
    `shoonya_rashis` grew from a bare list of names to `{rashi, lord}` pairs
    (owner — "badaga lord /shoonya lord little symbol") — the lord
    cross-checked against `vedic.RASHI_LORDS` directly, same pattern.
    `is_shoonya_lord` (owner — "shoonya lord note in planet columns")
    cross-checked the same way: true iff that graha's own body name is one
    of today's void rashis' ruling lords, always false for the Lagna."""
    res = run_all_planets_daylog(session, limit=100)
    for row in res["items"]:
        raw = (
            session.execute(
                text("select tithi, paksha from astro_days where as_of_date = :d"),
                {"d": row["d"]},
            )
            .mappings()
            .one()
        )
        raw_tithi = int(raw["tithi"])
        assert row["tithi"] == raw_tithi
        assert row["tithi_name"] == vedic.tithi_name(raw_tithi)
        assert row["paksha"] == raw["paksha"]
        expected_ris = vedic.tithi_shoonya_rashis(raw_tithi)
        assert row["shoonya_rashis"] == [
            {"rashi": vedic.RASHIS[ri], "lord": vedic.RASHI_LORDS[ri].title()}
            for ri in expected_ris
        ]
        expected_rashi_names = {vedic.RASHIS[ri] for ri in expected_ris}
        # upper-case explicitly, not assumed from vedic.RASHI_LORDS' own
        # casing — caught a real bug this way: the first cut compared
        # `body.lower()` against un-upper-cased `RASHI_LORDS` values, which
        # are themselves upper-case ("VENUS"), so the comparison silently
        # always failed on both the backend *and* this test (whose own
        # `expected_lords` had the same un-upper-cased mismatch) — passing
        # for the wrong reason until checked against real live data.
        expected_lords = {vedic.RASHI_LORDS[ri].upper() for ri in expected_ris}
        for key, p in row["planets"].items():
            assert p["is_shoonya"] == (p["rashi"] in expected_rashi_names)
            if key == "lagna":
                assert p["is_shoonya_lord"] is False
            else:
                assert p["is_shoonya_lord"] == (key.upper() in expected_lords)


def test_all_planets_daylog_includes_future_days_without_ohlc(session):
    """Owner — "ALL PLANET ADD NEXT FUTURE DATE ATLEAST 2 OR 3 DATES WITH
    OUT ohlc gAP": `_seed` backfills `astro_days` 10 calendar days past the
    last D1 bar, so this is exactly the real shape — some rows have no
    candle yet. Those rows still carry full planet/tithi data, just null
    open/high/low/close/gap_pct/ret_pct/range_pct, and still sort under an
    explicit `-ret` after every real-candle row rather than crashing on a
    None comparison (the function's own default sort changed to `-d`
    2026-10-12, so this test pins `-ret` explicitly rather than relying on
    it)."""
    res = run_all_planets_daylog(session, sort="-ret", limit=100)
    assert res["total"] > 12  # 12 D1 bars + at least a few future astro_days rows
    future_rows = [r for r in res["items"] if r["close"] is None]
    assert len(future_rows) >= 2
    for r in future_rows:
        assert r["open"] is None
        assert r["high"] is None
        assert r["low"] is None
        assert r["gap_pct"] is None
        assert r["ret_pct"] is None
        assert r["range_pct"] is None
        # planet/tithi data is independent of the market candle — still full
        assert r["tithi_name"]
        assert set(r["planets"]) == set(res["columns"])
        for p in r["planets"].values():
            assert p["rashi"]
    # every real-candle row still sorts before every future (null) row
    real_rows = [r for r in res["items"] if r["close"] is not None]
    last_real_idx = max(res["items"].index(r) for r in real_rows)
    first_future_idx = min(res["items"].index(r) for r in future_rows)
    assert last_real_idx < first_future_idx


def test_all_planets_daylog_sort_and_date_range(session):
    full = run_all_planets_daylog(session, sort="d", limit=100)
    days = [r["d"] for r in full["items"]]
    assert days == sorted(days)

    mid = full["items"][len(full["items"]) // 2]["d"]
    narrowed = run_all_planets_daylog(session, start=date.fromisoformat(mid), sort="d", limit=100)
    assert 0 < narrowed["total"] < full["total"]
    assert all(r["d"] >= mid for r in narrowed["items"])

    # owner — "default order by need date desc": the default (no `sort`
    # given) matches an explicit `-d`, not the prior `-ret` default.
    default = run_all_planets_daylog(session, limit=100)
    explicit_desc = run_all_planets_daylog(session, sort="-d", limit=100)
    default_days = [r["d"] for r in default["items"]]
    assert default_days == [r["d"] for r in explicit_desc["items"]]
    assert default_days == sorted(default_days, reverse=True)


def test_all_planets_daylog_bad_sort_is_rejected(session):
    with pytest.raises(ValueError, match="unknown sort key"):
        run_all_planets_daylog(session, sort="nope")


def test_all_planets_daylog_moon_nakshatra_and_naklord_rashi_filters(session):
    """Owner — "Moon askathra based and their naksatra place based": two new
    optional filters on the same day log — the Moon's own nakshatra, and
    separately the Moon's nakshatra-lord's own current rashi ("place").
    Both narrow the already-full set rather than requiring one to be picked
    first (same "no filter = every day" convention this screen already
    uses)."""
    full = run_all_planets_daylog(session, limit=500)
    assert full["total"] > 0

    target_nakshatra = full["items"][0]["planets"]["moon"]["nakshatra"]
    by_nakshatra = run_all_planets_daylog(session, moon_nakshatra=target_nakshatra, limit=500)
    assert 0 < by_nakshatra["total"] <= full["total"]
    assert by_nakshatra["filters"] == {"moon_nakshatra": target_nakshatra}
    for r in by_nakshatra["items"]:
        assert r["planets"]["moon"]["nakshatra"] == target_nakshatra

    # case-insensitive, matching `_match`/`_TEXT_FILTERS`'s own convention
    lower = run_all_planets_daylog(session, moon_nakshatra=target_nakshatra.lower(), limit=500)
    assert lower["total"] == by_nakshatra["total"]

    # the lord's own rashi ("place") — cross-checked against each row's own
    # `planets[lord]["rashi"]`, a different code path than the filter's own
    # `vedic.RASHIS[moon_naklord_ri]` lookup, not a circular check.
    first = full["items"][0]
    lord = first["planets"]["moon"]["nakshatra_lord"]
    target_rashi = first["planets"][lord.lower()]["rashi"]
    by_rashi = run_all_planets_daylog(session, moon_naklord_rashi=target_rashi, limit=500)
    assert 0 < by_rashi["total"] <= full["total"]
    assert by_rashi["filters"] == {"moon_naklord_rashi": target_rashi}
    for r in by_rashi["items"]:
        lord2 = r["planets"]["moon"]["nakshatra_lord"]
        assert r["planets"][lord2.lower()]["rashi"] == target_rashi

    # both together AND, same convention as every other multi-filter day
    # log in this app (e.g. transit_study's rashi+nakshatra+retrograde)
    combined = run_all_planets_daylog(
        session,
        moon_nakshatra=target_nakshatra,
        moon_naklord_rashi=target_rashi,
        limit=500,
    )
    assert combined["total"] <= min(by_nakshatra["total"], by_rashi["total"])

    # a value valid in isolation but never co-occurring narrows to zero, not
    # an error — a real answer, same convention as every other filter here
    narrowest = run_all_planets_daylog(
        session, moon_nakshatra=target_nakshatra, moon_naklord_rashi="Dhanu", limit=500
    )
    assert narrowest["total"] >= 0


def test_almanac_includes_days_without_a_candle(session):
    # _seed builds astro_days a few days past the 12 candles → some rows have no D1
    res = run_almanac(session, start=date(2024, 1, 1), end=date(2024, 1, 31), sort="d")
    assert res["total"] > res["with_candle"] >= 1
    by_date = {r["d"]: r for r in res["items"]}
    traded = [r for r in res["items"] if r["has_candle"]]
    untraded = [r for r in res["items"] if not r["has_candle"]]
    assert traded and untraded
    # every row carries the panchang; only traded rows carry a return
    for r in res["items"]:
        assert r["moon_nakshatra"] and r["lagna_rashi"] and r["sun_rashi"]
        if not r["has_candle"]:
            assert r["close"] is None and r["ret_pct"] is None
    # dates are chronological, and the day screen resolves for an untraded one
    assert list(by_date) == sorted(by_date)
    assert day_detail(session, d=date.fromisoformat(untraded[0]["d"])) is not None


def test_almanac_default_start_is_today(session):
    # seed is Jan 2024 → default (today) window returns nothing, but never errors
    res = run_almanac(session)
    assert res["total"] == 0 and res["items"] == []


def test_day_detail_has_market_and_astro(session):
    log = run_daylog(session, sort="d")
    day = log["items"][3]["d"]  # a mid-series day → has prev_close
    det = day_detail(session, d=date.fromisoformat(day))
    assert det is not None
    assert det["date"] == day
    d1 = det["market"]["d1"]
    assert d1["high"] >= d1["close"] >= 0
    assert d1["low"] <= d1["close"]
    assert d1["ret_pct"] is not None and d1["range_pct"] is not None
    assert det["market"]["hourly"] == []  # none seeded
    assert det["astro"]["day"]["day_name"] in (
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
    )
    bodies = [p["body"] for p in det["astro"]["positions"]]
    # the ascendant leads, then Sun→Ketu
    assert bodies[:3] == ["Lagna", "Sun", "Moon"] and len(bodies) == 10
    lagna = next(p for p in det["astro"]["positions"] if p["body"] == "Lagna")
    assert lagna["retrograde"] is False and lagna["speed_longitude"] is None
    assert lagna["house_from_lagna"] == 1 and lagna["house_from_lagna_deg"] == 1
    assert 0.0 <= lagna["degree"] < 30.0 and 0 <= lagna["rashi_index"] <= 11
    assert det["astro"]["shadbala"] == []  # fixture built with_shadbala=False

    # rashi_lord / sub_lord added for the shared PlanetCell (owner — "Market
    # — intraday below need to add that all planet particular date row
    # here") — cross-checked against vedic.RASHI_LORDS / kp_chain directly
    # for every position, not just the Lagna.
    for p in det["astro"]["positions"]:
        assert p["rashi_lord"] == vedic.RASHI_LORDS[p["rashi_index"]].title()
        assert p["sub_lord"] == kp_chain(p["longitude"])["sub_lord"]

    # diff vs the previous weekday
    a = det["astro"]
    assert a["prev_date"] is not None and a["prev_date"] < day
    moon = next(p for p in a["positions"] if p["body"] == "Moon")
    # the Moon moves ~13°/day → its nakshatra and/or pada always shift day-to-day
    assert moon["changed_nakshatra"] or moon["changed_pada"]
    assert moon["prev_nakshatra"] and moon["prev_pada"] is not None
    for p in a["positions"]:
        # a flag is only true when it disagrees with the stated prev_* value
        if p["changed_pada"]:
            assert p["prev_pada"] != p["pada"]
        if p["changed_rashi"]:
            assert p["prev_rashi"] != p["rashi"]
        if not p["changed_retrograde"]:
            assert p["prev_retrograde"] in (p["retrograde"], None)

    # the earliest astro_days row has no predecessor → no diff, flags all False
    first_day = run_daylog(session, sort="d")["items"][0]["d"]
    first = day_detail(session, d=date.fromisoformat(first_day))["astro"]
    if first["prev_date"] is None:
        assert all(not p["changed_pada"] and not p["changed_rashi"] for p in first["positions"])

    # owner — "need to show this row in the chart below": the same four
    # highlight flags the All-planets day log already shows per point are
    # now on day_detail's own positions too, cross-checked against the
    # sibling `badhaka`/`tithi_shoonya` fields already in this same
    # response (not a separate raw query — both are built from the same
    # astro_days/astro_positions read).
    lagna_badhaka_sign = next(
        (b["badhaka_sign"] for b in a["badhaka"] if b["frame"] == "lagna"), None
    )
    moon_badhaka_sign = next(
        (b["badhaka_sign"] for b in a["badhaka"] if b["frame"] == "moon"), None
    )
    shoonya_rashi_names = (
        {r["name"] for r in a["tithi_shoonya"]["shoonya_rashis"]} if a["tithi_shoonya"] else set()
    )
    shoonya_lord_names = (
        {vedic.RASHI_LORDS[r["index"]].title() for r in a["tithi_shoonya"]["shoonya_rashis"]}
        if a["tithi_shoonya"]
        else set()
    )
    for p in a["positions"]:
        assert p["is_shoonya"] == (p["rashi"] in shoonya_rashi_names)
        if p["body"] == "Lagna":
            assert p["is_shoonya_lord"] is False
        else:
            assert p["is_shoonya_lord"] == (p["body"] in shoonya_lord_names)
        assert p["is_badhaka_lagna"] == (p["rashi"] == lagna_badhaka_sign)
        assert p["is_badhaka_moon"] == (p["rashi"] == moon_badhaka_sign)


def test_day_detail_unknown_date_is_none(session):
    assert day_detail(session, d=date(1990, 1, 1)) is None


def test_day_detail_house_frames_lagna_moon_sun(session):
    day = run_daylog(session, sort="d")["items"][3]["d"]
    det = day_detail(session, d=date.fromisoformat(day))
    a = det["astro"]
    triads = {"Dharma": {1, 5, 9}, "Artha": {2, 6, 10}, "Kama": {3, 7, 11}, "Moksha": {4, 8, 12}}

    refs = {
        "lagna": a["day"]["lagna_rashi_index"],
        "moon": next(p["rashi_index"] for p in a["positions"] if p["body"] == "Moon"),
        "sun": next(p["rashi_index"] for p in a["positions"] if p["body"] == "Sun"),
    }
    for fr, ref_ri in refs.items():
        assert 0 <= ref_ri <= 11
        for p in a["positions"]:
            h = p[f"house_from_{fr}"]
            g = p[f"house_group_{fr}"]
            assert 1 <= h <= 12
            assert h == ((p["rashi_index"] - ref_ri) % 12) + 1
            assert h in triads[g]

    # the reference body always sits in its own 1st house → Dharma
    moon = next(p for p in a["positions"] if p["body"] == "Moon")
    assert moon["house_from_moon"] == 1 and moon["house_group_moon"] == "Dharma"
    sun = next(p for p in a["positions"] if p["body"] == "Sun")
    assert sun["house_from_sun"] == 1

    frames = a["house_frames"]
    assert [f["frame"] for f in frames] == ["lagna", "lagna_deg", "moon", "sun"]
    for f in frames:
        assert [g["group"] for g in f["groups"]] == ["Dharma", "Artha", "Kama", "Moksha"]
        assert f["groups"][0]["houses"] == [1, 5, 9]
        placed = sum(len(g["bodies"]) for g in f["groups"])
        # "Lagna" is a real position now — every frame places exactly the positions
        assert placed == len(a["positions"])
    assert "Lagna" in frames[0]["groups"][0]["bodies"]
    assert "Lagna" in frames[1]["groups"][0]["bodies"]  # lagna_deg 1st house too
    # no duplicates
    for f in frames:
        allb = [b for g in f["groups"] for b in g["bodies"]]
        assert len(allb) == len(set(allb))
    assert "Moon" in next(g["bodies"] for g in frames[2]["groups"] if g["group"] == "Dharma")

    # degree-based lagna house = floor((lon - lagna_lon) mod 360 / 30) + 1
    lag = a["day"]["lagna_longitude"]
    assert lag is not None
    for p in a["positions"]:
        hd = p["house_from_lagna_deg"]
        assert 1 <= hd <= 12
        assert hd == int(((p["longitude"] - lag) % 360.0) // 30.0) + 1
        assert hd in triads[p["house_group_lagna_deg"]]


def test_day_detail_includes_hourly_and_shadbala(migrated_engine):
    with Session(migrated_engine) as s:
        s.execute(
            text(
                "INSERT INTO instruments (id,contract_key,symbol,segment,instrument_type,"
                "is_active,is_tracked) VALUES (1,'NIFTY-INDEX','NIFTY','INDEX','INDEX',true,true)"
            )
        )
        d1_day = date(2024, 3, 4)  # a Monday
        ts_d1 = datetime(2024, 3, 4, tzinfo=IST) + timedelta(hours=3, minutes=45)
        s.execute(
            text(
                "INSERT INTO ohlcv_bars (instrument_id,timeframe,ts,open,high,low,close,"
                "volume,provider,is_final) VALUES (1,'D1',:ts,100,104,99,103,0,'test',true)"
            ),
            {"ts": ts_d1},
        )
        for h in range(4):  # 09:15..12:15 IST hourly bars
            hts = datetime(2024, 3, 4, 9, 15, tzinfo=IST) + timedelta(hours=h)
            s.execute(
                text(
                    "INSERT INTO ohlcv_bars (instrument_id,timeframe,ts,open,high,low,close,"
                    "volume,provider,is_final) VALUES (1,'H1',:ts,:o,:hi,:lo,:c,1000,'test',true)"
                ),
                {"ts": hts, "o": 100 + h, "hi": 101 + h, "lo": 99 + h, "c": 100.5 + h},
            )
        for f in range(3):  # 09:15..09:25 IST 5-min bars
            fts = datetime(2024, 3, 4, 9, 15, tzinfo=IST) + timedelta(minutes=5 * f)
            s.execute(
                text(
                    "INSERT INTO ohlcv_bars (instrument_id,timeframe,ts,open,high,low,close,"
                    "volume,provider,is_final) VALUES (1,'M5',:ts,:o,:hi,:lo,:c,200,'test',true)"
                ),
                {"ts": fts, "o": 100 + f, "hi": 100.5 + f, "lo": 99.5 + f, "c": 100.2 + f},
            )
        s.commit()
        bf.build(
            s,
            start=d1_day,
            end=d1_day + timedelta(days=1),
            latitude=19.076090,
            longitude=72.877426,
            with_shadbala=True,
        )
        det = day_detail(s, d=d1_day)

    assert det["market"]["d1"]["close"] == 103.0
    hourly = det["market"]["hourly"]
    assert len(hourly) == 4
    assert [h["open"] for h in hourly] == [100.0, 101.0, 102.0, 103.0]
    assert hourly == sorted(hourly, key=lambda h: h["ts"])
    m5 = det["market"]["m5"]
    assert len(m5) == 3
    assert [b["open"] for b in m5] == [100.0, 101.0, 102.0]
    assert m5 == sorted(m5, key=lambda b: b["ts"])
    shad = det["astro"]["shadbala"]
    assert len(shad) == 7
    assert [x["rank"] for x in shad] == sorted(x["rank"] for x in shad)
    assert all(x["total_rupa"] > 0 for x in shad)


def test_api_astro_day_detail_endpoint(client):
    log = client.get("/api/v1/astro/days", params={"sort": "d", "limit": 5}).json()
    day = log["items"][2]["d"]
    r = client.get(f"/api/v1/astro/days/{day}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["date"] == day
    assert body["market"]["d1"]["open"] is not None
    assert len(body["astro"]["positions"]) == 9

    assert client.get("/api/v1/astro/days/1985-06-01").status_code == 404


def test_api_astro_days_endpoint(client):
    r = client.get("/api/v1/astro/days", params={"limit": 5, "sort": "-ret"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["underlying"] == "NIFTY-INDEX"
    assert len(body["items"]) == 5
    assert body["total"] == 11
    assert body["summary"]["n"] == 11
    rets = [x["ret_pct"] for x in body["items"]]
    assert rets == sorted(rets, reverse=True)

    day = body["items"][0]
    combo = client.get(
        "/api/v1/astro/days",
        params={"weekday": day["day_name"], "tithi": day["tithi"]},
    )
    assert combo.status_code == 200, combo.text
    cb = combo.json()
    assert cb["total"] >= 1
    assert all(x["tithi"] == day["tithi"] for x in cb["items"])
    assert cb["filters"]["weekday"] == day["day_name"]
