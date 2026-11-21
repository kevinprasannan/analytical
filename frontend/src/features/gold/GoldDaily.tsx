/** Gold — day-wise, USD and INR (docs/07 §4.28, docs/08).
 *
 * One row per date across the loaded reference series: LBMA gold in USD/oz, USD/INR, gold in INR
 * per 10 g (an *international-parity* figure — it leaves out import duty, GST and the local
 * premium), the Gold BeES ETF and MCX gold futures (real INR prices). Each carries its own
 * day-over-day %. Reference data — descriptive only; the same series can be studied against the
 * planets on the Astro screen. Table only (decision 11). */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useGoldDaily } from "@/api/queries";
import { Badge, DataTable, Panel, ProblemError, Skeleton, type Col } from "@/components/primitives";
import { LastUpdated } from "@/components/LastUpdated";
import type { GoldDayRow, GoldSeriesMeta } from "@/api/generated/schema";
import { DASH, num } from "@/lib/format";

const chg = (v: number | null) =>
  v == null ? (
    <span className="text-slate-300">{DASH}</span>
  ) : (
    <span className={v >= 0 ? "text-emerald-600" : "text-rose-600"}>
      {v > 0 ? "+" : ""}
      {num(v, 2)}%
    </span>
  );
const px = (v: number | null, dp = 2) => (v == null ? <span className="text-slate-300">{DASH}</span> : num(v, dp));

const ASTRO_LINKS: { key: string; label: string }[] = [
  { key: "GOLD-USD-INDEX", label: "Gold USD" },
  { key: "GOLD-INR-INDEX", label: "Gold INR (parity)" },
  { key: "GOLDBEES-INDEX", label: "Gold BeES" },
  { key: "USDINR-INDEX", label: "USD/INR" },
];

