import { describe, expect, it } from "vitest";
import { buildLadder, kindsForSession } from "@/features/instrument-detail/KeyLevelsPanel";
import type { KeyLevel } from "@/api/generated/schema";

function lvl(kind: string, session: string, price: number): KeyLevel {
  return {
    kind,
    session,
    session_date: "2026-09-20",
    price,
    distance: 0,
    side: "ABOVE",
    tier: "FAR",
    acceptance: null,
  } as KeyLevel;
}

describe("buildLadder", () => {
  it("merges two sessions' levels that land on the exact same price into one row", () => {
    const levels = [
      lvl("LOW", "D-1", 24000),
      lvl("LOW", "D-2", 24000),
      lvl("HIGH", "D-1", 24500),
    ];
    const rows = buildLadder(levels, 24250);
    const lowRow = rows.find((r) => r.price === 24000);
    expect(lowRow).toBeDefined();
    expect(lowRow!.entries).toHaveLength(2);
    expect(lowRow!.entries.map((e) => e.session).sort()).toEqual(["D-1", "D-2"]);
    // still one row, not two, for the coincident price
    expect(rows.filter((r) => r.price === 24000)).toHaveLength(1);
  });

  it("inserts current price as its own row when it doesn't sit on a level", () => {
    const levels = [lvl("HIGH", "D-1", 24500), lvl("LOW", "D-1", 24000)];
    const rows = buildLadder(levels, 24250);
    const cur = rows.find((r) => r.isCurrent);
    expect(cur).toBeDefined();
    expect(cur!.price).toBe(24250);
    expect(cur!.entries).toHaveLength(0);
  });

  it("marks the level row itself as current when price sits exactly on a level, without adding a second row", () => {
    const levels = [lvl("POC", "D-1", 24100), lvl("LOW", "D-1", 24000)];
    const rows = buildLadder(levels, 24100);
    expect(rows.filter((r) => r.price === 24100)).toHaveLength(1);
    const row = rows.find((r) => r.price === 24100)!;
    expect(row.isCurrent).toBe(true);
    expect(row.entries).toHaveLength(1);
  });

  it("sorts rows by price descending", () => {
    const levels = [lvl("LOW", "D-1", 24000), lvl("HIGH", "D-1", 24500), lvl("POC", "D-1", 24100)];
    const rows = buildLadder(levels, 24250);
    const prices = rows.map((r) => r.price);
    expect(prices).toEqual([...prices].sort((a, b) => b - a));
  });

  it("ignores non-ladder kinds like IB", () => {
    const levels = [lvl("HIGH", "D-1", 24500), lvl("IB_HIGH", "D-1", 24450)];
    const rows = buildLadder(levels, 24250);
    expect(rows.some((r) => r.price === 24450)).toBe(false);
  });

  it("folds 1H/1D MA values in as their own rows on the same price scale", () => {
    const levels = [lvl("HIGH", "D-1", 24500)];
    const extraLevels = [
      { price: 24300, kind: "MA_50", session: "1H MA" },
      { price: 24100, kind: "MA_200", session: "1D MA" },
    ];
    const rows = buildLadder(levels, 24250, extraLevels);
    const fastRow = rows.find((r) => r.price === 24300);
    expect(fastRow?.entries).toEqual([{ kind: "MA_50", session: "1H MA" }]);
    const slowRow = rows.find((r) => r.price === 24100);
    expect(slowRow?.entries).toEqual([{ kind: "MA_200", session: "1D MA" }]);
  });

  it("folds an M15 7-EMA value in alongside the 1H/1D MAs (owner: \"7EMA 15 min add\")", () => {
    const levels = [lvl("HIGH", "D-1", 24500)];
    const extraLevels = [
      { price: 24300, kind: "MA_50", session: "1H MA" },
      { price: 24100, kind: "MA_200", session: "1D MA" },
      { price: 24210, kind: "EMA_7", session: "M15 EMA" },
    ];
    const rows = buildLadder(levels, 24250, extraLevels);
    const emaRow = rows.find((r) => r.price === 24210);
    expect(emaRow?.entries).toEqual([{ kind: "EMA_7", session: "M15 EMA" }]);
    // all three MA rows coexist as distinct rows, none clobbering another
    expect(rows.filter((r) => r.entries.some((e) => e.session.endsWith("MA") || e.session.endsWith("EMA")))).toHaveLength(3);
  });

  it("merges an MA value with a session level that lands on the same price", () => {
    const levels = [lvl("POC", "D-1", 24300)];
    const extraLevels = [{ price: 24300, kind: "MA_50", session: "1H MA" }];
    const rows = buildLadder(levels, 24250, extraLevels);
    expect(rows.filter((r) => r.price === 24300)).toHaveLength(1);
    const row = rows.find((r) => r.price === 24300)!;
    expect(row.entries).toHaveLength(2);
  });

  it("folds CPR daily/weekly TC/P/BC in as their own rows (owner: \"add cpr daily and weekly\")", () => {
    const levels = [lvl("HIGH", "D-1", 24500)];
    const extraLevels = [
      { price: 24280, kind: "TC", session: "CPR D1" },
      { price: 24260, kind: "P", session: "CPR D1" },
      { price: 24240, kind: "BC", session: "CPR D1" },
      { price: 24350, kind: "TC", session: "CPR W1" },
      { price: 24320, kind: "P", session: "CPR W1" },
      { price: 24290, kind: "BC", session: "CPR W1" },
    ];
    const rows = buildLadder(levels, 24250, extraLevels);
    expect(rows.find((r) => r.price === 24260)?.entries).toEqual([{ kind: "P", session: "CPR D1" }]);
    expect(rows.find((r) => r.price === 24320)?.entries).toEqual([{ kind: "P", session: "CPR W1" }]);
  });

  it("folds Bollinger upper/middle/lower and VWAP in alongside everything else", () => {
    const levels = [lvl("HIGH", "D-1", 24500)];
    const extraLevels = [
      { price: 24400, kind: "UPPER", session: "BB D1" },
      { price: 24250, kind: "MIDDLE", session: "BB D1" },
      { price: 24100, kind: "LOWER", session: "BB D1" },
      { price: 24230, kind: "VWAP", session: "VWAP" },
    ];
    const rows = buildLadder(levels, 24250, extraLevels);
    expect(rows.find((r) => r.price === 24400)?.entries).toEqual([{ kind: "UPPER", session: "BB D1" }]);
    expect(rows.find((r) => r.price === 24230)?.entries).toEqual([{ kind: "VWAP", session: "VWAP" }]);
    // MIDDLE (24250) merges with the current-price row since they land on the same price
    const midRow = rows.find((r) => r.price === 24250)!;
    expect(midRow.isCurrent).toBe(true);
    expect(midRow.entries).toEqual([{ kind: "MIDDLE", session: "BB D1" }]);
  });
});

describe("kindsForSession", () => {
  it("returns only the given session's kind(s) at a row, ignoring the other session", () => {
    const entries = [
      { kind: "LOW", session: "D-1" },
      { kind: "LOW", session: "D-2" },
    ];
    expect(kindsForSession(entries, "D-1")).toEqual(["LOW"]);
    expect(kindsForSession(entries, "D-2")).toEqual(["LOW"]);
  });

  it("returns an empty list when that session has no level at this row", () => {
    const entries = [{ kind: "HIGH", session: "D-1" }];
    expect(kindsForSession(entries, "D-2")).toEqual([]);
  });

  it("returns every kind when two of the same session's kinds coincide at one price", () => {
    const entries = [
      { kind: "HIGH", session: "D-1" },
      { kind: "IB_HIGH", session: "D-1" },
    ];
    expect(kindsForSession(entries, "D-1")).toEqual(["HIGH", "IB HIGH"]);
  });
});
