import { expect, test } from "bun:test";
import { mkdtemp } from "node:fs/promises";
import { createQueryBudget, DEFAULT_LIMITS } from "./query.ts";

const agentEntry = process.env.PI_CODING_AGENT_ENTRY;
const aiCompatEntry = process.env.PI_AI_COMPAT_ENTRY;
if (!agentEntry || !aiCompatEntry) {
  throw new Error("Set PI_CODING_AGENT_ENTRY and PI_AI_COMPAT_ENTRY to the installed Pi modules");
}
const agent = await import(agentEntry);
const ai = await import(aiCompatEntry);

const fixtureModel = {
  id: "allowed",
  name: "allowed",
  api: "openai-completions",
  provider: "fixture",
  baseUrl: "https://fixture.invalid/v1",
  reasoning: false,
  input: ["text"],
  cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
  contextWindow: 128000,
  maxTokens: 128,
};

type Call = { body: any; signal?: AbortSignal };
type Fetch = (call: Call) => Promise<Response>;
type Options = {
  model?: any;
  settings?: Record<string, unknown>;
  before?: ((pi: any) => void)[];
  after?: ((pi: any) => void)[];
  tools?: string[];
};
const streams: Record<string, () => any> = {
  "openai-completions": () => ai.openAICompletionsApi(),
  "anthropic-messages": () => ai.anthropicMessagesApi(),
};

function sse(...chunks: unknown[]) {
  const body = chunks.map((chunk) => `data: ${JSON.stringify(chunk)}\n\n`).join("") + "data: [DONE]\n\n";
  return new Response(body, { status: 200, headers: { "content-type": "text/event-stream" } });
}
const chunk = (delta: unknown, finish_reason: string | null, usage?: unknown) => ({
  id: "chatcmpl-fixture",
  object: "chat.completion.chunk",
  created: 1,
  model: "fixture",
  choices: [{ index: 0, delta, finish_reason }],
  ...(usage ? { usage } : {}),
});
function okResponse(promptTokens = 1) {
  return sse(
    chunk({ role: "assistant", content: "ok" }, null),
    chunk({}, "stop", { prompt_tokens: promptTokens, completion_tokens: 1, total_tokens: promptTokens + 1 }),
  );
}

// Real Pi session, synthetic provider, intercepted fetch (same seam as disclosure-boundary.test.ts).
async function createSession(cwd: string, sessionManager: any, budget: any, calls: Call[], respond: Fetch, options: Options = {}) {
  const model = options.model ?? fixtureModel;
  const modelRuntime = await agent.ModelRuntime.create({
    authPath: `${cwd}/agent/auth.json`,
    modelsPath: null,
    refreshOnCreate: false,
  });
  const settingsManager = agent.SettingsManager.inMemory({
    compaction: { enabled: false, keepRecentTokens: 0 },
    retry: { enabled: true, maxRetries: 3, baseDelayMs: 1 },
    ...options.settings,
  });
  const resourceLoader = new agent.DefaultResourceLoader({
    cwd,
    agentDir: `${cwd}/agent`,
    settingsManager,
    extensionFactories: [
      ...(options.before ?? []),
      budget.extension,
      (pi: any) => {
        pi.registerProvider(model.provider, {
          baseUrl: model.baseUrl,
          apiKey: "synthetic-not-a-credential",
          api: model.api,
          models: [model],
          streamSimple: (requestModel: any, context: any, streamOptions: any) =>
            streams[model.api]().streamSimple(requestModel, context, {
              ...streamOptions,
              fetch: async (_input: unknown, init?: { body?: unknown; signal?: AbortSignal }) => {
                if (init?.signal?.aborted) throw new DOMException("aborted", "AbortError");
                const call = { body: JSON.parse(String(init?.body ?? "{}")), signal: init?.signal };
                calls.push(call);
                return respond(call);
              },
            }),
        });
      },
      ...(options.after ?? []),
    ],
    noSkills: true,
    noPromptTemplates: true,
    noThemes: true,
    noContextFiles: true,
  });
  await resourceLoader.reload();
  const { session } = await agent.createAgentSession({
    cwd,
    agentDir: `${cwd}/agent`,
    model,
    modelRuntime,
    resourceLoader,
    sessionManager,
    settingsManager,
    ...(options.tools ? { tools: options.tools } : { noTools: "all" }),
    sessionStartEvent: { type: "session_start", reason: sessionManager.isPersisted() ? "resume" : "startup" },
  });
  await session.bindExtensions({ mode: "json" });
  return session;
}

