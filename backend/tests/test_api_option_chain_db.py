"""``GET /instruments/{underlying_id}/option-chain`` (docs/07 §4.4) — end to end
on PostgreSQL: a seeded NIFTY index + a few CE/PE strikes, one cycle, then the
chain assembled on read."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from analytical_core.enums import (
    ExpiryKind,
    InstrumentSegment,
    InstrumentType,
    OptionType,
)
from app.api.deps import get_db
from app.api.main import create_app
from app.config import Settings, get_settings
from app.db import models as md
from app.db.repositories.sqlalchemy import build_sqlalchemy_repositories
from app.providers.upstox import UpstoxProvider
from app.providers.upstox.http import UpstoxHTTPClient
from app.worker.cycle import run_cycle

pytestmark = pytest.mark.db

NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)
EXPIRY = date(2026, 9, 29)


def _m1(n, base):
    rows = [
        [
            f"2026-08-27T{(555 + i) // 60:02d}:{(555 + i) % 60:02d}:00+05:30",
            base + (i % 5),
            base + 4 + (i % 5),
            base - 2 + (i % 5),
            base + (i % 3),
            10 + i,
            50000 + 20 * i,
        ]
        for i in range(n)
    ]
    rows.reverse()
    return rows


def _provider():
    def handler(req):
        u = str(req.url)
        base = 24100 if "Nifty%2050" in u or "Nifty 50" in u else (150 if "CE" in u else 130)
        c = (
            [["2026-08-25T00:00:00+05:30", base, base + 50, base - 50, base + 10, 5000, 40000]]
            if "/days/1/" in u
            else _m1(200, base)
        )
        return httpx.Response(200, json={"status": "success", "data": {"candles": c}})

    cl = UpstoxHTTPClient(
        base_url="https://api.upstox.com",
        token_provider=lambda: "t",
        transport=httpx.MockTransport(handler),
        max_rps=0,
        max_retries=0,
        sleep_fn=lambda _s: None,
    )
    return UpstoxProvider(
        Settings(active_provider="upstox", upstox_access_token="x"), http_client=cl
    )


@pytest.fixture()
def client(migrated_engine, monkeypatch):
    monkeypatch.setenv("ANALYTICAL_ACTIVE_PROVIDER", "upstox")
    get_settings.cache_clear()
    with Session(migrated_engine) as seed:
        idx = md.Instrument(
            contract_key="NIFTY-INDEX",
            symbol="NIFTY",
            segment=InstrumentSegment.INDEX,
            instrument_type=InstrumentType.INDEX,
            is_tracked=True,
        )
        seed.add(idx)
        seed.flush()
        seed.add(
            md.ProviderInstrumentMap(
                instrument_id=idx.id,
                provider="upstox",
                provider_symbol="NSE_INDEX|Nifty 50",
                is_active=True,
            )
        )
        for strike in (24000, 24100, 24200):
            for ot in ("CE", "PE"):
                o = md.Instrument(
                    contract_key=f"NIFTY-{strike}-{ot}-2026-09",
                    symbol="NIFTY",
                    segment=InstrumentSegment.OPT,
                    instrument_type=InstrumentType.OPTION,
                    is_tracked=True,
                    underlying_id=idx.id,
                    expiry_date=EXPIRY,
                    expiry_kind=ExpiryKind.MONTHLY,
                    strike_price=Decimal(strike),
                    option_type=OptionType(ot),
                )
                seed.add(o)
                seed.flush()
                seed.add(
                    md.ProviderInstrumentMap(
                        instrument_id=o.id,
                        provider="upstox",
                        provider_symbol=f"NSE_FO|{strike}{ot}",
                        is_active=True,
                    )
                )
        seed.commit()
        idx_id = idx.id
        run_cycle(
            build_sqlalchemy_repositories(seed),
            _provider(),
            settings=Settings(active_provider="upstox"),
            now_fn=lambda: NOW,
        )
        seed.commit()

    app = create_app()

    def _override():
        s = Session(migrated_engine)
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override
    c = TestClient(app)
    c.idx_id = idx_id
    yield c
    get_settings.cache_clear()


def test_option_chain_assembled_from_ingested_data(client):
    r = client.get(f"/api/v1/instruments/{client.idx_id}/option-chain")
    assert r.status_code == 200, r.text
    ch = r.json()
    assert ch["underlying_symbol"] == "NIFTY"
    assert ch["expiry"] == "2026-09-29"
    assert ch["expiries"] == ["2026-09-29"]
    assert ch["spot"] > 0
    assert ch["algo_version"].startswith("3.")
    assert [row["strike"] for row in ch["rows"]] == [24000.0, 24100.0, 24200.0]
    assert ch["atm_strike"] in (24000.0, 24100.0, 24200.0)
    assert ch["total_call_oi"] > 0 and ch["total_put_oi"] > 0
    assert ch["pcr_oi"] is not None and ch["max_pain_strike"] in (24000.0, 24100.0, 24200.0)

    mid = next(row for row in ch["rows"] if row["strike"] == 24100.0)
    assert mid["call"] is not None and mid["put"] is not None
    assert mid["call"]["ltp"] is not None and mid["call"]["oi"] is not None
    # premiums are well inside the no-arb band -> IV + greeks solve
    assert mid["call"]["iv"] is not None and 0.0 < mid["call"]["delta"] < 1.0
    assert mid["put"]["iv"] is not None and mid["put"]["delta"] < 0.0


def test_unknown_expiry_is_404(client):
    r = client.get(f"/api/v1/instruments/{client.idx_id}/option-chain?expiry=2099-01-01")
    assert r.status_code == 404


def test_untracked_old_expiry_is_hidden_from_the_dropdown_but_still_reachable(
    client, migrated_engine
):
    """Owner (2026-09-28) — "option chain need to move one by one near expiry
    old expiry data no need to show if its much more data data need to move
    historical data": a live DB check found 874 untracked option instruments
    already carrying 3M+ stale OHLCV/OI rows on this dev machine, all still
    listed by the unfiltered `option_expiries()` the dropdown used to read
    from. Seed one extra OLD, untracked expiry and confirm the `expiries`
    list (the dropdown's data) no longer offers it, while an explicit
    `?expiry=` deep link to it still resolves (nothing was deleted/moved,
    only what the picker *offers* changed)."""
    old_expiry = date(2026, 8, 25)
    with Session(migrated_engine) as seed:
        o = md.Instrument(
            contract_key="NIFTY-24100-CE-2026-08",
            symbol="NIFTY",
            segment=InstrumentSegment.OPT,
            instrument_type=InstrumentType.OPTION,
            is_tracked=False,  # rolled off — exactly the "old expiry" case
            underlying_id=client.idx_id,
            expiry_date=old_expiry,
            expiry_kind=ExpiryKind.MONTHLY,
            strike_price=Decimal(24100),
            option_type=OptionType.CE,
        )
        seed.add(o)
        seed.flush()
        seed.add(
            md.ProviderInstrumentMap(
                instrument_id=o.id,
                provider="upstox",
                provider_symbol="NSE_FO|24100CE_OLD",
                is_active=False,
            )
        )
        seed.commit()

    r = client.get(f"/api/v1/instruments/{client.idx_id}/option-chain")
    assert r.status_code == 200, r.text
    ch = r.json()
    assert ch["expiry"] == "2026-09-29"  # unaffected — still auto-picks the tracked expiry
    assert ch["expiries"] == ["2026-09-29"]  # the old, untracked expiry is not offered
    assert old_expiry.isoformat() not in ch["expiries"]

    # a direct/bookmarked link to the old expiry itself still works — nothing was deleted
    r2 = client.get(f"/api/v1/instruments/{client.idx_id}/option-chain?expiry={old_expiry}")
    assert r2.status_code == 200, r2.text
    assert r2.json()["expiry"] == old_expiry.isoformat()


def test_non_underlying_instrument_has_no_chain(client):
    # the index has options; a strike itself has none -> 404
    opt = client.get("/api/v1/instruments?instrument_type=OPTION&limit=1").json()["items"][0]
    r = client.get(f"/api/v1/instruments/{opt['id']}/option-chain")
    assert r.status_code == 404


# -- manual strategy builder payoff (docs/07 §4.13, docs/05 §11.7) ---------------


def _payoff(client, body):
    return client.post(f"/api/v1/instruments/{client.idx_id}/option-strategies/payoff", json=body)


def _ltp(client, strike, side):
    ch = client.get(f"/api/v1/instruments/{client.idx_id}/option-chain").json()
    row = next(r for r in ch["rows"] if r["strike"] == strike)
    return row["call" if side == "CE" else "put"]["ltp"]


def test_payoff_defaults_entry_to_live_ltp_and_charges_every_trade(client):
    r = _payoff(
        client,
        {
            "lot_size": 75,
            "legs": [
                {"option_type": "CE", "strike": 24100, "side": "SELL", "lots": 1},
                {"option_type": "CE", "strike": 24200, "side": "BUY", "lots": 1},
            ],
        },
    )
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["lot_size"] == 75 and p["open_trades"] == 2 and p["close_trades"] == 0
    assert p["charges_paid"] == 100.0  # 2 opening trades x 50
    short, long_ = p["legs"]
    assert short["entry_price"] == _ltp(client, 24100.0, "CE") == short["ltp_now"]
    assert long_["entry_price"] == _ltp(client, 24200.0, "CE")
    assert p["net_now"] == -100.0  # priced at LTP: only the charges are lost
    assert p["net_if_closed_now"] == -200.0
    assert p["ladder"] and p["disclaimer"]


def test_payoff_booked_leg_reopened_strike_is_a_new_charge(client):
    p = _payoff(
        client,
        {
            "lot_size": 75,
            "charge_per_trade": 50,
            "legs": [
                {
                    "option_type": "CE",
                    "strike": 24100,
                    "side": "SELL",
                    "lots": 1,
                    "entry_price": 100,
                    "exit_price": 60,
                },
                {"option_type": "CE", "strike": 24100, "side": "SELL", "lots": 1},
            ],
        },
    ).json()
    assert p["booked_legs"] == 1 and p["open_legs"] == 1
    assert p["open_trades"] == 2 and p["close_trades"] == 1
    assert p["charges_paid"] == 150.0  # open+close on the booked row, open on the new one
    assert p["realized_pnl"] == 3000.0  # (100 - 60) x 75
    assert p["exit_charges_if_closed_now"] == 50.0


def test_payoff_needs_a_lot_size_when_the_contract_has_none(client):
    r = _payoff(
        client, {"legs": [{"option_type": "CE", "strike": 24100, "side": "SELL", "lots": 1}]}
    )
    assert r.status_code == 422 and "lot size" in r.json()["detail"]


def test_payoff_unresolvable_open_leg_without_entry_is_422(client):
    r = _payoff(
        client,
        {
            "lot_size": 75,
            "legs": [{"option_type": "CE", "strike": 99999, "side": "SELL", "lots": 1}],
        },
    )
    assert r.status_code == 422 and "no live LTP" in r.json()["detail"]


def test_payoff_validates_body_and_instrument(client):
    bad_side = {"legs": [{"option_type": "CE", "strike": 24100, "side": "HOLD", "lots": 1}]}
    assert _payoff(client, bad_side).status_code == 422
    assert _payoff(client, {"legs": []}).status_code == 422
    booked_no_entry = {
        "legs": [{"option_type": "CE", "strike": 24100, "side": "SELL", "lots": 1, "exit_price": 5}]
    }
    assert _payoff(client, booked_no_entry).status_code == 422
    r = client.post(
        "/api/v1/instruments/999999/option-strategies/payoff",
        json={"legs": [{"option_type": "CE", "strike": 24100, "side": "SELL", "lots": 1}]},
    )
    assert r.status_code == 404


def test_payoff_partial_exit_remainder_has_no_second_opening_charge(client):
    p = _payoff(
        client,
        {
            "lot_size": 75,
            "legs": [
                {
                    "option_type": "CE",
                    "strike": 24100,
                    "side": "SELL",
                    "lots": 1,
                    "entry_price": 100,
                    "exit_price": 60,
                },
                {
                    "option_type": "CE",
                    "strike": 24100,
                    "side": "SELL",
                    "lots": 2,
                    "entry_price": 100,
                    "opening_charge": False,
                },
            ],
        },
    ).json()
    assert p["open_trades"] == 1 and p["close_trades"] == 1 and p["charges_paid"] == 100.0


def test_oi_ladder_accepts_25_marks(client):
    # owner — "Big OI movers ... scroll view 25 columns check": 25 marks at a 15m step is
    # a full NSE session (375 min / 15 = 25) in one ladder; the router previously capped
    # `marks` at 8.
    r = client.get(
        f"/api/v1/instruments/{client.idx_id}/oi-ladder", params={"marks": 25, "step_min": 15}
    )
    assert r.status_code == 200
    body = r.json()
    assert len(body["marks"]) == 25
    for row in body["rows"]:
        assert len(row["call"]) == 25
        assert len(row["put"]) == 25


def test_oi_ladder_marks_above_30_is_422(client):
    r = client.get(
        f"/api/v1/instruments/{client.idx_id}/oi-ladder", params={"marks": 31, "step_min": 15}
    )
    assert r.status_code == 422


def test_oi_ladder_accepts_30_and_60_minute_steps(client):
    # owner — "step 1m 3m 5m 10m 15m need to ad 30 min and 1 hr": the ladder's own step sizes
    # were split into `_LADDER_STEPS`, separate from the Movers tab's `_TIME_BANDS` (which
    # still tops out at 15).
    for step in (30, 60):
        r = client.get(
            f"/api/v1/instruments/{client.idx_id}/oi-ladder",
            params={"marks": 3, "step_min": step},
        )
        assert r.status_code == 200, step
        assert r.json()["step_min"] == step


def test_oi_ladder_step_min_20_is_422(client):
    # 20 is not one of the offered granularities (1/3/5/10/15/30/60)
    r = client.get(
        f"/api/v1/instruments/{client.idx_id}/oi-ladder", params={"marks": 3, "step_min": 20}
    )
    assert r.status_code == 422


def test_oi_ladder_from_to_time_replaces_the_recent_marks_window(client):
    # owner 2026-09-29 — "need to set from and to time because track old today": an
    # explicit HH:MM window generates its own column count (range/step + 1), overriding
    # `marks` entirely. 00:00-00:05 step 1 is always safely in the past for "today" by the
    # time this test runs, so the mark count is deterministic regardless of wall-clock time.
    r = client.get(
        f"/api/v1/instruments/{client.idx_id}/oi-ladder",
        params={"marks": 3, "step_min": 1, "from_time": "00:00", "to_time": "00:05"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["marks"]) == 6  # (00:05-00:00)/1min + 1, NOT the `marks=3` param
    for row in body["rows"]:
        assert len(row["call"]) == 6
        assert len(row["put"]) == 6


def test_oi_ladder_from_time_without_to_time_is_422(client):
    r = client.get(
        f"/api/v1/instruments/{client.idx_id}/oi-ladder",
        params={"marks": 3, "step_min": 1, "from_time": "09:15"},
    )
    assert r.status_code == 422


def test_oi_ladder_from_after_to_is_422(client):
    r = client.get(
        f"/api/v1/instruments/{client.idx_id}/oi-ladder",
        params={"marks": 3, "step_min": 1, "from_time": "10:00", "to_time": "09:00"},
    )
    assert r.status_code == 422


def test_oi_ladder_bad_hhmm_format_is_422(client):
    # "9:15" (no leading zero) is fine — strptime("%H:%M") accepts it; use a
    # genuinely malformed hour instead
    r = client.get(
        f"/api/v1/instruments/{client.idx_id}/oi-ladder",
        params={"marks": 3, "step_min": 1, "from_time": "25:00", "to_time": "09:45"},
    )
    assert r.status_code == 422


def test_oi_ladder_from_to_range_too_wide_for_the_step_is_422(client):
    # 00:00-01:00 at a 1-minute step is 61 columns, over the 50-column cap
    r = client.get(
        f"/api/v1/instruments/{client.idx_id}/oi-ladder",
        params={"step_min": 1, "from_time": "00:00", "to_time": "01:00"},
    )
    assert r.status_code == 422


def test_oi_movers_time_band_unaffected_by_the_ladder_step_widening(client):
    # the Movers tab's own `time_band` still validates against the original 1/3/5/10/15 set —
    # confirms the split kept these two independently bounded, not accidentally widened together.
    r = client.get(f"/api/v1/instruments/{client.idx_id}/oi-movers", params={"time_band": 30})
    assert r.status_code == 422
