# Development (implementation-facing)

The architecture/specification documents (`docs/01`–`docs/12`, `.claude/CLAUDE.md`)
are authoritative and are updated in the same change as any behaviour they cover.
This file is a pointer to the runnable pieces.

## Implemented

- **Foundations:** repo scaffold, PostgreSQL 16 schema + Alembic baseline,
  authoritative enum contract, provider protocols + `StubProvider`, the
  provider-validation gate (CLI + adapter guard) — currently **CLEAR**.
- **Ingestion:** real Upstox v3 candle adapter (M1/D1), M1 → session-anchored
  M5/M15/H1 aggregation, historical backfill (`analytical-backfill`), and the
  live INGEST phase wired into the cycle.
- **Analysis engine (`analytical_core`, pure):** RSI, Bollinger, EMA (+ATR),
  Golden Cross, Volume, Open Interest, and Market Profile (TPO + Volume profile).
  `ALGO_VERSION` with an engine-output snapshot guard (`tests/test_version_guard.py`).
- **Scoring engine:** `weighted_v1` aggregation → composite + confidence +
  raw/effective label + per-factor breakdown + `explanation`. `SCORING_VERSION`.
- **Worker:** one `analysis_runs` row per cycle (INGEST → ANALYZE → SCORE),
  per-phase / per-instrument status, partial-failure tolerance, single-flight
  advisory lock, the `run-completed` hook registry (`app/worker/hooks.py`), and
  the APScheduler loop (`analytical-worker serve`, session-gated).
- **API (`/api/v1`):** instruments, analyses, scores, runs (async `POST /runs`
  with `Idempotency-Key`), config, calendar, health, meta. RFC-7807 errors.
- **`app_settings` merge:** `PATCH /config` changes the effective scoring /
  Market Profile config from the next cycle; recorded on the run.
- **Deploy:** `deploy/docker-compose.yml` (db + backend + frontend, optional
  `worker` profile), `backend.Dockerfile`, `.env.example`.
- **Frontend:** complete React + TS + Vite + Tailwind + TanStack Query source
  (`frontend/`) — **not yet built/verified in this environment (needs Node).**

Backend setup, migration, test, gate and stub-provider instructions:
[`backend/README.md`](../backend/README.md).

## Provider-validation gate

`docs/11-provider-validation.status.yaml` is the machine-readable source of truth.
Run `python -m app.providers.validation.gate` (from `backend/`) — exit `0` = CLEAR,
`1` = BLOCKED, `2` = invalid file. Never change a PV status as a side effect of
coding.

## Not yet done

- Live Upstox checkpoints A–G (need a real access token).
- Frontend build / lint / test (need a Node toolchain).
- WebSockets / streaming (future work per docs/10).

## Sharing a read-only view (Tailscale or a temporary tunnel)

The app is single-user with no server auth, so anything shared must not reach the write
endpoints (`PATCH /config`, `POST`/`DELETE /instruments`, `POST /runs`) or the machine's files.

**Never share the Vite dev server.** Vite 6.0.3 (pinned until 2026-12-06) had a file-read bypass:
`/@fs/<abs path>?import&raw??` returned `backend/pyproject.toml` from *outside* the frontend
folder (verified 2026-09-21), so anyone who can reach the dev server can read
`backend/.secrets/upstox_token.json`. The shared instance on **:5173 is `vite preview` of the
built app** — static files only, no `/@fs` route. Develop on a separate localhost-only port
(`npm run dev -- --host 127.0.0.1 --port 5174`; add `VITE_SHARE_MODE=0` for Playwright).
**Upgraded to Vite 6.4.6 on 2026-12-06** (owner sign-off): every variant of the trick now returns 403 with no file content. Keep sharing only the preview anyway — the dev server is still meant for localhost.

Layers (all in `frontend/vite.config.ts`, applied to both the dev and preview servers):

1. **API on loopback** — `uvicorn ... --host 127.0.0.1 --port 8000`. Only the Vite proxy reaches it.
2. **Server-side login** — `frontend/vite.share.ts`. This PC and its LAN (loopback, 10/8,
   172.16/12, 192.168/16) are untouched. Everything else — a tunnel, a Tailscale peer, the internet
   — must log in with **`SHARE_PASSWORD`**, an env var read at server start and never in the bundle
   (the old client-side passcode ships its hash in the JS and is brute-forceable). No
   `SHARE_PASSWORD` set ⇒ remote access is refused (503, fail closed). Session cookie:
   HttpOnly, SameSite=Lax, `Secure` behind https, 12 h, in memory (a restart logs everyone out).
   Login is rate-limited (5 wrong guesses per client per 5 min; 30 overall per 10 min → 429).
   "Remote" means a non-local peer **or** any request carrying a forwarding header
   (`X-Forwarded-For`, `CF-Connecting-IP`, `Tailscale-User-Login`, …), so tunnels and
   `tailscale serve`, which connect from 127.0.0.1, are still treated as remote.
