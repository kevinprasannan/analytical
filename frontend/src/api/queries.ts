/** TanStack Query hooks — one per API resource the UI reads. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { istSessionWindow } from "@/lib/marketClock";
import type {
  PaperAccountOut,
  PaperFillOut,
  PaperLevelsIn,
  PaperOrderIn,
  PaperOrderOut,
  PaperOrderResponse,
  PaperPositionOut,
  PaperRulesIn,
  PaperStatsOut,
  AnalysisRuns,
  AnalysisSeries,
  OrbBacktestParams,
  PayoffRequest,
  PayoffResponse,
  OrbBacktestResponse,
  Applicability,
  AstroStudyResponse,
  MoonLordDayLogResponse,
  MultiTransitStudyResponse,
  TransitDayLogResponse,
  TransitPeriodsResponse,
  TransitStudyResponse,
  BarsResponse,
  CalendarResponse,
  CalendarStatus,
  ConfigPatchResponse,
  ConfigResponse,
  AlmanacParams,
  AlmanacResponse,
  DashaParams,
  DashaResponse,
  MoonDashaParams,
  MoonDashaResponse,
  DayDetailResponse,
  KpTimelineResponse,
  KpLordDayLogResponse,
  DayLogParams,
  DayLogResponse,
  PlanetsDayLogResponse,
  HealthReady,
  InstrumentAnalyses,
  InstrumentCatalog,
  InstrumentCoverage,
  InstrumentCreate,
  InstrumentCreated,
  InstrumentDeleted,
  InstrumentDetail,
  InstrumentSummary,
  MarketBoard,
  MarketProfile,
  MetaVersions,
  OptionChainResponse,
  OptionStrategyResponse,
  IndexConstituentsResponse,
  ConstituentLevelsResponse,
  OiPulseResponse,
  OiMoversResponse,
  OiMoverLtpTraceResponse,
  OiLadderResponse,
  PremiumDecayResponse,
  DailyDigestResponse,
  KeyLevelsResponse,
  CandlesGridResponse,
  GoldenCrossGridResponse,
  FvgGridResponse,
  CrtGridResponse,
  StructureGridResponse,
  GannCyclesResponse,
  GoldDailyResponse,
  FyersAuthExchangeResponse,
  FyersAuthLoginUrlResponse,
  FyersChargeRateModelResponse,
  FyersChargesResponse,
  FyersClosedPositionsResponse,
  FyersMtfFundingLedgerResponse,
  FyersMtfInterestResponse,
  FyersChargesBySymbolResponse,
  FyersManualPair,
  FyersManualTradeLeg,
  FyersOrderPnlLadderResponse,
  FyersPnlResponse,
  FyersPositionDetailResponse,
  FyersPositionsResponse,
  FyersTradeLogResponse,
  GapFadeStudyResponse,
  EventCalendarResponse,
  PivotsResponse,
  DailyDigestParams,
  Page,
  RunDetail,
  RunSummary,
  ScoreDetail,
  ScoreHistory,
  ScoreListItem,
  Timeframe,
} from "./generated/schema";

const k = {
  meta: ["meta"] as const,
  health: ["health", "ready"] as const,
  applicability: ["meta", "applicability"] as const,
  config: ["config"] as const,
  calStatus: ["calendar", "status"] as const,
};

export const useMetaVersions = () =>
  useQuery({ queryKey: k.meta, queryFn: () => api.get<MetaVersions>("/meta/versions") });

export const useHealthReady = (refetchInterval?: number | false) =>
  useQuery({
    queryKey: k.health,
    queryFn: () => api.get<HealthReady>("/health/ready"),
    refetchInterval,
  });

export const useApplicability = () =>
  useQuery({ queryKey: k.applicability, queryFn: () => api.get<Applicability>("/meta/applicability") });

export const useBoard = (refetchInterval?: number | false) =>
  useQuery({
    queryKey: ["board"] as const,
    queryFn: () => api.get<MarketBoard>("/board"),
    refetchInterval,
  });

export const useCalendarStatus = (refetchInterval?: number | false) =>
  useQuery({
    queryKey: k.calStatus,
    queryFn: () => api.get<CalendarStatus>("/calendar/status"),
    refetchInterval,
  });

export const useCalendar = (start: string, end: string) =>
  useQuery({
    queryKey: ["calendar", start, end],
    queryFn: () => api.get<CalendarResponse>("/calendar", { start, end }),
    enabled: !!start && !!end,
  });

// -- scores (watchlist) --------------------------------------------
export interface ScoreFilters {
  timeframe: Timeframe;
  instrument_type?: string;
  label?: string;
  min_confidence?: number;
  sort?: string;
}
export const useScores = (f: ScoreFilters, refetchInterval?: number) =>
  useQuery({
    queryKey: ["scores", f],
    queryFn: () =>
      api.get<Page<ScoreListItem>>("/scores", {
        timeframe: f.timeframe,
        instrument_type: f.instrument_type,
        label: f.label,
        min_confidence: f.min_confidence,
        sort: f.sort ?? "-composite_score",
        limit: 500,
      }),
    refetchInterval,
  });

// -- instruments -------------------------------------------------
export const useInstruments = (params: {
  is_tracked?: boolean;
  instrument_type?: string;
  q?: string;
  sort?: string;
}) =>
  useQuery({
    queryKey: ["instruments", params],
    queryFn: () =>
      api.get<Page<InstrumentSummary>>("/instruments", { ...params, limit: 500 }),
  });

export const useInstrument = (id: number) =>
  useQuery({
    queryKey: ["instrument", id],
    queryFn: () => api.get<InstrumentDetail>(`/instruments/${id}`),
    enabled: Number.isFinite(id),
  });

export const useCoverage = (id: number) =>
  useQuery({
    queryKey: ["instrument", id, "coverage"],
    queryFn: () => api.get<InstrumentCoverage>(`/instruments/${id}/coverage`),
    enabled: Number.isFinite(id),
  });

export const useBars = (id: number, timeframe: Timeframe) =>
  useQuery({
    queryKey: ["instrument", id, "bars", timeframe],
    queryFn: () =>
      api.get<BarsResponse>(`/instruments/${id}/bars`, { timeframe, limit: 200 }),
    enabled: Number.isFinite(id),
  });

export const usePatchInstrument = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: number; is_tracked?: boolean; profile_bin_size?: string }) =>
      api.patch<InstrumentDetail>(`/instruments/${v.id}`, {
        is_tracked: v.is_tracked,
        profile_bin_size: v.profile_bin_size,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["instruments"] });
      qc.invalidateQueries({ queryKey: ["scores"] });
    },
  });
};

export const useInstrumentCatalog = (q: string, instrument_type?: string) =>
  useQuery({
    queryKey: ["catalog", q, instrument_type ?? ""] as const,
    queryFn: () =>
      api.get<InstrumentCatalog>("/instruments/catalog", {
        q,
        instrument_type,
        limit: 20,
      }),
    enabled: q.trim().length >= 2,
    staleTime: 60_000,
  });

export const useCreateInstrument = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: InstrumentCreate) =>
      api.post<InstrumentCreated>("/instruments", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["instruments"] });
      qc.invalidateQueries({ queryKey: ["board"] });
    },
  });
};

export const useDeleteInstrument = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: number; force?: boolean }) =>
      api.del<InstrumentDeleted>(`/instruments/${v.id}`, v.force ? { force: true } : undefined),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["instruments"] });
      qc.invalidateQueries({ queryKey: ["board"] });
      qc.invalidateQueries({ queryKey: ["scores"] });
    },
  });
};

// -- analyses --------------------------------------------------
export const useInstrumentAnalyses = (id: number, timeframe: Timeframe) =>
  useQuery({
    queryKey: ["instrument", id, "analyses", timeframe],
    queryFn: () =>
      api.get<InstrumentAnalyses>(`/instruments/${id}/analyses`, { timeframe }),
    enabled: Number.isFinite(id),
  });

export const useAnalysisSeries = (id: number, key: string, timeframe: Timeframe) =>
  useQuery({
    queryKey: ["instrument", id, "series", key, timeframe],
    queryFn: () =>
      api.get<AnalysisSeries>(`/instruments/${id}/analyses/${key}/series`, { timeframe }),
    enabled: Number.isFinite(id) && !!key,
  });

export const useAnalysisRuns = (id: number, key: string) =>
  useQuery({
    queryKey: ["instrument", id, "analysis-runs", key],
    queryFn: () => api.get<AnalysisRuns>(`/instruments/${id}/analyses/${key}/runs`),
    enabled: Number.isFinite(id) && !!key,
  });

export const useMarketProfile = (id: number, sessionDate?: string) =>
  useQuery({
    queryKey: ["instrument", id, "market-profile", sessionDate ?? "latest"] as const,
    queryFn: () => {
      const qs = sessionDate ? `?session_date=${sessionDate}` : "";
      return api.get<MarketProfile>(`/instruments/${id}/market-profile${qs}`);
    },
    enabled: Number.isFinite(id),
    retry: false,
  });

// -- score detail ------------------------------------------------
export const useScoreDetail = (id: number, timeframe: Timeframe) =>
  useQuery({
    queryKey: ["instrument", id, "score", timeframe],
    queryFn: () => api.get<ScoreDetail>(`/instruments/${id}/score`, { timeframe }),
    enabled: Number.isFinite(id),
    retry: false,
  });

export const useScoreHistory = (id: number, timeframe: Timeframe) =>
  useQuery({
    queryKey: ["instrument", id, "score-history", timeframe],
    queryFn: () =>
      api.get<ScoreHistory>(`/instruments/${id}/score/history`, { timeframe }),
    enabled: Number.isFinite(id),
  });

// -- runs -------------------------------------------------------
export const useRuns = () =>
  useQuery({ queryKey: ["runs"], queryFn: () => api.get<Page<RunSummary>>("/runs", { limit: 100 }) });

export const useRun = (id: number) =>
  useQuery({
    queryKey: ["run", id],
    queryFn: () => api.get<RunDetail>(`/runs/${id}`),
    enabled: Number.isFinite(id),
  });

export const useTriggerRun = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { phases: string[] }) =>
      api.post<RunDetail>("/runs", { trigger: "MANUAL", phases: v.phases }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["runs"] });
      qc.invalidateQueries({ queryKey: ["scores"] });
    },
  });
};

// -- option chain -------------------------------------------
export const useOptionChain = (underlyingId: number, expiry?: string) =>
  useQuery({
    queryKey: ["option-chain", underlyingId, expiry ?? "near"] as const,
    queryFn: () =>
      api.get<OptionChainResponse>(
        `/instruments/${underlyingId}/option-chain${expiry ? `?expiry=${expiry}` : ""}`,
      ),
    // spot + ATM re-derive server-side each poll — the chain follows the money live
    refetchInterval: () => (istSessionWindow() ? 30_000 : false),
    placeholderData: (prev) => prev,
  });

// -- index constituents / weightage (docs/15) -------------
export const useIndexConstituents = (
  indexId: number,
  opts: { effectiveDate?: string; includeBeta?: boolean; lookback?: number; asOfDate?: string } = {},
) =>
  useQuery({
    queryKey: [
      "index-constituents",
      indexId,
      opts.effectiveDate ?? "latest",
      opts.includeBeta ?? false,
      opts.lookback ?? 60,
      opts.asOfDate ?? "live",
    ] as const,
    queryFn: () => {
      const qs = new URLSearchParams();
      if (opts.effectiveDate) qs.set("effective_date", opts.effectiveDate);
      if (opts.includeBeta) qs.set("include_beta", "true");
      if (opts.lookback) qs.set("lookback", String(opts.lookback));
      if (opts.asOfDate) qs.set("as_of_date", opts.asOfDate);
      const q = qs.toString();
      return api.get<IndexConstituentsResponse>(
        `/instruments/${indexId}/constituents${q ? `?${q}` : ""}`,
      );
    },
    refetchInterval: () => (opts.asOfDate ? false : istSessionWindow() ? 60_000 : false),
  });

// -- top-N constituents: levels + indicators (docs/07 §4.20) --
// heavy (live provider fetch per name) — enable only when the section is shown
export const useConstituentLevels = (indexId: number, n: number, enabled: boolean) =>
  useQuery({
    queryKey: ["constituent-levels", indexId, n] as const,
    queryFn: () =>
      api.get<ConstituentLevelsResponse>(`/instruments/${indexId}/constituents/levels`, { n }),
    enabled,
    staleTime: 5 * 60_000,
    refetchInterval: () => (istSessionWindow() ? 5 * 60_000 : false),
    retry: false,
  });

// -- opening-range breakout backtest (docs/16) ------------
export const useOrbBacktest = (
  indexId: number,
  params: OrbBacktestParams,
  enabled: boolean,
) =>
  useQuery({
    queryKey: ["orb-backtest", indexId, params] as const,
    queryFn: () => {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v != null && v !== "") qs.set(k, String(v));
      });
      const q = qs.toString();
      return api.get<OrbBacktestResponse>(
        `/instruments/${indexId}/backtest/orb${q ? `?${q}` : ""}`,
      );
    },
    enabled,
    staleTime: 5 * 60_000,
  });

// -- OI-based option-strategy suggestions ------------------
export const useOptionStrategies = (underlyingId: number, expiry?: string) =>
  useQuery({
    queryKey: ["option-strategies", underlyingId, expiry ?? "near"] as const,
    queryFn: () =>
      api.get<OptionStrategyResponse>(
        `/instruments/${underlyingId}/option-strategies${expiry ? `?expiry=${expiry}` : ""}`,
      ),
    refetchInterval: () => (istSessionWindow() ? 60_000 : false),
  });

// -- manual strategy builder payoff (docs/05 §11.7) ----------
// POST but read-only: stateless, nothing is stored or ordered. Re-runs every 30 s in
// session so the mark-to-market follows live LTPs.
export const useStrategyPayoff = (underlyingId: number, req: PayoffRequest | null) =>
  useQuery({
    queryKey: ["strategy-payoff", underlyingId, JSON.stringify(req)] as const,
    queryFn: () =>
      api.post<PayoffResponse>(`/instruments/${underlyingId}/option-strategies/payoff`, req),
    enabled: req !== null && req.legs.length > 0,
    refetchInterval: () => (istSessionWindow() ? 30_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- gold / USD-INR day-wise table (docs/07 §4.28) --------------
export const useGoldDaily = (opts: {
  start?: string;
  end?: string;
  sort?: string;
  limit?: number;
  offset?: number;
}) => {
  const sort = opts.sort ?? "-d";
  const limit = opts.limit ?? 50;
  const offset = opts.offset ?? 0;
  return useQuery({
    queryKey: ["gold-daily", opts.start ?? "", opts.end ?? "", sort, limit, offset] as const,
    queryFn: () =>
      api.get<GoldDailyResponse>("/gold/daily", {
        start: opts.start || undefined,
        end: opts.end || undefined,
        sort,
        limit,
        offset,
      }),
    placeholderData: (prev) => prev,
  });
};

// -- Fyers charges / MTF interest (docs/17, owner 2026-10-24) ----------
// Read-only reporting over the owner's own Fyers account — charges + MTF
// interest only, synced manually via `analytical-fyers sync` (the worker
// never touches this).
export const useFyersCharges = (opts: {
  start?: string;
  end?: string;
  groupBy?: "day" | "month";
  // owner — "need a filter equity and FNO"
  segment?: "all" | "equity" | "fno";
}) => {
  const groupBy = opts.groupBy ?? "day";
  const segment = opts.segment ?? "all";
  return useQuery({
    queryKey: ["fyers-charges", opts.start ?? "", opts.end ?? "", groupBy, segment] as const,
    queryFn: () =>
      api.get<FyersChargesResponse>("/fyers/charges", {
        start: opts.start || undefined,
        end: opts.end || undefined,
        group_by: groupBy,
        segment,
      }),
    placeholderData: (prev) => prev,
  });
};

export const useFyersMtfInterest = (opts: { start?: string; end?: string }) =>
  useQuery({
    queryKey: ["fyers-mtf-interest", opts.start ?? "", opts.end ?? ""] as const,
    queryFn: () =>
      api.get<FyersMtfInterestResponse>("/fyers/mtf-interest", {
        start: opts.start || undefined,
        end: opts.end || undefined,
      }),
    placeholderData: (prev) => prev,
  });

// owner 2026-10-26, pasting a real day-by-day "Funding added / (reversed)
// / Estimated cumulative funding / Daily interest / Cumulative interest"
// table: built from Fyers' own already-posted MTF funding/reversal
// ledger rows — account-wide (the ledger has no per-symbol field), not
// the per-order FIFO interest reconstruction used elsewhere on this page.
// Updated 2026-10-27 once the owner pasted Fyers' own real MTF interest
// slab-rate article: no more flat rate input — each day's rate now comes
// from Fyers' own published slab table, applied to the real ledger
// balance scaled by fundedPct.
export const useFyersMtfFundingLedger = (opts: {
  start?: string;
  end?: string;
  fundedPct?: number;
}) => {
  const fundedPct = opts.fundedPct ?? 72.5;
  return useQuery({
    queryKey: ["fyers-mtf-funding-ledger", opts.start ?? "", opts.end ?? "", fundedPct] as const,
    queryFn: () =>
      api.get<FyersMtfFundingLedgerResponse>("/fyers/mtf-funding-ledger", {
        start: opts.start || undefined,
        end: opts.end || undefined,
        funded_pct: fundedPct,
      }),
    placeholderData: (prev) => prev,
  });
};

export const useFyersChargesBySymbol = (opts: {
  start?: string;
  end?: string;
  segment?: "all" | "equity" | "fno";
}) => {
  const segment = opts.segment ?? "all";
  return useQuery({
    queryKey: ["fyers-charges-by-symbol", opts.start ?? "", opts.end ?? "", segment] as const,
    queryFn: () =>
      api.get<FyersChargesBySymbolResponse>("/fyers/charges/by-symbol", {
        start: opts.start || undefined,
        end: opts.end || undefined,
        segment,
      }),
    placeholderData: (prev) => prev,
  });
};

// owner 2026-10-24 — "add P/L and daya wise and stock wise" (a deliberate
// reversal of this module's original "Charges and MTF charges only"
// scope, recorded as such). Reads Fyers' own already-computed realised
// P&L, not re-derived from raw trades.
export const useFyersPnl = (opts: {
  start?: string;
  end?: string;
  groupBy?: "day" | "symbol";
  segment?: "all" | "equity" | "fno";
}) => {
  const groupBy = opts.groupBy ?? "day";
  const segment = opts.segment ?? "all";
  return useQuery({
    queryKey: ["fyers-pnl", opts.start ?? "", opts.end ?? "", groupBy, segment] as const,
    queryFn: () =>
      api.get<FyersPnlResponse>("/fyers/pnl", {
        start: opts.start || undefined,
        end: opts.end || undefined,
        group_by: groupBy,
        segment,
      }),
    placeholderData: (prev) => prev,
  });
};

// owner 2026-10-24 — "P&L need equity wise ... need to show exact break
// even to get profit after mtf and charges ... every day count changes
// p/l and broker fee". **Live** — not synced/persisted; fetches current
// open positions fresh from Fyers on every call. interestRatePct is
// user-editable (default 16.49% p.a.) since Fyers exposes neither the
// exact MTF-borrowed amount per position nor real-time unposted interest.
export const useFyersPositions = (opts: { interestRatePct?: number; fundedPct?: number }) => {
  const interestRatePct = opts.interestRatePct ?? 16.49;
  const fundedPct = opts.fundedPct ?? 70;
  return useQuery({
    queryKey: ["fyers-positions", interestRatePct, fundedPct] as const,
    queryFn: () =>
      api.get<FyersPositionsResponse>("/fyers/positions", {
        interest_rate_pct: interestRatePct,
        funded_pct: fundedPct,
      }),
    placeholderData: (prev) => prev,
  });
};

// owner 2026-10-27 — "Open positions — breakeven after MTF & charges / add
// closed also": every symbol with synced trade history Fyers' live
// Positions call no longer reports as open.
export const useFyersClosedPositions = (opts: { interestRatePct?: number; fundedPct?: number }) => {
  const interestRatePct = opts.interestRatePct ?? 16.49;
  const fundedPct = opts.fundedPct ?? 70;
  return useQuery({
    queryKey: ["fyers-closed-positions", interestRatePct, fundedPct] as const,
    queryFn: () =>
      api.get<FyersClosedPositionsResponse>("/fyers/positions/closed", {
        interest_rate_pct: interestRatePct,
        funded_pct: fundedPct,
      }),
    placeholderData: (prev) => prev,
  });
};

// owner 2026-10-24 — "I WANT EACH BUY NEED TO SHOW SELL ALSO NEED TO SHOW
// WHEN DRAG DOP ITS MATCH WITH THAT": the raw chronological trade log, not
// Fyers' own FIFO lot-matching (not exposed) — every trade in order.
export const useFyersTradeLog = (opts: {
  start?: string;
  end?: string;
  symbol?: string;
  segment?: "all" | "equity" | "fno";
  enabled?: boolean;
}) => {
  const segment = opts.segment ?? "all";
  return useQuery({
    queryKey: [
      "fyers-trade-log",
      opts.start ?? "",
      opts.end ?? "",
      opts.symbol ?? "",
      segment,
    ] as const,
    queryFn: () =>
      api.get<FyersTradeLogResponse>("/fyers/trades", {
        start: opts.start || undefined,
        end: opts.end || undefined,
        symbol: opts.symbol || undefined,
        segment,
      }),
    enabled: opts.enabled ?? true,
    placeholderData: (prev) => prev,
  });
};

// owner 2026-10-24 — "pAY OFF GRAph AND EXECUTION CHARGES AND INTEREST
// BREAKUP NEEDED": the click-through detail behind one open position — a
// payoff table ladder (decision 11 bars charts), real charge components,
// and a day-by-day MTF interest accrual ladder. Fetched only once a
// position is actually clicked (``enabled``).
export const useFyersPositionDetail = (opts: {
  symbol?: string;
  interestRatePct?: number;
  fundedPct?: number;
  enabled?: boolean;
}) => {
  const interestRatePct = opts.interestRatePct ?? 16.49;
  const fundedPct = opts.fundedPct ?? 70;
  return useQuery({
    queryKey: ["fyers-position-detail", opts.symbol ?? "", interestRatePct, fundedPct] as const,
    queryFn: () =>
      api.get<FyersPositionDetailResponse>("/fyers/positions/detail", {
        symbol: opts.symbol,
        interest_rate_pct: interestRatePct,
        funded_pct: fundedPct,
      }),
    enabled: (opts.enabled ?? true) && !!opts.symbol,
    placeholderData: (prev) => prev,
  });
};

// owner 2026-10-30 — "no need to set one stock its common Buy Sell Partly
// if i sell 100 quantity 1 rupee means 20 20 Chages Dp charges 14 and STT
// will be dybnamic like i need a break up": this account's own observed
// charge rate, broken into every real named component Fyers charges — not
// scoped to a symbol, since the fee structure is the same for every equity
// symbol in a segment. Every estimate (buy/sell breakdown, qty ladder,
// split-vs-single compare) is computed client-side from this one model via
// estimateFyersOrderCharge below — no second endpoint needed, since every
// value-proportional component is linear in trade value.
export const useFyersChargeRateModel = (opts: { segment?: "equity" | "fno"; enabled?: boolean }) => {
  const segment = opts.segment ?? "equity";
  return useQuery({
    queryKey: ["fyers-charge-rate-model", segment] as const,
    queryFn: () => api.get<FyersChargeRateModelResponse>("/fyers/charges/rate-model", { segment }),
    enabled: opts.enabled ?? true,
    placeholderData: (prev) => prev,
  });
};

/** Mirrors the backend's own `estimate_order_charge` exactly — one
 * hypothetical order at this account's observed rate model, broken into
 * every real named component. `dpCharge` is caller-supplied (Fyers posts DP
 * charges on a settlement lag that doesn't reduce to one clean formula from
 * this account's own history — see `charges.py`'s module comment) and only
 * ever applied on a SELL; stamp duty only ever applies on a BUY (both by
 * rule). GST = 18% of (brokerage + transaction charges), confirmed real
 * formula, not its own rate — which means an extra order also costs 18% of
 * one more brokerage fee in GST, not just the brokerage itself. */
