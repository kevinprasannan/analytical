/** Paper trading (docs/18, owner-authorised 2026-12-06).
 *
 * Simulated only — fills at the live price ± slippage; nothing is ever sent to a broker. The
 * user enters every trade; the backend checks the user's own rules first and auto-closes a
 * position only on the user's stop-loss / target / square-off time. Tables only (decision 11).
 */
import { useMemo, useState, type ReactNode } from "react";
import {
  useClosePaperPosition,
  useInstruments,
  usePaperAccount,
  usePaperFills,
  usePaperOrders,
  usePaperPositions,
  usePaperStats,
  usePlacePaperOrder,
  useSetPaperLevels,
  useUpdatePaperRules,
} from "@/api/queries";
import type {
  InstrumentSummary,
  PaperFillOut,
  PaperOrderIn,
  PaperOrderOut,
  PaperOrderResponse,
  PaperPositionOut,
  PaperRulesIn,
} from "@/api/generated/schema";
import {
  Badge,
  DataTable,
  Empty,
  Panel,
  ProblemError,
  Skeleton,
  StatGrid,
  type Col,
} from "@/components/primitives";
import { DASH, num } from "@/lib/format";

type Product = PaperOrderIn["product"];
type SideT = PaperOrderIn["side"];

const PRODUCTS: { value: Product; label: string }[] = [
  { value: "OPTION", label: "Option" },
  { value: "FUTURE", label: "Future" },
  { value: "EQ_INTRADAY", label: "Stock — intraday" },
  { value: "EQ_DELIVERY", label: "Stock — delivery" },
  { value: "EQ_MTF", label: "Stock — MTF" },
];
const UNDERLYINGS = ["NIFTY", "BANKNIFTY", "SENSEX"];

const inr = (v: number | null | undefined, dp = 2) =>
  v == null ? <span className="text-slate-300">{DASH}</span> : `₹${num(v, dp)}`;
const pnl = (v: number | null | undefined) =>
  v == null ? (
    <span className="text-slate-300">{DASH}</span>
  ) : (
    <span className={v > 0 ? "text-emerald-600" : v < 0 ? "text-rose-600" : "text-slate-600"}>
      {v > 0 ? "+" : ""}₹{num(v, 2)}
    </span>
  );
const time = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
const optNum = (s: string): number | undefined => {
  const v = Number(s);
  return s.trim() !== "" && Number.isFinite(v) && v > 0 ? v : undefined;
};
const sourceLabel: Record<string, string> = {
  MANUAL: "manual",
  STOP_LOSS: "stop-loss",
  TARGET: "target",
  SQUARE_OFF: "square-off",
  DAILY_LOSS: "daily-loss limit",
};

// ---------------------------------------------------------------- account
function AccountPanel() {
  const q = usePaperAccount();
  if (q.isLoading) return <Skeleton rows={4} />;
  if (q.error) return <ProblemError error={q.error} onRetry={() => q.refetch()} />;
  const a = q.data!;
  const r = a.rules;
  return (
    <Panel
      title="Account"
      right={
        <>
          {a.entries_blocked && <Badge tone="bad">daily loss limit hit — exits only</Badge>}
          <Badge tone={a.in_session ? "ok" : "muted"}>
            {a.in_session ? "market open" : "market closed"}
          </Badge>
        </>
      }
    >
      <div className="grid gap-4 md:grid-cols-3">
        <StatGrid
          rows={[
            ["Equity", inr(a.equity)],
            ["Starting capital", inr(a.starting_capital, 0)],
            ["Net P&L", pnl(a.net_pnl)],
            ["Today", pnl(a.day_pnl)],
          ]}
        />
        <StatGrid
          rows={[
            ["Realised (gross)", pnl(a.realized_pnl)],
            ["Unrealised", pnl(a.unrealized_pnl)],
            ["Charges paid", inr(a.charges)],
            ["MTF interest (accrued)", inr(a.mtf_interest_accrued)],
          ]}
        />
        <StatGrid
          rows={[
            [
              "Capital in use",
              <span key="c">
                {inr(a.capital_in_use, 0)}{" "}
                <span className="text-slate-500">
                  ({num(a.capital_in_use_pct, 1)}% / max {String(r.max_capital_used_pct)}%)
                </span>
              </span>,
            ],
            ["Open positions", `${a.open_positions} / ${String(r.max_open_positions)}`],
            ["Entries today", `${a.entries_today} / ${String(r.max_trades_per_day)}`],
            ["Daily loss left", inr(a.daily_loss_left, 0)],
          ]}
        />
      </div>
      <p className="mt-3 text-xs text-amber-700">{a.disclaimer}</p>
    </Panel>
  );
}

