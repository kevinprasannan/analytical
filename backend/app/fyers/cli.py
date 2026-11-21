"""``analytical-fyers`` — manage the runtime Fyers access token and sync
charges/MTF reports (docs/17).

    analytical-fyers login              # daily OAuth: prints the login URL,
                                         #   exchanges the pasted code for a token
    analytical-fyers login --code ...   # skip the prompt (code / redirected URL)
    analytical-fyers set-token          # store a token you already have (STDIN)
    analytical-fyers show               # auth state + issue/expiry time (no token)
    analytical-fyers clear              # delete the stored token
    analytical-fyers sync --start 2026-10-01 --end 2026-10-24
    analytical-fyers inspect --report charges|ledger|trades --start ... --end ...

The token is never echoed, logged, or printed back. ``sync``/``inspect``
need the ``fyers-apiv3`` package installed (owner sign-off 2026-10-24).
"""

from __future__ import annotations

import argparse
import json
import sys

from app.config import Settings, get_settings
from app.fyers import token_store
from app.fyers.auth import FyersAuthProvider


def _login(args: argparse.Namespace) -> int:
    from app.fyers import oauth

    settings = get_settings()
    client_id = settings.fyers_client_id.get_secret_value() if settings.fyers_client_id else None
    app_secret = settings.fyers_app_secret.get_secret_value() if settings.fyers_app_secret else None
    redirect = settings.fyers_redirect_uri
    if not client_id or not app_secret:
        sys.stderr.write(
            "error: set ANALYTICAL_FYERS_CLIENT_ID and ANALYTICAL_FYERS_APP_SECRET "
            "(deploy/.env) — from the Fyers developer portal's Individual App.\n"
        )
        return 2

    if args.code:
        code = oauth.code_from_redirect(args.code)
    else:
        url = oauth.authorize_url(
            client_id=client_id, redirect_uri=redirect, base_url=settings.fyers_base_url
        )
        sys.stderr.write(f"\n1. Open this URL, log in to Fyers, approve:\n\n   {url}\n\n")
        if not args.no_browser:
            try:
                import webbrowser

                webbrowser.open(url)
            except Exception:  # noqa: BLE001 - headless / no browser is fine
                pass
        sys.stderr.write(
            f"2. You are redirected to {redirect}?auth_code=...  — paste that whole URL "
            "(or just the code), then Enter:\n"
        )
        code = oauth.code_from_redirect(sys.stdin.readline())

    if not code:
        sys.stderr.write("error: no authorization code\n")
        return 2
    try:
        token = oauth.exchange_code(
            auth_code=code,
            client_id=client_id,
            app_secret=app_secret,
            base_url=settings.fyers_base_url,
        )
    except oauth.FyersOAuthError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1

    stored = token_store.save(settings.fyers_token_file, token)
    state = FyersAuthProvider(settings).auth_state()
    sys.stdout.write(
        f"token stored at {settings.fyers_token_file} "
        f"(issued {stored.issued_at.isoformat()}); auth_state={state.value}\n"
    )
    _sync_after_login(settings)
    return 0


def _set_token() -> int:
    sys.stderr.write("Paste the Fyers access token, then press Enter:\n")
    token = sys.stdin.readline().strip()
    if not token:
        sys.stderr.write("error: no token on STDIN\n")
        return 2
    settings = get_settings()
    stored = token_store.save(settings.fyers_token_file, token)
    state = FyersAuthProvider(settings).auth_state()
    sys.stdout.write(
        f"token stored at {settings.fyers_token_file} "
        f"(issued {stored.issued_at.isoformat()}); auth_state={state.value}\n"
    )
    _sync_after_login(settings)
    return 0