export function estimateFyersOrderCharge(
  qty: number,
  price: number,
  side: "BUY" | "SELL",
  model: Pick<
    FyersChargeRateModelResponse,
    | "per_order_fee"
    | "transaction_charges_rate_pct"
    | "stt_rate_pct"
    | "stamp_duty_rate_pct"
    | "sebi_toc_rate_pct"
    | "ipft_rate_pct"
    | "gst_rate_pct"
  >,
  dpCharge = 0,
) {
  const tradeValue = qty * price;
  const transactionCharges = (tradeValue * model.transaction_charges_rate_pct) / 100;
  const stt = (tradeValue * model.stt_rate_pct) / 100;
  const stampDuty = side === "BUY" ? (tradeValue * model.stamp_duty_rate_pct) / 100 : 0;
  const sebiToc = (tradeValue * model.sebi_toc_rate_pct) / 100;
  const ipft = (tradeValue * model.ipft_rate_pct) / 100;
  const gst = ((model.per_order_fee + transactionCharges) * model.gst_rate_pct) / 100;
  const appliedDp = side === "SELL" ? dpCharge : 0;
  const totalCharge =
    model.per_order_fee + appliedDp + transactionCharges + gst + stt + stampDuty + sebiToc + ipft;
  return {
    side,
    qty,
    price,
    tradeValue,
    brokerage: model.per_order_fee,
    dpCharge: appliedDp,
    transactionCharges,
    gst,
    stt,
    stampDuty,
    sebiToc,
    ipft,
    totalCharge,
  };
}