async function inMemory(budget: any, calls: Call[], respond: Fetch = async () => okResponse(), options: Options = {}) {
  const cwd = await mkdtemp("/tmp/lumio-pi-budget-");
  const manager = agent.SessionManager.inMemory(cwd);
  return { manager, session: await createSession(cwd, manager, budget, calls, respond, options) };
}

test("an ordinary bounded request completes, debits output across calls and clamps limits", async () => {
  const calls: Call[] = [];
  const budget = createQueryBudget();
  const { session } = await inMemory(budget, calls);
  try {
    // A caller may lower a limit, never raise it (spec 0012 §5.3).
    const raised = budget.begin("req-raised", { modelCalls: 100, inputTokens: 10 ** 6, outputTokens: 10 ** 6, wallMs: 10 ** 9 });
    expect(raised.limits).toEqual({ modelCalls: 6, inputTokens: 24_000, outputTokens: 6_000, wallMs: 90_000 });
    expect(DEFAULT_LIMITS).toEqual(raised.limits);

    budget.begin("req-ok", { outputTokens: 150 });
    await session.prompt("Answer briefly");
    await session.prompt("And once more");
    expect(calls).toHaveLength(2);
    // Model default is 128: the first call reserves 128, the second only the remaining 22.
    expect(calls[0].body.max_completion_tokens).toBe(128);
    expect(calls[1].body.max_completion_tokens).toBe(22);
    expect(session.getLastAssistantText()).toBe("ok");
    expect(budget.state()?.stop).toBeUndefined();
    expect(budget.state()?.spent).toMatchObject({ modelCalls: 2, outputTokens: 150 });
  } finally {
    session.dispose();
  }
});

test("an over-budget request never reaches fetch", async () => {
  const calls: Call[] = [];
  const budget = createQueryBudget();
  const { session } = await inMemory(budget, calls);
  try {
    budget.begin("req-output", { outputTokens: 0 });
    await session.prompt("No output allowance is left");
    expect(calls).toHaveLength(0);
    expect(budget.state()?.stop).toEqual({ outcome: "budget_exhausted", limit: "outputTokens" });
  } finally {
    session.dispose();
  }
});

test("the input-token bound is reported unavailable, not enforced", async () => {
  const calls: Call[] = [];
  const budget = createQueryBudget();
  const { session } = await inMemory(budget, calls);
  try {
    // No pre-send upper bound on provider input tokens exists on Pi 1.7.0 (README); the adapter must say so.
    expect(budget.begin("req-input").unavailable).toEqual(["inputTokens"]);
  } finally {
    session.dispose();
  }
});

test("retries and failed calls debit the same request", async () => {
  const calls: Call[] = [];
  const budget = createQueryBudget();
  const { session } = await inMemory(budget, calls, async () => new Response("overloaded", { status: 503 }));
  try {
    // Pi retries a 503 automatically; the failed first call already spent the only allowed call.
    budget.begin("req-retry", { modelCalls: 1 });
    await session.prompt("The provider fails");
    expect(calls).toHaveLength(1);
    expect(budget.state()?.spent.modelCalls).toBe(1);
    expect(budget.state()?.stop).toEqual({ outcome: "budget_exhausted", limit: "modelCalls" });
  } finally {
    session.dispose();
  }
});

test("a running request is aborted at its deadline", async () => {
  const calls: Call[] = [];
  let abortedAfterMs: number | undefined;
  const budget = createQueryBudget();
  const hang: Fetch = ({ signal }) =>
    new Promise((_resolve, reject) => {
      const sentAt = Date.now();
      signal?.addEventListener("abort", () => {
        abortedAfterMs = Date.now() - sentAt;
        reject(new DOMException("aborted", "AbortError"));
      });
    });
  const { session } = await inMemory(budget, calls, hang);
  try {
    budget.begin("req-deadline", { wallMs: 300 });
    await session.prompt("The provider never answers");
    expect(calls).toHaveLength(1);
    // Close to the 300 ms deadline: a late abort fails.
    expect(abortedAfterMs).toBeGreaterThanOrEqual(200);
    expect(abortedAfterMs).toBeLessThan(1000);
    expect(budget.state()?.stop).toEqual({ outcome: "budget_exhausted", limit: "wallMs" });
  } finally {
    session.dispose();
  }
});