def _sync_after_login(settings: Settings) -> None:
    """Owner — "order sync need to done every day after token create": a
    fresh Fyers token is issued once a day, and the standing sync job
    (``app.worker.scheduler.run_fyers_sync``) otherwise only fires on its
    own ``fyers_sync_interval_seconds`` timer (default 6h) or once when
    the worker process starts — so a token created mid-session could sit
    for hours before that day's orders actually sync. Triggering the same
    helper right here closes that gap for both CLI paths (``login`` and
    ``set-token``); it is already defensive (never raises, returns
    ``None`` on any skip/error) so this is safe to call unconditionally."""
    from app.worker.scheduler import run_fyers_sync

    counts = run_fyers_sync(settings)
    if counts is not None:
        sys.stdout.write(f"fyers sync (post-login): {counts}\n")
    else:
        sys.stdout.write("fyers sync (post-login): skipped (see logs)\n")


def _show() -> int:
    settings = get_settings()
    auth = FyersAuthProvider(settings)
    stored = token_store.load(settings.fyers_token_file)
    exp = auth.expires_at()
    sys.stdout.write(
        f"token_present={stored is not None} "
        f"issued_at={stored.issued_at.isoformat() if stored else None} "
        f"expires_at={exp.isoformat() if exp else None} "
        f"auth_state={auth.auth_state().value}\n"
    )
    return 0


def _clear() -> int:
    settings = get_settings()
    removed = token_store.clear(settings.fyers_token_file)
    sys.stdout.write(f"token {'removed' if removed else 'not present'}\n")
    return 0


def _build_client():
    from app.fyers.client import FyersReportsClient

    settings = get_settings()
    client_id = settings.fyers_client_id.get_secret_value() if settings.fyers_client_id else None
    if not client_id:
        sys.stderr.write("error: set ANALYTICAL_FYERS_CLIENT_ID\n")
        return None
    auth = FyersAuthProvider(settings)
    return FyersReportsClient(client_id=client_id, token_provider=auth.access_token)


def _sync(args: argparse.Namespace) -> int:
    from app.db.session import get_sessionmaker
    from app.fyers.sync import sync_range

    client = _build_client()
    if client is None:
        return 2
    settings = get_settings()
    with get_sessionmaker(settings)() as session:
        counts = sync_range(session, client, start=args.start, end=args.end)
    for table, n in counts.items():
        sys.stdout.write(f"  {table:16s} {n:6d} rows upserted\n")
    return 0


def _inspect(args: argparse.Namespace) -> int:
    client = _build_client()
    if client is None:
        return 2
    calls = {
        "charges": lambda: client.charges_report(from_date=args.start, to_date=args.end),
        "ledger": lambda: client.ledger_report(from_date=args.start, to_date=args.end),
        "trades": lambda: client.trade_history(from_date=args.start, to_date=args.end),
    }
    rows = calls[args.report]()
    sys.stdout.write(json.dumps(rows[: args.limit], indent=2, default=str) + "\n")
    sys.stderr.write(f"\n({len(rows)} total rows, showing up to {args.limit})\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="analytical-fyers")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_login = sub.add_parser("login", help="daily OAuth: get + store an access token")
    p_login.add_argument("--code", help="authorization code or the full redirected URL")
    p_login.add_argument("--no-browser", action="store_true", help="do not auto-open the login URL")
    sub.add_parser("set-token", help="store a Fyers access token read from STDIN")
    sub.add_parser("show", help="print auth state (never the token)")
    sub.add_parser("clear", help="delete the stored token")

    p_sync = sub.add_parser("sync", help="pull charges/ledger/trade reports and upsert them")
    p_sync.add_argument("--start", required=True, help="YYYY-MM-DD")
    p_sync.add_argument("--end", required=True, help="YYYY-MM-DD")

    p_inspect = sub.add_parser("inspect", help="dump raw report rows (debug / verification)")
    p_inspect.add_argument("--report", choices=["charges", "ledger", "trades"], required=True)
    p_inspect.add_argument("--start", required=True, help="YYYY-MM-DD")
    p_inspect.add_argument("--end", required=True, help="YYYY-MM-DD")
    p_inspect.add_argument("--limit", type=int, default=5)

    args = parser.parse_args(argv)
    if args.cmd == "login":
        return _login(args)
    if args.cmd == "sync":
        return _sync(args)
    if args.cmd == "inspect":
        return _inspect(args)
    return {"set-token": _set_token, "show": _show, "clear": _clear}[args.cmd]()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