// owner 2026-10-26 — pasted a mock table asking for Buy/Sell charges, MTF
// charges, MTF interest, P/L and unrealised all attributed per order. A
// new dedicated view (per AskUserQuestion) — FIFO-matched against the
// symbol's own order history (our own reconstruction, not Fyers' own).
// owner 2026-10-26 — "Today sold tata stell not reflecting" then "yes
// then only average will work out": Fyers' own Trade History report
// lags real fills by up to a day (confirmed live). manualTrades lets a
// not-yet-posted trade still participate in FIFO matching for this one
// read — nothing is persisted server-side, so the caller (FyersCharges,
// via localStorage) has to keep supplying it every time.
// owner 2026-10-26 — pasting the ladder's own real output: "i want to pair
// this 71.07-72.02 to match": manualPairs overrides the default oldest-
// lot-first FIFO match for one or more sell orders, pinning each to a
// specific buy order instead — also stateless, re-supplied every read.
export const useFyersOrderPnlLadder = (opts: {
  symbol?: string;
  interestRatePct?: number;
  fundedPct?: number;
  manualTrades?: FyersManualTradeLeg[];
  manualPairs?: FyersManualPair[];
  enabled?: boolean;
}) => {
  const interestRatePct = opts.interestRatePct ?? 16.49;
  const fundedPct = opts.fundedPct ?? 70;
  const manualTrades = opts.manualTrades ?? [];
  const manualPairs = opts.manualPairs ?? [];
  return useQuery({
    queryKey: [
      "fyers-order-pnl-ladder",
      opts.symbol ?? "",
      interestRatePct,
      fundedPct,
      manualTrades,
      manualPairs,
    ] as const,
    queryFn: () =>
      api.post<FyersOrderPnlLadderResponse>("/fyers/positions/order-pnl", {
        symbol: opts.symbol,
        interest_rate_pct: interestRatePct,
        funded_pct: fundedPct,
        manual_trades: manualTrades,
        manual_pairs: manualPairs,
      }),
    enabled: (opts.enabled ?? true) && !!opts.symbol,
    placeholderData: (prev) => prev,
  });
};