test("resuming a request restores its own counters and deadline, also after reopening", async () => {
  const cwd = await mkdtemp("/tmp/lumio-pi-budget-");
  const calls: Call[] = [];
  const manager = agent.SessionManager.create(cwd, `${cwd}/sessions`);
  const first = createQueryBudget();
  let session = await createSession(cwd, manager, first, calls, async () => okResponse());
  const startedAt = first.begin("req-a", { modelCalls: 1 }).startedAt;
  await session.prompt("First call of request A");
  await Bun.sleep(5);
  first.begin("req-b", { modelCalls: 2 });
  await session.prompt("First call of request B");
  expect(calls).toHaveLength(2);
  // A/B/A in the same process: A keeps its spent call and its start time.
  expect(first.begin("req-a", { modelCalls: 1 })).toMatchObject({ startedAt, spent: { modelCalls: 1 } });
  session.dispose();

  // A fresh extension instance on the reopened file: the latest entry is B, then A is resumed.
  const reopened = createQueryBudget();
  session = await createSession(cwd, agent.SessionManager.open(manager.getSessionFile()), reopened, calls, async () =>
    okResponse(),
  );
  try {
    expect(reopened.state()?.requestId).toBe("req-b");
    expect(reopened.begin("req-a", { modelCalls: 1 })).toMatchObject({ startedAt, spent: { modelCalls: 1 } });
    await session.prompt("Resumed call of request A");
    expect(calls).toHaveLength(2);
    expect(reopened.state()?.stop).toEqual({ outcome: "budget_exhausted", limit: "modelCalls" });
  } finally {
    session.dispose();
  }
});

test("a reservation or stop that cannot be persisted never reaches fetch", async () => {
  for (const requested of [{}, { modelCalls: 0 }]) {
    const calls: Call[] = [];
    const budget = createQueryBudget();
    const { manager, session } = await inMemory(budget, calls);
    try {
      budget.begin("req-disk-full", requested);
      manager.appendCustomEntry = () => {
        throw new Error("ENOSPC: no space left on device");
      };
      await session.prompt("The session file cannot be written");
      expect(calls).toHaveLength(0);
      expect(budget.state()?.stop?.limit).toBe(requested.modelCalls === 0 ? "modelCalls" : "persistence");
    } finally {
      session.dispose();
    }
  }
});

test("provider retries and payloads without an output cap are refused before dispatch", async () => {
  const cases: [Options, string][] = [
    [{ settings: { retry: { enabled: true, maxRetries: 3, baseDelayMs: 1, provider: { maxRetries: 2 } } } }, "retry.provider.maxRetries"],
    [
      {
        before: [
          (pi: any) =>
            pi.on("before_provider_request", (event: any) => {
              const { max_completion_tokens: _cap, ...rest } = event.payload;
              return rest;
            }),
        ],
      },
      "max-output field",
    ],
  ];
  for (const [options, limit] of cases) {
    const calls: Call[] = [];
    const budget = createQueryBudget();
    const { session } = await inMemory(budget, calls, async () => okResponse(), options);
    try {
      budget.begin("req-route");
      await session.prompt("Unaccountable route");
      expect(calls).toHaveLength(0);
      expect(budget.state()?.stop).toEqual({ outcome: "capability_unavailable", limit });
    } finally {
      session.dispose();
    }
  }
});

