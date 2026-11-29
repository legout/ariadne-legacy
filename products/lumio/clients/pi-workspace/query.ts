import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

// Spec 0012 §5.3 approved request-wide defaults for the host adapter's share.
export const DEFAULT_LIMITS = { modelCalls: 6, inputTokens: 24_000, outputTokens: 6_000, wallMs: 90_000 };
// No pre-send upper bound on provider input tokens exists on Pi 1.7.0 (see README), so this bound is not enforced.
export const UNAVAILABLE = ["inputTokens"] as const;
type Limit = keyof typeof DEFAULT_LIMITS;
type Spent = { modelCalls: number; inputTokens: number; outputTokens: number };
type Outcome = "budget_exhausted" | "capability_unavailable";
export type BudgetState = {
  requestId: string;
  startedAt: number;
  limits: typeof DEFAULT_LIMITS;
  spent: Spent;
  unavailable: typeof UNAVAILABLE;
  stop?: { outcome: Outcome; limit: string };
};

const ENTRY = "lumio-query-budget";
const CAP_FIELDS = ["max_completion_tokens", "max_tokens", "max_output_tokens"];
// Built-in transports that send again after one before_provider_request (pi-ai 1.7.0 dist/api):
// codex retries/falls back from its WebSocket, Bedrock's AWS client retries by default.
const RESENDING_APIS: Record<string, string> = {
  "openai-codex-responses": "openai-codex-responses resend",
  "bedrock-converse-stream": "bedrock-converse-stream SDK retry",
  // The physical model, and so its transport, is chosen after this hook.
  "pi-virtual": "virtual model route",
};

function resendRoute(model: ExtensionContext["model"]) {
  if (!model) return "no model";
  if (RESENDING_APIS[model.api]) return RESENDING_APIS[model.api];
  // anthropic-messages resends a rejected thread request without the hook (anthropic-messages.js sendThreadRequest).
  const threads = (model.compat as { supportsMessageThreads?: boolean } | undefined)?.supportsMessageThreads;
  if (model.api === "anthropic-messages" && (threads ?? model.baseUrl.includes("api.anthropic.com"))) {
    return "anthropic message threads";
  }
  return undefined;
}

export function createQueryBudget() {
  let pi: ExtensionAPI | undefined;
  let state: BudgetState | undefined;
  const known = new Map<string, BudgetState>();
  let timer: ReturnType<typeof setTimeout> | undefined;

  const save = () => {
    if (!state) return;
    known.set(state.requestId, state);
    pi?.appendEntry(ENTRY, structuredClone(state));
  };
  const clearTimer = () => {
    if (timer) clearTimeout(timer);
    timer = undefined;
  };
  const stop = (ctx: ExtensionContext, limit: string, outcome: Outcome = "budget_exhausted") => {
    clearTimer();
    // Abort first: throwing in before_provider_request is fail-open, and abort reaches the provider signal before fetch.
    ctx.abort();
    if (state && !state.stop) state.stop = { outcome, limit };
    try {
      save();
    } catch {
      // The abort above already holds; the stop is kept in memory.
    }
  };

  return {
    extension(api: ExtensionAPI) {
      pi = api;
      api.on("session_start", (_event, ctx) => {
        // Restore every request of the active branch; resume never resets one.
        for (const entry of ctx.sessionManager.getBranch()) {
          if (entry.type === "custom" && entry.customType === ENTRY) {
            state = structuredClone(entry.data as BudgetState);
            known.set(state.requestId, state);
          }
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
        const route = resendRoute(ctx.model);
        if (route) return stop(ctx, route, "capability_unavailable");
        const remainingMs = state.startedAt + state.limits.wallMs - Date.now();
        if (remainingMs <= 0) return stop(ctx, "wallMs");
        if (state.spent.modelCalls + 1 > state.limits.modelCalls) return stop(ctx, "modelCalls");
        const payload = event.payload as Record<string, unknown>;
        const field = CAP_FIELDS.find((name) => typeof payload[name] === "number");
        if (!field) return stop(ctx, "max-output field", "capability_unavailable");
        const remainingOutput = state.limits.outputTokens - state.spent.outputTokens;
        if (remainingOutput <= 0) return stop(ctx, "outputTokens");
        const cap = Math.min(payload[field] as number, remainingOutput);
        // Reserve before the call: a failed or retried call stays debited.
        state.spent.modelCalls += 1;
        state.spent.outputTokens += cap;
        try {
          save();
        } catch {
          // A reservation that cannot be persisted must not reach the provider.
          return stop(ctx, "persistence", "capability_unavailable");
        }
        clearTimer();
        timer = setTimeout(() => stop(ctx, "wallMs"), remainingMs);
        return { ...payload, [field]: cap };
      });
      api.on("message_end", (event) => {
        if (event.message.role !== "assistant" || !state) return;
        clearTimer();
        // Accounting only, after the spend: reported input is not a pre-send bound.
        const usage = event.message.usage;
        const input = (usage?.input ?? 0) + (usage?.cacheRead ?? 0) + (usage?.cacheWrite ?? 0);
        if (input > 0) {
          state.spent.inputTokens += input;
          save();
        }
      });
      // Codemode scripts call models through ctx.modelRegistry, outside before_provider_request.
      api.on("tool_call", (event) =>
        state && event.toolName === "codemode"
          ? { block: true, reason: "capability_unavailable: codemode model calls bypass the request budget" }
          : undefined,
      );
      // Cache refreshes run on their own signal, which ctx.abort() cannot stop.
      api.on("cache_warming_decision", () => (state ? { action: "stop" as const } : undefined));
      // Summaries call the provider outside before_provider_request, so they cannot be reserved.
      // Also after a stop: Pi checks auto-compaction before the prompt that resumes the request.
      api.on("session_before_compact", () => (state ? { cancel: true } : undefined));
      api.on("session_before_tree", (event) =>
        state && event.preparation.userWantsSummary ? { cancel: true } : undefined,
      );
    },
    begin(requestId: string, requested: Partial<typeof DEFAULT_LIMITS> = {}) {
      // A known request resumes with its own counters and deadline.
      const resumed = known.get(requestId);
      if (resumed) return (state = resumed);
      const limits = { ...DEFAULT_LIMITS };
      for (const key of Object.keys(limits) as Limit[]) {
        // A caller may lower a limit, never raise it.
        if (requested[key] !== undefined) limits[key] = Math.min(limits[key], Math.max(0, requested[key]!));
      }
      state = {
        requestId,
        startedAt: Date.now(),
        limits,
        spent: { modelCalls: 0, inputTokens: 0, outputTokens: 0 },
        unavailable: UNAVAILABLE,
      };
      save();
      return state;
    },
    state: () => state,
  };
}
