/** Saved strategies for the strategy builder — name, load, update, rename, delete,
 * export / import (docs/08, owner request 2026-09-21).
 *
 * Kept in this browser's localStorage, per underlying — there is no server table, so a
 * strategy saved on `127.0.0.1` is not visible from `192.168.x.x` (different origin) or
 * another device. **Export** writes a JSON file and **Import** reads it back, which is
 * how to back a library up or move it. The working legs themselves are the builder's
 * own auto-saved draft; this panel only snapshots / restores them. */
import { useEffect, useRef, useState } from "react";
import { Panel } from "@/components/primitives";
import type { BuilderLegIn } from "@/api/generated/schema";

export type Row = BuilderLegIn & { cid: string };
export interface Snapshot {
  rows: Row[];
  expiry?: string;
  charge: number;
  lot?: number;
}
interface SavedItem {
  id: string;
  name: string;
  savedAt: string; // ISO
  snap: Snapshot;
}

export const newId = () => Math.random().toString(36).slice(2, 10);
const libKey = (uid: number) => `strategy-builder:lib:v1:${uid}`;

function loadLib(uid: number): SavedItem[] {
  try {
    const raw = localStorage.getItem(libKey(uid));
    if (raw) {
      const v = JSON.parse(raw) as { items?: SavedItem[] };
      if (Array.isArray(v.items)) return v.items;
    }
  } catch {
    /* blocked / corrupt storage — start with an empty library */
  }
  return [];
}

/** Validate one imported leg; returns a clean Row (fresh cid) or null. */
function cleanRow(x: unknown): Row | null {
  if (typeof x !== "object" || x === null) return null;
  const r = x as Record<string, unknown>;
  const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  const strike = num(r.strike);
  const lots = num(r.lots);
  const entry = num(r.entry_price);
  const exit = r.exit_price == null ? null : num(r.exit_price);
  if (
    (r.option_type !== "CE" && r.option_type !== "PE") ||
    (r.side !== "BUY" && r.side !== "SELL") ||
    strike == null ||
    strike <= 0 ||
    lots == null ||
    lots < 1 ||
    !Number.isInteger(lots) ||
    entry == null ||
    entry < 0 ||
    (r.exit_price != null && (exit == null || exit < 0))
  )
    return null;
  return {
    cid: newId(),
    option_type: r.option_type,
    side: r.side,
    strike,
    lots,
    entry_price: entry,
    exit_price: exit,
    opening_charge: r.opening_charge === false ? false : true,
  };
}

const legCounts = (rows: Row[]) => {
  const booked = rows.filter((r) => r.exit_price != null).length;
  return `${rows.length - booked} open · ${booked} booked`;
};

const btn = "rounded border border-slate-300 bg-white px-2 py-1 text-xs hover:bg-slate-100";