// ---------------------------------------------------------------- order form
function useContracts(product: Product) {
  const type = product === "OPTION" ? "OPTION" : product === "FUTURE" ? "FUTURE" : undefined;
  const q = useInstruments({ is_tracked: true, instrument_type: type });
  const today = new Date().toISOString().slice(0, 10);
  const rows = useMemo(
    () =>
      type
        ? ((q.data?.items ?? []) as InstrumentSummary[]).filter(
            (i) => i.instrument_type === type && (!i.expiry_date || i.expiry_date >= today),
          )
        : [],
    [q.data, type, today],
  );
  return { rows, loading: !!type && q.isLoading };
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-slate-500">
      {label}
      {children}
    </label>
  );
}
const inputCls =
  "rounded border border-slate-300 px-2 py-1 text-sm text-slate-900 focus:border-sky-500 focus:outline-none";

function OrderForm() {
  const [product, setProduct] = useState<Product>("OPTION");
  const [underlying, setUnderlying] = useState("NIFTY");
  const [expiry, setExpiry] = useState("");
  const [optType, setOptType] = useState<"CE" | "PE">("CE");
  const [strike, setStrike] = useState("");
  const [future, setFuture] = useState("");
  const [stock, setStock] = useState("");
  const [side, setSide] = useState<SideT>("BUY");
  const [lots, setLots] = useState("1");
  const [qty, setQty] = useState("1");
  const [limit, setLimit] = useState("");
  const [stop, setStop] = useState("");
  const [target, setTarget] = useState("");
  const [result, setResult] = useState<PaperOrderResponse | null>(null);
  const place = usePlacePaperOrder();
  const { rows, loading } = useContracts(product);

  const byUnderlying = rows.filter((i) => i.symbol === underlying);
  const expiries = [...new Set(byUnderlying.map((i) => i.expiry_date ?? ""))].sort();
  const exp = expiries.includes(expiry) ? expiry : (expiries[0] ?? "");
  const chain = byUnderlying.filter((i) => i.expiry_date === exp && i.option_type === optType);
  const strikes = [...new Set(chain.map((i) => Number(i.strike_price)))].sort((a, b) => a - b);
  const mid = strikes[Math.floor(strikes.length / 2)];
  const st = strikes.includes(Number(strike)) ? Number(strike) : mid;

  let contract: InstrumentSummary | undefined;
  if (product === "OPTION") contract = chain.find((i) => Number(i.strike_price) === st);
  else if (product === "FUTURE")
    contract = rows.find((i) => i.contract_key === future) ?? byUnderlying[0];

  const isDeriv = product === "OPTION" || product === "FUTURE";
  const lotSize = contract?.lot_size ?? 1;
  const units = isDeriv ? (Number(lots) || 0) * lotSize : Number(qty) || 0;
  const symbol = isDeriv ? (contract?.contract_key ?? "") : stock.trim().toUpperCase();

  const submit = () => {
    if (!symbol || units <= 0) return;
    setResult(null);
    place.mutate(
      {
        symbol,
        product,
        side,
        qty: units,
        limit_price: optNum(limit),
        stop_loss: optNum(stop),
        target: optNum(target),
      },
      { onSuccess: (r) => setResult(r) },
    );
  };

  return (
    <Panel title="New paper order">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="product">
          <select className={inputCls} value={product} onChange={(e) => setProduct(e.target.value as Product)}>
            {PRODUCTS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
        </Field>

        {isDeriv && (
          <Field label="underlying">
            <select className={inputCls} value={underlying} onChange={(e) => setUnderlying(e.target.value)}>
              {UNDERLYINGS.map((u) => (
                <option key={u}>{u}</option>
              ))}
            </select>
          </Field>
        )}
        {product === "OPTION" && (
          <>
            <Field label="expiry">
              <select className={inputCls} value={exp} onChange={(e) => setExpiry(e.target.value)}>
                {expiries.map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </Field>
            <Field label="type">
              <select className={inputCls} value={optType} onChange={(e) => setOptType(e.target.value as "CE" | "PE")}>
                <option>CE</option>
                <option>PE</option>
              </select>
            </Field>
            <Field label="strike">
              <select className={inputCls} value={st ?? ""} onChange={(e) => setStrike(e.target.value)}>
                {strikes.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </Field>
          </>
        )}
        {product === "FUTURE" && (
          <Field label="contract">
            <select
              className={inputCls}
              value={contract?.contract_key ?? ""}
              onChange={(e) => setFuture(e.target.value)}
            >
              {byUnderlying.map((i) => (
                <option key={i.contract_key}>{i.contract_key}</option>
              ))}
            </select>
          </Field>
        )}
        {!isDeriv && (
          <Field label="NSE symbol">
            <input className={inputCls} value={stock} placeholder="e.g. IRCTC" onChange={(e) => setStock(e.target.value)} />
          </Field>
        )}

        <Field label="side">
          <div className="flex overflow-hidden rounded border border-slate-300 text-sm">
            {(["BUY", "SELL"] as const).map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setSide(s)}
                className={`px-3 py-1 ${
                  side === s ? (s === "BUY" ? "bg-emerald-600 text-white" : "bg-rose-600 text-white") : "bg-white text-slate-700"
                }`}
              >
                {s}
              </button>
            ))}
          </div>
        </Field>
        {isDeriv ? (
          <Field label={`lots (× ${lotSize} = ${units})`}>
            <input className={`${inputCls} w-20`} type="number" min={1} value={lots} onChange={(e) => setLots(e.target.value)} />
          </Field>
        ) : (
          <Field label="quantity">
            <input className={`${inputCls} w-24`} type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} />
          </Field>
        )}
        <Field label="limit (blank = market)">
          <input className={`${inputCls} w-28`} type="number" step="0.05" value={limit} onChange={(e) => setLimit(e.target.value)} />
        </Field>
        <Field label="stop-loss">
          <input className={`${inputCls} w-28`} type="number" step="0.05" value={stop} onChange={(e) => setStop(e.target.value)} />
        </Field>
        <Field label="target">
          <input className={`${inputCls} w-28`} type="number" step="0.05" value={target} onChange={(e) => setTarget(e.target.value)} />
        </Field>
        <button
          type="button"
          onClick={submit}
          disabled={!symbol || units <= 0 || place.isPending}
          className="rounded bg-sky-600 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-40"
        >
          {place.isPending ? "Placing…" : `Paper ${side.toLowerCase()}`}
        </button>
      </div>
      {loading && <p className="mt-2 text-xs text-slate-400">loading contracts…</p>}
      {isDeriv && !loading && !contract && (
        <p className="mt-2 text-xs text-amber-700">No tracked contract for this selection.</p>
      )}
      {symbol && <p className="mt-2 font-mono text-xs text-slate-500">{symbol}</p>}
      {place.error && (
        <div className="mt-2">
          <ProblemError error={place.error} />
        </div>
      )}
      {result && <OrderResult r={result} />}
    </Panel>
  );
}

