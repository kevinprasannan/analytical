"""Fyers OAuth2 authorization-code helper (docs/17).

Mirrors ``app/providers/upstox/oauth.py``'s shape for a different broker: an
Individual App (``client_id`` + ``app_secret`` + ``redirect_uri``) plus a
one-time ``code`` becomes a **daily** access token — Fyers documents the
token as expiring every day at 06:30 IST, with no supported silent refresh
(a ``refresh_token`` is present in the response but using it is unverified
and out of scope here; this runs once each morning via
``analytical-fyers login``). The token is never returned in a log line —
callers hand it straight to ``token_store.save``.

Endpoints confirmed against the live Fyers v3 docs (2026-10-24):
  GET  {base_url}/api/v3/generate-authcode   — login dialog
  POST {base_url}/api/v3/validate-authcode   — code -> access_token
"""

from __future__ import annotations

import hashlib
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

_AUTHCODE_PATH = "/api/v3/generate-authcode"
_VALIDATE_PATH = "/api/v3/validate-authcode"


class FyersOAuthError(Exception):
    """The Fyers login dialog or token exchange failed."""


def app_id_hash(client_id: str, app_secret: str) -> str:
    """SHA-256 of ``client_id:app_secret`` — Fyers' ``appIdHash``."""
    return hashlib.sha256(f"{client_id}:{app_secret}".encode()).hexdigest()


def authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    base_url: str = "https://api-t1.fyers.in",
    state: str | None = None,
) -> str:
    """The URL the user opens in a browser to log in and approve."""
    query = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code"}
    if state:
        query["state"] = state
    return f"{base_url}{_AUTHCODE_PATH}?{urlencode(query)}"


def code_from_redirect(pasted: str) -> str:
    """Accept either a bare ``auth_code`` or the full redirected URL and return the code."""
    pasted = (pasted or "").strip()
    if pasted.startswith("http") or "?" in pasted:
        qs = parse_qs(urlparse(pasted).query)
        if qs.get("auth_code"):
            return qs["auth_code"][0]
        if qs.get("code"):
            return qs["code"][0]
    return pasted


def exchange_code(
    *,
    auth_code: str,
    client_id: str,
    app_secret: str,
    base_url: str = "https://api-t1.fyers.in",
    client: httpx.Client | None = None,
) -> str:
    """POST the one-time ``auth_code`` to validate-authcode; return the access token."""
    body = {
        "grant_type": "authorization_code",
        "appIdHash": app_id_hash(client_id, app_secret),
        "code": auth_code,
    }
    own = client is None
    c = client or httpx.Client(timeout=15.0)
    try:
        resp = c.post(
            f"{base_url}{_VALIDATE_PATH}",
            json=body,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
        )
    finally:
        if own:
            c.close()

    if resp.status_code != 200:
        raise FyersOAuthError(f"token exchange failed: HTTP {resp.status_code} — {resp.text[:300]}")
    try:
        data = resp.json()
    except ValueError as exc:
        raise FyersOAuthError("validate-authcode returned non-JSON") from exc
    if data.get("s") != "ok":
        raise FyersOAuthError(f"validate-authcode error: {data.get('message') or data}")
    token = data.get("access_token")
    if not token:
        raise FyersOAuthError(f"no access_token in response ({sorted(data)})")
    return str(token)
