import { randomUUID } from "node:crypto";

export const QUERY_USAGE =
  "Usage: /workspace-query <question> [--mode basic|local|path|global] [--key K] [--resume] " +
  "[--scope canonical|discovery] [--seed TITLE]... [--from TITLE --to TITLE] [--graph-context] " +
  "[--entity-resolution lexical|semantic] [--refine JSON] [--assess ID,ID [--report-citations JSON]] | " +
  "/workspace-query --key K --read-passage EVIDENCE_ID --read-key R";
const MODES = ["basic", "local", "path", "global"];

// Split like a shell: whitespace separates, single or double quotes group.
function tokens(input: string): string[] {
  return [...input.matchAll(/'([^']*)'|"((?:[^"\\]|\\.)*)"|(\S+)/g)].map(
    (match) => match[1] ?? match[2]?.replace(/\\(.)/g, "$1") ?? match[3],
  );
}

/** Build the plan_knowledge arguments; the key is reused verbatim across actions. */
export function parseQuery(input: string): { arguments: Record<string, unknown>; generatedKey: boolean } {
  const words: string[] = [];
  let mode: string | undefined;
  let scope: string | undefined;
  let reportCitations: string | undefined;
  let key: string | undefined;
  let resume = false;
  let refine: string | undefined;
  let assess: string | undefined;
  let graphContext = false;
  let entityResolution: string | undefined;
  let readPassage: string | undefined;
  let readKey: string | undefined;
  const seeds: string[] = [];
  let from: string | undefined;
  let to: string | undefined;
  const parts = tokens(input);
  for (let index = 0; index < parts.length; index++) {
    const part = parts[index];
    const value = () => {
      const next = parts[++index];
      if (next === undefined) throw new Error(`${part} needs a value. ${QUERY_USAGE}`);
      return next;
    };
    if (part === "--mode") mode = value();
    else if (part === "--scope") scope = value();
    else if (part === "--report-citations") reportCitations = value();
    else if (part === "--key") key = value();
    else if (part === "--resume") resume = true;
    else if (part === "--refine") refine = value();
    else if (part === "--assess") assess = value();
    else if (part === "--seed") seeds.push(value());
    else if (part === "--from") from = value();
    else if (part === "--to") to = value();
    else if (part === "--graph-context") graphContext = true;
    else if (part === "--entity-resolution") entityResolution = value();
    else if (part === "--read-passage") readPassage = value();
    else if (part === "--read-key") readKey = value();
    else words.push(part);
  }
  if (reportCitations !== undefined && assess === undefined) {
    throw new Error(`--report-citations requires --assess. ${QUERY_USAGE}`);
  }
  if (readPassage !== undefined || readKey !== undefined) {
    // An explicit reread of one delivered passage: nothing else goes with it.
    if (readPassage === undefined || readKey === undefined || !key) {
      throw new Error(`--read-passage needs --key and --read-key. ${QUERY_USAGE}`);
    }
    if (words.length || resume || refine !== undefined || assess !== undefined || graphContext || entityResolution !== undefined || seeds.length || from !== undefined || to !== undefined || mode !== undefined || scope !== undefined) {
      throw new Error(`--read-passage takes only --key and --read-key. ${QUERY_USAGE}`);
    }
    return { arguments: { action: "read_passage", key, evidence_id: readPassage, read_key: readKey }, generatedKey: false };
  }
  if ([resume, refine !== undefined, assess !== undefined].filter(Boolean).length > 1) {
    throw new Error(`Use only one of --resume, --refine or --assess. ${QUERY_USAGE}`);
  }
  if ((resume || refine !== undefined || assess !== undefined) && !key) {
    throw new Error(`--resume, --refine and --assess need the request's --key. ${QUERY_USAGE}`);
  }
  if (entityResolution !== undefined && (assess !== undefined || refine !== undefined)) {
    throw new Error(`--entity-resolution is for start/resume; put refinements in --refine JSON. ${QUERY_USAGE}`);
  }
  if (assess !== undefined) {
    const supporting = assess.split(",").map((id) => id.trim());
    if (supporting.some((id) => !id)) throw new Error(`--assess needs comma-separated IDs with no empty field. ${QUERY_USAGE}`);
    const arguments_: Record<string, unknown> = { action: "assess", key, supporting };
    if (reportCitations !== undefined) {
      let citations: unknown;
      try {
        citations = JSON.parse(reportCitations);
      } catch {
        throw new Error(`--report-citations needs a JSON array. ${QUERY_USAGE}`);
      }
      if (!Array.isArray(citations) || !citations.length) {
        throw new Error(`--report-citations needs a nonempty JSON array. ${QUERY_USAGE}`);
      }
      arguments_.report_citations = citations;
    }
    return { arguments: arguments_, generatedKey: false };
  }
  if (refine !== undefined) {
    let understanding: unknown;
    try {
      understanding = JSON.parse(refine);
    } catch {
      throw new Error(`--refine needs a complete structured understanding as JSON. ${QUERY_USAGE}`);
    }
    const object = understanding as { question?: unknown; mode?: unknown } | null;
    if (
      !object || typeof object !== "object" || Array.isArray(object) ||
      typeof object.question !== "string" || !object.question.trim() ||
      typeof object.mode !== "string" || !MODES.includes(object.mode)
    ) {
      throw new Error(`--refine needs an object with a non-empty question and mode basic|local|path|global. ${QUERY_USAGE}`);
    }
    return { arguments: { action: "refine", key, understanding }, generatedKey: false };
  }
  const question = words.join(" ");
  mode ??= "basic";
  if (!question) throw new Error(QUERY_USAGE);
  if (!MODES.includes(mode)) throw new Error(`--mode must be basic, local, path or global. ${QUERY_USAGE}`);
  if (from !== undefined || to !== undefined) {
    if (from === undefined || to === undefined) throw new Error(`--from and --to go together. ${QUERY_USAGE}`);
    seeds.push(from, to);
  }
  if (seeds.some((seed) => !seed.trim())) throw new Error(`Seeds must not be empty. ${QUERY_USAGE}`);
  if ((mode === "basic" || mode === "global") && seeds.length) throw new Error(`--mode ${mode} takes no seeds. ${QUERY_USAGE}`);
  if (mode === "local" && !seeds.length) throw new Error(`--mode local needs at least one --seed. ${QUERY_USAGE}`);
  if (mode === "path" && seeds.length !== 2) throw new Error(`--mode path needs exactly two seeds (--from/--to or two --seed). ${QUERY_USAGE}`);
  if (graphContext && mode !== "local" && mode !== "path") throw new Error(`--graph-context needs --mode local or path. ${QUERY_USAGE}`);
  const understanding: Record<string, unknown> = seeds.length ? { question, mode, seeds } : { question, mode };
  if (scope !== undefined) {
    if (mode === "basic" || !["canonical", "discovery"].includes(scope)) {
      throw new Error(`--scope canonical|discovery needs local, path or global mode. ${QUERY_USAGE}`);
    }
    understanding.scope = scope;
  }
  if (graphContext) understanding.projection = "graph_context";
  if (entityResolution !== undefined) {
    if (mode === "global" || !["lexical", "semantic"].includes(entityResolution)) {
      throw new Error(`--entity-resolution lexical|semantic needs basic, local or path mode. ${QUERY_USAGE}`);
    }
    understanding.entity_resolution = { mode: entityResolution };
  }
  return {
    arguments: { action: resume ? "resume" : "start", key: key ?? randomUUID(), understanding },
    generatedKey: !key,
  };
}

