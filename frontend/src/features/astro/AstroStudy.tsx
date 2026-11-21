/** Astro × market cross-check (docs/08 §4.9, docs/13 §5).
 *
 * Two views over every NIFTY/BANKNIFTY/SENSEX trading day since 2000, read
 * against the sky at 09:00 IST over Mumbai (sidereal, Lahiri):
 *   • Patterns — descriptive stats grouped by weekday / nakshatra / tithi / …
 *   • Day log  — the individual days, filterable by a weekday + tithi + nakshatra
 *                combination, sorted by return, paginated, with a summary strip.
 * Exploratory — no forecast, no execution language. Tables only. */
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  useAstroAlmanac,
  useAstroDasha,
  useAstroDays,
  useAstroKpLordDays,
  useAstroMoonLordDays,
  useAstroPlanetsDays,
  useAstroStudy,
  useAstroTransitDays,
  useAstroTransitMulti,
  useAstroTransitPeriods,
  useAstroTransitStudy,
} from "@/api/queries";
import type { MultiTransitLegInput } from "@/api/queries";
import { Badge, Panel, ProblemError, Skeleton, StatGrid } from "@/components/primitives";
import type { Col } from "@/components/primitives";
import { DataTable } from "@/components/primitives";
import { LastUpdated } from "@/components/LastUpdated";
import { KpLordsPanel } from "@/features/astro/KpLordsPanel";
import { PlanetCell } from "@/features/astro/PlanetCell";
import type {
  AlmanacRow,
  AstroStudyResponse,
  DayLogParams,
  DayLogRow,
  KpLordDayPoint,
  KpLordDayRow,
  MoonLordDayRow,
  MultiTransitDayRow,
  PeriodOhlc,
  PlanetsDayRow,
  StudyBucket,
  TransitDayRow,
  TransitPeriod,
} from "@/api/generated/schema";
import { DASH, num } from "@/lib/format";

const signed = (v: number, dp = 2) => (v >= 0 ? "+" : "") + num(v, dp);

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];
const RASHIS = [
  "Mesha", "Vrishabha", "Mithuna", "Karka", "Simha", "Kanya",
  "Tula", "Vrischika", "Dhanu", "Makara", "Kumbha", "Meena",
];
const NAKSHATRAS = [
  "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra", "Punarvasu",
  "Pushya", "Ashlesha", "Magha", "Purva Phalguni", "Uttara Phalguni", "Hasta",
  "Chitra", "Swati", "Vishakha", "Anuradha", "Jyeshtha", "Mula", "Purva Ashadha",
  "Uttara Ashadha", "Shravana", "Dhanishta", "Shatabhisha", "Purva Bhadrapada",
  "Uttara Bhadrapada", "Revati",
];

type DayFilters = Pick<
  DayLogParams,
  | "start"
  | "end"
  | "weekday"
  | "weekday_lord"
  | "month"
  | "day"
  | "tithi"
  | "paksha"
  | "moon_nakshatra"
  | "moon_nakshatra_lord"
  | "moon_rashi"
  | "moon_pada"
  | "lagna_rashi"
  | "lagna_nakshatra"
>;

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

/** diverging bar around a zero centre; width ∝ |v| / max. */
function MeanBar({ v, max }: { v: number; max: number }) {
  const w = Math.min(Math.abs(v) / max, 1) * 50;
  const up = v >= 0;
  return (
    <span className="inline-flex items-center gap-2">
      <span className="relative inline-block h-3 w-[72px] bg-[linear-gradient(theme(colors.slate.300),theme(colors.slate.300))] bg-[length:1px_100%] bg-center bg-no-repeat">
        <span
          className={`absolute top-0.5 bottom-0.5 ${up ? "left-1/2 bg-emerald-500/70" : "right-1/2 bg-rose-500/70"}`}
          style={{ width: `${w}%` }}
        />
      </span>
      <span className={`tabular-nums ${up ? "text-emerald-600" : "text-rose-600"}`}>
        {signed(v)}
      </span>
    </span>
  );
}

type SortKey = "key" | "n" | "mean_ret" | "pct_up" | "median_ret" | "std_ret" | "mean_range";

function BucketTable({
  buckets,
  naturalOrder,
  extra,
  drillTo,
  onDrill,
}: {
  buckets: StudyBucket[];
  naturalOrder?: boolean;
  extra?: (b: StudyBucket) => string | undefined;
  drillTo?: (b: StudyBucket) => DayFilters;
  onDrill?: (f: DayFilters) => void;
}) {
  const [sort, setSort] = useState<string>(naturalOrder ? "" : "-mean_ret");
  const max = useMemo(
    () => Math.max(0.01, ...buckets.map((b) => Math.abs(b.mean_ret))) * 1.05,
    [buckets],
  );

  const rows = useMemo(() => {
    if (!sort) return buckets;
    const desc = sort.startsWith("-");
    const key = (desc ? sort.slice(1) : sort) as SortKey;
    return [...buckets].sort((a, b) => {
      const av = a[key];
      const bv = b[key];
      const cmp =
        typeof av === "string" ? av.localeCompare(bv as string) : (av as number) - (bv as number);
      return desc ? -cmp : cmp;
    });
  }, [buckets, sort]);

  const onSort = (key: string) => setSort((s) => (s === `-${key}` ? key : s === key ? "" : `-${key}`));

  const cols: Col<StudyBucket>[] = [
    {
      key: "key",
      header: "bucket",
      sortKey: "key",
      cell: (b) => (
        <span>
          {drillTo && onDrill ? (
            <button
              type="button"
              onClick={() => onDrill(drillTo(b))}
              className="text-blue-700 hover:underline"
              title="show the days behind this bucket"
            >
              {b.key}
            </button>
          ) : (
            b.key
          )}
          {extra?.(b) && <span className="ml-1.5 text-xs text-slate-400">· {extra(b)}</span>}
        </span>
      ),
    },
    { key: "n", header: "n", sortKey: "n", align: "right", cell: (b) => b.n },
    {
      key: "mean_ret",
      header: "mean %",
      sortKey: "mean_ret",
      align: "right",
      cell: (b) => <MeanBar v={b.mean_ret} max={max} />,
    },
    { key: "pct_up", header: "up %", sortKey: "pct_up", align: "right", cell: (b) => num(b.pct_up, 1) },
    {
      key: "median_ret",
      header: "med %",
      sortKey: "median_ret",
      align: "right",
      cell: (b) => (
        <span className={b.median_ret >= 0 ? "text-emerald-600" : "text-rose-600"}>
          {signed(b.median_ret)}
        </span>
      ),
    },
    { key: "std_ret", header: "vol", sortKey: "std_ret", align: "right", cell: (b) => num(b.std_ret, 2) },
    {
      key: "mean_range",
      header: "range %",
      sortKey: "mean_range",
      align: "right",
      cell: (b) => num(b.mean_range, 2),
    },
  ];

  return <DataTable cols={cols} rows={rows} rowKey={(b) => b.key} onSort={onSort} sort={sort} />;
}

