/** One graha/Lagna's full position cell — rashi · rashi-lord · nakshatra-lord
 * · nakshatra degree° (+ retrograde), the SP/SL (Shoonya, gray) and
 * BL/BM/BN/BLN (Badhaka, red) highlight flags, the KP sub lord, and the
 * house-from-Lagna/Moon lines. Extracted out of the
 * All-planets day log (AstroStudy.tsx) so the Day-detail screen's own
 * planet-places chart lane and "Planets" table can render the identical
 * cell from their own `positions` data (owner — "Market — intraday below
 * need to add that all planet particular date row here") rather than a
 * second, divergent copy of the same rendering — the same precedent as
 * extracting KpLordsPanel out of AstroDay.tsx earlier this project.
 * docs/13 §5.2a / §5.3. */
import { DASH, num } from "@/lib/format";

export interface PlanetCellData {
  rashi: string;
  rashi_lord: string;
  degree: number;
  nakshatra: string;
  nakshatra_lord: string;
  sub_lord: string;
  retrograde: boolean | null;
  // non-null on the All-planets day log (always computed for all 10
  // points there); day_detail's own positions type these nullable, so
  // PlanetCell renders a dash rather than assuming non-null.
  house_from_lagna: number | null;
  house_from_moon: number | null;
  // this point's own nakshatra-lord's house counted with the Moon's own
  // rashi as house 1 (owner — "here its Moon naksatra based another one
  // add moon based also add") — only on the All-planets day log so far
  // (day_detail's own positions don't carry it yet), so optional here.
  lord_relation_moon?: number;
  is_shoonya: boolean;
  is_shoonya_lord: boolean;
  is_badhaka_lagna: boolean;
  is_badhaka_moon: boolean;
  // third reference: the Moon's own current nakshatra-lord's rashi (owner —
  // "ADD MOON NATCHATRA LORD BASED BADHAGATHI PATH AND COUNT"). Optional
  // since day_detail's own positions don't carry it yet (same reasoning as
  // lord_relation_moon above).
  is_badhaka_naklord?: boolean;
  // fourth reference: the same chain started from the Lagna's own
  // nakshatra instead of the Moon's (owner, walking through a worked
  // example — "moon in purva bhadrapada so naksatra jupiter..jupiter in
  // karka we need to take one lagna and badhagathibathi to take").
  // Optional for the same reason as is_badhaka_naklord above.
  is_badhaka_lagna_naklord?: boolean;
}

/** rashi · rashi-lord · nakshatra-lord · nakshatra degree° — the owner's own
 * worked example ("Tula · Venus · Mars · Chitra 6.25°"), confirmed against
 * the live DB that the trailing number is degree *within the sign*. */
export const pointRest = (p: PlanetCellData) =>
  `${p.rashi_lord} · ${p.nakshatra_lord} · ${p.nakshatra} ${num(p.degree, 2)}°${
    p.retrograde ? " ℞" : ""
  }`;

export function PlanetCell({ p }: { p: PlanetCellData }) {
  return (
    <span className="block max-w-[150px] whitespace-normal break-words font-mono text-xs">
      <span className="block font-semibold text-orange-600">
        L-H{p.house_from_lagna ?? DASH}
      </span>
      {/* owner — "Soonya Lord/Planet/Rasi ... Gray Bold": SP/SL (and the
          row-level SS→SR line below) share one plain gray-bold treatment,
          distinct from the red Badhaka tags. */}
      <span className={p.is_shoonya ? "font-bold text-black" : undefined}>{p.rashi}</span>
      {p.is_shoonya && <span className="font-bold text-slate-600"> (SP)</span>}
      {p.is_shoonya_lord && <span className="font-bold text-slate-600"> (SL)</span>}
      {/* owner — "need all BL BM BN for badagathi pathi in the column
          where there need highlight": the four Badhakadhipathi tags
          renamed with a B- prefix (matching the row-level "(B) L:" etc.
          label's own B) and unified to one red, replacing the previous
          four different colours. */}
      {p.is_badhaka_lagna && <span className="font-bold text-red-600"> (BL)</span>}
      {p.is_badhaka_moon && <span className="font-bold text-red-600"> (BM)</span>}
      {p.is_badhaka_naklord && <span className="font-bold text-red-600"> (BN)</span>}
      {p.is_badhaka_lagna_naklord && (
        <span className="font-bold text-red-600"> (BLN)</span>
      )}{" "}
      · {pointRest(p)}
      <span className="block font-semibold text-purple-600">Sub: {p.sub_lord}</span>
      {p.lord_relation_moon !== undefined && (
        <span className="block font-semibold text-slate-900">
          Relation (Moon): {p.lord_relation_moon}
        </span>
      )}
      <span className="block text-slate-500">M-H{p.house_from_moon ?? DASH}</span>
    </span>
  );
}