// owner, after three real consecutive "invalid auth code" rejections on a
// manual copy-paste login: Fyers' one-time auth code is almost certainly
// consumed well inside the time a human needs to copy a URL out of a
// browser and paste it into chat. Not a cached query — a one-shot,
// fire-once side effect called directly from Dashboard's own mount effect
// (the registered OAuth redirect target), not through useQuery/useMutation,
// since there is nothing here worth caching or retrying automatically.
export const exchangeFyersAuthCode = (authCode: string) =>
  api.post<FyersAuthExchangeResponse>("/fyers/auth/exchange", { auth_code: authCode });

// owner — "can u display link fyers url instead of error mssage": every
// Fyers panel's error display can offer a direct login link the instant
// the token's expired, instead of just printing the raw error text.
// `enabled` lets a caller (ProblemError) only fetch this when the error it's
// rendering actually is the Fyers-token-expired one — a long staleTime since
// the URL only changes if client_id/redirect_uri/base_url themselves change.
export const useFyersLoginUrl = (opts?: { enabled?: boolean }) =>
  useQuery({
    queryKey: ["fyers-auth-login-url"] as const,
    queryFn: () => api.get<FyersAuthLoginUrlResponse>("/fyers/auth/login-url"),
    enabled: opts?.enabled ?? true,
    staleTime: 60 * 60 * 1000,
    retry: false,
  });

