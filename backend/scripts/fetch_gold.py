"""Fetch day-wise gold price history (USD and INR) into CSV files under ``backend/data/gold/``.

Owner request 2026-09-21: "gold data day wise inr and india … as much as we can, inr and usd".
Files only — nothing is written to the database and nothing else in the app reads them yet.
Standard library only (no new dependencies). Re-runnable; overwrites the CSVs.

    python scripts/fetch_gold.py            # run from backend/ (the Upstox token file is relative)

Outputs
  gold_usd_daily.csv        LBMA gold price, USD/GBP/EUR per troy oz, AM + PM fix   1968 -> today
  usdinr_daily.csv          USD/INR (FRED DEXINUS, Fed H.10; Yahoo INR=X as fallback)
  gold_inr_10g_daily.csv    DERIVED: LBMA PM USD x USDINR / 31.1034768 x 10 = INR per 10 g,
                            international parity - NOT the Indian retail/MCX price
                            (no import duty / GST / local premium)
  goldbees_daily.csv ...    NSE gold ETFs, INR, exchange-traded (Upstox daily candles;
                            from 2007 for GOLDBEES)
  mcx_gold_fut_daily.csv    MCX GOLD futures INR per 10 g, front-month stitched from the
                            contracts Upstox still lists (~1 year - expired ones are gone)
"""

from __future__ import annotations

import csv
import datetime as dt
import gzip
import io
import json
import statistics
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "gold"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124 Safari/537.36"}
GRAMS_PER_TROY_OZ = 31.1034768
ETFS = ("GOLDBEES", "GOLD1", "HDFCGOLD", "GOLDIETF", "GOLDCASE")


def get(url: str, headers: dict | None = None, timeout: int = 90) -> bytes:
    return urllib.request.urlopen(
        urllib.request.Request(url, headers=headers or UA), timeout=timeout
    ).read()


