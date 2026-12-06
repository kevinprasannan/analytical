"""Paper trading (owner-authorised 2026-12-06, ``docs/18-PAPER-TRADING.md``).

Simulated trading only — **no order is ever sent to any broker**. The user enters every
trade; the app enforces the user's own rules before accepting it and auto-closes open
positions only on the user's own stop-loss / target / square-off-time rules.

Pure core (no DB, no IO): ``model`` (types), ``charges`` (Fyers-style charge table),
``rules`` (pre-trade checks), ``ledger`` (fills -> positions / P&L / capital),
``autoclose`` (stop / target / square-off decisions).
"""