// -- OI pulse (trending OI) --------------------------------
export const useOiPulse = (
  underlyingId: number,
  opts: { expiry?: string; traceUp?: number; traceDown?: number } = {},
) =>
  useQuery({
    queryKey: [
      "oi-pulse",
      underlyingId,
      opts.expiry ?? "near",
      opts.traceUp ?? "all",
      opts.traceDown ?? "all",
    ] as const,
    queryFn: () => {
      const qs = new URLSearchParams();
      if (opts.expiry) qs.set("expiry", opts.expiry);
      if (opts.traceUp != null) qs.set("trace_up", String(opts.traceUp));
      if (opts.traceDown != null) qs.set("trace_down", String(opts.traceDown));
      const q = qs.toString();
      return api.get<OiPulseResponse>(
        `/instruments/${underlyingId}/oi-pulse${q ? `?${q}` : ""}`,
      );
    },
    // only during session hours (~15:40 IST cutoff) — after that the pulse is fixed
    refetchInterval: () => (istSessionWindow() ? 60_000 : false),
  });

// -- big OI movement, options only (docs/05 §11.4) --------
export const useOiMovers = (
  underlyingId: number,
  opts: { top?: number; timeBand?: number; moneyness?: string[] } = {},
) =>
  useQuery({
    queryKey: [
      "oi-movers",
      underlyingId,
      opts.top ?? 15,
      opts.timeBand ?? 15,
      [...(opts.moneyness ?? [])].sort().join(","),
    ] as const,
    queryFn: () => {
      const qs = new URLSearchParams({ top: String(opts.top ?? 15), time_band: String(opts.timeBand ?? 15) });
      (opts.moneyness ?? []).forEach((m) => qs.append("moneyness", m));
      return api.get<OiMoversResponse>(`/instruments/${underlyingId}/oi-movers?${qs}`);
    },
    refetchInterval: () => (istSessionWindow() ? 45_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- one strike's session LTP next to the underlying's LTP (docs/05 §11.4) --
export const useOiMoverLtpTrace = (
  underlyingId: number,
  strike: number | null,
  optionType: "CE" | "PE" | null,
) =>
  useQuery({
    queryKey: ["oi-mover-ltp-trace", underlyingId, strike, optionType] as const,
    queryFn: () => {
      const qs = new URLSearchParams({ strike: String(strike), option_type: String(optionType) });
      return api.get<OiMoverLtpTraceResponse>(
        `/instruments/${underlyingId}/oi-movers/ltp-trace?${qs}`,
      );
    },
    enabled: strike != null && optionType != null,
    refetchInterval: () => (istSessionWindow() ? 45_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- strike-by-time CE|strike|PE OI-change ladder (docs/05 §11.4) --
export const useOiLadder = (
  underlyingId: number,
  opts: {
    marks?: number;
    stepMin?: number;
    windowUp?: number;
    windowDown?: number;
    // an explicit HH:MM (IST) window into today's session — owner 2026-09-29:
    // "need to set from and to time because track old today"; given together
    // or not at all, and replace the default "marks recent columns" anchor
    fromTime?: string;
    toTime?: string;
  } = {},
) =>
  useQuery({
    queryKey: [
      "oi-ladder",
      underlyingId,
      opts.marks ?? 3,
      opts.stepMin ?? 1,
      opts.windowUp ?? 6,
      opts.windowDown ?? 6,
      opts.fromTime ?? "",
      opts.toTime ?? "",
    ] as const,
    queryFn: () => {
      const qs = new URLSearchParams({
        marks: String(opts.marks ?? 3),
        step_min: String(opts.stepMin ?? 1),
        window_up: String(opts.windowUp ?? 6),
        window_down: String(opts.windowDown ?? 6),
      });
      if (opts.fromTime && opts.toTime) {
        qs.set("from_time", opts.fromTime);
        qs.set("to_time", opts.toTime);
      }
      return api.get<OiLadderResponse>(`/instruments/${underlyingId}/oi-ladder?${qs}`);
    },
    // a fixed from/to window into today doesn't need to keep polling — only the
    // default "recent marks ending now" mode benefits from a live re-fetch
    refetchInterval: () =>
      opts.fromTime && opts.toTime ? false : istSessionWindow() ? 45_000 : false,
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- premium decay: theta vs. the session's actual move (docs/05 §11.6) --
export const usePremiumDecay = (underlyingId: number, opts: { expiry?: string } = {}) =>
  useQuery({
    queryKey: ["premium-decay", underlyingId, opts.expiry ?? "near"] as const,
    queryFn: () => {
      const qs = new URLSearchParams();
      if (opts.expiry) qs.set("expiry", opts.expiry);
      const q = qs.toString();
      return api.get<PremiumDecayResponse>(
        `/instruments/${underlyingId}/premium-decay${q ? `?${q}` : ""}`,
      );
    },
    refetchInterval: () => (istSessionWindow() ? 45_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- daily digest (OHLC + PDH/PDL break + day profile) -----
export const useDailyDigest = (instrumentId: number, params: DailyDigestParams = {}) =>
  useQuery({
    queryKey: ["daily-digest", instrumentId, params] as const,
    queryFn: () =>
      api.get<DailyDigestResponse>(`/instruments/${instrumentId}/daily-digest`, { ...params }),
    placeholderData: (prev) => prev,
  });

// -- key levels (docs/05 §10.12) --------------------------------
export const useKeyLevels = (instrumentId: number) =>
  useQuery({
    queryKey: ["key-levels", instrumentId] as const,
    queryFn: () => api.get<KeyLevelsResponse>(`/instruments/${instrumentId}/key-levels`),
    refetchInterval: () => (istSessionWindow() ? 60_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- multi-timeframe candle grid (docs/05 §9b) -----------------
export const useCandlesGrid = (instrumentId: number, limit = 5) =>
  useQuery({
    queryKey: ["candles-grid", instrumentId, limit] as const,
    queryFn: () =>
      api.get<CandlesGridResponse>(`/instruments/${instrumentId}/candles-grid`, { limit }),
    refetchInterval: () => (istSessionWindow() ? 60_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- Golden Cross per timeframe (docs/05 §7) -------------------
export const useGoldenCrossGrid = (instrumentId: number) =>
  useQuery({
    queryKey: ["golden-cross-grid", instrumentId] as const,
    queryFn: () =>
      api.get<GoldenCrossGridResponse>(`/instruments/${instrumentId}/golden-cross-grid`),
    refetchInterval: () => (istSessionWindow() ? 60_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- ICT swing Fair Value Gaps per timeframe (docs/05 §9c) -----
export const useFvgGrid = (instrumentId: number) =>
  useQuery({
    queryKey: ["fvg-grid", instrumentId] as const,
    queryFn: () => api.get<FvgGridResponse>(`/instruments/${instrumentId}/fvg-grid`),
    refetchInterval: () => (istSessionWindow() ? 60_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- Gann time cycles (docs/05 §9e) — D1-derived, no intraday refetch -----
export const useGannCycles = (instrumentId: number) =>
  useQuery({
    queryKey: ["gann-cycles", instrumentId] as const,
    queryFn: () => api.get<GannCyclesResponse>(`/instruments/${instrumentId}/gann-cycles`),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- Gap-fade streak study (docs/05 §9f) — full history, no intraday refetch --
export type GapFadeStudyParams = {
  gap_up_min_pct?: number;
  chg_down_max_pct?: number;
  gap_down_max_pct?: number;
  chg_up_min_pct?: number;
  box_days?: number;
  breakout_buffer_pct?: number;
  max_breakout_search_days?: number;
};
export const useGapFadeStudy = (instrumentId: number, params: GapFadeStudyParams = {}) =>
  useQuery({
    queryKey: ["gap-fade-study", instrumentId, params] as const,
    queryFn: () =>
      api.get<GapFadeStudyResponse>(`/instruments/${instrumentId}/gap-fade-study`, { ...params }),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- Economic event calendar (docs/05 §9g) — full history, no intraday refetch --
export const useEventCalendar = (instrumentId: number) =>
  useQuery({
    queryKey: ["event-calendar", instrumentId] as const,
    queryFn: () => api.get<EventCalendarResponse>(`/instruments/${instrumentId}/event-calendar`),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- Candle Range Theory per timeframe (docs/05 §9d) -----
export const useCrtGrid = (instrumentId: number) =>
  useQuery({
    queryKey: ["crt-grid", instrumentId] as const,
    queryFn: () => api.get<CrtGridResponse>(`/instruments/${instrumentId}/crt-grid`),
    refetchInterval: () => (istSessionWindow() ? 60_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- Market structure: HH/HL/LH/LL + COC/COS per timeframe (docs/05 §9h) -----
export const useStructureGrid = (instrumentId: number) =>
  useQuery({
    queryKey: ["structure-grid", instrumentId] as const,
    queryFn: () => api.get<StructureGridResponse>(`/instruments/${instrumentId}/structure-grid`),
    refetchInterval: () => (istSessionWindow() ? 60_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- CPR + classic pivots, daily/weekly/monthly (docs/05 §10.13) --
export const usePivots = (
  instrumentId: number,
  opts: { dailyOn?: string; dailyYears?: number } = {},
) =>
  useQuery({
    queryKey: ["pivots", instrumentId, opts.dailyOn ?? null, opts.dailyYears ?? null] as const,
    queryFn: () =>
      api.get<PivotsResponse>(`/instruments/${instrumentId}/pivots`, {
        ...(opts.dailyOn ? { daily_on: opts.dailyOn, daily_years: opts.dailyYears ?? 20 } : {}),
      }),
    refetchInterval: () => (istSessionWindow() ? 60_000 : false),
    placeholderData: (prev) => prev,
    retry: false,
  });

// -- astro x market study -----------------------------------
export const useAstroStudy = (opts: { underlying?: string; start?: string; end?: string } = {}) => {
  const underlying = opts.underlying ?? "NIFTY-INDEX";
  return useQuery({
    queryKey: ["astro-study", underlying, opts.start ?? "", opts.end ?? ""] as const,
    queryFn: () =>
      api.get<AstroStudyResponse>("/astro/study", {
        underlying,
        start: opts.start,
        end: opts.end,
      }),
  });
};

// -- astro planet-transit x market study (owner: "select Planet ... select
// place rasi select or natchatiram select based tat period day by market
// change need") --
export const useAstroTransitStudy = (opts: {
  body: string | null;
  rashi?: string;
  nakshatra?: string;
  retrograde?: boolean;
  underlying?: string;
}) => {
  const underlying = opts.underlying ?? "NIFTY-INDEX";
  return useQuery({
    queryKey: [
      "astro-transit-study",
      opts.body ?? "",
      opts.rashi ?? "",
      opts.nakshatra ?? "",
      opts.retrograde ?? "",
      underlying,
    ] as const,
    queryFn: () =>
      api.get<TransitStudyResponse>("/astro/transit-study", {
        body: opts.body,
        rashi: opts.rashi,
        nakshatra: opts.nakshatra,
        retrograde: opts.retrograde,
        underlying,
      }),
    enabled: opts.body != null,
    placeholderData: (prev) => prev,
    retry: false,
  });
};

// -- astro planet-transit day log (owner: "i m not able to seen i need day
// log like planet transit") — same filters as useAstroTransitStudy, but a
// full sortable/paginated day-by-day list, usable with no filter at all --
export const useAstroTransitDays = (opts: {
  body: string | null;
  rashi?: string;
  nakshatra?: string;
  retrograde?: boolean;
  start?: string;
  end?: string;
  sort?: string;
  limit?: number;
  offset?: number;
  underlying?: string;
  enabled?: boolean;
}) => {
  const underlying = opts.underlying ?? "NIFTY-INDEX";
  const sort = opts.sort ?? "-ret";
  const limit = opts.limit ?? 50;
  const offset = opts.offset ?? 0;
  return useQuery({
    queryKey: [
      "astro-transit-days",
      opts.body ?? "",
      opts.rashi ?? "",
      opts.nakshatra ?? "",
      opts.retrograde ?? "",
      opts.start ?? "",
      opts.end ?? "",
      sort,
      limit,
      offset,
      underlying,
    ] as const,
    queryFn: () =>
      api.get<TransitDayLogResponse>("/astro/transit-study/days", {
        body: opts.body,
        rashi: opts.rashi,
        nakshatra: opts.nakshatra,
        retrograde: opts.retrograde,
        start: opts.start,
        end: opts.end,
        sort,
        limit,
        offset,
        underlying,
      }),
    enabled: opts.body != null && opts.enabled !== false,
    placeholderData: (prev) => prev,
    retry: false,
  });
};

// -- Moon nakshatra-lord day log (owner: "Moon, Moon Nakshatra, Moon Nakshatra
// lord, [lord's] current place and market that day value ... retro also need
// and power like neesam utcham") --------------------------------------------
export const useAstroMoonLordDays = (opts: {
  lord?: string;
  moonRashi?: string;
  moonNakshatra?: string;
  lordRashi?: string;
  lordRetrograde?: boolean;
  lordDignity?: string;
  relation?: number;
  start?: string;
  end?: string;
  sort?: string;
  limit?: number;
  offset?: number;
  underlying?: string;
}) => {
  const underlying = opts.underlying ?? "NIFTY-INDEX";
  const sort = opts.sort ?? "-ret";
  const limit = opts.limit ?? 50;
  const offset = opts.offset ?? 0;
  return useQuery({
    queryKey: [
      "astro-moon-lord-days",
      opts.lord ?? "",
      opts.moonRashi ?? "",
      opts.moonNakshatra ?? "",
      opts.lordRashi ?? "",
      opts.lordRetrograde ?? "",
      opts.lordDignity ?? "",
      opts.relation ?? "",
      opts.start ?? "",
      opts.end ?? "",
      sort,
      limit,
      offset,
      underlying,
    ] as const,
    queryFn: () =>
      api.get<MoonLordDayLogResponse>("/astro/moon-lord/days", {
        lord: opts.lord,
        moon_rashi: opts.moonRashi,
        moon_nakshatra: opts.moonNakshatra,
        lord_rashi: opts.lordRashi,
        lord_retrograde: opts.lordRetrograde,
        lord_dignity: opts.lordDignity,
        relation: opts.relation,
        start: opts.start,
        end: opts.end,
        sort,
        limit,
        offset,
        underlying,
      }),
    placeholderData: (prev) => prev,
    retry: false,
  });
};

export type MultiTransitLegInput = {
  body: string;
  rashi?: string;
  nakshatra?: string;
  retrograde?: boolean;
};

// -- astro multi-planet transit day log (owner: "planet rasi naksathiram
// retrogate like need to add more filter default any anny like ..
// example saturn meenam rahu kumbam like") — AND-intersection across N
// grahas, each its own rasi/nakshatra/motion filter --
export const useAstroTransitMulti = (opts: {
  legs: MultiTransitLegInput[];
  start?: string;
  end?: string;
  sort?: string;
  limit?: number;
  offset?: number;
  underlying?: string;
  enabled?: boolean;
}) => {
  const underlying = opts.underlying ?? "NIFTY-INDEX";
  const sort = opts.sort ?? "-ret";
  const limit = opts.limit ?? 50;
  const offset = opts.offset ?? 0;
  const legsJson = JSON.stringify(opts.legs);
  return useQuery({
    queryKey: [
      "astro-transit-multi",
      legsJson,
      opts.start ?? "",
      opts.end ?? "",
      sort,
      limit,
      offset,
      underlying,
    ] as const,
    queryFn: () =>
      api.get<MultiTransitStudyResponse>("/astro/transit-study/multi", {
        legs: legsJson,
        start: opts.start,
        end: opts.end,
        sort,
        limit,
        offset,
        underlying,
      }),
    enabled: opts.legs.length > 0 && opts.enabled !== false,
    placeholderData: (prev) => prev,
    retry: false,
  });
};

// -- astro planet-transit nakshatra periods (owner: "i need aggregate the
// continuos period like select planet natchatram example planet if
// select natcharam group by day1 to day70 low high needed group by
// natchatram their low and high if retrogate is there add also that
// period low and high needed") — contiguous nakshatra-stay periods with
// market low/high per period, retrograde sub-periods broken out --
export const useAstroTransitPeriods = (opts: {
  body: string | null;
  nakshatra?: string;
  rashi?: string;
  pada?: number;
  groupBy?: string;
  sort?: string;
  limit?: number;
  offset?: number;
  underlying?: string;
}) => {
  const underlying = opts.underlying ?? "NIFTY-INDEX";
  const groupBy = opts.groupBy ?? "nakshatra";
  const sort = opts.sort ?? "-start";
  const limit = opts.limit ?? 50;
  const offset = opts.offset ?? 0;
  return useQuery({
    queryKey: [
      "astro-transit-periods",
      opts.body ?? "",
      opts.nakshatra ?? "",
      opts.rashi ?? "",
      opts.pada ?? "",
      groupBy,
      sort,
      limit,
      offset,
      underlying,
    ] as const,
    queryFn: () =>
      api.get<TransitPeriodsResponse>("/astro/transit-study/periods", {
        body: opts.body,
        nakshatra: opts.nakshatra,
        rashi: opts.rashi,
        pada: opts.pada,
        group_by: groupBy,
        sort,
        limit,
        offset,
        underlying,
      }),
    enabled: opts.body != null,
    placeholderData: (prev) => prev,
    retry: false,
  });
};

export const useAstroDays = (params: DayLogParams) =>
  useQuery({
    queryKey: ["astro-days", params] as const,
    queryFn: () => api.get<DayLogResponse>("/astro/days", { ...params }),
    placeholderData: (prev) => prev, // keep the last page visible while the next loads
  });

export const useAstroPlanetsDays = (opts: {
  underlying?: string;
  start?: string;
  end?: string;
  // owner — "Moon askathra based and their naksatra place based": the
  // Moon's own nakshatra, and separately its nakshatra-lord's own current
  // rashi ("place") — docs/13 §5.2a.
  moonNakshatra?: string;
  moonNaklordRashi?: string;
  sort?: string;
  limit?: number;
  offset?: number;
} = {}) => {
  const underlying = opts.underlying ?? "NIFTY-INDEX";
  const sort = opts.sort ?? "-ret";
  const limit = opts.limit ?? 50;
  const offset = opts.offset ?? 0;
  return useQuery({
    queryKey: [
      "astro-planets-days",
      opts.start ?? "",
      opts.end ?? "",
      opts.moonNakshatra ?? "",
      opts.moonNaklordRashi ?? "",
      sort,
      limit,
      offset,
      underlying,
    ] as const,
    queryFn: () =>
      api.get<PlanetsDayLogResponse>("/astro/planets/days", {
        start: opts.start,
        end: opts.end,
        moon_nakshatra: opts.moonNakshatra,
        moon_naklord_rashi: opts.moonNaklordRashi,
        sort,
        limit,
        offset,
        underlying,
      }),
    placeholderData: (prev) => prev,
  });
};

export const useAstroAlmanac = (params: AlmanacParams) =>
  useQuery({
    queryKey: ["astro-almanac", params] as const,
    queryFn: () => api.get<AlmanacResponse>("/astro/almanac", { ...params }),
    placeholderData: (prev) => prev,
  });

export const useAstroDasha = (params: DashaParams = {}) =>
  useQuery({
    queryKey: ["astro-dasha", params] as const,
    queryFn: () => api.get<DashaResponse>("/astro/dasha", { ...params }),
    placeholderData: (prev) => prev,
  });

export const useAstroMoonDasha = (params: MoonDashaParams | undefined) =>
  useQuery({
    queryKey: ["astro-moon-dasha", params] as const,
    queryFn: () => api.get<MoonDashaResponse>("/astro/dasha/moon", { ...params }),
    enabled: !!params?.d,
    placeholderData: (prev) => prev,
  });

export const useAstroDayDetail = (d: string | undefined, underlying = "NIFTY-INDEX") =>
  useQuery({
    queryKey: ["astro-day", d ?? "", underlying] as const,
    queryFn: () => api.get<DayDetailResponse>(`/astro/days/${d}`, { underlying }),
    enabled: !!d,
  });

export const useAstroKpTimeline = (
  d: string | undefined,
  end: string,
  level: "sub" | "sub_sub",
  underlying = "NIFTY-INDEX",
  // session start (added 2026-09-29, owner: "need opening time 09:00 & 09:15
  // enough") — 09:00 or later; defaults to 09:00 to match the endpoint's own default
  start = "09:00",
) =>
  useQuery({
    queryKey: ["astro-kp-timeline", d ?? "", start, end, level, underlying] as const,
    queryFn: () =>
      api.get<KpTimelineResponse>(`/astro/days/${d}/kp-timeline`, {
        start,
        end,
        level,
        underlying,
      }),
    enabled: !!d,
    placeholderData: (prev) => prev,
  });

// -- KP lord day log (added 2026-09-29, owner: "in kp lord day wise needed
// not need time ? like day log") — one row per day, no start/end/level picker --
export const useAstroKpLordDays = (opts: {
  start?: string;
  end?: string;
  sort?: string;
  limit?: number;
  offset?: number;
  underlying?: string;
} = {}) => {
  const underlying = opts.underlying ?? "NIFTY-INDEX";
  const sort = opts.sort ?? "-ret";
  const limit = opts.limit ?? 50;
  const offset = opts.offset ?? 0;
  return useQuery({
    queryKey: [
      "astro-kp-lord-days",
      opts.start ?? "",
      opts.end ?? "",
      sort,
      limit,
      offset,
      underlying,
    ] as const,
    queryFn: () =>
      api.get<KpLordDayLogResponse>("/astro/kp-lords/days", {
        start: opts.start,
        end: opts.end,
        sort,
        limit,
        offset,
        underlying,
      }),
    placeholderData: (prev) => prev,
    retry: false,
  });
};

// -- config ---------------------------------------------------
export const useConfig = () =>
  useQuery({ queryKey: k.config, queryFn: () => api.get<ConfigResponse>("/config") });

export const useConfigSchema = () =>
  useQuery({
    queryKey: ["config", "schema"],
    queryFn: () => api.get<Record<string, unknown>>("/config/schema"),
  });

export const usePatchConfig = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: Record<string, unknown>) =>
      api.patch<ConfigPatchResponse>("/config", patch),
    onSuccess: () => qc.invalidateQueries({ queryKey: k.config }),
  });
};

// ---------------------------------------------------------------- paper trading (docs/18)
// Simulated only — nothing here reaches a broker. Live views refetch every 15 s.
const PAPER_LIVE_MS = 15_000;

export const usePaperAccount = () =>
  useQuery({
    queryKey: ["paper", "account"] as const,
    queryFn: () => api.get<PaperAccountOut>("/paper/account"),
    refetchInterval: PAPER_LIVE_MS,
    retry: false,
  });

export const usePaperPositions = () =>
  useQuery({
    queryKey: ["paper", "positions"] as const,
    queryFn: () => api.get<PaperPositionOut[]>("/paper/positions"),
    refetchInterval: PAPER_LIVE_MS,
    retry: false,
  });

export const usePaperOrders = (status?: "FILLED" | "REJECTED") =>
  useQuery({
    queryKey: ["paper", "orders", status ?? "all"] as const,
    queryFn: () => api.get<PaperOrderOut[]>("/paper/orders", { status, limit: 200 }),
    refetchInterval: PAPER_LIVE_MS,
    retry: false,
  });

export const usePaperFills = () =>
  useQuery({
    queryKey: ["paper", "fills"] as const,
    queryFn: () => api.get<PaperFillOut[]>("/paper/fills", { limit: 500 }),
    refetchInterval: PAPER_LIVE_MS,
    retry: false,
  });

export const usePaperStats = () =>
  useQuery({
    queryKey: ["paper", "stats"] as const,
    queryFn: () => api.get<PaperStatsOut>("/paper/stats"),
    refetchInterval: PAPER_LIVE_MS,
    retry: false,
  });

const usePaperInvalidate = () => {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["paper"] });
};

export const usePlacePaperOrder = () => {
  const done = usePaperInvalidate();
  return useMutation({
    mutationFn: (body: PaperOrderIn) => api.post<PaperOrderResponse>("/paper/orders", body),
    onSuccess: done,
  });
};

export const useClosePaperPosition = () => {
  const done = usePaperInvalidate();
  return useMutation({
    mutationFn: (symbol: string) =>
      api.post<PaperOrderResponse>(`/paper/positions/${encodeURIComponent(symbol)}/close`, {}),
    onSuccess: done,
  });
};

export const useSetPaperLevels = () => {
  const done = usePaperInvalidate();
  return useMutation({
    mutationFn: (v: { symbol: string } & PaperLevelsIn) =>
      api.patch<PaperPositionOut>(`/paper/positions/${encodeURIComponent(v.symbol)}`, {
        stop_loss: v.stop_loss ?? null,
        target: v.target ?? null,
      }),
    onSuccess: done,
  });
};

export const useUpdatePaperRules = () => {
  const done = usePaperInvalidate();
  return useMutation({
    mutationFn: (body: PaperRulesIn) => api.put<PaperAccountOut>("/paper/rules", body),
    onSuccess: done,
  });
};