/** small segmented control */
function Seg({
  options,
  value,
  onChange,
}: {
  options: { id: string; label: string }[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <div className="inline-flex overflow-hidden rounded border border-slate-300 text-xs">
      {options.map((o, i) => (
        <button
          key={o.id}
          type="button"
          aria-pressed={value === o.id}
          onClick={() => onChange(o.id)}
          className={`px-2 py-1 ${i > 0 ? "border-l border-slate-200" : ""} ${
            value === o.id ? "bg-slate-800 text-white" : "text-slate-600 hover:text-slate-900"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

const WD_GRAHA: Record<string, string> = {
  Monday: "Moon",
  Tuesday: "Mars",
  Wednesday: "Mercury",
  Thursday: "Jupiter",
  Friday: "Venus",
};

function Patterns({ s, onDrill }: { s: AstroStudyResponse; onDrill: (f: DayFilters) => void }) {
  const b = s.baseline;
  const [nakCut, setNakCut] = useState("nak");
  const [signCut, setSignCut] = useState("lagna");
  const [tithiCut, setTithiCut] = useState("tithi");

  return (
    <div className="space-y-4">
      <Panel
        title="The reference line"
        right={
          <span className="font-mono text-xs text-slate-400">
            {s.first} → {s.last}
          </span>
        }
      >
        <p className="mb-3 max-w-2xl text-sm text-slate-500">
          All {s.n_days.toLocaleString("en-IN")} trading days pooled. Every table below is read
          against these numbers — a green bar beats an average day, a red bar lags it. Click any
          bucket name to open its days in the Day log.
        </p>
        <StatGrid
          rows={[
            ["Days", s.n_days.toLocaleString("en-IN")],
            ["Mean return", `${signed(b.mean_ret)} %`],
            ["Median", `${signed(b.median_ret)} %`],
            ["Up days", `${num(b.pct_up, 1)} %`],
            ["Avg range", `${num(b.mean_range, 2)} %`],
            ["Best / worst day", `${signed(b.best)} / ${signed(b.worst)} %`],
          ]}
        />
      </Panel>

      <Panel title="By weekday">
        <p className="mb-3 text-sm text-slate-500">
          The plain trading-week cut. The graha beside each day is its fixed lord.
        </p>
        <BucketTable
          buckets={s.by_weekday}
          naturalOrder
          extra={(x) => WD_GRAHA[x.key]}
          drillTo={(x) => ({ weekday: x.key })}
          onDrill={onDrill}
        />
      </Panel>

      <Panel
        title="By Moon nakshatra"
        right={
          <Seg
            value={nakCut}
            onChange={setNakCut}
            options={[
              { id: "nak", label: "27 nakshatras" },
              { id: "lord", label: "by dispositor" },
            ]}
          />
        }
      >
        <p className="mb-3 max-w-2xl text-sm text-slate-500">
          The lunar mansion the Moon held at 9:00&nbsp;AM IST. ~245 days per bucket — a mean-return
          gap of a few basis points is well inside the noise (daily σ ≈ 1.4%).
        </p>
        {nakCut === "nak" ? (
          <BucketTable
            buckets={s.by_moon_nakshatra}
            drillTo={(x) => ({ moon_nakshatra: x.key })}
            onDrill={onDrill}
          />
        ) : (
          <BucketTable
            buckets={s.by_moon_nakshatra_lord}
            drillTo={(x) => ({ moon_nakshatra_lord: x.key })}
            onDrill={onDrill}
          />
        )}
      </Panel>

      <Panel
        title="By rising sign"
        right={
          <Seg
            value={signCut}
            onChange={setSignCut}
            options={[
              { id: "lagna", label: "Lagna" },
              { id: "moon", label: "Moon sign" },
            ]}
          />
        }
      >
        <p className="mb-3 max-w-2xl text-sm text-slate-500">
          Lagna is the rashi on the eastern horizon at 9:00&nbsp;AM over Mumbai; it walks all twelve
          signs in a day, so a fixed clock time samples each for a bounded slice of the session.
        </p>
        {signCut === "lagna" ? (
          <BucketTable
            buckets={s.by_lagna_rashi}
            naturalOrder
            drillTo={(x) => ({ lagna_rashi: x.key })}
            onDrill={onDrill}
          />
        ) : (
          <BucketTable
            buckets={s.by_moon_rashi}
            naturalOrder
            drillTo={(x) => ({ moon_rashi: x.key })}
            onDrill={onDrill}
          />
        )}
      </Panel>

      <Panel
        title="By tithi"
        right={
          <Seg
            value={tithiCut}
            onChange={setTithiCut}
            options={[
              { id: "tithi", label: "30 tithis" },
              { id: "paksha", label: "paksha" },
            ]}
          />
        }
      >
        <p className="mb-3 text-sm text-slate-500">
          The lunar day — the Moon–Sun angle in 12° steps — and the fortnight it falls in.
        </p>
        {tithiCut === "tithi" ? (
          <BucketTable
            buckets={s.by_tithi}
            naturalOrder
            drillTo={(x) => ({ tithi: Number(x.key) })}
            onDrill={onDrill}
          />
        ) : (
          <BucketTable
            buckets={s.by_paksha}
            naturalOrder
            drillTo={(x) => ({ paksha: x.key })}
            onDrill={onDrill}
          />
        )}
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Day log
// ---------------------------------------------------------------------------

const FILTER_LABEL: Record<keyof DayFilters, string> = {
  start: "from",
  end: "to",
  weekday: "weekday",
  weekday_lord: "weekday lord",
  month: "month",
  day: "day",
  tithi: "tithi",
  paksha: "paksha",
  moon_nakshatra: "nakshatra",
  moon_nakshatra_lord: "nak. lord",
  moon_rashi: "Moon rashi",
  moon_pada: "pada",
  lagna_rashi: "lagna",
  lagna_nakshatra: "lagna nakshatra",
};

const chipValue = (k: keyof DayFilters, v: string | number): string =>
  k === "month" ? (MONTHS[Number(v) - 1] ?? String(v)) : String(v);

type FOpt = string | number | { value: string | number; label: string };

function FSelect({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string | number | undefined;
  onChange: (v: string | undefined) => void;
  options: FOpt[];
}) {
  return (
    <label className="flex flex-col gap-0.5 text-xs text-slate-500">
      {label}
      <select
        className="rounded border border-slate-300 bg-white px-2 py-1 text-sm text-slate-800"
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value || undefined)}
      >
        <option value="">any</option>
        {options.map((o) => {
          const v = typeof o === "object" ? o.value : o;
          const l = typeof o === "object" ? o.label : o;
          return (
            <option key={v} value={v}>
              {l}
            </option>
          );
        })}
      </select>
    </label>
  );
}

function FDate({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string | undefined;
  onChange: (v: string | undefined) => void;
}) {
  return (
    <label className="flex flex-col gap-0.5 text-xs text-slate-500">
      {label}
      <input
        type="date"
        className="rounded border border-slate-300 bg-white px-2 py-1 text-sm text-slate-800"
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value || undefined)}
      />
    </label>
  );
}

function DayRetCell({ v }: { v: number | null }) {
  // null — e.g. a future astro day with no D1 candle yet (owner — "ALL
  // PLANET ADD NEXT FUTURE DATE ATLEAST 2 OR 3 DATES WITH OUT ohlc gAP")
  if (v === null) return <span className="font-mono text-slate-300">{DASH}</span>;
  return (
    <span className={`font-mono tabular-nums ${v >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
      {signed(v, 2)}
    </span>
  );
}

function DayLog({
  underlying,
  filters,
  setFilters,
  sort,
  setSort,
  offset,
  setOffset,
  pageSize,
  setPageSize,
}: {
  underlying: string;
  filters: DayFilters;
  setFilters: (f: DayFilters) => void;
  sort: string;
  setSort: (s: string) => void;
  offset: number;
  setOffset: (n: number) => void;
  pageSize: number;
  setPageSize: (n: number) => void;
}) {
  const params: DayLogParams = { underlying, sort, limit: pageSize, offset, ...filters };
  const q = useAstroDays(params);

  const setF = (patch: Partial<DayFilters>) => {
    setOffset(0);
    setFilters({ ...filters, ...patch });
  };
  const clearKey = (k: keyof DayFilters) => setF({ [k]: undefined });
  const clearAll = () => {
    setOffset(0);
    setFilters({});
  };

  // header sort → backend token (d | ret | range | tithi)
  const onSort = (k: string) => {
    setOffset(0);
    setSort(sort === `-${k}` ? k : `-${k}`);
  };

  const cols: Col<DayLogRow>[] = [
    {
      key: "d",
      header: "date",
      sortKey: "d",
      cell: (r) => (
        <Link
          to={`/astro/day/${r.d}?underlying=${underlying}`}
          className="font-mono text-blue-700 hover:underline"
        >
          {r.d}
        </Link>
      ),
    },
    { key: "day", header: "day", cell: (r) => r.day_name.slice(0, 3) },
    { key: "tithi", header: "tithi", sortKey: "tithi", align: "right", cell: (r) => r.tithi },
    { key: "paksha", header: "paksha", cell: (r) => r.paksha },
    {
      key: "nak",
      header: "nakshatra",
      cell: (r) => (
        <span>
          {r.moon_nakshatra}
          <span className="ml-1 text-xs text-slate-400">· {r.moon_nakshatra_lord}</span>
        </span>
      ),
    },
    { key: "moon", header: "Moon", cell: (r) => r.moon_rashi },
    { key: "lagna", header: "lagna", cell: (r) => r.lagna_rashi },
    {
      key: "lagna_nak",
      header: "lagna nakshatra",
      cell: (r) => r.lagna_nakshatra,
    },
    {
      key: "dasha",
      header: "dasha @open",
      cell: (r) =>
        r.dasha_lord ? (
          <span
            className="whitespace-nowrap"
            title={`Moon-anchored (390 min): ${r.dasha_lord} mahadasha, ${r.dasha_sub_lord} antardasha at session open · balance ${r.dasha_balance_hms}`}
          >
            {r.dasha_lord}
            <span className="text-slate-400"> – {r.dasha_sub_lord}</span>
          </span>
        ) : (
          <span className="text-slate-300">{DASH}</span>
        ),
    },
    { key: "close", header: "close", sortKey: "close", align: "right", cell: (r) => num(r.close, 2) },
    { key: "ret", header: "chg %", sortKey: "ret", align: "right", cell: (r) => <DayRetCell v={r.ret_pct} /> },
    {
      key: "range",
      header: "range %",
      sortKey: "range",
      align: "right",
      cell: (r) => num(r.range_pct, 2),
    },
    {
      key: "gap",
      header: "gap %",
      sortKey: "gap",
      align: "right",
      cell: (r) => <DayRetCell v={r.gap_pct} />,
    },
  ];

  const activeChips = (Object.keys(filters) as (keyof DayFilters)[]).filter(
    (k) => filters[k] !== undefined && filters[k] !== "",
  );

  const d = q.data;
  const sm = d?.summary;
  const showTo = d ? Math.min(offset + d.items.length, d.total) : 0;

  return (
    <div className="space-y-4">
      <Panel title="Filter the days">
        <div className="flex flex-wrap items-end gap-3">
          <FDate label="from" value={filters.start} onChange={(v) => setF({ start: v })} />
          <FDate label="to" value={filters.end} onChange={(v) => setF({ end: v })} />
          <FSelect
            label="weekday"
            value={filters.weekday}
            onChange={(v) => setF({ weekday: v })}
            options={WEEKDAYS}
          />
          <FSelect
            label="month"
            value={filters.month}
            onChange={(v) => setF({ month: v ? Number(v) : undefined })}
            options={MONTHS.map((m, i) => ({ value: i + 1, label: m }))}
          />
          <FSelect
            label="day"
            value={filters.day}
            onChange={(v) => setF({ day: v ? Number(v) : undefined })}
            options={Array.from({ length: 31 }, (_, i) => i + 1)}
          />
          <FSelect
            label="tithi"
            value={filters.tithi}
            onChange={(v) => setF({ tithi: v ? Number(v) : undefined })}
            options={Array.from({ length: 30 }, (_, i) => i + 1)}
          />
          <FSelect
            label="paksha"
            value={filters.paksha}
            onChange={(v) => setF({ paksha: v })}
            options={["Shukla", "Krishna"]}
          />
          <FSelect
            label="Moon nakshatra"
            value={filters.moon_nakshatra}
            onChange={(v) => setF({ moon_nakshatra: v })}
            options={NAKSHATRAS}
          />
          <FSelect
            label="Moon rashi"
            value={filters.moon_rashi}
            onChange={(v) => setF({ moon_rashi: v })}
            options={RASHIS}
          />
          <FSelect
            label="lagna rashi"
            value={filters.lagna_rashi}
            onChange={(v) => setF({ lagna_rashi: v })}
            options={RASHIS}
          />
          <FSelect
            label="lagna nakshatra"
            value={filters.lagna_nakshatra}
            onChange={(v) => setF({ lagna_nakshatra: v })}
            options={NAKSHATRAS}
          />
          {activeChips.length > 0 && (
            <button
              type="button"
              onClick={clearAll}
              className="rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
            >
              clear all
            </button>
          )}
        </div>
        {activeChips.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {activeChips.map((k) => (
              <button
                key={k}
                type="button"
                onClick={() => clearKey(k)}
                className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-200"
                title="remove this filter"
              >
                {FILTER_LABEL[k]}:{" "}
                <b className="font-semibold">{chipValue(k, filters[k] as string | number)}</b> ×
              </button>
            ))}
          </div>
        )}
      </Panel>

      <Panel
        title={activeChips.length ? "This combination" : "All days"}
        right={
          d && d.first ? (
            <span className="font-mono text-xs text-slate-400">
              {d.first} → {d.last}
            </span>
          ) : undefined
        }
      >
        {q.isLoading && !d ? (
          <Skeleton rows={4} />
        ) : sm && sm.n > 0 ? (
          <StatGrid
            rows={[
              ["Days", sm.n.toLocaleString("en-IN")],
              ["Mean return", `${signed(sm.mean_ret)} %`],
              ["Median", `${signed(sm.median_ret)} %`],
              ["Up days", `${num(sm.pct_up, 1)} %`],
              ["Avg range", `${num(sm.mean_range, 2)} %`],
              ["Volatility (σ)", `${num(sm.std_ret, 2)} %`],
              ["Best / worst day", `${signed(sm.best)} / ${signed(sm.worst)} %`],
            ]}
          />
        ) : (
          <p className="text-sm text-slate-500">{DASH} no day matches this combination.</p>
        )}
      </Panel>

      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && d.items.length > 0 && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-500">
            <span>
              showing <b className="text-slate-700">{offset + 1}</b>–
              <b className="text-slate-700">{showTo}</b> of{" "}
              <b className="text-slate-700">{d.total.toLocaleString("en-IN")}</b> days
              <span className="ml-2 text-xs text-slate-400">
                sorted {sort.startsWith("-") ? "↓" : "↑"} {sort.replace("-", "")}
              </span>
            </span>
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-1 text-xs">
                page size
                <select
                  className="rounded border border-slate-300 bg-white px-1 py-0.5"
                  value={pageSize}
                  onChange={(e) => {
                    setOffset(0);
                    setPageSize(Number(e.target.value));
                  }}
                >
                  {[25, 50, 100, 200].map((n) => (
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
          </div>
          <DataTable cols={cols} rows={d.items} rowKey={(r) => r.d} onSort={onSort} sort={sort} />
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// All planets — one row per day, every graha + the Lagna (owner — "Lagna
// (Tula) (Venus) (sevai)(Chitra 6.25) ... like this need all planet")
// ---------------------------------------------------------------------------

const PLANET_LABELS: Record<string, string> = {
  lagna: "Lagna",
  sun: "Sun",
  moon: "Moon",
  mars: "Mars",
  mercury: "Mercury",
  jupiter: "Jupiter",
  venus: "Venus",
  saturn: "Saturn",
  rahu: "Rahu",
  ketu: "Ketu",
};

function AllPlanetsDayLog({ underlying }: { underlying: string }) {
  const [start, setStart] = useState<string | undefined>();
  const [end, setEnd] = useState<string | undefined>();
  // owner — "Moon askathra based and their naksatra place based": the
  // Moon's own nakshatra, and separately its nakshatra-lord's own current
  // rashi ("place") — docs/13 §5.2a.
  const [moonNakshatra, setMoonNakshatra] = useState<string | undefined>();
  const [moonNaklordRashi, setMoonNaklordRashi] = useState<string | undefined>();
  // owner — "default order by need date desc"
  const [sort, setSort] = useState("-d");
  const [offset, setOffset] = useState(0);
  const [pageSize, setPageSize] = useState(50);

  useEffect(() => {
    setOffset(0);
  }, [underlying, start, end, moonNakshatra, moonNaklordRashi]);

  const q = useAstroPlanetsDays({
    start,
    end,
    moonNakshatra,
    moonNaklordRashi,
    sort,
    limit: pageSize,
    offset,
    underlying,
  });
  const d = q.data;

  const onSort = (k: string) => {
    setOffset(0);
    setSort(sort === `-${k}` ? k : `-${k}`);
  };

  const columns =
    d?.columns ??
    ["lagna", "sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu", "ketu"];

  const cols: Col<PlanetsDayRow>[] = [
    {
      key: "d",
      header: "date",
      sortKey: "d",
      cell: (r) => (
        <span className="block">
          <Link
            to={`/astro/day/${r.d}?underlying=${underlying}`}
            className="font-mono text-blue-700 hover:underline"
          >
            {r.d}
          </Link>
          {/* owner — "ADD TIDHI BEWLO THE DATE" */}
          <span className="block whitespace-nowrap text-xs text-slate-500">
            {r.tithi_name} ({r.paksha === "Krishna" ? "K" : "S"})
          </span>
          {/* owner — "need to add shoonya sign both here its show if planet
              available only", labels shortened same day per the owner's
              own "(S)"/"Badhaka (L)"/"Badhaka (M)" example, then "Badhaka"
              itself abbreviated to "(B)": shown unconditionally now (both
              void rashis when a tithi has two), not only inferred from
              which planet happens to be flagged. Each rashi's own lord
              added same day (owner — "badaga lord /shoonya lord little
              symbol"), paired with the same "→" the badhaka lines below
              already use. "(S)" renamed "(SS)" same day (owner — "Shoonya
              planet (SP)and Shoonya sign(SS)") to disambiguate from the
              per-planet "(SP)" tag added alongside it, then "(SS)"→"(SR)"
              ("Soonya Rasi") to match SL/SP's own S-prefix naming, gray
              bold like the per-planet SP/SL tags instead of rose (owner —
              "Soonya Lord/Planet/Rasi ... Gray Bold"). Each rashi → lord
              pair stacked on its own line same day (owner — "/one by one
              below"), rather than comma-joined on one long line. */}
          {r.shoonya_rashis.length > 0 && (
            <span className="block whitespace-nowrap text-xs font-bold text-slate-600">
              (SR):
              {r.shoonya_rashis.map((s) => (
                <span key={s.rashi} className="block">
                  {s.rashi} → {s.lord}
                </span>
              ))}
            </span>
          )}
          {/* owner — "add bathagathibathi sign & lord alert / and add
              badhagathi bathi based moon sign" */}
          <span className="block whitespace-nowrap text-xs font-semibold text-amber-600">
            (B) L: {r.badhaka_lagna.badhaka_sign} → {r.badhaka_lagna.badhaka_lord}
          </span>
          <span className="block whitespace-nowrap text-xs font-semibold text-amber-600">
            (B) M: {r.badhaka_moon.badhaka_sign} → {r.badhaka_moon.badhaka_lord}
          </span>
          {/* third reference — the Moon's own current nakshatra-lord's
              rashi (owner — "ADD MOON NATCHATRA LORD BASED BADHAGATHI PATH
              AND COUNT"), matching the per-planet teal "(N)" tag below. */}
          <span className="block whitespace-nowrap text-xs font-semibold text-amber-600">
            (B) N: {r.badhaka_naklord.badhaka_sign} → {r.badhaka_naklord.badhaka_lord}
          </span>
          {/* fourth reference — the same chain started from the Lagna's own
              nakshatra instead of the Moon's (owner, walking through a
              worked example — "moon in purva bhadrapada so naksatra
              jupiter..jupiter in karka we need to take one lagna and
              badhagathibathi to take"), matching the per-planet violet
              "(LN)" tag below. */}
          <span className="block whitespace-nowrap text-xs font-semibold text-amber-600">
            (B) LN: {r.badhaka_lagna_naklord.badhaka_sign} → {r.badhaka_lagna_naklord.badhaka_lord}
          </span>
        </span>
      ),
    },
    ...columns.map((k): Col<PlanetsDayRow> => ({
      key: k,
      header: PLANET_LABELS[k] ?? k,
      cell: (r) => {
        const p = r.planets[k];
        if (!p) return <span className="font-mono text-xs">{DASH}</span>;
        return (
          // owner — "All planets wrap this columns": each cell used to force
          // one long nowrap line, making the table enormously wide; capping
          // the width and letting it wrap keeps the table navigable.
          // owner — "lagna based position top row orange and bottom row
          // moon based position": the Bhava (whole-sign house) that point
          // occupies counted from the Lagna (top, orange) and from the
          // Moon (bottom) — two different classical reference charts.
          // owner — "add thithi soonya rasi bold black and planet bold like
          // some color": when this point's own rashi is today's Tithi
          // Shunya Rashi, bold+black the rashi word and add a bold
          // rose-coloured flag naming the planet, so a "blunted" graha
          // reads at a glance.
          // owner — "EACH PLANET SUB LORD NEED TO ADD ON PURPLE COLOR": the
          // KP sub lord of this point's own longitude, in purple.
          // owner — "in the columns planet also need highlight different
          // color" then "(L),(M) ENOUGH AND COLOR BOLD IN THE PLANET":
          // dropped the separate "<planet> badhaka (L/M)" lines for a
          // compact bold "(L)"/"(M)" suffix right on the rashi itself —
          // indigo for the Lagna-based badhaka sign, cyan for the
          // Moon-based one. Then "Shoonya planet (SP)and Shoonya sign(SS)"
          // — the shoonya tag compacted the same way, from a separate
          // "<planet> shoonya" line to an inline bold rose "(SP)" suffix
          // right beside the others (the row-level alert's own "(S):"
          // label became "(SS):" for the matching rename). A graha that
          // *rules* (not sits in) a void rashi gets its own fuchsia bold
          // "(SL)" suffix, added same day (owner — "shoonya lord note in
          // planet columns (S) or some color bold") — a different reading
          // than (SP), so a different two-letter code and colour rather
          // than reusing (SP) or the bare "(S)" the owner floated (which
          // would have collided with (SS)/(SP) already in use). Extracted
          // into the shared `PlanetCell` 2026-10-13 so the Day-detail
          // screen can render the identical cell (owner — "Market —
          // intraday below need to add that all planet particular date
          // row here").
          <PlanetCell p={p} />
        );
      },
    })),
    {
      // owner — "open high low close make it single column", then "wrap it
      // one by one": one column, each of O/H/L/C stacked on its own line
      key: "ohlc",
      header: "O / H / L / C",
      align: "right",
      cell: (r) => (
        <span className="block font-mono text-xs leading-tight">
          <span className="block">O {num(r.open, 2)}</span>
          <span className="block">H {num(r.high, 2)}</span>
          <span className="block">L {num(r.low, 2)}</span>
          <span className="block">C {num(r.close, 2)}</span>
        </span>
      ),
    },
    {
      key: "gap",
      header: "gap %",
      sortKey: "gap",
      align: "right",
      cell: (r) => <DayRetCell v={r.gap_pct} />,
    },
    {
      key: "ret",
      header: "chg %",
      sortKey: "ret",
      align: "right",
      cell: (r) => <DayRetCell v={r.ret_pct} />,
    },
    {
      key: "range",
      header: "range %",
      sortKey: "range",
      align: "right",
      cell: (r) => num(r.range_pct, 2),
    },
  ];

  const showTo = d ? Math.min(offset + d.items.length, d.total) : 0;

  return (
    <div className="space-y-4">
      <Panel title="Narrow (optional)">
        <div className="flex flex-wrap items-end gap-3">
          <FDate label="from" value={start} onChange={setStart} />
          <FDate label="to" value={end} onChange={setEnd} />
          {/* owner — "Moon askathra based and their naksatra place based" */}
          <FSelect
            label="Moon nakshatra"
            value={moonNakshatra}
            onChange={setMoonNakshatra}
            options={NAKSHATRAS}
          />
          <FSelect
            label="nakshatra-lord's place"
            value={moonNaklordRashi}
            onChange={setMoonNaklordRashi}
            options={RASHIS}
          />
        </div>
      </Panel>

      <Panel
        title={start || end ? "This range" : "Every day"}
        right={
          d && d.first ? (
            <span className="font-mono text-xs text-slate-400">
              {d.first} → {d.last}
            </span>
          ) : undefined
        }
      >
        {q.isLoading && !d ? (
          <Skeleton rows={4} />
        ) : d && d.summary.n > 0 ? (
          <StatGrid
            rows={[
              ["Days", d.summary.n.toLocaleString("en-IN")],
              ["Mean return", `${signed(d.summary.mean_ret)} %`],
              ["Median", `${signed(d.summary.median_ret)} %`],
              ["Up days", `${num(d.summary.pct_up, 1)} %`],
              ["Avg range", `${num(d.summary.mean_range, 2)} %`],
              ["Best / worst day", `${signed(d.summary.best)} / ${signed(d.summary.worst)} %`],
            ]}
          />
        ) : (
          <p className="text-sm text-slate-500">{DASH} no day matches this range.</p>
        )}
      </Panel>

      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && d.items.length > 0 && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-500">
            <span>
              showing <b className="text-slate-700">{offset + 1}</b>–
              <b className="text-slate-700">{showTo}</b> of{" "}
              <b className="text-slate-700">{d.total.toLocaleString("en-IN")}</b> days
              <span className="ml-2 text-xs text-slate-400">
                sorted {sort.startsWith("-") ? "↓" : "↑"} {sort.replace("-", "")}
              </span>
            </span>
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-1 text-xs">
                page size
                <select
                  className="rounded border border-slate-300 bg-white px-1 py-0.5"
                  value={pageSize}
                  onChange={(e) => {
                    setOffset(0);
                    setPageSize(Number(e.target.value));
                  }}
                >
                  {[25, 50, 100, 200].map((n) => (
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
          </div>
          <DataTable cols={cols} rows={d.items} rowKey={(r) => r.d} onSort={onSort} sort={sort} />
          <p className="text-xs text-slate-400">
            {DASH} each planet cell's top line (
            <span className="font-semibold text-orange-600">L-H</span>, orange) is the whole-sign
            house that point occupies counted from the <b>Lagna</b> as house 1, and the bottom
            line (<span className="font-semibold text-slate-500">M-H</span>) the same counted from
            the <b>Moon</b> — two different classical reference charts. In between: rashi ·
            rashi-lord · nakshatra-lord · nakshatra degree°, degree measured within the{" "}
            <span className="font-semibold text-slate-600">sign</span> (0-30), not within the
            nakshatra; ℞ marks a retrograde graha (not applicable to the Lagna). A{" "}
            <span className="font-bold text-black">bold black rashi</span> plus a{" "}
            <span className="font-bold text-rose-600">bold rose "&lt;planet&gt; shoonya"</span>{" "}
            flag means that point's own rashi is today's{" "}
            <b>Tithi Shunya Rashi</b> — a different classical void concept from the Day-detail
            screen's Masa Shunya Tithi — the rashi(s) held void for today's own tithi
            (tithi-in-paksha), fixed by a classical table, no ephemeris involved. The{" "}
            <span className="font-semibold text-purple-600">purple "Sub: …"</span> line is the KP
            (Krishnamurti Paddhati) sub lord of that point's own longitude — one level more
            decisive than the nakshatra-lord above it, from the same chain the KP lords tab uses.
          </p>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Almanac — the sky for the days ahead (candle or not)
// ---------------------------------------------------------------------------

function Almanac({ underlying }: { underlying: string }) {
  const [start, setStart] = useState<string>();
  const [end, setEnd] = useState<string>();
  const [offset, setOffset] = useState(0);
  const pageSize = 60;

  useEffect(() => {
    setOffset(0);
  }, [underlying]);

  const q = useAstroAlmanac({ underlying, start, end, limit: pageSize, offset });
  const d = q.data;

  return (
    <div className="space-y-4">
      <Panel title="Almanac — the sky, day by day">
        <p className="mb-3 max-w-3xl text-sm text-slate-500">
          Every computed day (default: today onward), whether or not the market has traded it. Rows
          with no candle still carry the full panchang — click a date to open its planets, Shadbala
          and chart.
        </p>
        <div className="flex flex-wrap items-end gap-3 text-xs">
          <label className="flex flex-col gap-0.5 text-slate-500">
            from
            <input
              type="date"
              className="rounded border border-slate-300 bg-white px-2 py-1 text-sm text-slate-800"
              value={start ?? ""}
              onChange={(e) => {
                setStart(e.target.value || undefined);
                setOffset(0);
              }}
            />
          </label>
          <label className="flex flex-col gap-0.5 text-slate-500">
            to
            <input
              type="date"
              className="rounded border border-slate-300 bg-white px-2 py-1 text-sm text-slate-800"
              value={end ?? ""}
              onChange={(e) => {
                setEnd(e.target.value || undefined);
                setOffset(0);
              }}
            />
          </label>
        </div>
      </Panel>

      {q.isLoading && !d && <Skeleton rows={10} />}
      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && (
        <Panel
          title={`${d.items.length} of ${d.total} days · ${d.with_candle} with a candle`}
          right={
            <div className="flex items-center gap-2 text-xs">
              <button
                className="rounded border border-slate-300 px-2 py-1 disabled:opacity-40"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - pageSize))}
              >
                ← prev
              </button>
              <button
                className="rounded border border-slate-300 px-2 py-1 disabled:opacity-40"
                disabled={offset + pageSize >= d.total}
                onClick={() => setOffset(offset + pageSize)}
              >
                next →
              </button>
            </div>
          }
        >
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-slate-400">
                <tr className="border-b border-slate-200">
                  {["date", "day", "tithi", "paksha", "nakshatra", "Moon", "lagna", "Sun", "chg %"].map(
                    (h, i) => (
                      <th key={h} className={`px-2 py-1 ${i < 2 ? "text-left" : "text-right"}`}>
                        {h}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {d.items.map((r: AlmanacRow) => (
                  <tr key={r.d} className="border-b border-slate-100">
                    <td className="px-2 py-1">
                      <Link
                        className="font-mono text-blue-700 underline"
                        to={`/astro/day/${r.d}?underlying=${underlying}`}
                      >
                        {r.d}
                      </Link>
                    </td>
                    <td className="px-2 py-1 text-slate-500">{r.day_name.slice(0, 3)}</td>
                    <td className="px-2 py-1 text-right tabular-nums">{r.tithi}</td>
                    <td className="px-2 py-1 text-right">{r.paksha}</td>
                    <td className="px-2 py-1 text-right">{r.moon_nakshatra}</td>
                    <td className="px-2 py-1 text-right">{r.moon_rashi}</td>
                    <td className="px-2 py-1 text-right">{r.lagna_rashi}</td>
                    <td className="px-2 py-1 text-right">{r.sun_rashi}</td>
                    <td className="px-2 py-1 text-right tabular-nums">
                      {r.has_candle && r.ret_pct != null ? (
                        <span className={r.ret_pct >= 0 ? "text-emerald-600" : "text-rose-600"}>
                          {signed(r.ret_pct, 2)}
                        </span>
                      ) : (
                        <span className="text-slate-300">no candle</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Vimshottari dasha — the 120-year lord cycle scaled to one session
// ---------------------------------------------------------------------------

const DASHA_LORDS = [
  "Ketu", "Venus", "Sun", "Moon", "Mars", "Rahu", "Jupiter", "Saturn", "Mercury",
];

function Dasha() {
  const [minutesText, setMinutesText] = useState("390");
  const [startLord, setStartLord] = useState("Ketu");
  const minutes = Number(minutesText);
  const validMinutes = Number.isFinite(minutes) && minutes > 0;
  const q = useAstroDasha({
    minutes: validMinutes ? minutes : undefined,
    start_lord: startLord,
  });
  const d = q.data;
  const cols = d ? d.rows[0].antardashas.map((c) => c.lord) : [];

  return (
    <div className="space-y-4">
      <Panel title="Vimshottari dasha — one session, the whole cycle">
        <p className="mb-3 max-w-3xl text-sm text-slate-500">
          The nine lords rule in fixed proportion — Ketu&nbsp;7 · Venus&nbsp;20 · Sun&nbsp;6 ·
          Moon&nbsp;10 · Mars&nbsp;7 · Rahu&nbsp;18 · Jupiter&nbsp;16 · Saturn&nbsp;19 ·
          Mercury&nbsp;17 = 120&nbsp;years. Every cell keeps that ratio, so the grid reads both as
          years and as <b>H:MM:SS of a {validMinutes ? minutes : "—"}-minute session</b>. Rows are
          the mahadasha (major period); columns the antardasha (sub-period) within it.
        </p>
        <div className="flex flex-wrap items-end gap-3 text-xs">
          <label className="flex flex-col gap-0.5 text-slate-500">
            session minutes
            <input
              type="number"
              min={1}
              step={5}
              className="w-28 rounded border border-slate-300 bg-white px-2 py-1 text-sm text-slate-800"
              value={minutesText}
              onChange={(e) => setMinutesText(e.target.value)}
            />
          </label>
          <div className="flex gap-1">
            {["390", "400", "375"].map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMinutesText(m)}
                className={`rounded border px-2 py-1 ${
                  minutesText === m
                    ? "border-slate-800 bg-slate-800 text-white"
                    : "border-slate-300 text-slate-600 hover:bg-slate-50"
                }`}
              >
                {m}
              </button>
            ))}
          </div>
          <label className="flex flex-col gap-0.5 text-slate-500">
            start lord (mahadasha at t=0)
            <select
              className="rounded border border-slate-300 bg-white px-2 py-1 text-sm text-slate-800"
              value={startLord}
              onChange={(e) => setStartLord(e.target.value)}
            >
              {DASHA_LORDS.map((l) => (
                <option key={l} value={l}>
                  {l}
                </option>
              ))}
            </select>
          </label>
        </div>
        {!validMinutes && (
          <p className="mt-2 text-xs text-rose-600">enter a session length greater than 0</p>
        )}
      </Panel>

      {q.isLoading && !d && <Skeleton rows={10} />}
      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && (
        <Panel
          title="Mahadasha × antardasha"
          right={
            <span className="font-mono text-xs text-slate-400">
              120y {d.total_hms ? `· ${d.total_hms}` : ""} · from {d.start_lord}
            </span>
          }
        >
          <div className="overflow-x-auto">
            <table className="w-full text-xs tabular-nums">
              <thead className="text-slate-400">
                <tr className="border-b border-slate-200">
                  <th className="px-2 py-1 text-left">mahadasha</th>
                  <th className="px-2 py-1 text-right">period total</th>
                  {cols.map((l) => (
                    <th key={l} className="px-2 py-1 text-right">
                      {d.abbr[l] ?? l.slice(0, 2)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {d.rows.map((r) => (
                  <tr key={r.lord} className="border-b border-slate-100">
                    <td className="whitespace-nowrap px-2 py-1 font-medium text-slate-700">
                      {r.lord}{" "}
                      <span className="text-slate-400">({r.abbr})</span>
                    </td>
                    <td className="px-2 py-1 text-right">
                      <div className="font-medium text-slate-800">{r.years_label}</div>
                      {r.hms && <div className="text-[10px] text-slate-400">{r.hms}</div>}
                    </td>
                    {r.antardashas.map((c) => {
                      const isMd = c.lord === r.lord;
                      return (
                        <td
                          key={c.lord}
                          className={`px-2 py-1 text-right ${isMd ? "bg-amber-50" : ""}`}
                          title={`${r.lord} → ${c.lord}: ${c.years_label}${c.hms ? ` · ${c.hms}` : ""}`}
                        >
                          <div className="text-slate-700">{c.hms ?? c.years_label}</div>
                          <div className="text-[10px] text-slate-400">
                            {c.hms ? c.years_label : num(c.years, 3) + "y"}
                          </div>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="border-t-2 border-slate-300 font-medium text-slate-600">
                  <td className="px-2 py-1">Total</td>
                  <td className="px-2 py-1 text-right">
                    120y{d.total_hms ? ` · ${d.total_hms}` : ""}
                  </td>
                  {cols.map((l) => {
                    const yrs = d.years[l];
                    return (
                      <td key={l} className="px-2 py-1 text-right text-slate-400">
                        {yrs}y
                      </td>
                    );
                  })}
                </tr>
              </tfoot>
            </table>
          </div>
          <p className="mt-2 text-[11px] text-slate-400">
            Amber cell = the sub-period ruled by the mahadasha lord itself (where the chronological
            sequence begins). Column totals are the lord's base years; each mahadasha row also sums
            to its own period total.
          </p>
        </Panel>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------

type AstroView =
  | "patterns"
  | "transit"
  | "moonlord"
  | "kp"
  | "daylog"
  | "planets"
  | "almanac"
  | "dasha";
const ASTRO_VIEWS: AstroView[] = [
  "patterns",
  "transit",
  "moonlord",
  "kp",
  "daylog",
  "planets",
  "almanac",
  "dasha",
];

/** What the study can be run on. The gold / FX series are reference data loaded by
 * `python -m app.gold.loader load` (docs/07 §4.28) — untracked INDEX-type instruments. */
const UNDERLYINGS: { key: string; label: string }[] = [
  { key: "NIFTY-INDEX", label: "NIFTY-INDEX" },
  { key: "BANKNIFTY-INDEX", label: "BANKNIFTY-INDEX" },
  { key: "SENSEX-INDEX", label: "SENSEX-INDEX" },
  { key: "GOLD-USD-INDEX", label: "Gold USD/oz (LBMA)" },
  { key: "GOLD-INR-INDEX", label: "Gold ₹/10g (parity)" },
  { key: "GOLDBEES-INDEX", label: "Gold BeES ETF (₹)" },
  { key: "MCXGOLD-INDEX", label: "MCX Gold ₹/10g" },
  { key: "USDINR-INDEX", label: "USD/INR" },
];
/** One price per day (a fix / a close): no intraday High-Low, so range % is 0 and "gap" is the whole move. */
const SINGLE_PRICE = new Set(["GOLD-USD-INDEX", "GOLD-INR-INDEX", "USDINR-INDEX"]);

const GRAHAS = [
  "SUN", "MOON", "MARS", "MERCURY", "JUPITER", "VENUS", "SATURN", "RAHU", "KETU",
];
const GRAHA_LABEL: Record<string, string> = {
  SUN: "Sun", MOON: "Moon", MARS: "Mars", MERCURY: "Mercury", JUPITER: "Jupiter",
  VENUS: "Venus", SATURN: "Saturn", RAHU: "Rahu", KETU: "Ketu",
};

/** Owner: "new screen need to add in astro want to analze Planet select
 * then place rasi select or natchatiram select based tat period day by
 * market change need if select Planet saturn and select place meenam and
 * Revathi that period market ?" — pick a graha + a rasi and/or nakshatra,
 * read the market on every day it actually sat there since 2000. */
/** Full sortable/paginated day log for a Planet-transit read (owner
 * 2026-09-20: "i m not able to seen i need day log like planet transit") —
 * same rasi/nakshatra/motion filters as the aggregate view above, but
 * usable standalone: no filter returns every day, mirroring the "All
 * days" default the plain Day log tab already uses. */
function TransitDayLog({
  body,
  rashi,
  nakshatra,
  retrograde,
  underlying,
  label,
  filterLabel,
  hasFilter,
}: {
  body: string;
  rashi?: string;
  nakshatra?: string;
  retrograde?: boolean;
  underlying: string;
  label: string;
  filterLabel: string;
  hasFilter: boolean;
}) {
  const [start, setStart] = useState<string | undefined>();
  const [end, setEnd] = useState<string | undefined>();
  const [sort, setSort] = useState("-ret");
  const [offset, setOffset] = useState(0);
  const [pageSize, setPageSize] = useState(50);

  // the planet/rasi/nakshatra/motion/underlying filters live one level up
  // (shared with the aggregate view) — reset paging whenever any of them, or
  // our own date range, changes so page 2 of an old combination never lingers.
  useEffect(() => {
    setOffset(0);
  }, [body, underlying, rashi, nakshatra, retrograde, start, end]);

  const q = useAstroTransitDays({
    body,
    rashi,
    nakshatra,
    retrograde,
    start,
    end,
    sort,
    limit: pageSize,
    offset,
    underlying,
  });
  const d = q.data;

  const onSort = (k: string) => {
    setOffset(0);
    setSort(sort === `-${k}` ? k : `-${k}`);
  };

  const cols: Col<TransitDayRow>[] = [
    {
      key: "d",
      header: "date",
      sortKey: "d",
      cell: (r) => (
        <Link
          to={`/astro/day/${r.d}?underlying=${underlying}`}
          className="font-mono text-blue-700 hover:underline"
        >
          {r.d}
        </Link>
      ),
    },
    { key: "rashi", header: "rasi", cell: (r) => r.rashi },
    { key: "nakshatra", header: "nakshatra", cell: (r) => r.nakshatra },
    {
      key: "retrograde",
      header: "motion",
      cell: (r) => (
        <span className={r.retrograde ? "text-amber-600" : "text-slate-500"}>
          {r.retrograde ? "Retrograde" : "Direct"}
        </span>
      ),
    },
    { key: "open", header: "open", align: "right", cell: (r) => num(r.open, 2) },
    { key: "ret", header: "chg %", sortKey: "ret", align: "right", cell: (r) => <DayRetCell v={r.ret} /> },
    {
      key: "range",
      header: "range %",
      sortKey: "range",
      align: "right",
      cell: (r) => num(r.range, 2),
    },
  ];

  const showTo = d ? Math.min(offset + d.items.length, d.total) : 0;

  return (
    <div className="space-y-4">
      <Panel title="Narrow by date (optional)">
        <div className="flex flex-wrap items-end gap-3">
          <FDate label="from" value={start} onChange={setStart} />
          <FDate label="to" value={end} onChange={setEnd} />
        </div>
      </Panel>

      <Panel
        title={hasFilter ? `${label} in ${filterLabel}` : `${label} — every day`}
        right={
          d && d.first ? (
            <span className="font-mono text-xs text-slate-400">
              {d.first} → {d.last}
            </span>
          ) : undefined
        }
      >
        {q.isLoading && !d ? (
          <Skeleton rows={4} />
        ) : d && d.summary.n > 0 ? (
          <StatGrid
            rows={[
              ["Days", d.summary.n.toLocaleString("en-IN")],
              ["Mean return", `${signed(d.summary.mean_ret)} %`],
              ["Median", `${signed(d.summary.median_ret)} %`],
              ["Up days", `${num(d.summary.pct_up, 1)} %`],
              ["Avg range", `${num(d.summary.mean_range, 2)} %`],
              ["Best / worst day", `${signed(d.summary.best)} / ${signed(d.summary.worst)} %`],
            ]}
          />
        ) : (
          <p className="text-sm text-slate-500">{DASH} no day matches this combination.</p>
        )}
      </Panel>

      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && d.items.length > 0 && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-500">
            <span>
              showing <b className="text-slate-700">{offset + 1}</b>–
              <b className="text-slate-700">{showTo}</b> of{" "}
              <b className="text-slate-700">{d.total.toLocaleString("en-IN")}</b> days
              <span className="ml-2 text-xs text-slate-400">
                sorted {sort.startsWith("-") ? "↓" : "↑"} {sort.replace("-", "")}
              </span>
            </span>
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-1 text-xs">
                page size
                <select
                  className="rounded border border-slate-300 bg-white px-1 py-0.5"
                  value={pageSize}
                  onChange={(e) => {
                    setOffset(0);
                    setPageSize(Number(e.target.value));
                  }}
                >
                  {[25, 50, 100, 200].map((n) => (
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
          </div>
          <DataTable cols={cols} rows={d.items} rowKey={(r) => r.d} onSort={onSort} sort={sort} />
        </>
      )}
    </div>
  );
}

const DIGNITY_LABELS = [
  "exalted",
  "debilitated",
  "moolatrikona",
  "own",
  "friend",
  "neutral",
  "enemy",
];
const DIGNITY_CLS: Record<string, string> = {
  exalted: "bg-emerald-100 text-emerald-800",
  debilitated: "bg-rose-100 text-rose-800",
  moolatrikona: "bg-sky-100 text-sky-800",
  own: "bg-sky-100 text-sky-800",
  friend: "bg-teal-100 text-teal-800",
  neutral: "bg-slate-100 text-slate-600",
  enemy: "bg-amber-100 text-amber-800",
};

/** New astro screen (owner: "Moon ,Moon Nakatram ,Moon natchatiram lord
 * ,moon natchiran lord current pace and market that day value in that
 * moon natchiram retro also need and power like neesam utcham") — every
 * trading day's Moon rasi/nakshatra, that nakshatra's ruling graha (the
 * Vimshottari lord), *that lord's own* current place, whether it's
 * retrograde, its dignity ("power" — exalted/uccha vs debilitated/neecha),
 * and the day's market move. A day log in the same shape as `TransitDayLog`
 * above — no filter shows every day. */
function MoonNakshatraLord({ underlying }: { underlying: string }) {
  const [lord, setLord] = useState<string>("");
  const [dignity, setDignity] = useState<string>("");
  const [motion, setMotion] = useState<"" | "retro" | "direct">("");
  const [relation, setRelation] = useState<string>("");
  const [start, setStart] = useState<string | undefined>();
  const [end, setEnd] = useState<string | undefined>();
  const [sort, setSort] = useState("-ret");
  const [offset, setOffset] = useState(0);
  const [pageSize, setPageSize] = useState(50);

  useEffect(() => {
    setOffset(0);
  }, [lord, dignity, motion, relation, underlying, start, end]);

  const q = useAstroMoonLordDays({
    lord: lord || undefined,
    lordDignity: dignity || undefined,
    lordRetrograde: motion === "" ? undefined : motion === "retro",
    relation: relation === "" ? undefined : Number(relation),
    start,
    end,
    sort,
    limit: pageSize,
    offset,
    underlying,
  });
  const d = q.data;

  const onSort = (k: string) => {
    setOffset(0);
    setSort(sort === `-${k}` ? k : `-${k}`);
  };

  const cols: Col<MoonLordDayRow>[] = [
    {
      key: "d",
      header: "date",
      sortKey: "d",
      cell: (r) => (
        <Link
          to={`/astro/day/${r.d}?underlying=${underlying}`}
          className="font-mono text-blue-700 hover:underline"
        >
          {r.d}
        </Link>
      ),
    },
    { key: "moon_rashi", header: "Moon", cell: (r) => r.moon_rashi },
    { key: "lagna_rashi", header: "Lagna", cell: (r) => r.lagna_rashi },
    { key: "moon_nakshatra", header: "Moon nakshatra", cell: (r) => r.moon_nakshatra },
    { key: "moon_pada", header: "pada", align: "right", cell: (r) => r.moon_pada },
    { key: "lord", header: "lord", cell: (r) => GRAHA_LABEL[r.lord] ?? r.lord },
    { key: "lord_rashi", header: "lord's place", cell: (r) => r.lord_rashi },
    {
      key: "house_lord",
      header: "house lord",
      cell: (r) => (
        <>
          {GRAHA_LABEL[r.house_lord] ?? r.house_lord}
          <span className="text-slate-400"> → {r.house_lord_rashi}</span>
        </>
      ),
    },
    {
      key: "relation",
      header: "relation (Moon)",
      sortKey: "relation",
      align: "right",
      // owner — "Moon relation black color", to set it apart from the new
      // green Lagna relation right beside it
      cell: (r) => <span className="font-semibold text-slate-900">{r.relation}</span>,
    },
    {
      key: "lagna_relation",
      header: "relation (Lagna)",
      align: "right",
      // owner — "lagna releation on green color"
      cell: (r) => <span className="font-semibold text-emerald-600">{r.lagna_relation}</span>,
    },
    { key: "lord_nakshatra", header: "lord's nakshatra", cell: (r) => r.lord_nakshatra },
    {
      key: "sub_lord",
      header: "nakshatra's lord",
      cell: (r) => (
        <>
          {GRAHA_LABEL[r.sub_lord] ?? r.sub_lord}
          <span className="text-slate-400"> → {r.sub_lord_rashi}</span>
        </>
      ),
    },
    { key: "sub_relation", header: "sub relation", align: "right", cell: (r) => r.sub_relation },
    {
      key: "lord_retrograde",
      header: "motion",
      cell: (r) => (
        <span className={r.lord_retrograde ? "text-amber-600" : "text-slate-500"}>
          {r.lord_retrograde ? "Retrograde" : "Direct"}
        </span>
      ),
    },
    {
      key: "lord_dignity",
      header: "power",
      cell: (r) =>
        r.lord_dignity ? (
          <span className={`rounded px-1.5 py-0.5 text-xs ${DIGNITY_CLS[r.lord_dignity] ?? ""}`}>
            {r.lord_dignity}
          </span>
        ) : (
          <span className="text-slate-400">{DASH}</span>
        ),
    },
    { key: "open", header: "open", align: "right", cell: (r) => num(r.open, 2) },
    { key: "ret", header: "chg %", sortKey: "ret", align: "right", cell: (r) => <DayRetCell v={r.ret} /> },
    {
      key: "range",
      header: "range %",
      sortKey: "range",
      align: "right",
      cell: (r) => num(r.range, 2),
    },
  ];

  const showTo = d ? Math.min(offset + d.items.length, d.total) : 0;

  return (
    <div className="space-y-4">
      <Panel title="Pick a nakshatra lord and/or its power (optional)">
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1 text-xs text-slate-500">
            lord
            <select
              className="rounded border border-slate-300 bg-white px-2 py-1 text-sm"
              value={lord}
              onChange={(e) => setLord(e.target.value)}
            >
              <option value="">any</option>
              {GRAHAS.map((g) => (
                <option key={g} value={g}>
                  {GRAHA_LABEL[g]}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-slate-500">
            power (dignity)
            <select
              className="rounded border border-slate-300 bg-white px-2 py-1 text-sm"
              value={dignity}
              onChange={(e) => setDignity(e.target.value)}
            >
              <option value="">any</option>
              {DIGNITY_LABELS.map((label) => (
                <option key={label} value={label}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-slate-500">
            motion
            <select
              className="rounded border border-slate-300 bg-white px-2 py-1 text-sm"
              value={motion}
              onChange={(e) => setMotion(e.target.value as "" | "retro" | "direct")}
            >
              <option value="">any</option>
              <option value="retro">Retrograde</option>
              <option value="direct">Direct</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-slate-500">
            relation
            <select
              className="rounded border border-slate-300 bg-white px-2 py-1 text-sm"
              value={relation}
              onChange={(e) => setRelation(e.target.value)}
            >
              <option value="">any</option>
              {Array.from({ length: 12 }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          <FDate label="from" value={start} onChange={setStart} />
          <FDate label="to" value={end} onChange={setEnd} />
        </div>
        <p className="mt-2 max-w-2xl text-xs text-slate-400">
          {DASH} "power" is the lord's classical dignity that day — exalted (uccha) / debilitated
          (neecha) / moolatrikona / own / friend / neutral / enemy; blank for Rahu/Ketu, which
          carry no classical dignity in this system. "relation" is the lord's house counted with
          the Moon's own rashi as house 1 (1-12) — e.g. relation 1 means the lord shares the
          Moon's own rashi that day. "house lord" is a different graha from "lord": the ruler of
          the Moon's own rashi (sign) that day, not the ruler of its nakshatra (lunar mansion) —
          e.g. Moon in Kumbha means the house lord is Saturn, Kumbha's classical ruler — shown
          with that graha's own current placement. The same nakshatra-lord idea applied one more
          time, to the lord instead of the Moon: "lord's nakshatra" is the lord's own current
          nakshatra, "nakshatra's lord" is the ruling graha of that nakshatra (with its own
          current placement), and "sub relation" is that graha's house counted with the lord's
          own rashi as house 1 — mirroring "relation" one level deeper. "Lagna" is the day's
          ascendant rashi at 09:00 IST; "relation (Lagna)" is the same house-count formula rebased
          onto the Lagna instead of the Moon — shown in{" "}
          <span className="font-semibold text-emerald-600">green</span> to tell it apart at a
          glance from the original Moon-based{" "}
          <span className="font-semibold text-slate-900">relation (Moon)</span>.
        </p>
      </Panel>

      <Panel
        title={lord || dignity || motion || relation ? "This combination" : "Every day"}
        right={
          d && d.first ? (
            <span className="font-mono text-xs text-slate-400">
              {d.first} → {d.last}
            </span>
          ) : undefined
        }
      >
        {q.isLoading && !d ? (
          <Skeleton rows={4} />
        ) : d && d.summary.n > 0 ? (
          <StatGrid
            rows={[
              ["Days", d.summary.n.toLocaleString("en-IN")],
              ["Mean return", `${signed(d.summary.mean_ret)} %`],
              ["Median", `${signed(d.summary.median_ret)} %`],
              ["Up days", `${num(d.summary.pct_up, 1)} %`],
              ["Avg range", `${num(d.summary.mean_range, 2)} %`],
              ["Best / worst day", `${signed(d.summary.best)} / ${signed(d.summary.worst)} %`],
            ]}
          />
        ) : (
          <p className="text-sm text-slate-500">{DASH} no day matches this combination.</p>
        )}
      </Panel>

      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && d.items.length > 0 && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-500">
            <span>
              showing <b className="text-slate-700">{offset + 1}</b>–
              <b className="text-slate-700">{showTo}</b> of{" "}
              <b className="text-slate-700">{d.total.toLocaleString("en-IN")}</b> days
              <span className="ml-2 text-xs text-slate-400">
                sorted {sort.startsWith("-") ? "↓" : "↑"} {sort.replace("-", "")}
              </span>
            </span>
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-1 text-xs">
                page size
                <select
                  className="rounded border border-slate-300 bg-white px-1 py-0.5"
                  value={pageSize}
                  onChange={(e) => {
                    setOffset(0);
                    setPageSize(Number(e.target.value));
                  }}
                >
                  {[25, 50, 100, 200].map((n) => (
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
          </div>
          <DataTable cols={cols} rows={d.items} rowKey={(r) => r.d} onSort={onSort} sort={sort} />
        </>
      )}
    </div>
  );
}

type PeriodRow = {
  period: TransitPeriod;
  retro: boolean;
  ohlc: PeriodOhlc;
  isFirstOfGroup: boolean;
  rowSpan: number;
};

/** owner 2026-09-20: "natchatraim Period Retro oPEN HIGH LOW CLOSE
 * OPEN-CLOSE" — flattens each period into 1-2 rows (a Yes row if any
 * retrograde days occurred, a No row for the direct days), sharing the
 * nakshatra/period/days cells via rowSpan. */
function periodRows(items: TransitPeriod[]): PeriodRow[] {
  const out: PeriodRow[] = [];
  for (const period of items) {
    const subRows: { retro: boolean; ohlc: PeriodOhlc }[] = [];
    if (period.retro) subRows.push({ retro: true, ohlc: period.retro });
    if (period.direct) subRows.push({ retro: false, ohlc: period.direct });
    subRows.forEach((sr, i) => {
      out.push({ period, retro: sr.retro, ohlc: sr.ohlc, isFirstOfGroup: i === 0, rowSpan: subRows.length });
    });
  }
  return out;
}

/** Contiguous nakshatra-stay periods for one graha (owner 2026-09-20: "i
 * need aggregate the continuos period like select planet natchatram
 * example planet if select natcharam group by day1 to day70 low high
 * needed group by natchatram their low and high if retrogate is there add
 * also that period low and high needed"; refined same day to "natchatraim
 * Period Retro oPEN HIGH LOW CLOSE OPEN-CLOSE") — every run of
 * consecutive days the graha spent in the same nakshatra collapses into
 * one group, split into a Retro=Yes row (its retrograde days' OHLC) and a
 * Retro=No row (its direct days' OHLC) — either can be absent when the
 * period never held that state. */
function TransitPeriods({
  body,
  underlying,
  nakshatra,
  rashi,
  pada,
  label,
}: {
  body: string;
  underlying: string;
  nakshatra?: string;
  rashi?: string;
  pada?: number;
  label: string;
}) {
  const [sort, setSort] = useState("-start");
  const [offset, setOffset] = useState(0);
  const [pageSize, setPageSize] = useState(50);
  const [groupBy, setGroupBy] = useState<"nakshatra" | "pada">("nakshatra");

  useEffect(() => {
    setOffset(0);
  }, [body, underlying, nakshatra, rashi, pada, groupBy]);

  const q = useAstroTransitPeriods({
    body,
    underlying,
    nakshatra,
    rashi,
    pada,
    groupBy,
    sort,
    limit: pageSize,
    offset,
  });
  const d = q.data;

  const onSort = (k: string) => {
    setOffset(0);
    setSort(sort === `-${k}` ? k : `-${k}`);
  };
  const arrow = (k: string) => (sort === k ? " ▲" : sort === `-${k}` ? " ▼" : "");

  const showTo = d ? Math.min(offset + d.items.length, d.total) : 0;
  const rows = d ? periodRows(d.items) : [];

  return (
    <div className="space-y-4">
      <Panel
        title={`Nakshatra-stay periods — ${label}${
          [nakshatra, rashi, pada ? `pada ${pada}` : ""].filter(Boolean).length
            ? ` in ${[nakshatra, rashi, pada ? `pada ${pada}` : ""].filter(Boolean).join(" · ")}`
            : ""
        }`}
      >
        <p className="mb-3 max-w-2xl text-sm text-slate-500">
          Every contiguous run of days {label} spent in the same{" "}
          {groupBy === "pada" ? "nakshatra and pada" : "nakshatra"} since 2000, split into
          its direct-days OHLC (Retro: No) and, when it happened, its retrograde-days OHLC (Retro:
          Yes) — open/close are the first/last matching day's, high/low the max/min across every
          matching day. A fast graha (Moon, Sun, Mercury, Venus, Mars) changes nakshatra almost
          daily — its periods will mostly be 1 day long; a slow outer graha (Jupiter, Saturn,
          Rahu, Ketu) can linger for months.{" "}
          {groupBy === "pada"
            ? "Grouping by pada instead of just nakshatra splits a long stay into one row per pada, so each period's own Rasi/Pada column always shows exactly one value."
            : "Rasi/pada narrow to periods that held that rasi/pada on any of their days — a nakshatra can straddle a rasi boundary (e.g. Krittika: pada 1 in Mesha, pada 2-4 in Vrishabha), so a period's own Rasi/Pada column can show more than one value."}
        </p>
        <div className="mb-3 flex items-center gap-2 text-xs">
          <span className="text-slate-500">group by</span>
          {(["nakshatra", "pada"] as const).map((g) => (
            <button
              key={g}
              type="button"
              onClick={() => setGroupBy(g)}
              className={`rounded border px-2 py-1 ${
                groupBy === g
                  ? "border-slate-700 bg-slate-700 text-white"
                  : "border-slate-300 text-slate-600 hover:bg-slate-50"
              }`}
            >
              {g}
            </button>
          ))}
        </div>
        {q.isLoading && !d ? (
          <Skeleton rows={4} />
        ) : d ? (
          <StatGrid rows={[["Periods", d.total.toLocaleString("en-IN")]]} />
        ) : null}
      </Panel>

      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && d.items.length > 0 && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-500">
            <span>
              showing <b className="text-slate-700">{offset + 1}</b>–
              <b className="text-slate-700">{showTo}</b> of{" "}
              <b className="text-slate-700">{d.total.toLocaleString("en-IN")}</b> periods
              <span className="ml-2 text-xs text-slate-400">
                sorted {sort.startsWith("-") ? "↓" : "↑"} {sort.replace("-", "")}
              </span>
            </span>
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-1 text-xs">
                page size
                <select
                  className="rounded border border-slate-300 bg-white px-1 py-0.5"
                  value={pageSize}
                  onChange={(e) => {
                    setOffset(0);
                    setPageSize(Number(e.target.value));
                  }}
                >
                  {[25, 50, 100, 200].map((n) => (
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
          </div>
          <div className="overflow-x-auto rounded-lg border border-slate-200">
            <table className="w-full border-collapse text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th
                    className="cursor-pointer select-none px-3 py-2 font-semibold hover:text-slate-800"
                    onClick={() => onSort("nakshatra")}
                  >
                    nakshatra{arrow("nakshatra")}
                  </th>
                  <th
                    className="cursor-pointer select-none px-3 py-2 font-semibold hover:text-slate-800"
                    onClick={() => onSort("start")}
                  >
                    period{arrow("start")}
                  </th>
                  <th
                    className="cursor-pointer select-none px-3 py-2 text-right font-semibold hover:text-slate-800"
                    onClick={() => onSort("days")}
                  >
                    days{arrow("days")}
                  </th>
                  <th className="px-3 py-2 font-semibold">
                    <span
                      className="cursor-pointer select-none hover:text-slate-800"
                      onClick={() => onSort("rashi")}
                      title="sorts by each period's first rasi"
                    >
                      rasi{arrow("rashi")}
                    </span>{" "}
                    /{" "}
                    <span
                      className="cursor-pointer select-none hover:text-slate-800"
                      onClick={(e) => {
                        e.stopPropagation();
                        onSort("pada");
                      }}
                      title="sorts by each period's first pada"
                    >
                      pada{arrow("pada")}
                    </span>
                  </th>
                  <th className="px-3 py-2 font-semibold">motion</th>
                  <th
                    className="cursor-pointer select-none px-3 py-2 text-right font-semibold hover:text-slate-800"
                    onClick={() => onSort("open")}
                  >
                    open{arrow("open")}
                  </th>
                  <th className="px-3 py-2 text-right font-semibold">high</th>
                  <th className="px-3 py-2 text-right font-semibold">low</th>
                  <th
                    className="cursor-pointer select-none px-3 py-2 text-right font-semibold hover:text-slate-800"
                    onClick={() => onSort("high_low")}
                  >
                    high-low{arrow("high_low")}
                  </th>
                  <th
                    className="cursor-pointer select-none px-3 py-2 text-right font-semibold hover:text-slate-800"
                    onClick={() => onSort("high_low_pct")}
                  >
                    high-low %{arrow("high_low_pct")}
                  </th>
                  <th
                    className="cursor-pointer select-none px-3 py-2 text-right font-semibold hover:text-slate-800"
                    onClick={() => onSort("close")}
                  >
                    close{arrow("close")}
                  </th>
                  <th
                    className="cursor-pointer select-none px-3 py-2 text-right font-semibold hover:text-slate-800"
                    onClick={() => onSort("open_close")}
                  >
                    open→close{arrow("open_close")}
                  </th>
                  <th
                    className="cursor-pointer select-none px-3 py-2 text-right font-semibold hover:text-slate-800"
                    onClick={() => onSort("open_close_pct")}
                  >
                    open→close %{arrow("open_close_pct")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((r) => {
                  const delta = r.ohlc.close - r.ohlc.open;
                  const range = r.ohlc.high - r.ohlc.low;
                  const deltaPct = r.ohlc.open ? (delta / r.ohlc.open) * 100 : 0;
                  const rangePct = r.ohlc.open ? (range / r.ohlc.open) * 100 : 0;
                  return (
                    <tr
                      key={`${r.period.nakshatra}-${r.period.start}-${r.retro}`}
                      className="hover:bg-slate-50"
                    >
                      {r.isFirstOfGroup && (
                        <td className="px-3 py-2 align-top" rowSpan={r.rowSpan}>
                          {r.period.nakshatra}
                        </td>
                      )}
                      <td className="whitespace-nowrap px-3 py-2 font-mono text-xs">
                        {r.ohlc.start} → {r.ohlc.end}
                      </td>
                      {r.isFirstOfGroup && (
                        <td className="px-3 py-2 text-right align-top" rowSpan={r.rowSpan}>
                          {r.period.days}
                        </td>
                      )}
                      {r.isFirstOfGroup && (
                        <td className="px-3 py-2 align-top text-xs text-slate-600" rowSpan={r.rowSpan}>
                          {r.period.rashis.join(", ")}
                          <span className="text-slate-400"> · pada {r.period.padas.join(",")}</span>
                        </td>
                      )}
                      <td
                        className={`px-3 py-2 ${r.retro ? "font-medium text-amber-600" : "text-slate-500"}`}
                      >
                        {r.retro ? "Retrograde" : "Direct"}
                      </td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums">
                        {num(r.ohlc.open, 2)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums text-emerald-600">
                        {num(r.ohlc.high, 2)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums text-rose-600">
                        {num(r.ohlc.low, 2)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums">
                        {num(range, 2)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums text-slate-500">
                        {num(rangePct, 2)}%
                      </td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums">
                        {num(r.ohlc.close, 2)}
                      </td>
                      <td
                        className={`px-3 py-2 text-right font-mono tabular-nums ${delta >= 0 ? "text-emerald-600" : "text-rose-600"}`}
                      >
                        {signed(delta, 2)}
                      </td>
                      <td
                        className={`px-3 py-2 text-right font-mono tabular-nums ${deltaPct >= 0 ? "text-emerald-600" : "text-rose-600"}`}
                      >
                        {signed(deltaPct, 2)}%
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

type LegState = {
  body: string;
  rashi: string;
  nakshatra: string;
  retrograde: "" | "true" | "false";
};

const EMPTY_LEG = (body: string): LegState => ({ body, rashi: "", nakshatra: "", retrograde: "" });

/** Combine **multiple** grahas at once, AND-intersected (owner 2026-09-20:
 * "planet rasi naksathiram retrogate like need to add more filter default
 * any anny like .. example saturn meenam rahu kumbam like") — e.g. days
 * Saturn sat in Meena *and*, on that same day, Rahu sat in Kumbha. */
function MultiPlanetTransit({ underlying }: { underlying: string }) {
  const [legs, setLegs] = useState<LegState[]>([EMPTY_LEG("SATURN"), EMPTY_LEG("RAHU")]);
  const [start, setStart] = useState<string | undefined>();
  const [end, setEnd] = useState<string | undefined>();
  const [sort, setSort] = useState("-ret");
  const [offset, setOffset] = useState(0);
  const [pageSize, setPageSize] = useState(50);

  const apiLegs: MultiTransitLegInput[] = legs.map((l) => ({
    body: l.body,
    rashi: l.rashi || undefined,
    nakshatra: l.nakshatra || undefined,
    retrograde: l.retrograde === "" ? undefined : l.retrograde === "true",
  }));
  const legsKey = JSON.stringify(apiLegs);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => {
    setOffset(0);
  }, [legsKey, underlying, start, end]);

  const q = useAstroTransitMulti({
    legs: apiLegs,
    start,
    end,
    sort,
    limit: pageSize,
    offset,
    underlying,
  });
  const d = q.data;

  const updateLeg = (i: number, patch: Partial<LegState>) =>
    setLegs((prev) => prev.map((l, idx) => (idx === i ? { ...l, ...patch } : l)));
  const addLeg = () => setLegs((prev) => [...prev, EMPTY_LEG("JUPITER")]);
  const removeLeg = (i: number) => setLegs((prev) => prev.filter((_, idx) => idx !== i));

  const onSort = (k: string) => {
    setOffset(0);
    setSort(sort === `-${k}` ? k : `-${k}`);
  };

  const cols: Col<MultiTransitDayRow>[] = [
    {
      key: "d",
      header: "date",
      sortKey: "d",
      cell: (r) => (
        <Link
          to={`/astro/day/${r.d}?underlying=${underlying}`}
          className="font-mono text-blue-700 hover:underline"
        >
          {r.d}
        </Link>
      ),
    },
    ...legs.map((leg, i) => ({
      key: `leg-${i}`,
      header: GRAHA_LABEL[leg.body] ?? leg.body,
      cell: (r: MultiTransitDayRow) => {
        const p = r.positions[i];
        if (!p) return DASH;
        return (
          <span>
            {p.rashi} · {p.nakshatra}{" "}
            <span className={p.retrograde ? "text-amber-600" : "text-slate-400"}>
              ({p.retrograde ? "R" : "D"})
            </span>
          </span>
        );
      },
    })),
    { key: "open", header: "open", align: "right" as const, cell: (r: MultiTransitDayRow) => num(r.open, 2) },
    {
      key: "ret",
      header: "chg %",
      sortKey: "ret",
      align: "right" as const,
      cell: (r: MultiTransitDayRow) => <DayRetCell v={r.ret} />,
    },
    {
      key: "range",
      header: "range %",
      sortKey: "range",
      align: "right" as const,
      cell: (r: MultiTransitDayRow) => num(r.range, 2),
    },
  ];

  const showTo = d ? Math.min(offset + d.items.length, d.total) : 0;
  const legsLabel = legs
    .map((l) => {
      const parts = [GRAHA_LABEL[l.body] ?? l.body];
      if (l.rashi) parts.push(l.rashi);
      if (l.nakshatra) parts.push(l.nakshatra);
      if (l.retrograde) parts.push(l.retrograde === "true" ? "Retrograde" : "Direct");
      return parts.join(" ");
    })
    .join(" + ");

  return (
    <div className="space-y-4">
      <Panel title="Combine multiple planets (AND)">
        <p className="mb-3 max-w-2xl text-sm text-slate-500">
          Pick two or more grahas, each with its own rasi / nakshatra / motion (default "any") —
          reads the days every one of them held its condition <b>at once</b>, e.g. Saturn in Meena
          while Rahu is in Kumbha.
        </p>
        <div className="space-y-2">
          {legs.map((leg, i) => (
            <div key={i} className="flex flex-wrap items-center gap-3 text-xs">
              <label className="flex items-center gap-1">
                <span className="text-slate-500">planet</span>
                <select
                  className="rounded border border-slate-300 px-1.5 py-1"
                  value={leg.body}
                  onChange={(e) => updateLeg(i, { body: e.target.value })}
                >
                  {GRAHAS.map((g) => (
                    <option key={g} value={g}>
                      {GRAHA_LABEL[g]}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex items-center gap-1">
                <span className="text-slate-500">rasi</span>
                <select
                  className="rounded border border-slate-300 px-1.5 py-1"
                  value={leg.rashi}
                  onChange={(e) => updateLeg(i, { rashi: e.target.value })}
                >
                  <option value="">any</option>
                  {RASHIS.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex items-center gap-1">
                <span className="text-slate-500">nakshatra</span>
                <select
                  className="rounded border border-slate-300 px-1.5 py-1"
                  value={leg.nakshatra}
                  onChange={(e) => updateLeg(i, { nakshatra: e.target.value })}
                >
                  <option value="">any</option>
                  {NAKSHATRAS.map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex items-center gap-1">
                <span className="text-slate-500">motion</span>
                <select
                  className="rounded border border-slate-300 px-1.5 py-1"
                  value={leg.retrograde}
                  onChange={(e) =>
                    updateLeg(i, { retrograde: e.target.value as "" | "true" | "false" })
                  }
                >
                  <option value="">any</option>
                  <option value="true">retrograde</option>
                  <option value="false">direct</option>
                </select>
              </label>
              {legs.length > 1 && (
                <button
                  type="button"
                  onClick={() => removeLeg(i)}
                  className="rounded border border-slate-300 px-2 py-1 text-slate-500 hover:bg-slate-50"
                >
                  remove
                </button>
              )}
            </div>
          ))}
          <button
            type="button"
            onClick={addLeg}
            className="rounded border border-dashed border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
          >
            + add planet
          </button>
        </div>
      </Panel>

      <Panel title="Narrow by date (optional)">
        <div className="flex flex-wrap items-end gap-3">
          <FDate label="from" value={start} onChange={setStart} />
          <FDate label="to" value={end} onChange={setEnd} />
        </div>
      </Panel>

      <Panel
        title={legsLabel}
        right={
          d && d.first ? (
            <span className="font-mono text-xs text-slate-400">
              {d.first} → {d.last}
            </span>
          ) : undefined
        }
      >
        {q.isLoading && !d ? (
          <Skeleton rows={4} />
        ) : d && d.summary.n > 0 ? (
          <StatGrid
            rows={[
              ["Days", d.summary.n.toLocaleString("en-IN")],
              ["Mean return", `${signed(d.summary.mean_ret)} %`],
              ["Median", `${signed(d.summary.median_ret)} %`],
              ["Up days", `${num(d.summary.pct_up, 1)} %`],
              ["Avg range", `${num(d.summary.mean_range, 2)} %`],
              ["Best / worst day", `${signed(d.summary.best)} / ${signed(d.summary.worst)} %`],
            ]}
          />
        ) : (
          <p className="text-sm text-slate-500">{DASH} no day matches every leg at once.</p>
        )}
      </Panel>

      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && d.items.length > 0 && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-500">
            <span>
              showing <b className="text-slate-700">{offset + 1}</b>–
              <b className="text-slate-700">{showTo}</b> of{" "}
              <b className="text-slate-700">{d.total.toLocaleString("en-IN")}</b> days
              <span className="ml-2 text-xs text-slate-400">
                sorted {sort.startsWith("-") ? "↓" : "↑"} {sort.replace("-", "")}
              </span>
            </span>
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-1 text-xs">
                page size
                <select
                  className="rounded border border-slate-300 bg-white px-1 py-0.5"
                  value={pageSize}
                  onChange={(e) => {
                    setOffset(0);
                    setPageSize(Number(e.target.value));
                  }}
                >
                  {[25, 50, 100, 200].map((n) => (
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
          </div>
          <DataTable cols={cols} rows={d.items} rowKey={(r) => r.d} onSort={onSort} sort={sort} />
        </>
      )}
    </div>
  );
}

function PlanetTransit({ underlying }: { underlying: string }) {
  const [mode, setMode] = useState<"aggregate" | "daylog" | "periods" | "multi">("aggregate");
  const [body, setBody] = useState("SATURN");
  const [rashi, setRashi] = useState("");
  const [nakshatra, setNakshatra] = useState("");
  const [pada, setPada] = useState("");
  const [retrograde, setRetrograde] = useState<"" | "true" | "false">("");
  const q = useAstroTransitStudy({
    body,
    rashi: rashi || undefined,
    nakshatra: nakshatra || undefined,
    retrograde: retrograde === "" ? undefined : retrograde === "true",
    underlying,
  });
  const s = q.data;
  const label = GRAHA_LABEL[body] ?? body;
  const filterLabel = [rashi, nakshatra, retrograde && (retrograde === "true" ? "Retrograde" : "Direct")]
    .filter(Boolean)
    .join(" · ");
  const hasFilter = Boolean(rashi || nakshatra || retrograde);
  const retrogradeBool = retrograde === "" ? undefined : retrograde === "true";

  return (
    <div className="space-y-4">
      <div className="flex rounded border border-slate-300 text-xs w-fit">
        <button
          type="button"
          onClick={() => setMode("aggregate")}
          className={`px-3 py-1 ${mode === "aggregate" ? "bg-slate-800 text-white" : "text-slate-600"}`}
        >
          aggregate
        </button>
        <button
          type="button"
          onClick={() => setMode("daylog")}
          className={`px-3 py-1 border-l border-slate-300 ${mode === "daylog" ? "bg-slate-800 text-white" : "text-slate-600"}`}
        >
          day log
        </button>
        <button
          type="button"
          onClick={() => setMode("periods")}
          className={`px-3 py-1 border-l border-slate-300 ${mode === "periods" ? "bg-slate-800 text-white" : "text-slate-600"}`}
        >
          periods
        </button>
        <button
          type="button"
          onClick={() => setMode("multi")}
          className={`px-3 py-1 border-l border-slate-300 ${mode === "multi" ? "bg-slate-800 text-white" : "text-slate-600"}`}
        >
          multi-planet
        </button>
      </div>

      {mode !== "multi" && (
        <Panel
          title={
            mode === "periods"
              ? "Pick a planet, a nakshatra, a rasi and/or a pada"
              : "Pick a planet, a rasi, a nakshatra and/or its motion"
          }
        >
          <p className="mb-3 max-w-2xl text-sm text-slate-500">
            {mode === "periods" ? (
              <>
                Every {underlying.replace("-INDEX", "")} trading day since 2000, grouped into
                contiguous nakshatra-stay periods for this planet — pick a nakshatra to narrow to
                just that one's own separate historical stays, and/or a rasi/pada to narrow to
                periods that held that rasi/pada on any of their days (the motion selector doesn't
                apply here).
              </>
            ) : (
              <>
                Every {underlying.replace("-INDEX", "")} trading day since 2000, bucketed by where
                this planet actually sat (sidereal, 9:00&nbsp;AM IST) — pick a rasi, nakshatra
                and/or retrograde state to read exactly those days' market behaviour, next to the
                full by-rasi / by-nakshatra / retrograde-vs-direct breakdowns and an all-days
                baseline. Descriptive only — not a forecast.
              </>
            )}
          </p>
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <label className="flex items-center gap-1">
              <span className="text-slate-500">planet</span>
              <select
                className="rounded border border-slate-300 px-1.5 py-1"
                value={body}
                onChange={(e) => setBody(e.target.value)}
              >
                {GRAHAS.map((g) => (
                  <option key={g} value={g}>
                    {GRAHA_LABEL[g]}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-1">
              <span className="text-slate-500">rasi</span>
              <select
                className="rounded border border-slate-300 px-1.5 py-1"
                value={rashi}
                onChange={(e) => setRashi(e.target.value)}
              >
                <option value="">any</option>
                {RASHIS.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-1">
              <span className="text-slate-500">nakshatra</span>
              <select
                className="rounded border border-slate-300 px-1.5 py-1"
                value={nakshatra}
                onChange={(e) => setNakshatra(e.target.value)}
              >
                <option value="">any</option>
                {NAKSHATRAS.map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            {mode === "periods" && (
              <label className="flex items-center gap-1">
                <span className="text-slate-500">pada</span>
                <select
                  className="rounded border border-slate-300 px-1.5 py-1"
                  value={pada}
                  onChange={(e) => setPada(e.target.value)}
                >
                  <option value="">any</option>
                  {[1, 2, 3, 4].map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {mode !== "periods" && (
              <label className="flex items-center gap-1">
                <span className="text-slate-500">motion</span>
                <select
                  className="rounded border border-slate-300 px-1.5 py-1"
                  value={retrograde}
                  onChange={(e) => setRetrograde(e.target.value as "" | "true" | "false")}
                >
                  <option value="">any</option>
                  <option value="true">retrograde</option>
                  <option value="false">direct</option>
                </select>
              </label>
            )}
          </div>
        </Panel>
      )}

      {mode === "multi" && <MultiPlanetTransit underlying={underlying} />}
      {mode === "periods" && (
        <TransitPeriods
          body={body}
          underlying={underlying}
          nakshatra={nakshatra || undefined}
          rashi={rashi || undefined}
          pada={pada ? Number(pada) : undefined}
          label={label}
        />
      )}

      {mode === "daylog" && (
        <TransitDayLog
          body={body}
          rashi={rashi || undefined}
          nakshatra={nakshatra || undefined}
          retrograde={retrogradeBool}
          underlying={underlying}
          label={label}
          filterLabel={filterLabel}
          hasFilter={hasFilter}
        />
      )}

      {mode === "aggregate" && q.isLoading && !s && <Skeleton rows={8} />}
      {mode === "aggregate" && q.error && (
        <ProblemError error={q.error} onRetry={() => q.refetch()} />
      )}

      {mode === "aggregate" && s && (
        <>
          <Panel
            title="Baseline — all days"
            right={
              <span className="font-mono text-xs text-slate-400">
                {s.first} → {s.last}
              </span>
            }
          >
            <StatGrid
              rows={[
                ["Days", s.n_days.toLocaleString("en-IN")],
                ["Mean return", `${signed(s.baseline.mean_ret)} %`],
                ["Median", `${signed(s.baseline.median_ret)} %`],
                ["Up days", `${num(s.baseline.pct_up, 1)} %`],
                ["Avg range", `${num(s.baseline.mean_range, 2)} %`],
                ["Best / worst day", `${signed(s.baseline.best)} / ${signed(s.baseline.worst)} %`],
              ]}
            />
          </Panel>

          {hasFilter && (
            <Panel
              title={`${label} in ${filterLabel}`}
              right={
                <Badge tone={s.selected ? "ok" : "muted"}>
                  {s.selected ? `${s.selected.n} days` : "no matching days"}
                </Badge>
              }
            >
              {s.selected ? (
                <StatGrid
                  rows={[
                    ["Days", s.selected.n],
                    ["Mean return", `${signed(s.selected.mean_ret)} %`],
                    ["Median", `${signed(s.selected.median_ret)} %`],
                    ["Up days", `${num(s.selected.pct_up, 1)} %`],
                    ["Avg range", `${num(s.selected.mean_range, 2)} %`],
                    [
                      "Best / worst day",
                      `${signed(s.selected.best)} / ${signed(s.selected.worst)} %`,
                    ],
                  ]}
                />
              ) : (
                <p className="text-sm text-slate-500">
                  {DASH} {label} was never in {filterLabel} during {s.first} – {s.last}.
                </p>
              )}
            </Panel>
          )}

          <Panel title={`By rasi — ${label}`}>
            <BucketTable buckets={s.by_rashi} naturalOrder />
          </Panel>
          <Panel title={`By nakshatra — ${label}`}>
            <BucketTable buckets={s.by_nakshatra} naturalOrder />
          </Panel>
          <Panel title={`Retrograde vs direct — ${label}`}>
            <BucketTable buckets={s.by_retrograde} naturalOrder />
          </Panel>
        </>
      )}
    </div>
  );
}

/** today's date in IST, YYYY-MM-DD — the KP tab's default day. */
const todayIST = () =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());

/** **KP lords** tab (added 2026-09-29, owner — "another tab need to in that
 * like KP astrology lord start sub lord with lagna and naksathiram based two
 * this"): the day-detail screen's own `KpLordsPanel` (sign ⊃ star ⊃ sub lord
 * change-brackets for the Lagna *and* the Moon/nakshatra — "two this") on a
 * date picker, rather than requiring a click into one specific day first.
 * No `hourly` H1-bar data here (that's day-detail-specific); the panel
 * already hides that section when the array is empty.
 *
 * **Day-wise mode added same day** (owner — "in kp lord day wise needed not
 * need time ? like day log"): a `session` / `day log` switch — "session" is
 * the minute-by-minute bracket view above; "day log" swaps in
 * `KpLordDayLog`, one row per trading day at the fixed 09:00 IST snapshot,
 * no date/start/end/level picker needed since there's exactly one reading
 * per day. */
const chainStr = (c: { sign_lord_abbr: string; star_lord_abbr: string; sub_lord_abbr: string; sub_sub_lord_abbr: string }) =>
  `${c.sign_lord_abbr}·${c.star_lord_abbr}·${c.sub_lord_abbr}·${c.sub_sub_lord_abbr}`;

/** Owner — "Lagna Sign star sub syb relation needed ... i need moon based
 * all the ... lagna based all the relation": a relation (1-12) for every
 * chain lord, not just the sub lord — same sign·star·sub·sub-sub order as
 * `chainStr` so the two lines read together. */
const relationStr = (c: KpLordDayPoint) =>
  `${c.sign_lord_relation}·${c.star_lord_relation}·${c.sub_lord_relation}·${c.sub_sub_lord_relation}`;

function KpLordDayLog({ underlying }: { underlying: string }) {
  const [start, setStart] = useState<string | undefined>();
  const [end, setEnd] = useState<string | undefined>();
  const [sort, setSort] = useState("-ret");
  const [offset, setOffset] = useState(0);
  const [pageSize, setPageSize] = useState(50);

  useEffect(() => {
    setOffset(0);
  }, [underlying, start, end]);

  const q = useAstroKpLordDays({ start, end, sort, limit: pageSize, offset, underlying });
  const d = q.data;

  const onSort = (k: string) => {
    setOffset(0);
    setSort(sort === `-${k}` ? k : `-${k}`);
  };

  const cols: Col<KpLordDayRow>[] = [
    {
      key: "d",
      header: "date",
      sortKey: "d",
      cell: (r) => (
        <Link
          to={`/astro/day/${r.d}?underlying=${underlying}`}
          className="font-mono text-blue-700 hover:underline"
        >
          {r.d}
        </Link>
      ),
    },
    {
      key: "moon",
      header: "Moon (sign·star·sub·sub-sub)",
      cell: (r) => <span className="font-mono">{chainStr(r.moon)}</span>,
    },
    {
      key: "moon_relation",
      header: "relation (Moon)",
      align: "right",
      // owner — "put releation lagna and moon based", widened same day —
      // "i need moon based all the ... lagna based all the relation": all
      // four chain lords' relations, not just the sub lord — same
      // black/green convention the Moon nakshatra-lord day log already uses
      cell: (r) => (
        <span className="font-mono font-semibold text-slate-900">{relationStr(r.moon)}</span>
      ),
    },
    {
      key: "lagna",
      header: "Lagna (sign·star·sub·sub-sub)",
      cell: (r) => <span className="font-mono">{chainStr(r.lagna)}</span>,
    },
    {
      key: "lagna_relation",
      header: "relation (Lagna)",
      align: "right",
      cell: (r) => (
        <span className="font-mono font-semibold text-emerald-600">{relationStr(r.lagna)}</span>
      ),
    },
    { key: "open", header: "open", align: "right", cell: (r) => num(r.open, 2) },
    { key: "ret", header: "chg %", sortKey: "ret", align: "right", cell: (r) => <DayRetCell v={r.ret} /> },
    {
      key: "range",
      header: "range %",
      sortKey: "range",
      align: "right",
      cell: (r) => num(r.range, 2),
    },
  ];

  const showTo = d ? Math.min(offset + d.items.length, d.total) : 0;

  return (
    <div className="space-y-4">
      <Panel title="Narrow by date (optional)">
        <div className="flex flex-wrap items-end gap-3">
          <FDate label="from" value={start} onChange={setStart} />
          <FDate label="to" value={end} onChange={setEnd} />
        </div>
      </Panel>

      <Panel
        title={start || end ? "This range" : "Every day"}
        right={
          d && d.first ? (
            <span className="font-mono text-xs text-slate-400">
              {d.first} → {d.last}
            </span>
          ) : undefined
        }
      >
        {q.isLoading && !d ? (
          <Skeleton rows={4} />
        ) : d && d.summary.n > 0 ? (
          <StatGrid
            rows={[
              ["Days", d.summary.n.toLocaleString("en-IN")],
              ["Mean return", `${signed(d.summary.mean_ret)} %`],
              ["Median", `${signed(d.summary.median_ret)} %`],
              ["Up days", `${num(d.summary.pct_up, 1)} %`],
              ["Avg range", `${num(d.summary.mean_range, 2)} %`],
              ["Best / worst day", `${signed(d.summary.best)} / ${signed(d.summary.worst)} %`],
            ]}
          />
        ) : (
          <p className="text-sm text-slate-500">{DASH} no day matches this range.</p>
        )}
      </Panel>

      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && d.items.length > 0 && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-500">
            <span>
              showing <b className="text-slate-700">{offset + 1}</b>–
              <b className="text-slate-700">{showTo}</b> of{" "}
              <b className="text-slate-700">{d.total.toLocaleString("en-IN")}</b> days
              <span className="ml-2 text-xs text-slate-400">
                sorted {sort.startsWith("-") ? "↓" : "↑"} {sort.replace("-", "")}
              </span>
            </span>
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-1 text-xs">
                page size
                <select
                  className="rounded border border-slate-300 bg-white px-1 py-0.5"
                  value={pageSize}
                  onChange={(e) => {
                    setOffset(0);
                    setPageSize(Number(e.target.value));
                  }}
                >
                  {[25, 50, 100, 200].map((n) => (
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
          </div>
          <DataTable cols={cols} rows={d.items} rowKey={(r) => r.d} onSort={onSort} sort={sort} />
          <p className="text-xs text-slate-400">
            {DASH} each "relation" cell reads sign·star·sub·sub-sub, same order as the chain above
            it — that lord's own current rashi counted as a house (1-12) from the point's own rashi
            (Moon's for{" "}
            <span className="font-semibold text-slate-900">relation (Moon)</span>, Lagna's for{" "}
            <span className="font-semibold text-emerald-600">relation (Lagna)</span>) — e.g. a sub
            lord relation of 1 means the sub lord shares that point's own rashi that day.
          </p>
        </>
      )}
    </div>
  );
}

function KpLordsTab({ underlying }: { underlying: string }) {
  const [date, setDate] = useState(todayIST());
  const [mode, setMode] = useState<"session" | "daylog">("session");
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-xs">
        <span className="text-slate-500">view</span>
        <div className="inline-flex overflow-hidden rounded border border-slate-300">
          {(["session", "daylog"] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => setMode(m)}
              className={`px-2 py-1 ${mode === m ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-100"}`}
            >
              {m === "session" ? "session" : "day log"}
            </button>
          ))}
        </div>
      </div>
      {mode === "session" ? (
        <>
          <Panel title="Pick a date">
            <FDate label="date" value={date} onChange={(v) => setDate(v ?? todayIST())} />
          </Panel>
          <KpLordsPanel date={date} underlying={underlying} hourly={[]} />
        </>
      ) : (
        <KpLordDayLog underlying={underlying} />
      )}
    </div>
  );
}

export function AstroStudy() {
  const [params] = useSearchParams();
  const [underlying, setUnderlying] = useState(() => {
    const u = params.get("underlying");
    return UNDERLYINGS.some((x) => x.key === u) ? (u as string) : "NIFTY-INDEX";
  });
  const [view, setView] = useState<AstroView>(() => {
    const v = params.get("view") as AstroView | null;
    return v && ASTRO_VIEWS.includes(v) ? v : "patterns";
  });

  // Re-sync from the URL on every navigation to this screen, not just the first mount — e.g. the
  // "Study gold against the planets" links on /gold pass ?underlying=&view=, and if the browser
  // (or a stale link) lands here without remounting the component, a mount-only read would keep
  // showing whatever underlying/view was picked first (looked like "redirects back to NIFTY").
  useEffect(() => {
    const u = params.get("underlying");
    if (u && UNDERLYINGS.some((x) => x.key === u)) setUnderlying((prev) => (prev === u ? prev : u));
    const v = params.get("view") as AstroView | null;
    if (v && ASTRO_VIEWS.includes(v)) setView((prev) => (prev === v ? prev : v));
  }, [params]);
  const [filters, setFilters] = useState<DayFilters>({});
  const [sort, setSort] = useState("-ret");
  const [offset, setOffset] = useState(0);
  const [pageSize, setPageSize] = useState(50);

  // switching the underlying can change how many days match the Day log tab's current
  // filters/page — reset to page 1 so an old page number never lands on an empty page that
  // looks like "no values" for the newly-selected series.
  useEffect(() => {
    setOffset(0);
  }, [underlying]);

  const q = useAstroStudy({ underlying });

  const drill = (f: DayFilters) => {
    setFilters(f);
    setOffset(0);
    setSort("-ret");
    setView("daylog");
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-bold">Astro × market</h1>
        <Badge tone="muted">descriptive, not predictive</Badge>
        <LastUpdated q={q} />
        <Seg
          value={view}
          onChange={(v) => setView(v as AstroView)}
          options={[
            { id: "patterns", label: "Patterns" },
            { id: "transit", label: "Planet transit" },
            { id: "moonlord", label: "Moon nakshatra lord" },
            { id: "kp", label: "KP lords" },
            { id: "daylog", label: "Day log" },
            { id: "planets", label: "All planets" },
            { id: "almanac", label: "Almanac" },
            { id: "dasha", label: "Dasha" },
          ]}
        />
        <select
          className="ml-auto rounded border border-slate-300 bg-white px-2 py-1 text-sm"
          value={underlying}
          onChange={(e) => setUnderlying(e.target.value)}
        >
          {UNDERLYINGS.map((u) => (
            <option key={u.key} value={u.key}>
              {u.label}
            </option>
          ))}
        </select>
      </div>

      {view !== "dasha" && view !== "kp" && (
        <p className="max-w-3xl text-sm text-slate-500">
          Every {underlying.replace("-INDEX", "")} trading day since 2000, read against the sky at
          9:00&nbsp;AM IST over Mumbai (sidereal, Lahiri). Return is close-to-close; buckets are
          small, so read rank order as texture, not signal.
          {SINGLE_PRICE.has(underlying) && (
            <span className="mt-1 block text-amber-700">
              This series has one price per day (a fix / close), so there is no intraday High–Low:
              range % reads 0 and &ldquo;gap&rdquo; equals the day&apos;s whole move. Its Dasha /
              intraday panels stay empty.
            </span>
          )}
        </p>
      )}

      {view === "patterns" && (
        <>
          {q.isLoading && <Skeleton rows={12} />}
          {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}
          {q.data &&
            (q.data.n_days > 0 ? (
              <Patterns s={q.data} onDrill={drill} />
            ) : (
              <p className="text-sm text-slate-500">{DASH} no data</p>
            ))}
        </>
      )}
      {view === "transit" && <PlanetTransit underlying={underlying} />}
      {view === "moonlord" && <MoonNakshatraLord underlying={underlying} />}
      {view === "kp" && <KpLordsTab underlying={underlying} />}
      {view === "daylog" && (
        <DayLog
          underlying={underlying}
          filters={filters}
          setFilters={setFilters}
          sort={sort}
          setSort={setSort}
          offset={offset}
          setOffset={setOffset}
          pageSize={pageSize}
          setPageSize={setPageSize}
        />
      )}
      {view === "planets" && <AllPlanetsDayLog underlying={underlying} />}
      {view === "almanac" && <Almanac underlying={underlying} />}
      {view === "dasha" && <Dasha />}
    </div>
  );
}
