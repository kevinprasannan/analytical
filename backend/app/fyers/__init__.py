"""Fyers charges / MTF interest reporting (docs/17, owner 2026-10-24).

The owner's own Fyers trading account — charges (brokerage/STT/GST/exchange
fees/stamp duty/SEBI charges per trade) and MTF (Margin Trade Funding)
interest, explicitly scoped to charges/MTF reporting only: no order
placement, no live positions, no P&L, no signals. Not a `MarketDataProvider`
— isolated from the Upstox provider abstraction entirely (own auth, own
tables, own CLI). The worker never touches this; sync is a manual CLI step,
same isolation as the Gold reference series (docs/07 §4.28).
"""

from __future__ import annotations
