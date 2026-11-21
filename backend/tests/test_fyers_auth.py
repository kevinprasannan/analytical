"""Fyers token store + daily-expiry auth seam (docs/17).

Covers: token store round-trip + perms; auth_state OK/EXPIRED/UNKNOWN with
the 06:30 IST daily-expiry rule (Fyers' own documented cutoff — different
from Upstox's 03:30 IST); ensure_authenticated raises ProviderAuthError; the
token never appears in repr/str/logs.
"""

from __future__ import annotations

import json
import os
import stat
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
import structlog

from analytical_core.enums import ProviderAuthState
from app.config import Settings
from app.fyers import token_store
from app.fyers.auth import FyersAuthProvider, _daily_expiry_after
from app.providers.base import ProviderAuthError

IST = ZoneInfo("Asia/Kolkata")
SECRET = "tok_SUPER_SECRET_do_not_log_1234567890"


def _settings(tmp_path, *, env_token: str | None = None) -> Settings:
    return Settings(
        fyers_token_file=str(tmp_path / ".secrets" / "fyers_token.json"),
        fyers_access_token=env_token,
    )


# --- token store ------------------------------------------------------


def test_token_store_round_trip_and_perms(tmp_path):
    path = tmp_path / ".secrets" / "t.json"
    stored = token_store.save(path, SECRET)
    assert path.is_file()
    loaded = token_store.load(path)
    assert loaded is not None
    assert loaded.access_token == SECRET
    assert loaded.issued_at.tzinfo is not None
    assert abs((loaded.issued_at - stored.issued_at).total_seconds()) < 2
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert token_store.clear(path) is True
    assert token_store.load(path) is None


def test_token_store_rejects_empty(tmp_path):
    with pytest.raises(ValueError):
        token_store.save(tmp_path / "t.json", "   ")


def test_token_store_ignores_corrupt_file(tmp_path):
    p = tmp_path / "t.json"
    p.write_text("{not json", encoding="utf-8")
    assert token_store.load(p) is None


def test_stored_token_repr_hides_secret(tmp_path):
    stored = token_store.save(tmp_path / "t.json", SECRET)
    assert SECRET not in repr(stored)
    assert "***" in repr(stored)


# --- daily-expiry rule (06:30 IST, Fyers' own documented cutoff) ----


@pytest.mark.parametrize(
    ("issued", "expected_expiry"),
    [
        # issued 8 PM Tue -> expires 6:30 AM Wed
        ((2026, 3, 3, 20, 0), (2026, 3, 4, 6, 30)),
        # issued 5:30 AM Wed -> still expires 6:30 AM the SAME Wed
        ((2026, 3, 4, 5, 30), (2026, 3, 4, 6, 30)),
        # issued 7:00 AM Wed -> expires 6:30 AM Thu
        ((2026, 3, 4, 7, 0), (2026, 3, 5, 6, 30)),
        # issued exactly 6:30 -> next day (>= boundary)
        ((2026, 3, 4, 6, 30), (2026, 3, 5, 6, 30)),
    ],
)
def test_daily_expiry_after(issued, expected_expiry):
    got = _daily_expiry_after(datetime(*issued, tzinfo=IST))
    assert got == datetime(*expected_expiry, tzinfo=IST)


# --- FyersAuthProvider --------------------------------------------


def test_auth_state_unknown_without_token(tmp_path):
    auth = FyersAuthProvider(_settings(tmp_path))
    assert auth.auth_state() is ProviderAuthState.UNKNOWN
    with pytest.raises(ProviderAuthError):
        auth.ensure_authenticated()


def test_auth_state_ok_with_fresh_file_token(tmp_path):
    s = _settings(tmp_path)
    token_store.save(s.fyers_token_file, SECRET)
    auth = FyersAuthProvider(s)
    assert auth.auth_state() is ProviderAuthState.OK
    auth.ensure_authenticated()  # no raise
    assert auth.access_token() == SECRET


def test_auth_state_expired_after_daily_boundary(tmp_path):
    s = _settings(tmp_path)
    issued = datetime(2026, 3, 3, 20, 0, tzinfo=IST)
    token_store.save(s.fyers_token_file, SECRET, issued_at=issued)
    auth = FyersAuthProvider(s)
    # before boundary -> OK
    assert auth.auth_state(now=datetime(2026, 3, 4, 6, 0, tzinfo=IST)) is ProviderAuthState.OK
    # after 06:30 IST -> EXPIRED
    assert auth.auth_state(now=datetime(2026, 3, 4, 6, 31, tzinfo=IST)) is ProviderAuthState.EXPIRED
    assert auth.expires_at() == datetime(2026, 3, 4, 6, 30, tzinfo=IST)


def test_env_token_takes_precedence_and_is_ok(tmp_path):
    auth = FyersAuthProvider(_settings(tmp_path, env_token="env_tok_value_abc"))
    assert auth.auth_state() is ProviderAuthState.OK
    assert auth.access_token() == "env_tok_value_abc"
    assert auth.expires_at() is None  # env token has no issue time


def test_auth_repr_and_str_never_leak_token(tmp_path):
    s = _settings(tmp_path)
    token_store.save(s.fyers_token_file, SECRET)
    auth = FyersAuthProvider(s)
    assert SECRET not in repr(auth)
    assert SECRET not in str(auth)
    assert SECRET not in repr(s)  # SecretStr in Settings
    assert SECRET not in str(s)


def test_token_never_written_to_logs(tmp_path):
    cap = structlog.testing.LogCapture()
    structlog.configure(processors=[cap], cache_logger_on_first_use=False)
    try:
        s = _settings(tmp_path)
        token_store.save(s.fyers_token_file, SECRET)
        auth = FyersAuthProvider(s)
        auth.ensure_authenticated()
        _ = auth.access_token()
        _ = auth.auth_state()
        blob = json.dumps(cap.entries)
        assert SECRET not in blob
    finally:
        structlog.reset_defaults()
