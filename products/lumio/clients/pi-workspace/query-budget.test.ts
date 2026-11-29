import { expect, test } from "bun:test";
import { mkdtemp } from "node:fs/promises";
import { createQueryBudget } from "./query.ts";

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

function okResponse() {
  const chunk = {
    id: "chatcmpl-fixture",
    object: "chat.completion.chunk",
    created: 1,
    model: "fixture",
    choices: [{ index: 0, delta: { role: "assistant", content: "ok" }, finish_reason: null }],
  };
  const done = {
    ...chunk,
    choices: [{ index: 0, delta: {}, finish_reason: "stop" }],
    usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 },
  };
  return new Response(`data: ${JSON.stringify(chunk)}\n\ndata: ${JSON.stringify(done)}\n\ndata: [DONE]\n\n`, {
    status: 200,
    headers: { "content-type": "text/event-stream" },
  });
}

type Call = { body: any; signal?: AbortSignal };
type Fetch = (call: Call) => Promise<Response>;

// Real Pi session, synthetic provider, intercepted fetch (same seam as disclosure-boundary.test.ts).
async function createSession(cwd: string, sessionManager: any, budget: any, calls: Call[], respond: Fetch) {
  const modelRuntime = await agent.ModelRuntime.create({
    authPath: `${cwd}/agent/auth.json`,
    modelsPath: null,
    refreshOnCreate: false,
  });
  const settingsManager = agent.SettingsManager.inMemory({
    compaction: { enabled: false, keepRecentTokens: 0 },
    retry: { enabled: true, maxRetries: 3, baseDelayMs: 1 },
  });
  const resourceLoader = new agent.DefaultResourceLoader({
    cwd,
    agentDir: `${cwd}/agent`,
    settingsManager,
    extensionFactories: [
      budget.extension,
      (pi: any) => {
        pi.registerProvider("fixture", {
          baseUrl: "https://fixture.invalid/v1",
          apiKey: "synthetic-not-a-credential",
          api: "openai-completions",
          models: [fixtureModel],
          streamSimple: (requestModel: any, context: any, options: any) =>
            ai.openAICompletionsApi().streamSimple(requestModel, context, {
              ...options,
              fetch: async (_input: unknown, init?: { body?: unknown; signal?: AbortSignal }) => {
                const call = { body: JSON.parse(String(init?.body ?? "{}")), signal: init?.signal };
                calls.push(call);
                return respond(call);
              },
            }),
        });
      },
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
    model: fixtureModel,
    modelRuntime,
    resourceLoader,
    sessionManager,
    settingsManager,
    noTools: "all",
    sessionStartEvent: { type: "session_start", reason: sessionManager.isPersisted() ? "resume" : "startup" },
  });
  await session.bindExtensions({ mode: "json" });
  return session;
}

test("an ordinary bounded request completes and reserves its output cap at transport", async () => {
  const cwd = await mkdtemp("/tmp/lumio-pi-budget-");
  const calls: Call[] = [];
  const budget = createQueryBudget();
  const session = await createSession(cwd, agent.SessionManager.inMemory(cwd), budget, calls, async () => okResponse());
  try {
    budget.begin("req-ok", { outputTokens: 50 });
    await session.prompt("Answer briefly");
    expect(calls).toHaveLength(1);
    // Model default is 128; the remaining output allowance (50) is the reserved cap sent to the provider.
    expect(calls[0].body.max_completion_tokens).toBe(50);
    expect(session.getLastAssistantText()).toBe("ok");
    expect(budget.state()?.stop).toBeUndefined();
    expect(budget.state()?.spent.modelCalls).toBe(1);
  } finally {
    session.dispose();
  }
});

test("an over-budget request never reaches fetch", async () => {
  const cwd = await mkdtemp("/tmp/lumio-pi-budget-");
  const calls: Call[] = [];
  const budget = createQueryBudget();
  const session = await createSession(cwd, agent.SessionManager.inMemory(cwd), budget, calls, async () => okResponse());
  try {
    // A single prompt payload is far larger than 10 estimated input tokens.
    budget.begin("req-input", { inputTokens: 10 });
    await session.prompt("This request is larger than its input allowance");
    expect(calls).toHaveLength(0);
    expect(budget.state()?.stop).toEqual({ outcome: "budget_exhausted", limit: "inputTokens" });
  } finally {
    session.dispose();
  }
});

test("retries and failed calls debit the same request", async () => {
  const cwd = await mkdtemp("/tmp/lumio-pi-budget-");
  const calls: Call[] = [];
  const budget = createQueryBudget();
  const session = await createSession(cwd, agent.SessionManager.inMemory(cwd), budget, calls, async () =>
    new Response("overloaded", { status: 503 }),
  );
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
  const cwd = await mkdtemp("/tmp/lumio-pi-budget-");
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
  const session = await createSession(cwd, agent.SessionManager.inMemory(cwd), budget, calls, hang);
  try {
    budget.begin("req-deadline", { wallMs: 300 });
    await session.prompt("The provider never answers");
    expect(calls).toHaveLength(1);
    expect(abortedAfterMs).toBeGreaterThanOrEqual(200);
    expect(abortedAfterMs).toBeLessThan(5000);
    expect(budget.state()?.stop).toEqual({ outcome: "budget_exhausted", limit: "wallMs" });
  } finally {
    session.dispose();
  }
});

test("counters are not reset after the session is reopened", async () => {
  const cwd = await mkdtemp("/tmp/lumio-pi-budget-");
  const calls: Call[] = [];
  const manager = agent.SessionManager.create(cwd, `${cwd}/sessions`);
  const first = createQueryBudget();
  let session = await createSession(cwd, manager, first, calls, async () => okResponse());
  first.begin("req-resume", { modelCalls: 1 });
  await session.prompt("First call of the request");
  expect(calls).toHaveLength(1);
  session.dispose();

  // A fresh extension instance on the reopened file: same request identity, same limits.
  const reopened = createQueryBudget();
  session = await createSession(cwd, agent.SessionManager.open(manager.getSessionFile()), reopened, calls, async () =>
    okResponse(),
  );
  try {
    expect(reopened.state()?.spent.modelCalls).toBe(1);
    reopened.begin("req-resume", { modelCalls: 1 });
    await session.prompt("Resumed call of the same request");
    expect(calls).toHaveLength(1);
    expect(reopened.state()?.stop).toEqual({ outcome: "budget_exhausted", limit: "modelCalls" });
  } finally {
    session.dispose();
  }
});
