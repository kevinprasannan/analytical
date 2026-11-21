"""Thin wrapper over the official ``fyers-apiv3`` SDK's Reports API (docs/17).

Fyers' own docs expose the Reports endpoints (charges/ledger/trade history)
only as SDK method calls, not as documented raw REST paths — unlike the auth
endpoints in ``oauth.py``, which were confirmed directly against the docs'
own text. Rather than guess at unconfirmed paths, this module delegates the
HTTP work to Fyers' own maintained SDK (owner sign-off 2026-10-24) and keeps
everything else (token storage, the daily-expiry check, the sync/aggregation
logic) as plain project code.

Each report method here loops ``page_no`` until a page comes back short of
``page_size`` (the documented default page size is 100) — the docs don't
state a hard max page count, so this is a plain "stop when a page isn't
full" loop rather than a fixed retry budget.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


class FyersReportsError(Exception):
    """A Reports API call returned ``s != "ok"`` or a malformed response."""


_PAGE_SIZE = 100


class FyersReportsClient:
    """``token_provider`` is a zero-arg callable returning the current raw
    access token (bound to ``FyersAuthProvider.access_token``, mirroring how
    ``UpstoxHTTPClient`` takes its token provider) — the client is rebuilt
    per call so a token refreshed mid-process is picked up immediately."""

    def __init__(self, *, client_id: str, token_provider: Callable[[], str]) -> None:
        self._client_id = client_id
        self._token_provider = token_provider

    def _model(self):
        from fyers_apiv3 import fyersModel  # import here: optional dep, only needed live

        return fyersModel.FyersModel(
            client_id=self._client_id, token=self._token_provider(), is_async=False, log_path=""
        )

    def _paged(
        self, call: Callable[[dict[str, Any]], dict[str, Any]], data: dict[str, Any]
    ) -> list[dict]:
        rows: list[dict] = []
        page = 1
        while True:
            req = {**data, "page_size": str(_PAGE_SIZE), "page_no": str(page)}
            resp = call(req)
            if resp.get("s") != "ok":
                raise FyersReportsError(f"Fyers report call failed: {resp.get('message') or resp}")
            page_rows = resp.get("data") or []
            rows.extend(page_rows)
            if len(page_rows) < _PAGE_SIZE:
                return rows
            page += 1

    def charges_report(
        self, *, from_date: str, to_date: str, segment_type: int = 0, exchange_type: int = 0
    ) -> list[dict]:
        """Day-wise rows: brokerage/transaction_charges/gst/ipft/sebi_toc/
        stamp_duty/stt/total/turnover/trade_date. No symbol field — day-level,
        not per-trade."""
        model = self._model()
        return self._paged(
            model.charges_history,
            {
                "from_date": from_date,
                "to_date": to_date,
                "segment_type": str(segment_type),
                "exchange_type": str(exchange_type),
                "report_type": "1",  # date-wise, not the segment summary
            },
        )

    def ledger_report(
        self, *, from_date: str | None = None, to_date: str | None = None, transaction_type: int = 0
    ) -> list[dict]:
        """Money-movement rows: date/transaction_type/description/
        credit_amount/debit_amount/running_balance. ``transaction_type=5`` is
        documented as "MTF (Margin Trading Facility)"."""
        model = self._model()
        data: dict[str, Any] = {"transaction_type": str(transaction_type)}
        if from_date:
            data["from_date"] = from_date
        if to_date:
            data["to_date"] = to_date
        return self._paged(model.ledger_history, data)

    def trade_history(
        self, *, from_date: str, to_date: str, segment_type: int = 0, exchange_type: int = 0
    ) -> list[dict]:
        """Per-trade rows: symbol/product_type/side/traded_qty/trade_price/
        trade_value/orderDateTime/orderNumber/tradeNumber. MTF trades are
        expected to carry ``product_type == "MTF"`` — confirm against real
        account data (unverified from docs alone)."""
        model = self._model()
        return self._paged(
            model.tradehistory,
            {
                "from_date": from_date,
                "to_date": to_date,
                "segment_type": str(segment_type),
                "exchange_type": str(exchange_type),
            },
        )

    def realised_pnl(
        self, *, from_date: str, to_date: str, segment_type: int = 0, exchange_type: int = 0
    ) -> list[dict]:
        """Rows for **fully-closed** positions only, one per symbol —
        confirmed live that the response has no date field, so ``sync.py``
        calls this once per (day, segment) rather than once for a whole
        range, treating the queried day as the close date. Fields:
        symbol_name/realized_pnl/buy_qty/buy_rate/sell_qty/sell_rate/
        exchange_name/segment_name."""
        model = self._model()
        return self._paged(
            model.realised_profit_history,
            {
                "from_date": from_date,
                "to_date": to_date,
                "segment_type": str(segment_type),
                "exchange_type": str(exchange_type),
            },
        )

    def positions(self) -> list[dict]:
        """**Live** open positions (owner 2026-10-24 — "P&L need equity
        wise ... need to show exact break even to get profit after mtf
        and charges"). Unlike every other method on this client, this is
        the Trading API's ``netPositions`` (a current snapshot, no date
        range, no pagination) — never persisted, fetched fresh on each
        call, same "quote-on-read" treatment as this app's Index
        Constituents live quotes. Confirmed live fields: symbol/buyAvg/
        buyQty/buyVal/qty/productType/ltp/unrealized_profit/pl."""
        model = self._model()
        resp = model.positions()
        if resp.get("s") != "ok":
            raise FyersReportsError(f"Fyers positions call failed: {resp.get('message') or resp}")
        return resp.get("netPositions") or []