/** One stateless Streamable HTTP MCP tools/call of plan_knowledge; the result is returned unchanged. */
export async function planKnowledge(baseUrl: string, token: string, args: Record<string, unknown>): Promise<unknown> {
  const endpoint = `${baseUrl.replace(/\/$/, "")}/mcp`;
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
    Accept: "application/json, text/event-stream",
  };
  let id = 0;
  const send = async (method: string, params: Record<string, unknown>, notification = false) => {
    const response = await fetch(endpoint, {
      method: "POST",
      headers,
      body: JSON.stringify({ jsonrpc: "2.0", method, params, ...(notification ? {} : { id: ++id }) }),
    });
    if (!response.ok) {
      let detail = response.statusText;
      try {
        const body = (await response.json()) as { error?: unknown; error_description?: unknown };
        const parts = [body.error, body.error_description].filter((x): x is string => typeof x === "string" && !!x);
        if (parts.length) detail = parts.join(": ");
      } catch {
        // Not a JSON body: the status text above is the diagnostic.
        detail = response.statusText;
      }
      throw new Error(`workspace query failed (${response.status}): ${detail}`);
    }
    const session = response.headers.get("mcp-session-id");
    if (session) headers["Mcp-Session-Id"] = session;
    if (notification) return undefined;
    const message = (await response.json()) as { result?: any; error?: { message?: string } };
    if (message.error) throw new Error(`workspace query failed: ${message.error.message ?? "error"}`);
    return message.result;
  };
  const init = await send("initialize", {
    protocolVersion: "2025-06-18",
    capabilities: {},
    clientInfo: { name: "lumio-pi-workspace", version: "0.1.0" },
  });
  headers["MCP-Protocol-Version"] = init.protocolVersion;
  await send("notifications/initialized", {}, true);
  const result = await send("tools/call", { name: "plan_knowledge", arguments: args });
  if (result.isError) {
    const text = (result.content ?? []).map((item: { text?: string }) => item.text ?? "").join("\n");
    throw new Error(`plan_knowledge refused: ${text}`);
  }
  return result.structuredContent ?? JSON.parse(result.content?.[0]?.text ?? "null");
}
