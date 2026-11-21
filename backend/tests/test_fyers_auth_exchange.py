"""``POST /fyers/auth/exchange`` (docs/17). No DB needed.

Owner — "order sync need to done every day after token create": once the
token is stored, a sync for that day must fire immediately rather than
waiting for the standing timer job's own interval. These tests confirm the
endpoint schedules ``run_fyers_sync`` as a background task on a successful
exchange, and does not on any failure path.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config import get_settings
from app.fyers import oauth

client = TestClient(create_app())


def _clear_fyers_env(monkeypatch):
    for key in (
        "ANALYTICAL_FYERS_CLIENT_ID",
        "ANALYTICAL_FYERS_APP_SECRET",
        "ANALYTICAL_FYERS_TOKEN_FILE",
    ):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()


def test_exchange_returns_503_when_app_not_configured(monkeypatch):
    _clear_fyers_env(monkeypatch)
    r = client.post("/api/v1/fyers/auth/exchange", json={"auth_code": "x"})
    get_settings.cache_clear()
    assert r.status_code == 503


def test_exchange_returns_422_when_no_code_found(monkeypatch, tmp_path):
    monkeypatch.setenv("ANALYTICAL_FYERS_CLIENT_ID", "APP-100")
    monkeypatch.setenv("ANALYTICAL_FYERS_APP_SECRET", "SECRET")
    monkeypatch.setenv("ANALYTICAL_FYERS_TOKEN_FILE", str(tmp_path / "tok.json"))
    get_settings.cache_clear()
    r = client.post("/api/v1/fyers/auth/exchange", json={"auth_code": "   "})
    get_settings.cache_clear()
    assert r.status_code == 422


def test_exchange_returns_502_when_fyers_rejects_the_code(monkeypatch, tmp_path):
    monkeypatch.setenv("ANALYTICAL_FYERS_CLIENT_ID", "APP-100")
    monkeypatch.setenv("ANALYTICAL_FYERS_APP_SECRET", "SECRET")
    monkeypatch.setenv("ANALYTICAL_FYERS_TOKEN_FILE", str(tmp_path / "tok.json"))
    get_settings.cache_clear()

    def _raise(**_kw):
        raise oauth.FyersOAuthError("bad appIdHash")

    monkeypatch.setattr(oauth, "exchange_code", _raise)
    called: list[object] = []
    monkeypatch.setattr("app.worker.scheduler.run_fyers_sync", lambda *a, **k: called.append(1))
    r = client.post("/api/v1/fyers/auth/exchange", json={"auth_code": "bad"})
    get_settings.cache_clear()
    assert r.status_code == 502
    assert not called  # a rejected exchange never schedules a sync


def test_successful_exchange_stores_token_and_schedules_a_sync(monkeypatch, tmp_path):
    tf = tmp_path / "tok.json"
    monkeypatch.setenv("ANALYTICAL_FYERS_CLIENT_ID", "APP-100")
    monkeypatch.setenv("ANALYTICAL_FYERS_APP_SECRET", "SECRET")
    monkeypatch.setenv("ANALYTICAL_FYERS_TOKEN_FILE", str(tf))
    get_settings.cache_clear()
    monkeypatch.setattr(oauth, "exchange_code", lambda **_kw: "eyJ0.LIVE")

    seen: list[object] = []
    monkeypatch.setattr(
        "app.worker.scheduler.run_fyers_sync",
        lambda settings: seen.append(settings.fyers_client_id.get_secret_value()),
    )

    r = client.post(
        "/api/v1/fyers/auth/exchange",
        json={"auth_code": "http://localhost/?auth_code=abc123&state=z"},
    )
    get_settings.cache_clear()
    assert r.status_code == 200
    assert r.json()["auth_state"] == "OK"

    from app.fyers import token_store

    assert token_store.load(str(tf)).access_token == "eyJ0.LIVE"
    # TestClient runs queued BackgroundTasks before returning control here.
    assert seen == ["APP-100"]
