import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

// Spec 0012 §5.3 approved request-wide defaults for the host adapter's share.
export const DEFAULT_LIMITS = { modelCalls: 6, inputTokens: 24_000, outputTokens: 6_000, wallMs: 90_000 };
type Limit = keyof typeof DEFAULT_LIMITS;
type Spent = { modelCalls: number; inputTokens: number; outputTokens: number };
export type BudgetState = {
  requestId: string;
  startedAt: number;
  limits: typeof DEFAULT_LIMITS;
  spent: Spent;
  stop?: { outcome: "budget_exhausted" | "capability_unavailable"; limit: string };
};

const ENTRY = "lumio-query-budget";
const CAP_FIELDS = ["max_completion_tokens", "max_tokens", "max_output_tokens"];

export function createQueryBudget() {
  let pi: ExtensionAPI | undefined;
  let state: BudgetState | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let reservedInput = 0;

  const save = () => state && pi?.appendEntry(ENTRY, structuredClone(state));
  const clearTimer = () => {
    if (timer) clearTimeout(timer);
    timer = undefined;
  };
  const stop = (ctx: ExtensionContext, limit: string, outcome: "budget_exhausted" | "capability_unavailable" = "budget_exhausted") => {
    clearTimer();
    if (state && !state.stop) state.stop = { outcome, limit };
    save();
    // Throwing in before_provider_request is fail-open; abort reaches the provider signal before fetch.
    ctx.abort();
  };
  const active = () => state !== undefined && state.stop === undefined;

  return {
    extension(api: ExtensionAPI) {
      pi = api;
      api.on("session_start", (_event, ctx) => {
        // Restore the latest counters of the active branch; resume never resets them.
        for (const entry of ctx.sessionManager.getBranch()) {
          if (entry.type === "custom" && entry.customType === ENTRY) state = structuredClone(entry.data as BudgetState);
        }
      });
      api.on("session_shutdown", clearTimer);
      api.on("before_provider_request", (event, ctx) => {
        if (!state) return;
        if (state.stop) return stop(ctx, state.stop.limit, state.stop.outcome);
        // Provider-level retries reuse this payload without firing the hook again, so they cannot be attributed.
        if ((api.getSettings().retry?.provider?.maxRetries ?? 0) > 0) {
          return stop(ctx, "retry.provider.maxRetries", "capability_unavailable");
        }
        const remainingMs = state.startedAt + state.limits.wallMs - Date.now();
        if (remainingMs <= 0) return stop(ctx, "wallMs");
        if (state.spent.modelCalls + 1 > state.limits.modelCalls) return stop(ctx, "modelCalls");
        const payload = event.payload as Record<string, unknown>;
        // shortcut: characters / 4 estimate (Pi's own heuristic), reconciled with reported usage on message_end.
        const input = Math.ceil(JSON.stringify(payload).length / 4);
        if (state.spent.inputTokens + input > state.limits.inputTokens) return stop(ctx, "inputTokens");
        const field = CAP_FIELDS.find((name) => typeof payload[name] === "number");
        if (!field) return stop(ctx, "max-output field", "capability_unavailable");
        const remainingOutput = state.limits.outputTokens - state.spent.outputTokens;
        if (remainingOutput <= 0) return stop(ctx, "outputTokens");
        const cap = Math.min(payload[field] as number, remainingOutput);
        // Reserve before the call: a failed or retried call stays debited.
        state.spent.modelCalls += 1;
        state.spent.inputTokens += input;
        state.spent.outputTokens += cap;
        reservedInput = input;
        save();
        clearTimer();
        timer = setTimeout(() => stop(ctx, "wallMs"), remainingMs);
        return { ...payload, [field]: cap };
      });
      api.on("message_end", (event) => {
        if (event.message.role !== "assistant" || !state) return;
        clearTimer();
        const extra = (event.message.usage?.input ?? 0) - reservedInput;
        reservedInput = 0;
        if (extra > 0) {
          state.spent.inputTokens += extra;
          save();
        }
      });
      // Cache refreshes run on their own signal, which ctx.abort() cannot stop.
      api.on("cache_warming_decision", () => (state ? { action: "stop" as const } : undefined));
      // Summaries call the provider outside before_provider_request, so they cannot be reserved.
      api.on("session_before_compact", () => (active() ? { cancel: true } : undefined));
      api.on("session_before_tree", (event) =>
        active() && event.preparation.userWantsSummary ? { cancel: true } : undefined,
      );
    },
    begin(requestId: string, requested: Partial<typeof DEFAULT_LIMITS> = {}) {
      if (state?.requestId === requestId) return state;
      const limits = { ...DEFAULT_LIMITS };
      for (const key of Object.keys(limits) as Limit[]) {
        // A caller may lower a limit, never raise it.
        if (requested[key] !== undefined) limits[key] = Math.min(limits[key], Math.max(0, requested[key]!));
      }
      state = { requestId, startedAt: Date.now(), limits, spent: { modelCalls: 0, inputTokens: 0, outputTokens: 0 } };
      save();
      return state;
    },
    state: () => state,
  };
}
