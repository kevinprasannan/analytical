"""Fyers OAuth2 authorization-code helper (docs/17). No live call."""

from __future__ import annotations

import json

import httpx
import pytest

from app.fyers import oauth


def test_authorize_url_shape():
    url = oauth.authorize_url(client_id="APP-100", redirect_uri="http://localhost", state="xy")
    assert url.startswith("https://api-t1.fyers.in/api/v3/generate-authcode?")
    assert "client_id=APP-100" in url
    assert "redirect_uri=http%3A%2F%2Flocalhost" in url
    assert "response_type=code" in url
    assert "state=xy" in url


def test_authorize_url_omits_state_when_not_given():
    url = oauth.authorize_url(client_id="APP-100", redirect_uri="http://localhost")
    assert "state=" not in url


def test_code_from_redirect_accepts_bare_code_and_full_url():
    assert oauth.code_from_redirect("abc123") == "abc123"
    assert oauth.code_from_redirect("  abc123  ") == "abc123"
    assert oauth.code_from_redirect("http://localhost/?auth_code=abc123&state=xy") == "abc123"
    assert oauth.code_from_redirect("https://127.0.0.1?state=z&code=deadbeef") == "deadbeef"


def test_app_id_hash_is_sha256_of_client_id_colon_secret():
    import hashlib

    expected = hashlib.sha256(b"APP-100:SECRET").hexdigest()
    assert oauth.app_id_hash("APP-100", "SECRET") == expected
    assert len(oauth.app_id_hash("APP-100", "SECRET")) == 64


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_exchange_code_posts_json_and_returns_token():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["body"] = req.content.decode()
        return httpx.Response(200, json={"s": "ok", "code": 200, "access_token": "eyJ0.OKTOKEN"})

    tok = oauth.exchange_code(
        auth_code="CODE", client_id="APP-100", app_secret="SECRET", client=_client(handler)
    )
    assert tok == "eyJ0.OKTOKEN"
    assert seen["url"].endswith("/api/v3/validate-authcode")
    body = json.loads(seen["body"])
    assert body == {
        "grant_type": "authorization_code",
        "appIdHash": oauth.app_id_hash("APP-100", "SECRET"),
        "code": "CODE",
    }


def test_exchange_code_raises_on_http_error():
    def handler(_req):
        return httpx.Response(400, json={"s": "error", "message": "invalid code"})

    with pytest.raises(oauth.FyersOAuthError, match="HTTP 400"):
        oauth.exchange_code(auth_code="BAD", client_id="A", app_secret="S", client=_client(handler))


def test_exchange_code_raises_on_s_error_even_with_200():
    def handler(_req):
        return httpx.Response(200, json={"s": "error", "code": -99, "message": "bad appIdHash"})

    with pytest.raises(oauth.FyersOAuthError, match="bad appIdHash"):
        oauth.exchange_code(auth_code="C", client_id="A", app_secret="S", client=_client(handler))


def test_exchange_code_raises_when_no_token_in_body():
    def handler(_req):
        return httpx.Response(200, json={"s": "ok", "code": 200})

    with pytest.raises(oauth.FyersOAuthError, match="no access_token"):
        oauth.exchange_code(auth_code="C", client_id="A", app_secret="S", client=_client(handler))


# -- `analytical-fyers login` CLI ----------------------------------


def test_login_cli_errors_without_app_credentials(monkeypatch, capsys):
    from app.config import get_settings
    from app.fyers import cli

    monkeypatch.delenv("ANALYTICAL_FYERS_CLIENT_ID", raising=False)
    monkeypatch.delenv("ANALYTICAL_FYERS_APP_SECRET", raising=False)
    get_settings.cache_clear()
    rc = cli.main(["login", "--code", "x"])
    get_settings.cache_clear()
    assert rc == 2
    assert "ANALYTICAL_FYERS_CLIENT_ID" in capsys.readouterr().err


def test_login_cli_happy_path_stores_token(monkeypatch, tmp_path, capsys):
    from app.config import get_settings
    from app.fyers import cli, oauth, token_store

    tf = tmp_path / "tok.json"
    monkeypatch.setenv("ANALYTICAL_FYERS_CLIENT_ID", "APP-100")
    monkeypatch.setenv("ANALYTICAL_FYERS_APP_SECRET", "SECRET")
    monkeypatch.setenv("ANALYTICAL_FYERS_TOKEN_FILE", str(tf))
    get_settings.cache_clear()
    monkeypatch.setattr(oauth, "exchange_code", lambda **_kw: "eyJ0.LIVE")
    monkeypatch.setattr("app.worker.scheduler.run_fyers_sync", lambda settings: None)

    rc = cli.main(["login", "--code", "http://localhost/?auth_code=abc123&state=z", "--no-browser"])
    get_settings.cache_clear()
    assert rc == 0
    assert token_store.load(str(tf)).access_token == "eyJ0.LIVE"
    assert "token stored" in capsys.readouterr().out


# -- post-login/set-token auto-sync (owner — "order sync need to done every
# day after token create") --------------------------------------------------


def test_login_cli_triggers_a_sync_right_after_storing_the_token(monkeypatch, tmp_path, capsys):
    from app.config import get_settings
    from app.fyers import cli, oauth

    tf = tmp_path / "tok.json"
    monkeypatch.setenv("ANALYTICAL_FYERS_CLIENT_ID", "APP-100")
    monkeypatch.setenv("ANALYTICAL_FYERS_APP_SECRET", "SECRET")
    monkeypatch.setenv("ANALYTICAL_FYERS_TOKEN_FILE", str(tf))
    get_settings.cache_clear()
    monkeypatch.setattr(oauth, "exchange_code", lambda **_kw: "eyJ0.LIVE")

    calls: list[object] = []

    def _fake_sync(settings):
        calls.append(settings.fyers_client_id.get_secret_value())
        return {"trades": 3, "charges": 1, "ledger_entries": 2, "realized_pnl": 0}

    monkeypatch.setattr("app.worker.scheduler.run_fyers_sync", _fake_sync)

    rc = cli.main(["login", "--code", "abc123", "--no-browser"])
    get_settings.cache_clear()
    assert rc == 0
    assert calls == ["APP-100"]
    out = capsys.readouterr().out
    assert "token stored" in out
    assert "fyers sync (post-login):" in out
    assert "'trades': 3" in out


def test_set_token_cli_triggers_a_sync_right_after_storing_the_token(monkeypatch, tmp_path, capsys):
    from app.config import get_settings
    from app.fyers import cli

    tf = tmp_path / "tok.json"
    monkeypatch.setenv("ANALYTICAL_FYERS_CLIENT_ID", "APP-100")
    monkeypatch.setenv("ANALYTICAL_FYERS_TOKEN_FILE", str(tf))
    get_settings.cache_clear()

    calls: list[object] = []
    monkeypatch.setattr(
        "app.worker.scheduler.run_fyers_sync",
        lambda settings: (calls.append(1), None)[1],
    )
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("eyJ0.STORED\n"))

    rc = cli.main(["set-token"])
    get_settings.cache_clear()
    assert rc == 0
    assert calls == [1]
    assert "fyers sync (post-login): skipped" in capsys.readouterr().out
