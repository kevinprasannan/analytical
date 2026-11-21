/** Smart View — a per-instrument screen reserved for the owner's own picks of what to see
 * together (docs/08, owner request 2026-09-23: "instrument view need to develop a smart view
 * ... i am planning to add my requirements").
 *
 * No panel here is guessed or pre-built — each one lands only on an explicit owner instruction
 * naming it (the same discipline the rest of this repo follows, `.claude/CLAUDE.md` §2), reusing
 * existing hooks/components rather than new backend work where the data already exists elsewhere
 * in the app. Table only — no charts, no BUY/SELL (decisions 11 and 15 apply here exactly as
 * everywhere else).
 *
 * Moved here 2026-09-24 (owner — "Key levels — last 2 sessions need to be in smart view not
 * instrument"): `KeyLevelsPanel` (incl. its 2026-09-24 price ladder) relocated off the
 * instrument-detail screen onto this one, removed there. It was previously shown for every
 * instrument type on the detail page; this screen is currently INDEX-only (the "smart view" link
 * on instrument-detail only appears for INDEX), so the panel's own reach narrows to INDEX as a
 * consequence of the move, not a separate decision.
 *
 * Added 2026-09-24 (owner — "Golden Cross — 5m / 15m / 1h / 1D add in smart view"): unlike Key
 * Levels above, this is an *add*, not a move — no "not instrument" qualifier was given, so
 * `GoldenCrossGridPanel` stays on instrument-detail too and is simply also rendered here, same
 * `!== "OPTION"` gate instrument-detail already applies to it (Golden Cross needs a long-enough
 * INDEX/FUTURE series — docs/05 §7). */
import { Link, useParams } from "react-router-dom";
import { useInstrument } from "@/api/queries";
import { Badge, Panel, ProblemError, Skeleton } from "@/components/primitives";
import { DASH } from "@/lib/format";
import { KeyLevelsPanel } from "@/features/instrument-detail/KeyLevelsPanel";
import { GoldenCrossGridPanel } from "@/features/instrument-detail/GoldenCrossGridPanel";

export function SmartView() {
  const id = Number(useParams().id);
  const inst = useInstrument(id);

  if (inst.isLoading) return <Skeleton rows={6} />;
  if (inst.isError) return <ProblemError error={inst.error} onRetry={() => inst.refetch()} />;
  const d = inst.data!;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-bold">Smart View — {d.contract_key}</h1>
        <Badge tone="muted">work in progress</Badge>
        <Link className="text-sm text-blue-700 underline" to={`/instruments/${id}`}>
          instrument
        </Link>
        {d.instrument_type === "INDEX" && (
          <Link className="text-sm text-blue-700 underline" to={`/instruments/${id}/strategy-builder`}>
            strategy builder
          </Link>
        )}
      </div>

      <KeyLevelsPanel instrumentId={id} />

      {d.instrument_type !== "OPTION" && <GoldenCrossGridPanel instrumentId={id} />}

      <Panel title="Smart View — more">
        <p className="max-w-2xl text-sm text-slate-500">
          {DASH} this page is reserved for whatever you want pinned together for {d.contract_key} —
          say what to add next (an existing panel from the instrument page, a particular analysis,
          a table) and it goes here, one piece at a time.
        </p>
      </Panel>
    </div>
  );
}