test("transports that resend after one payload hook are refused before dispatch", async () => {
  const models: [any, string][] = [
    // Built-in Anthropic adapter: message threads default on for api.anthropic.com and resend a rejected thread request.
    [{ ...fixtureModel, provider: "fixture-anthropic", api: "anthropic-messages", baseUrl: "https://api.anthropic.com" }, "anthropic-messages"],
    [{ ...fixtureModel, provider: "fixture-codex", api: "openai-codex-responses" }, "openai-codex-responses"],
    [{ ...fixtureModel, provider: "fixture-bedrock", api: "bedrock-converse-stream" }, "bedrock-converse-stream"],
  ];
  for (const [model, api] of models) {
    if (!streams[api]) streams[api] = streams["openai-completions"];
    const calls: Call[] = [];
    const budget = createQueryBudget();
    const { session } = await inMemory(budget, calls, async () => okResponse(), { model });
    try {
      budget.begin("req-transport");
      await session.prompt("Resending transport");
      expect(calls).toHaveLength(0);
      expect(budget.state()?.stop?.outcome).toBe("capability_unavailable");
    } finally {
      session.dispose();
    }
  }
});

test("a virtual model, whose physical transport is chosen after the payload hook, is refused", async () => {
  const calls: Call[] = [];
  const budget = createQueryBudget();
  const router = (pi: any) =>
    pi.registerVirtualModel({
      provider: "router",
      id: "auto",
      name: "Auto",
      route: (_request: any, ctx: any) => ({ model: ctx.modelRegistry.find("fixture", "allowed"), thinkingLevel: "off" }),
    });
  const { session } = await inMemory(budget, calls, async () => okResponse(), { after: [router] });
  try {
    await session.setModel(session.modelRuntime.getModel("router", "auto"));
    budget.begin("req-virtual");
    await session.prompt("Routed request");
    expect(calls).toHaveLength(0);
    expect(budget.state()?.stop).toEqual({ outcome: "capability_unavailable", limit: "virtual model route" });
  } finally {
    session.dispose();
  }
});

test("codemode model calls are refused while a budget exists", async () => {
  const calls: Call[] = [];
  const budget = createQueryBudget();
  const toolCall = {
    index: 0,
    id: "call_1",
    type: "function",
    function: { name: "codemode", arguments: JSON.stringify({ code: "return 1" }) },
  };
  const respond: Fetch = async () =>
    calls.length === 1
      ? sse(chunk({ role: "assistant", tool_calls: [toolCall] }, null), chunk({}, "tool_calls", { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 }))
      : okResponse();
  const { session } = await inMemory(budget, calls, respond, {
    after: [agent.createCodemodeExtension()],
    tools: ["codemode"],
  });
  try {
    budget.begin("req-codemode");
    await session.prompt("Run a script");
    const result = session.messages.find((message: any) => message.role === "toolResult");
    expect(result?.isError).toBe(true);
    expect(JSON.stringify(result?.content)).toContain("capability_unavailable");
  } finally {
    session.dispose();
  }
});

test("summaries and cache warming are refused while a budget exists, also after a stop", async () => {
  const cwd = await mkdtemp("/tmp/lumio-pi-budget-");
  const calls: Call[] = [];
  const budget = createQueryBudget();
  // A 11 s cache lifetime schedules a refresh after 1 s; 1M prompt tokens make Pi's own decision "warm".
  const model = {
    ...fixtureModel,
    cost: { input: 3, output: 15, cacheRead: 0.3, cacheWrite: 3.75 },
    promptCache: { short: 11 },
  };
  const manager = agent.SessionManager.inMemory(cwd);
  const session = await createSession(cwd, manager, budget, calls, async () => okResponse(1_000_000), {
    model,
    settings: { cacheWarming: "idle" },
  });
  try {
    budget.begin("req-summary", { modelCalls: 1 });
    await session.prompt("Only call");
    await Bun.sleep(1500);
    expect(session.cacheWarmingStatus).toMatchObject({ state: "inactive", reason: "stopped by extension" });
    await session.prompt("Stopped: no call allowed");
    expect(budget.state()?.stop).toEqual({ outcome: "budget_exhausted", limit: "modelCalls" });
    expect(calls).toHaveLength(1);

    await expect(session.compact()).rejects.toThrow("Compaction cancelled");
    const firstUser = manager.getEntries().find((entry: any) => entry.type === "message" && entry.message.role === "user");
    expect(await session.navigateTree(firstUser.id, { summarize: true })).toEqual({ cancelled: true });
    expect(calls).toHaveLength(1);
  } finally {
    session.dispose();
  }
});
