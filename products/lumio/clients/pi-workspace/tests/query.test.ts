// /workspace-query <question> [--mode basic|local|path] [--key K] [--resume]
//   [--refine JSON] [--assess ID,ID]
// --key identifies the same service request across start, resume, refine and assess.
import assert from "node:assert/strict";
import { createServer } from "node:http";
import test from "node:test";
import extension from "../index.ts";

const token = "synthetic-not-a-credential";
const question = "How do I restart?";
const evidence = {
  evidence: { id: "evidence:restart", page_path: "restart.md", text: "Restart the worker." },
  citation: { relative_path: "restart.md" }, snippet: "Restart the worker.",
  score: 1, reason: "match", trace: {},
};
const result = (overrides: Record<string, unknown> = {}) => ({
  plan: { key: "request-1", question, mode: "basic", published_version: "v1", visible_set: "visible", outcome: null, reason: "evidence returned for host review", progress: 1 },
  evidence: [evidence], outcome: null, reason: "evidence returned for host review", ...overrides,
});

async function exercise(
  replies: object[],
  run: (fixture: { command: (args: string, ctx: any) => Promise<void>; ctx: any; calls: any[]; requests: string[]; output: string[]; statuses: string[] }) => Promise<void>,
  guard?: string,
) {
  const calls: any[] = [];
  const requests: string[] = [];
  const server = createServer((request, response) => {
    response.setHeader("connection", "close");
    requests.push(request.method ?? "");
    const chunks: Buffer[] = [];
    request.on("data", (chunk: Buffer) => chunks.push(chunk));
    request.on("end", () => {
      const message = JSON.parse(Buffer.concat(chunks).toString());
      assert.equal(request.headers.authorization, `Bearer ${token}`);
      if (message.id === undefined) { response.writeHead(202).end(); return; }
      let payload: unknown;
      if (message.method === "initialize") {
        payload = { protocolVersion: message.params.protocolVersion, capabilities: { tools: {} }, serverInfo: { name: "fixture", version: "1" } };
      } else if (message.method === "tools/list") {
        payload = { tools: [{ name: "plan_knowledge", description: "Plan", inputSchema: { type: "object", properties: {} } }] };
      } else if (message.method === "tools/call") {
        calls.push(message.params);
        const value = replies[Math.min(calls.length - 1, replies.length - 1)];
        payload = { content: [{ type: "text", text: JSON.stringify(value) }], structuredContent: value, isError: false };
      } else {
        response.writeHead(400).end(); return;
      }
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ jsonrpc: "2.0", id: message.id, result: payload }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const previous = { ...process.env };
  try {
    const address = server.address();
    assert(address && typeof address === "object");
    Object.assign(process.env, {
      LUMIO_WORKSPACE_URL: `http://127.0.0.1:${address.port}`,
      LUMIO_WORKSPACE_AUTH_MODE: "local-token",
      LUMIO_WORKSPACE_API_TOKEN: token,
      LUMIO_WORKSPACE_ALLOWED_MODELS: "fixture/allowed",
    });
    if (guard === undefined) delete process.env.LUMIO_WORKSPACE_DISCLOSURE_GUARD;
    else process.env.LUMIO_WORKSPACE_DISCLOSURE_GUARD = guard;
    const output: string[] = [];
    const statuses: string[] = [];
    const commands = new Map<string, any>();
    extension({
      registerMcpServer() {}, on() {}, appendEntry() {},
      sendUserMessage: (message: string) => output.push(message),
      registerCommand: (name: string, command: any) => commands.set(name, command.handler),
    } as never);
    const ctx = {
      cwd: process.cwd(), model: { provider: "fixture", id: "not-allowlisted" },
      ui: { setStatus: (_key: string, message: string) => statuses.push(message), notify: (message: string) => output.push(message) },
      sessionManager: { getBranch: () => [] },
    };
    const command = commands.get("workspace-query");
    assert(command, "/workspace-query must be registered");
    await run({ command, ctx, calls, requests, output, statuses });
  } finally {
    for (const key of Object.keys(process.env)) if (!(key in previous)) delete process.env[key];
    Object.assign(process.env, previous);
    server.closeAllConnections();
    server.close();
  }
}

function args(calls: any[]) {
  assert(calls.every((call) => call.name === "plan_knowledge"));
  return calls.map((call) => call.arguments);
}

test("start, resume and refine preserve identity and show evidence and off-mode continuation", async () => {
  const context = result({ plan: { key: "request-1", question, mode: "local", graph_context: ["Network Topology"], outcome: null, reason: "new graph context, no new Evidence", progress: 2 }, evidence: [], reason: "new graph context, no new Evidence" });
  await exercise([result(), result(), context], async ({ command, ctx, calls, output, statuses }) => {
    await command(`${question} --mode basic --key request-1`, ctx);
    assert.match(output.join("\n"), /Restart the worker/);
    await command(`${question} --mode basic --key request-1 --resume`, ctx);
    await command(`${question} --key request-1 --refine '{"question":"How do I restart?","mode":"local","seeds":["Network"]}'`, ctx);
    const requests = args(calls);
    assert.deepEqual(requests.map((r) => [r.action, r.key]), [["start", "request-1"], ["resume", "request-1"], ["refine", "request-1"]]);
    assert.deepEqual(requests[0].understanding, { question, mode: "basic" });
    assert.deepEqual(requests[1].understanding, { question, mode: "basic" });
    assert.deepEqual(requests[2].understanding, { question, mode: "local", seeds: ["Network"] });
    assert.match(output.join("\n"), /Network Topology/);
    assert.doesNotMatch(output.join("\n"), /budget_exhausted|expired/i);
    assert.match(statuses.join("\n"), /Disclosure guard OFF/);
  });
});

test("displays service capability guidance and clarification candidates", async () => {
  const guidance = "Global Search needs prepared Community Reports for this exact Published Version and visible set";
  const unavailable = result({ plan: { key: "request-1", outcome: "capability_unavailable", reason: guidance }, evidence: [], outcome: "capability_unavailable", reason: guidance });
  const unclear = result({ plan: { key: "request-1", ambiguous_seeds: [{ seed: "shared", candidates: ["entity:alpha", "entity:beta"] }], outcome: "needs_clarification" }, evidence: [], outcome: "needs_clarification", reason: "seed does not resolve to exactly one Entity: shared" });
  await exercise([unavailable, unclear], async ({ command, ctx, output }) => {
    await command(`${question} --key request-1`, ctx);
    assert.match(output.join("\n"), /capability_unavailable/);
    assert.match(output.join("\n"), /prepared Community Reports/);
    await command(`${question} --key request-1 --resume`, ctx);
    assert.match(output.join("\n"), /needs_clarification/);
    assert.match(output.join("\n"), /entity:alpha/);
    assert.match(output.join("\n"), /entity:beta/);
  });
});

test("displays exhaustion and expiry only as returned by the service", async () => {
  const exhausted = result({ plan: { key: "request-1", outcome: "budget_exhausted", reason: "knowledge operation limit 16 reached" }, evidence: [], outcome: "budget_exhausted", reason: "knowledge operation limit 16 reached" });
  const expired = result({ plan: { key: "request-1", outcome: "budget_exhausted", reason: "request deadline expired" }, evidence: [], outcome: "budget_exhausted", reason: "request deadline expired" });
  await exercise([exhausted, expired], async ({ command, ctx, output }) => {
    await command(`${question} --key request-1`, ctx);
    assert.match(output.join("\n"), /budget_exhausted/);
    assert.match(output.join("\n"), /knowledge operation limit 16 reached/);
    await command(`${question} --key request-1 --resume`, ctx);
    assert.match(output.join("\n"), /request deadline expired/);
  });
});

test("assessment sends supporting Evidence IDs with the same key", async () => {
  const assessment = result({ evidence: [], outcome: "sufficient", reason: "host assessment named supporting Evidence" });
  const delivered = { key: "request-1", read_key: "read-1", status: "delivered", evidence: [evidence] };
  const replayed = { ...delivered, status: "replayed", evidence: [] };
  await exercise([assessment, delivered, replayed], async ({ command, ctx, calls, output }) => {
    await command(`${question} --key request-1 --assess evidence:restart,evidence:second`, ctx);
    assert.deepEqual(args(calls)[0], { action: "assess", key: "request-1", supporting: ["evidence:restart", "evidence:second"] });
    await command(`--key request-1 --read-passage evidence:restart --read-key read-1`, ctx);
    assert.deepEqual(args(calls)[1], {
      action: "read_passage", key: "request-1", evidence_id: "evidence:restart", read_key: "read-1",
    });
    assert.match(output.at(-1)!, /Restart the worker/);
    assert.equal(calls.length, 2);
    await command(`--key request-1 --read-passage evidence:restart --read-key read-1`, ctx);
    assert.deepEqual(args(calls)[2], args(calls)[1]);
    assert.match(output.at(-1)!, /replayed/);
    assert.doesNotMatch(output.at(-1)!, /Restart the worker/);
    assert.equal(calls.length, 3);
  });
});

test("no host budget fields or timer are introduced for a query", async () => {
  await exercise([result()], async ({ command, ctx, calls }) => {
    const original = globalThis.setTimeout;
    const timers: number[] = [];
    globalThis.setTimeout = ((handler: any, delay?: number, ...rest: any[]) => {
      timers.push(delay ?? 0);
      return original(handler, delay, ...rest);
    }) as typeof setTimeout;
    try { await command(`${question} --key request-1`, ctx); }
    finally { globalThis.setTimeout = original; }
    assert.deepEqual(timers, []);
    assert.deepEqual(args(calls)[0], { action: "start", key: "request-1", understanding: { question, mode: "basic" } });
  });
});

test("enforced disclosure blocks a non-allowlisted model before any MCP request", async () => {
  await exercise([result()], async ({ command, ctx, calls, requests, output, statuses }) => {
    await command(`${question} --key request-1`, ctx);
    assert.deepEqual(calls, []);
    assert.deepEqual(requests, []);
    assert.match(statuses.join("\n") + output.join("\n"), /blocked/i);
  }, "enforce");
});

test("graph and global queries send scope, seeds and report citations without overrides", async () => {
  await exercise([result()], async ({ command, ctx, calls, output }) => {
    await command(`${question} --mode local --seed Network --key k1`, ctx);
    await command(`${question} --mode local --seed Network --key k1 --resume`, ctx);
    await command(`${question} --mode path --from A --to B --key k2`, ctx);
    const sent = args(calls);
    assert.deepEqual(sent[0].understanding, { question, mode: "local", seeds: ["Network"] });
    assert.deepEqual(sent[1].understanding, sent[0].understanding);
    assert.deepEqual(sent[2].understanding, { question, mode: "path", seeds: ["A", "B"] });
    await command(`${question} --mode path --from A --to B --key k4 --graph-context`, ctx);
    assert.deepEqual(args(calls)[3].understanding, {
      question, mode: "path", seeds: ["A", "B"], projection: "graph_context",
    });
    await command(`${question} --mode global --scope discovery --key g1`, ctx);
    assert.deepEqual(args(calls)[4], {
      action: "start", key: "g1", understanding: { question, mode: "global", scope: "discovery" },
    });
    const reportCitations = [{ report_set_id: "set-a", report_id: "ops", section_id: "summary" }];
    await command(`--key g1 --assess evidence:restart --report-citations '${JSON.stringify(reportCitations)}'`, ctx);
    assert.deepEqual(args(calls)[5], {
      action: "assess", key: "g1", supporting: ["evidence:restart"], report_citations: reportCitations,
    });
    const entityFlags = `${question} --mode local --seed Network --entity-resolution semantic --key e1`;
    await command(entityFlags, ctx);
    await command(`${entityFlags} --resume`, ctx);
    const entityUnderstanding = { question, mode: "local", seeds: ["Network"], entity_resolution: { mode: "semantic" } };
    assert.deepEqual(args(calls).slice(6), [
      { action: "start", key: "e1", understanding: entityUnderstanding },
      { action: "resume", key: "e1", understanding: entityUnderstanding },
    ]);
    const before = calls.length;
    await command(`${question} --mode global --entity-resolution lexical --key g2`, ctx);
    await command(`${question} --mode global --graph-context --key g2`, ctx);
    await command(`${question} --mode local --key k3`, ctx);
    await command(`${question} --mode path --seed A --key k3`, ctx);
    assert.equal(calls.length, before);
    assert.match(output.join("\n"), /needs at least one --seed/);
  });
});

test("malformed follow-ups are rejected with zero requests", async () => {
  await exercise([result()], async ({ command, ctx, calls, requests }) => {
    for (const bad of [`--refine null`, `--refine '{}'`, `--refine '{"question":"q","mode":"x"}'`, `--assess A, B`, `--assess A,,B`, `--assess 'A,'`]) {
      await command(`${question} --key k ${bad}`, ctx);
    }
    await command(`--key k --read-passage evidence:restart --read-key r --mode basic`, ctx);
    assert.deepEqual(calls, []);
    assert.deepEqual(requests, []);
  });
});

test("the request key is shown before the first request", async () => {
  await exercise([result()], async ({ command, ctx, output }) => {
    await command(question, ctx);
    assert.match(output[0], /key=[0-9a-f-]{36}/);
  });
});

test("non-2xx shows service error fields, not headers or tokens", async () => {
  const server = createServer((_req, res) => {
    res.setHeader("connection", "close");
    res.writeHead(401, { "content-type": "application/json", "www-authenticate": "Bearer secret-header" });
    res.end(JSON.stringify({ error: "invalid_token", error_description: "token expired" }));
  });
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  const { planKnowledge } = await import("../query.ts");
  try {
    const address = server.address() as { port: number };
    await assert.rejects(planKnowledge(`http://127.0.0.1:${address.port}`, token, {}), (error: Error) => {
      assert.match(error.message, /401.*invalid_token: token expired/);
      assert.doesNotMatch(error.message, new RegExp(`${token}|secret-header`));
      return true;
    });
  } finally { server.closeAllConnections(); server.close(); }
});