export function SavedStrategies({
  uid,
  symbol,
  current,
  activeId,
  onActiveId,
  onLoad,
}: {
  uid: number;
  symbol: string;
  current: Snapshot;
  activeId: string | null;
  onActiveId: (id: string | null) => void;
  onLoad: (snap: Snapshot, id: string | null) => void;
}) {
  const [items, setItems] = useState<SavedItem[]>(() => loadLib(uid));
  const [name, setName] = useState("");
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    try {
      localStorage.setItem(libKey(uid), JSON.stringify({ items }));
    } catch {
      /* storage unavailable — saving will not persist past this tab */
    }
  }, [uid, items]);

  const active = items.find((i) => i.id === activeId) ?? null;
  const dirty = active != null && JSON.stringify(active.snap) !== JSON.stringify(current);
  const hasLegs = current.rows.length > 0;
  const nameTaken = (n: string, exceptId?: string) =>
    items.some((i) => i.id !== exceptId && i.name.toLowerCase() === n.toLowerCase());
  const now = () => new Date().toISOString();

  /** True when leaving the working legs would lose something not stored anywhere. */
  const confirmDiscard = () =>
    !hasLegs ||
    (active != null && !dirty) ||
    window.confirm("The legs on screen have unsaved changes — discard them?");

  const saveAsNew = () => {
    const n = name.trim();
    if (!n || !hasLegs) return;
    const clash = items.find((i) => i.name.toLowerCase() === n.toLowerCase());
    if (clash && !window.confirm(`A saved strategy named "${clash.name}" exists — overwrite it?`))
      return;
    const id = clash?.id ?? newId();
    const item: SavedItem = { id, name: clash?.name ?? n, savedAt: now(), snap: current };
    setItems((all) => (clash ? all.map((i) => (i.id === id ? item : i)) : [item, ...all]));
    onActiveId(id);
    setName("");
    setMsg({ text: `${clash ? "Overwrote" : "Saved"} "${item.name}".` });
  };

  const update = () => {
    if (!active) return;
    setItems((all) =>
      all.map((i) => (i.id === active.id ? { ...i, savedAt: now(), snap: current } : i)),
    );
    setMsg({ text: `Updated "${active.name}".` });
  };

  const rename = (it: SavedItem) => {
    const n = window.prompt("Rename strategy", it.name)?.trim();
    if (!n || n === it.name) return;
    if (nameTaken(n, it.id)) {
      setMsg({ text: `"${n}" is already used by another saved strategy.`, bad: true });
      return;
    }
    setItems((all) => all.map((i) => (i.id === it.id ? { ...i, name: n } : i)));
    setMsg({ text: `Renamed to "${n}".` });
  };

  const remove = (it: SavedItem) => {
    if (!window.confirm(`Delete saved strategy "${it.name}"? This cannot be undone.`)) return;
    setItems((all) => all.filter((i) => i.id !== it.id));
    if (it.id === activeId) onActiveId(null); // the legs stay on screen as an unsaved draft
    setMsg({ text: `Deleted "${it.name}".` });
  };

  const open = (it: SavedItem) => {
    if (it.id !== activeId && !confirmDiscard()) return;
    if (it.id === activeId && dirty && !window.confirm(`Discard changes and reload "${it.name}"?`))
      return;
    onLoad(it.snap, it.id);
    setMsg({ text: `Loaded "${it.name}".` });
  };

  const startBlank = () => {
    if (!confirmDiscard()) return;
    onLoad({ ...current, rows: [] }, null);
    setMsg(null);
  };

  const exportAll = () => {
    const body = JSON.stringify(
      { app: "analytical-strategy-builder", version: 1, underlying_id: uid, items },
      null,
      2,
    );
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([body], { type: "application/json" }));
    a.download = `strategies-${symbol || uid}-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const importFile = async (f: File | undefined) => {
    if (!f) return;
    try {
      const parsed = JSON.parse(await f.text()) as unknown;
      const list = Array.isArray(parsed)
        ? parsed
        : (parsed as { items?: unknown }).items;
      if (!Array.isArray(list)) throw new Error("no strategies found in this file");
      const taken = new Set(items.map((i) => i.name.toLowerCase()));
      const added: SavedItem[] = [];
      let skipped = 0;
      for (const raw of list) {
        const o = raw as { name?: unknown; snap?: Partial<Snapshot> };
        const rows = (Array.isArray(o?.snap?.rows) ? o.snap.rows : [])
          .map(cleanRow)
          .filter((r): r is Row => r !== null);
        if (rows.length === 0) {
          skipped++;
          continue;
        }
        let n = typeof o.name === "string" && o.name.trim() ? o.name.trim() : "Imported";
        while (taken.has(n.toLowerCase())) n = `${n} (imported)`;
        taken.add(n.toLowerCase());
        const snap = o.snap ?? {};
        added.push({
          id: newId(),
          name: n,
          savedAt: now(),
          snap: {
            rows,
            expiry: typeof snap.expiry === "string" ? snap.expiry : undefined,
            charge: typeof snap.charge === "number" && snap.charge >= 0 ? snap.charge : 50,
            lot: typeof snap.lot === "number" && snap.lot > 0 ? snap.lot : undefined,
          },
        });
      }
      setItems((all) => [...added, ...all]);
      setMsg({
        text: `Imported ${added.length} strateg${added.length === 1 ? "y" : "ies"}${
          skipped ? ` (${skipped} skipped — no valid legs)` : ""
        }.`,
        bad: added.length === 0,
      });
    } catch (e) {
      setMsg({ text: `Import failed — ${e instanceof Error ? e.message : "not a valid file"}.`, bad: true });
    }
    if (fileRef.current) fileRef.current.value = "";
  };

  return (
    <Panel
      title={`Saved strategies${items.length ? ` (${items.length})` : ""}`}
      right={
        active ? (
          <span className="text-xs text-slate-500">
            editing <b className="text-slate-800">{active.name}</b>
            {dirty && <span className="ml-1 text-amber-600">● unsaved changes</span>}
          </span>
        ) : hasLegs ? (
          <span className="text-xs text-amber-600">● not saved</span>
        ) : null
      }
    >
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <input
          type="text"
          value={name}
          maxLength={60}
          placeholder="name this strategy, e.g. Weekly condor 23150–23550"
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && saveAsNew()}
          className="w-80 rounded border border-slate-300 px-2 py-1 text-xs"
        />
        <button
          type="button"
          className={`${btn} font-semibold disabled:opacity-40`}
          disabled={!hasLegs || !name.trim()}
          onClick={saveAsNew}
          title={hasLegs ? "save the legs on screen under this name" : "add a leg first"}
        >
          save as new
        </button>
        {active && (
          <button
            type="button"
            className={`${btn} border-blue-400 font-semibold text-blue-800 disabled:opacity-40`}
            disabled={!dirty}
            onClick={update}
            title="overwrite the saved copy with the legs on screen"
          >
            update “{active.name}”
          </button>
        )}
        <button type="button" className={btn} onClick={startBlank}>
          new blank
        </button>
        <span className="ml-auto flex gap-2">
          <button type="button" className={`${btn} disabled:opacity-40`} disabled={!items.length} onClick={exportAll}>
            export
          </button>
          <button type="button" className={btn} onClick={() => fileRef.current?.click()}>
            import
          </button>
          <input
            ref={fileRef}
            type="file"
            accept=".json,application/json"
            className="hidden"
            onChange={(e) => void importFile(e.target.files?.[0])}
          />
        </span>
      </div>
      {msg && <p className={`mb-2 text-xs ${msg.bad ? "text-rose-600" : "text-emerald-700"}`}>{msg.text}</p>}

      {items.length === 0 ? (
        <p className="text-xs text-slate-400">
          — nothing saved yet. Build the legs below, type a name and press <b>save as new</b>. Saved
          strategies live in this browser only; <b>export</b> makes a backup you can <b>import</b> elsewhere.
        </p>
      ) : (
        <table className="w-full text-xs">
          <thead className="text-slate-400">
            <tr className="border-b border-slate-200">
              <th className="px-2 py-1 text-left">name</th>
              <th className="px-2 py-1 text-left">legs</th>
              <th className="px-2 py-1 text-left">expiry</th>
              <th className="px-2 py-1 text-left">saved</th>
              <th className="px-2 py-1" />
            </tr>
          </thead>
          <tbody>
            {items.map((it) => (
              <tr key={it.id} className={`border-b border-slate-100 ${it.id === activeId ? "bg-blue-50" : ""}`}>
                <td className="px-2 py-1 font-semibold text-slate-800">{it.name}</td>
                <td className="px-2 py-1 text-slate-600">{legCounts(it.snap.rows)}</td>
                <td className="px-2 py-1 font-mono text-slate-500">{it.snap.expiry ?? "near"}</td>
                <td className="px-2 py-1 text-slate-500">
                  {new Date(it.savedAt).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}
                </td>
                <td className="whitespace-nowrap px-2 py-1 text-right">
                  <button type="button" className="mr-3 text-blue-700 underline" onClick={() => open(it)}>
                    {it.id === activeId ? "reload" : "load"}
                  </button>
                  <button type="button" className="mr-3 text-slate-600 underline" onClick={() => rename(it)}>
                    rename
                  </button>
                  <button type="button" className="text-rose-600 underline" onClick={() => remove(it)}>
                    delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