function OrderResult({ r }: { r: PaperOrderResponse }) {
  const o = r.order;
  if (r.accepted)
    return (
      <div className="mt-3 rounded border border-emerald-300 bg-emerald-50 p-2 text-sm text-emerald-800">
        Filled: {o.side} {o.qty} {o.symbol} @ ₹{num(o.fill_price, 2)} (LTP ₹{num(o.ltp, 2)})
      </div>
    );
  return (
    <div className="mt-3 rounded border border-rose-300 bg-rose-50 p-2 text-sm text-rose-800">
      <div className="font-semibold">Blocked by your rules:</div>
      <ul className="ml-4 list-disc">
        {(o.violations ?? []).map((v) => (
          <li key={v.rule}>{v.message}</li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------- positions
function LevelsEditor({ p }: { p: PaperPositionOut }) {
  const [sl, setSl] = useState(p.stop_loss == null ? "" : String(p.stop_loss));
  const [tg, setTg] = useState(p.target == null ? "" : String(p.target));
  const save = useSetPaperLevels();
  const dirty = sl !== (p.stop_loss == null ? "" : String(p.stop_loss)) || tg !== (p.target == null ? "" : String(p.target));
  return (
    <div className="flex items-center gap-1">
      <input className={`${inputCls} w-24`} type="number" step="0.05" placeholder="stop" value={sl} onChange={(e) => setSl(e.target.value)} />
      <input className={`${inputCls} w-24`} type="number" step="0.05" placeholder="target" value={tg} onChange={(e) => setTg(e.target.value)} />
      {dirty && (
        <button
          type="button"
          className="rounded bg-slate-700 px-2 py-1 text-xs text-white"
          disabled={save.isPending}
          onClick={() => save.mutate({ symbol: p.symbol, stop_loss: optNum(sl) ?? null, target: optNum(tg) ?? null })}
        >
          save
        </button>
      )}
    </div>
  );
}

function PositionsPanel() {
  const q = usePaperPositions();
  const close = useClosePaperPosition();
  const cols: Col<PaperPositionOut>[] = [
    { key: "sym", header: "symbol", cell: (p) => <span className="font-mono text-xs">{p.symbol}</span> },
    { key: "prod", header: "product", cell: (p) => p.product.replace("EQ_", "").toLowerCase() },
    {
      key: "qty",
      header: "qty",
      align: "right",
      cell: (p) => <span className={p.net_qty > 0 ? "text-emerald-700" : "text-rose-700"}>{p.net_qty}</span>,
    },
    { key: "avg", header: "avg", align: "right", cell: (p) => num(p.avg_price, 2) },
    { key: "ltp", header: "ltp", align: "right", cell: (p) => num(p.ltp, 2) },
    { key: "pnl", header: "unrealised", align: "right", cell: (p) => pnl(p.unrealized_pnl) },
    { key: "lv", header: "stop / target", cell: (p) => <LevelsEditor key={`${p.symbol}-${p.stop_loss}-${p.target}`} p={p} /> },
    { key: "cap", header: "capital", align: "right", cell: (p) => num(p.capital_used, 0) },
    {
      key: "mtf",
      header: "MTF int.",
      align: "right",
      cell: (p) => (p.product === "EQ_MTF" ? num(p.mtf_interest_accrued, 2) : <span className="text-slate-300">{DASH}</span>),
    },
    { key: "at", header: "opened", cell: (p) => time(p.opened_at) },
    {
      key: "x",
      header: "",
      cell: (p) => (
        <button
          type="button"
          className="rounded border border-rose-300 px-2 py-1 text-xs text-rose-700 hover:bg-rose-50 disabled:opacity-40"
          disabled={close.isPending}
          onClick={() => {
            if (window.confirm(`Close paper position ${p.symbol} at market?`)) close.mutate(p.symbol);
          }}
        >
          close
        </button>
      ),
    },
  ];
  return (
    <Panel title="Open positions" right={<span className="text-xs text-slate-400">refreshes every 15 s</span>}>
      {q.isLoading ? (
        <Skeleton rows={3} />
      ) : q.error ? (
        <ProblemError error={q.error} onRetry={() => q.refetch()} />
      ) : (q.data ?? []).length === 0 ? (
        <Empty>No open paper positions.</Empty>
      ) : (
        <DataTable cols={cols} rows={q.data!} rowKey={(p) => p.symbol} />
      )}
      {close.data && !close.data.accepted && <OrderResult r={close.data} />}
    </Panel>
  );
}

// ---------------------------------------------------------------- history
function OrdersPanel() {
  const [only, setOnly] = useState<"all" | "REJECTED">("all");
  const q = usePaperOrders(only === "all" ? undefined : "REJECTED");
  const cols: Col<PaperOrderOut>[] = [
    { key: "t", header: "time", cell: (o) => time(o.created_at) },
    { key: "s", header: "symbol", cell: (o) => <span className="font-mono text-xs">{o.symbol}</span> },
    {
      key: "side",
      header: "side",
      cell: (o) => <span className={o.side === "BUY" ? "text-emerald-700" : "text-rose-700"}>{o.side}</span>,
    },
    { key: "q", header: "qty", align: "right", cell: (o) => o.qty },
    { key: "ltp", header: "ltp", align: "right", cell: (o) => num(o.ltp, 2) },
    { key: "f", header: "fill", align: "right", cell: (o) => num(o.fill_price, 2) },
    {
      key: "st",
      header: "status",
      cell: (o) => <Badge tone={o.status === "FILLED" ? "ok" : "bad"}>{o.status.toLowerCase()}</Badge>,
    },
    { key: "src", header: "by", cell: (o) => sourceLabel[o.source] ?? o.source },
    {
      key: "why",
      header: "reason blocked",
      cell: (o) =>
        (o.violations ?? []).length ? (
          <span className="text-xs text-rose-700">{(o.violations ?? []).map((v) => v.message).join("; ")}</span>
        ) : (
          ""
        ),
    },
  ];
  return (
    <Panel
      title="Orders"
      collapsible
      right={
        <select className={inputCls} value={only} onChange={(e) => setOnly(e.target.value as "all" | "REJECTED")}>
          <option value="all">all</option>
          <option value="REJECTED">blocked only</option>
        </select>
      }
    >
      {q.isLoading ? (
        <Skeleton rows={3} />
      ) : q.error ? (
        <ProblemError error={q.error} />
      ) : (q.data ?? []).length === 0 ? (
        <Empty>No orders yet.</Empty>
      ) : (
        <DataTable cols={cols} rows={q.data!} rowKey={(o) => o.id} />
      )}
    </Panel>
  );
}

function FillsPanel() {
  const q = usePaperFills();
  const cols: Col<PaperFillOut>[] = [
    { key: "t", header: "time", cell: (f) => time(f.ts) },
    { key: "s", header: "symbol", cell: (f) => <span className="font-mono text-xs">{f.symbol}</span> },
    {
      key: "side",
      header: "side",
      cell: (f) => <span className={f.side === "BUY" ? "text-emerald-700" : "text-rose-700"}>{f.side}</span>,
    },
    { key: "q", header: "qty", align: "right", cell: (f) => f.qty },
    { key: "p", header: "price", align: "right", cell: (f) => num(f.price, 2) },
    {
      key: "c",
      header: "charges",
      align: "right",
      cell: (f) => (
        <span
          className="cursor-help underline decoration-dotted"
          title={Object.entries(f.charge_breakdown)
            .filter(([, v]) => Number(v) !== 0)
            .map(([k, v]) => `${k.replace("_", " ")}: ₹${v}`)
            .join("\n")}
        >
          {num(f.charges, 2)}
        </span>
      ),
    },
    { key: "r", header: "closed by", cell: (f) => (f.close_reason ? sourceLabel[f.close_reason] : "") },
    { key: "pl", header: "realised (gross)", align: "right", cell: (f) => (f.realized_pnl == null ? "" : pnl(f.realized_pnl)) },
  ];
  return (
    <Panel title="Fills" collapsible>
      {q.isLoading ? (
        <Skeleton rows={3} />
      ) : q.error ? (
        <ProblemError error={q.error} />
      ) : (q.data ?? []).length === 0 ? (
        <Empty>No fills yet.</Empty>
      ) : (
        <>
          <DataTable cols={cols} rows={q.data!} rowKey={(f) => f.id} />
          <p className="mt-2 text-xs text-slate-400">Hover a charge for its breakdown.</p>
        </>
      )}
    </Panel>
  );
}

function StatsPanel() {
  const q = usePaperStats();
  if (q.isLoading) return <Skeleton rows={3} />;
  if (q.error) return <ProblemError error={q.error} />;
  const s = q.data!;
  return (
    <Panel title="Stats (closed trades)">
      <div className="grid gap-4 md:grid-cols-2">
        <StatGrid
          rows={[
            ["Closed trades", String(s.closed_trades)],
            ["Wins / losses", `${s.wins} / ${s.losses}`],
            ["Win rate", s.win_rate_pct == null ? DASH : `${num(s.win_rate_pct, 1)}%`],
            ["Avg win / avg loss", <span key="a">{pnl(s.avg_win)} / {pnl(s.avg_loss)}</span>],
          ]}
        />
        <StatGrid
          rows={[
            ["Gross realised", pnl(s.gross_realized)],
            ["Charges", inr(s.charges)],
            ["Net realised", pnl(s.net_realized)],
            ["Max drawdown", pnl(s.max_drawdown)],
          ]}
        />
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------- rules
const RULE_FIELDS: { key: keyof PaperRulesIn; label: string; kind: "num" | "int" | "bool" | "time" }[] = [
  { key: "starting_capital", label: "Starting capital ₹", kind: "num" },
  { key: "max_daily_loss", label: "Max loss per day ₹", kind: "num" },
  { key: "count_open_risk", label: "Daily limit counts open risk (to stops)", kind: "bool" },
  { key: "daily_loss_autoclose", label: "Close all positions when daily limit hit", kind: "bool" },
  { key: "max_risk_per_trade", label: "Max risk per trade ₹", kind: "num" },
  { key: "require_stop_loss", label: "Stop-loss required", kind: "bool" },
  { key: "max_open_positions", label: "Max open positions", kind: "int" },
  { key: "max_capital_used_pct", label: "Max capital in use %", kind: "num" },
  { key: "max_trades_per_day", label: "Max entries per day", kind: "int" },
  { key: "entry_start", label: "Entries from", kind: "time" },
  { key: "entry_end", label: "Entries until", kind: "time" },
  { key: "square_off", label: "Auto square-off", kind: "time" },
  { key: "option_max_expiry_rank", label: "Options: nearest N expiries", kind: "int" },
  { key: "option_max_strikes_from_atm", label: "Options: max strikes from ATM", kind: "int" },
  { key: "option_allow_short", label: "Options: allow selling", kind: "bool" },
  { key: "future_max_lots", label: "Futures: max lots", kind: "int" },
  { key: "equity_max_value_per_stock", label: "Stocks: max ₹ per stock", kind: "num" },
  { key: "allow_mtf", label: "Stocks: allow MTF", kind: "bool" },
  { key: "slippage_pct", label: "Slippage %", kind: "num" },
];

function RulesPanel() {
  const acct = usePaperAccount();
  const save = useUpdatePaperRules();
  const [draft, setDraft] = useState<Record<string, string | boolean>>({});
  const rules = acct.data?.rules ?? {};
  const val = (k: string) => (k in draft ? draft[k] : rules[k]);
  const dirty = Object.keys(draft).length > 0;

  const submit = () => {
    const body: Record<string, unknown> = {};
    for (const f of RULE_FIELDS) {
      if (!(f.key in draft)) continue;
      const v = draft[f.key];
      body[f.key] = f.kind === "bool" ? v : f.kind === "time" ? v : Number(v);
    }
    save.mutate(body as PaperRulesIn, { onSuccess: () => setDraft({}) });
  };

  return (
    <Panel title="Rules & restrictions" collapsible defaultCollapsed>
      <div className="grid gap-x-6 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
        {RULE_FIELDS.map((f) => (
          <label key={f.key} className="flex items-center justify-between gap-2 text-sm text-slate-700">
            <span>{f.label}</span>
            {f.kind === "bool" ? (
              <input
                type="checkbox"
                checked={Boolean(val(f.key))}
                onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.checked }))}
              />
            ) : (
              <input
                className={`${inputCls} w-28 text-right`}
                type={f.kind === "time" ? "time" : "number"}
                value={String(val(f.key) ?? "")}
                onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))}
              />
            )}
          </label>
        ))}
      </div>
      <div className="mt-3 flex items-center gap-3">
        <button
          type="button"
          disabled={!dirty || save.isPending}
          onClick={submit}
          className="rounded bg-slate-800 px-3 py-1.5 text-sm text-white disabled:opacity-40"
        >
          Save rules
        </button>
        {dirty && (
          <button type="button" className="text-sm text-slate-500 underline" onClick={() => setDraft({})}>
            discard
          </button>
        )}
        <span className="text-xs text-slate-400">Exits are never blocked by these rules.</span>
      </div>
      {save.error && <ProblemError error={save.error} />}
    </Panel>
  );
}

// ---------------------------------------------------------------- page
export function PaperTrading() {
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Paper trading</h1>
        <p className="text-sm text-slate-500">
          Simulated trades at the live price ± slippage, with real Fyers-style charges. You enter every
          trade; positions auto-close only on your stop-loss, target or the square-off time. Nothing is
          sent to a broker.
        </p>
      </div>
      <AccountPanel />
      <OrderForm />
      <PositionsPanel />
      <StatsPanel />
      <OrdersPanel />
      <FillsPanel />
      <RulesPanel />
    </div>
  );
}