3. **Read-only guard** — `frontend/vite.guard.ts`. After login a remote viewer can GET anything and
   use the stateless strategy-builder payoff POST; every other non-GET `/api` call is `403 Read-only`.
   `VITE_WRITE_ALLOW` (comma-separated addresses) keeps write access for e.g. the owner's phone.

Build the shared bundle with `VITE_SHARE_MODE=0` (the server login replaces the client gate).
Tests: `frontend/tests/viteShare.test.ts`, `viteGuard.test.ts` (21 cases).

### Temporary tunnel — viewer installs nothing

`powershell -File scripts\share.ps1` (add `-Rebuild` after frontend changes; `-Stop` to end):
builds the static app if needed, downloads Cloudflare's `cloudflared.exe` once into `tools\`
(git-ignored), starts `vite preview` on :5173 with a **fresh random password**, opens a Cloudflare
*quick tunnel* and prints `Link` + `Password`. The `*.trycloudflare.com` link changes every run and
dies when the tunnel stops or the PC restarts. Quick tunnels are for ad-hoc use (no uptime
guarantee). **Don't use Tailscale Funnel** — same idea, but it would expose the app publicly
without this repo's login unless routed through the same preview server.

### Tailscale device share (viewer installs Tailscale)

Admin console → Machines → this PC → *Share…*; they open `http://<tailscale-ip>:5173` and use the
same `SHARE_PASSWORD`. Share the **device**, not a tailnet invite (an invite exposes every device).

## Gold price history (USD + INR) — fetch, load, use

Owner request 2026-09-21: day-wise gold in USD and INR, as much history as possible, in the front UI and the Astro
planet-transit study. Two steps, run from `backend/`:

1. **`python scripts/fetch_gold.py`** — writes CSVs to the git-ignored `backend/data/gold/` (stdlib only, re-runnable):
   `gold_usd_daily.csv` (LBMA USD/GBP/EUR, AM+PM fix, **1968→**), `usdinr_daily.csv` (FRED `DEXINUS` if reachable, else Yahoo
   `INR=X`; **2003→**), `gold_inr_10g_daily.csv` (derived parity, 2003→), `goldbees_daily.csv` + 4 more NSE gold ETFs (Upstox D1,
   GOLDBEES **2007→**), `mcx_gold_fut_daily.csv` (front-month stitched from the contracts Upstox still lists — **~1 year only**).
2. **`python -m app.gold.loader load`** — idempotent upsert into the DB as five **untracked, inactive `INDEX`-type instruments**
   (`GOLD-USD-INDEX`, `GOLD-INR-INDEX`, `USDINR-INDEX`, `GOLDBEES-INDEX`, `MCXGOLD-INDEX`) with one D1 bar per date (09:15 IST bar-open,
   like NIFTY). **No schema change, no migration; the worker never touches them.** *Replace* semantics — rows dropped from a CSV are
   deleted from the DB. Days on/after today are skipped (a forming value is never stored as final). **`python -m app.gold.loader
   remove`** deletes exactly these instruments + bars. Target DB = `ANALYTICAL_DATABASE_URL`.

Then `GET /gold/daily` (`docs/07` §4.28) feeds the **Gold** screen, and every `/astro/*` endpoint accepts these `contract_key`s as
`underlying` (`docs/13` §5.1a).

**Data-quality rules** (each one found by checking the numbers): USD/INR is weekday-only (Yahoo's series carries ~690 weekend prints)
and a print is dropped when it is far from the median of its ±3 neighbours **and** either >4% off or >2% off with the next day
returning to the previous level — this removed exactly 5 glitches (52.49 on 2012-01-27/-31, 2013-09-03, 2023-11-02, 2026-08-25) and
kept real stress days (Lehman 2008, March 2020, the Aug 2013 rupee crash); dropped rows are printed, never interpolated. The exchange
Saturday sessions (Diwali muhurat, ETF 12 / MCX 1 rows) are genuine and kept.

**Caveats:** the INR series is *international parity* (LBMA PM × USD/INR ÷ 31.1035 × 10) — **not the Indian price** (no import duty,
GST, local premium; MCX closed ~15% above it on 2026-09-18) — use Gold BeES or MCX for the domestic price; the LBMA PM fix (3 pm London)
and the FX close are not simultaneous; MCX history is short because Upstox serves candles only for still-listed contracts; single-price
series have no High–Low. Pre-2003 INR needs a FRED `DEXINUS` file (FRED timed out from this network). Vetted: 2008-03 ₹13.1k, 2011-09
₹28.0k, 2020-08 ₹48.9k per 10 g; the largest single-day moves land on Oct 2008, Apr 2013 and the Fed's 25 Jan 2012 announcement.