def write_csv(name: str, header: list[str], rows: list[list]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    span = f"{rows[0][0]} -> {rows[-1][0]}" if rows else "empty"
    print(f"  wrote {name:26s} {len(rows):6d} rows  {span}")


# ---- USD: LBMA -----------------------------------------------------------------------------
def lbma() -> list[list]:
    def load(kind: str) -> dict[str, list]:
        return {
            r["d"]: r["v"]
            for r in json.loads(get(f"https://prices.lbma.org.uk/json/gold_{kind}.json"))
        }

    am, pm = load("am"), load("pm")
    rows = []
    for d in sorted(set(am) | set(pm)):
        a, p = am.get(d) or [None] * 3, pm.get(d) or [None] * 3
        rows.append([d, a[0], p[0], a[1], p[1], a[2], p[2]])
    return rows


# ---- USD/INR: FRED, then Yahoo ---------------------------------------------------------------
def usdinr() -> tuple[list[list], str]:
    for attempt in range(3):
        try:
            raw = get(
                "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS", timeout=150
            ).decode()
            rows = [r.split(",") for r in raw.strip().splitlines()][1:]
            out = [[d, float(v), "FRED DEXINUS"] for d, v in rows if v not in (".", "")]
            if out:
                return out, "FRED"
        except (
            Exception
        ) as e:  # noqa: BLE001 - network flakiness is expected, fall through to the next source
            print(f"  FRED attempt {attempt + 1} failed: {str(e)[:80]}")
    print("  falling back to Yahoo INR=X (chunked, daily)")
    out: dict[str, float] = {}
    start = dt.date(2003, 12, 1)
    while start < dt.date.today():
        end = min(start + dt.timedelta(days=1000), dt.date.today() + dt.timedelta(days=1))
        p1, p2 = (int(dt.datetime.combine(x, dt.time(), dt.UTC).timestamp()) for x in (start, end))
        try:
            d = json.loads(
                get(
                    f"https://query1.finance.yahoo.com/v8/finance/chart/INR%3DX?period1={p1}&period2={p2}&interval=1d"
                )
            )["chart"]["result"][0]
            for t, c in zip(d["timestamp"], d["indicators"]["quote"][0]["close"], strict=False):
                if c:
                    out[dt.datetime.fromtimestamp(t, dt.UTC).date().isoformat()] = round(c, 4)
        except Exception as e:  # noqa: BLE001
            print(f"  Yahoo chunk {start} failed: {str(e)[:80]}")
        start = end
    return [[d, v, "Yahoo INR=X"] for d, v in sorted(out.items())], "Yahoo"


def clean_fx(rows: list[list]) -> tuple[list[list], list[list]]:
    """Weekday-only USD/INR with bad prints removed. Yahoo's INR=X carries weekend prints and
    occasional one-day glitches (52.49 on 2012-01-27 and -31 while the rate was ~49.4). A weekday
    print is dropped when it is far from the median of its +-3 neighbouring weekdays AND either
      * it is >4% off (never real for the rupee in one day), or
      * it is >2% off and the very next day returns almost exactly to the previous level
        (|next/prev - 1| < 0.5%: an isolated spike, not a move).
    Real stress moves (2008, 2013, March 2020) do not return, so they survive. Dropped rows are
    returned, never interpolated; series ends are kept."""
    days = [r for r in rows if dt.date.fromisoformat(r[0]).weekday() < 5]
    vals = [r[1] for r in days]
    keep, dropped = [], []
    for i, r in enumerate(days):
        k = min(3, i, len(vals) - 1 - i)  # symmetric window, shrinking at the series ends
        if k == 0:
            keep.append(r)
            continue
        dev = abs(r[1] / statistics.median(vals[i - k : i + k + 1]) - 1)
        isolated = abs(vals[i + 1] / vals[i - 1] - 1) < 0.005
        (dropped if dev > 0.04 or (dev > 0.02 and isolated) else keep).append(r)
    return keep, dropped


def derive_inr(gold: list[list], fx: list[list]) -> list[list]:
    """LBMA PM (USD/oz) x USDINR -> INR per 10 g (USDINR carried over its holidays, <= 7 days)."""
    fx_by = {r[0]: r[1] for r in fx}
    fx_dates = sorted(fx_by)
    out, j, last, last_d = [], 0, None, None
    for r in gold:
        d, pm = r[0], r[2]
        while j < len(fx_dates) and fx_dates[j] <= d:
            last, last_d = fx_by[fx_dates[j]], fx_dates[j]
            j += 1
        if pm is None or last is None:
            continue
        if (dt.date.fromisoformat(d) - dt.date.fromisoformat(last_d)).days > 7:
            continue
        out.append([d, pm, round(last, 4), round(pm / GRAMS_PER_TROY_OZ * 10 * last, 2)])
    return out


# ---- INR, exchange traded: Upstox --------------------------------------------------------------
def upstox_token() -> str:
    return json.loads((ROOT / ".secrets" / "upstox_token.json").read_text())["access_token"]


def candles(tok: str, key: str, frm: str, to: str) -> list[list]:
    k = urllib.parse.quote(key, safe="")
    url = f"https://api.upstox.com/v3/historical-candle/{k}/days/1/{to}/{frm}"
    try:
        body = get(url, {**UA, "Authorization": f"Bearer {tok}", "Accept": "application/json"})
        return json.loads(body)["data"]["candles"]
    except urllib.error.HTTPError as e:
        print(f"  Upstox {key} {frm}..{to}: HTTP {e.code}")
        return []


def candle_rows(cs: list[list]) -> list[list]:
    seen: dict[str, list] = {}
    for c in cs:  # [ts, o, h, l, c, volume, oi]
        seen[c[0][:10]] = [c[0][:10], c[1], c[2], c[3], c[4], c[5], c[6] if len(c) > 6 else None]
    return [seen[d] for d in sorted(seen)]


def etfs(tok: str) -> None:
    nse = json.load(gzip.open(ROOT / ".data" / "upstox" / "NSE.json.gz"))
    for sym in ETFS:
        inst = next(
            (i for i in nse if i.get("trading_symbol") == sym and i.get("segment") == "NSE_EQ"),
            None,
        )
        if not inst:
            print(f"  {sym}: not in the NSE master, skipped")
            continue
        cs: list[list] = []
        for y0 in range(2005, dt.date.today().year + 1, 5):
            cs += candles(
                tok,
                inst["instrument_key"],
                f"{y0}-01-01",
                f"{min(y0 + 4, dt.date.today().year)}-12-31",
            )
        if cs:
            write_csv(
                f"{sym.lower()}_daily.csv",
                ["date", "open", "high", "low", "close", "volume", "oi"],
                candle_rows(cs),
            )


def mcx(tok: str) -> None:
    master = json.load(
        gzip.GzipFile(
            fileobj=io.BytesIO(
                get("https://assets.upstox.com/market-quote/instruments/exchange/MCX.json.gz")
            )
        )
    )
    contracts = sorted(
        (
            i
            for i in master
            if i.get("underlying_symbol") == "GOLD" and i.get("instrument_type") == "FUT"
        ),
        key=lambda x: x["expiry"],
    )
    per: list[tuple[dt.date, str, dict[str, list]]] = []
    for i in contracts:
        exp = dt.datetime.fromtimestamp(i["expiry"] / 1000).date()
        bars = {
            r[0]: r
            for r in candle_rows(
                candles(tok, i["instrument_key"], "2024-01-01", dt.date.today().isoformat())
            )
        }
        if bars:
            per.append((exp, i["trading_symbol"], bars))
    dates = sorted({d for _, _, b in per for d in b})
    rows = []
    for d in dates:  # front month = the nearest expiry still trading on that date
        live = [(e, sym, b[d]) for e, sym, b in per if d in b and e >= dt.date.fromisoformat(d)]
        if live:
            e, sym, r = min(live, key=lambda x: x[0])
            rows.append([d, r[1], r[2], r[3], r[4], r[5], r[6], sym])
    write_csv(
        "mcx_gold_fut_daily.csv",
        ["date", "open", "high", "low", "close", "volume", "oi", "contract"],
        rows,
    )


def main() -> int:
    # 2026-10-01: prices.lbma.org.uk started 403-ing every request (even with a
    # browser UA) — a new upstream block, not something in our control. LBMA
    # gold and its derived INR-parity series are independent of USD/INR,
    # the NSE ETFs and MCX futures below, so isolate the failure instead of
    # aborting the whole refresh over one source being down.
    print("USD gold (LBMA)")
    gold: list[list] | None = None
    try:
        gold = lbma()
    except Exception as e:  # noqa: BLE001
        print(f"  LBMA fetch failed ({e}); skipping USD gold + derived INR parity")
    else:
        write_csv(
            "gold_usd_daily.csv",
            ["date", "usd_am", "usd_pm", "gbp_am", "gbp_pm", "eur_am", "eur_pm"],
            gold,
        )
    print("USD/INR")
    fx, src = usdinr()
    fx, dropped = clean_fx(fx)
    print(
        f"  cleaned: weekdays only, {len(dropped)} bad prints dropped: "
        + ", ".join(f"{d[0]} ({d[1]})" for d in dropped)
    )
    write_csv("usdinr_daily.csv", ["date", "usdinr", "source"], fx)
    if gold is not None:
        print("Gold in INR per 10 g (derived, international parity)")
        write_csv(
            "gold_inr_10g_daily.csv",
            ["date", "usd_per_oz_pm", "usdinr", "inr_per_10g"],
            derive_inr(gold, fx),
        )
    try:
        tok = upstox_token()
    except Exception as e:  # noqa: BLE001
        print(f"Upstox token unavailable ({e}); skipping ETFs and MCX")
        return 0
    print("NSE gold ETFs (Upstox)")
    etfs(tok)
    print("MCX GOLD futures, front-month stitched (Upstox)")
    mcx(tok)
    return 0


if __name__ == "__main__":
    sys.exit(main())