function SeriesStrip({ series }: { series: GoldSeriesMeta[] }) {
  return (
    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
      {series.map((s) => (
        <div key={s.key} className="rounded border border-slate-200 bg-white p-2 text-xs">
          <div className="font-semibold text-slate-800">{s.label}</div>
          <div className="mt-0.5 text-slate-500">
            {s.n > 0 ? (
              <>
                {s.n.toLocaleString("en-IN")} days · {s.first} → {s.last}
              </>
            ) : (
              <span className="text-amber-600">not loaded</span>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

export function GoldDaily() {
  const [sort, setSort] = useState("-d");
  const [offset, setOffset] = useState(0);
  const [pageSize, setPageSize] = useState(50);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const q = useGoldDaily({ start, end, sort, limit: pageSize, offset });
  const d = q.data;

  const onSort = (k: string) => {
    setOffset(0);
    setSort(sort === `-${k}` ? k : `-${k}`);
  };

  const cols: Col<GoldDayRow>[] = [
    {
      key: "d",
      header: "date",
      sortKey: "d",
      cell: (r) => <span className="font-mono text-xs">{r.d}</span>,
    },
    { key: "usd", header: "gold USD/oz", sortKey: "usd", align: "right", cell: (r) => px(r.usd) },
    { key: "usd_chg", header: "chg %", sortKey: "usd_chg", align: "right", cell: (r) => chg(r.usd_chg) },
    { key: "usdinr", header: "USD/INR", sortKey: "usdinr", align: "right", cell: (r) => px(r.usdinr, 3) },
    { key: "inr", header: "gold ₹/10g (parity)", sortKey: "inr", align: "right", cell: (r) => px(r.inr, 0) },
    { key: "inr_chg", header: "chg %", sortKey: "inr_chg", align: "right", cell: (r) => chg(r.inr_chg) },
    { key: "goldbees", header: "Gold BeES ₹", sortKey: "goldbees", align: "right", cell: (r) => px(r.goldbees) },
    {
      key: "goldbees_chg",
      header: "chg %",
      sortKey: "goldbees_chg",
      align: "right",
      cell: (r) => chg(r.goldbees_chg),
    },
    { key: "mcx", header: "MCX gold ₹/10g", sortKey: "mcx", align: "right", cell: (r) => px(r.mcx, 0) },
    { key: "mcx_chg", header: "chg %", sortKey: "mcx_chg", align: "right", cell: (r) => chg(r.mcx_chg) },
  ];

  const showTo = d ? Math.min(offset + d.items.length, d.total) : 0;
  const loaded = d?.series.some((s) => s.n > 0) ?? false;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-bold">Gold — day wise, USD &amp; INR</h1>
        <Badge tone="muted">reference data · descriptive</Badge>
        <LastUpdated q={q} />
      </div>

      {q.isLoading && !d && <Skeleton rows={6} />}
      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && !loaded && (
        <Panel title="Nothing loaded yet">
          <p className="text-sm text-slate-600">
            The gold series are not in the database. From <code>backend/</code> run{" "}
            <code>python scripts/fetch_gold.py</code> then <code>python -m app.gold.loader load</code>.
          </p>
        </Panel>
      )}

      {d && loaded && (
        <>
          <SeriesStrip series={d.series} />

          <Panel
            title="Study gold against the planets"
            right={<span className="text-xs text-slate-500">opens the Astro screen on that series</span>}
          >
            <div className="flex flex-wrap gap-2 text-sm">
              {ASTRO_LINKS.map((a) => (
                <Link
                  key={a.key}
                  className="rounded border border-slate-300 px-2 py-1 text-blue-700 hover:bg-slate-50"
                  to={`/astro?underlying=${a.key}&view=transit`}
                >
                  Planet transit — {a.label}
                </Link>
              ))}
            </div>
          </Panel>

          <div className="flex flex-wrap items-end gap-3 text-xs">
            <label className="flex flex-col gap-0.5 text-slate-500">
              from
              <input
                type="date"
                className="rounded border border-slate-300 px-1.5 py-1 text-slate-800"
                value={start}
                onChange={(e) => {
                  setOffset(0);
                  setStart(e.target.value);
                }}
              />
            </label>
            <label className="flex flex-col gap-0.5 text-slate-500">
              to
              <input
                type="date"
                className="rounded border border-slate-300 px-1.5 py-1 text-slate-800"
                value={end}
                onChange={(e) => {
                  setOffset(0);
                  setEnd(e.target.value);
                }}
              />
            </label>
            {(start || end) && (
              <button
                type="button"
                className="rounded border border-slate-300 px-2 py-1 text-slate-600 hover:bg-slate-50"
                onClick={() => {
                  setStart("");
                  setEnd("");
                  setOffset(0);
                }}
              >
                clear dates
              </button>
            )}
            <span className="ml-auto text-slate-500">
              showing <b className="text-slate-700">{d.total ? offset + 1 : 0}</b>–
              <b className="text-slate-700">{showTo}</b> of{" "}
              <b className="text-slate-700">{d.total.toLocaleString("en-IN")}</b> days
              <span className="ml-2 text-slate-400">
                sorted {sort.startsWith("-") ? "↓" : "↑"} {sort.replace("-", "")}
              </span>
            </span>
            <label className="flex items-center gap-1">
              page size
              <select
                className="rounded border border-slate-300 bg-white px-1 py-0.5"
                value={pageSize}
                onChange={(e) => {
                  setOffset(0);
                  setPageSize(Number(e.target.value));
                }}
              >
                {[25, 50, 100, 200, 500].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - pageSize))}
              className="rounded border border-slate-300 px-2 py-1 disabled:opacity-40"
            >
              ← prev
            </button>
            <button
              type="button"
              disabled={offset + pageSize >= d.total}
              onClick={() => setOffset(offset + pageSize)}
              className="rounded border border-slate-300 px-2 py-1 disabled:opacity-40"
            >
              next →
            </button>
          </div>

          <DataTable cols={cols} rows={d.items} rowKey={(r) => r.d} onSort={onSort} sort={sort} />

          <p className="max-w-4xl text-xs text-slate-500">
            <b>Gold USD</b> is the LBMA PM fix (AM fix when no PM). <b>Gold ₹/10g (parity)</b> is that price ×
            USD/INR ÷ 31.1035 × 10 — the international-parity value, <b>not</b> the Indian price: it leaves out
            import duty, GST and the local premium, so MCX and the ETF sit above or below it. <b>Gold BeES</b> is
            the NSE-traded ETF (real INR prices, from 2007); <b>MCX gold</b> is the front-month future,
            unadjusted, and only about a year is available. Each change % is against that series&apos; own
            previous value, so a holiday in one market does not blank the others. Blank = no value that day.
          </p>
        </>
      )}
    </div>
  );
}
