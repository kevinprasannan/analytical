"""Key levels endpoint through a populated PostgreSQL (``@pytest.mark.db``).

Covers what `tests/test_key_levels.py`'s pure `build_key_levels` tests can't:
the DB-touching `services.key_levels()` wrapper and its M15 EMA(7) addition
(owner — "7EMA 15 min add", docs/05 §10.12), and the presence/null-handling
of the `vwap` fields (owner — "vwap"; the weighting math itself is unit-tested
without a DB in `tests/test_key_levels_vwap.py`, since `_session_vwap` compares
bar timestamps against the *real* wall-clock "now" — this fixture's bars are
dated in the past relative to whenever the test actually runs, so `vwap` is
correctly `None` here, not a flaky "sometimes populated" value)."""

from __future__ import annotations

import math
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from analytical_core.enums import InstrumentSegment, InstrumentType, Timeframe
from analytical_core.indicators._common import ema_series
from app.api.deps import get_db
from app.api.main import create_app
from app.config import Settings, get_settings
from app.db import models as md
from app.db.repositories.sqlalchemy import build_sqlalchemy_repositories
from app.providers.upstox import UpstoxProvider
from app.providers.upstox.http import UpstoxHTTPClient
from app.worker.cycle import run_cycle

pytestmark = pytest.mark.db

NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)  # after the 09:15-15:30 IST session


def _m1(n=200, sm=555):
    # a wide hump ~24000 +/- 150 so the session range spans many TPO bins, same shape
    # test_market_profile_db.py's own fixture uses, reused here for the same reason: a
    # completed TPO session is what makes key-levels return anything at all.
    rows = []
    for i in range(n):
        t = sm + i
        c = 24000.0 + 150.0 * math.exp(-((i - n / 2) ** 2) / (2 * (n / 6) ** 2))
        rows.append(
            [
                f"2026-08-27T{t // 60:02d}:{t % 60:02d}:00+05:30",
                c,
                c + 6,
                c - 6,
                c,
                100 + i,
                54000 + i,
            ]
        )
    rows.reverse()
    return rows


def _provider():
    def handler(req):
        candles = (
            [["2026-08-25T00:00:00+05:30", 24000, 24100, 23900, 24050, 5000, 0]]
            if "/days/1/" in str(req.url)
            else _m1()
        )
        return httpx.Response(200, json={"status": "success", "data": {"candles": candles}})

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
        seed.commit()
        iid = idx.id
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
    c.iid = iid
    yield c
    get_settings.cache_clear()


def test_ema7_m15_matches_the_real_m15_series(client, migrated_engine):
    r = client.get(f"/api/v1/instruments/{client.iid}/key-levels")
    assert r.status_code == 200
    body = r.json()
    assert "ema7_m15" in body
    assert body["ema7_m15"] is not None

    # cross-check against the same pure ema_series() run directly on the real, stored M15
    # closes — not a guessed/hardcoded value.
    with Session(migrated_engine) as db:
        rows = (
            db.execute(
                select(md.OhlcvBar.close)
                .where(
                    md.OhlcvBar.instrument_id == client.iid,
                    md.OhlcvBar.timeframe == Timeframe.M15,
                )
                .order_by(md.OhlcvBar.ts.asc())
            )
            .scalars()
            .all()
        )
    closes = [float(c) for c in rows]
    expected = ema_series(closes, 7)[-1]
    assert expected is not None
    assert body["ema7_m15"] == pytest.approx(expected, abs=0.01)


def test_ema7_m15_null_when_no_m15_bars_yet(client, migrated_engine):
    # delete the M15 bars this instrument's own cycle just wrote, leaving the TPO session
    # (still built off M1) intact, so key-levels still returns 200 with levels but no MA.
    with Session(migrated_engine) as db:
        db.execute(
            md.OhlcvBar.__table__.delete().where(
                md.OhlcvBar.instrument_id == client.iid,
                md.OhlcvBar.timeframe == Timeframe.M15,
            )
        )
        db.commit()

    r = client.get(f"/api/v1/instruments/{client.iid}/key-levels")
    assert r.status_code == 200
    body = r.json()
    assert body["ema7_m15"] is None
    assert len(body["levels"]) > 0  # the rest of the response is unaffected


def test_vwap_fields_present_and_null_when_no_current_session_bars(client):
    # the fixture's bars are all dated 2026-08-27 — no bars fall inside *today's* real
    # session window (`_session_vwap` uses real wall-clock "now"), and this INDEX has no
    # linked FUTURE in this fixture either, so all three fields come back null; the
    # weighting math itself is covered without a DB in test_key_levels_vwap.py.
    r = client.get(f"/api/v1/instruments/{client.iid}/key-levels")
    assert r.status_code == 200
    body = r.json()
    assert "vwap" in body and "vwap_source" in body and "vwap_source_contract_key" in body
    assert body["vwap"] is None
    assert body["vwap_source"] is None
    assert body["vwap_source_contract_key"] is None
