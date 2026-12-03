# Pi workspace client

**Accepted interim limitation — 2026-11-05:** The owner explicitly accepted the current API-token exposure for continued development, then authorized commit/merge/push and cleanup in BB `thr_26ccqihn5b`. Pi's default shell inherits its process environment: a model-callable shell or equivalent local tool can expose `LUMIO_WORKSPACE_API_TOKEN` in tool output, session history and model requests. The placeholder header alone does not isolate that secret. Until supported host isolation is qualified, use synthetic credentials/data only; do not claim secret isolation or real-user/private-HTTPS qualification. Browser credentials remain forbidden in Pi. This is a documented accepted development risk, not a fixed defect, a production-use grant, or completion of the remaining live checks.

A dependency-free Pi extension that registers the configured Streamable HTTP MCP server in an explicit `local-token` or `entra` mode. Local mode sends the current user's API token through Pi's supported `Authorization` header environment placeholder; it does not require Entra settings or request the token in conversation. Entra mode retains the pre-registered public-client OAuth flow and never falls back to local authentication. Browser sign-in credentials and cookies are separate and are never supplied to Pi or the model. Every workspace tool — including the R1 `retrieve_knowledge` Evidence tool — is covered by the same `mcp__lumio_workspace__*` prefix rule, so no per-tool allowlist exists or is needed.

`/workspace` shows connection guidance and whether the current provider/model is allowed by the owner’s disclosure policy; `/mcp` inspects the connection and, in Entra mode, performs OAuth sign-in. See [Shared workspace how-to](../../docs/howto-shared-workspace.md) for exact settings and the operator qualification recipe. Install this directory as a trusted Pi extension package, then reload Pi.

`/workspace-query <question> [--mode basic|local|path|global] [--scope canonical|discovery] [--seed TITLE]... [--from TITLE --to TITLE] [--key K] [--resume] [--refine JSON] [--assess ID,ID]` (explicit `local-token` mode) calls the Workspace `plan_knowledge` tool and hands the result to the model exactly as returned. `--key` names one service request across start, resume, refine and assess; without it a key is generated and shown, and you must pass it to resume, refine or assess. A `local` start needs at least one `--seed`; a `path` start exactly two (`--from/--to` or two `--seed`); `--resume` repeats the same arguments (nothing is stored client-side). The key is shown before the first request. With Entra sign-in the command refuses: ask the agent to call the registered, already authenticated `plan_knowledge` MCP tool. `--refine` takes a complete structured understanding as JSON; `--assess` takes supporting evidence IDs. The client adds no provider hook, result count, payload clamp or deadline. With `LUMIO_WORKSPACE_DISCLOSURE_GUARD=enforce` and a non-allowlisted model the command is blocked before any request; otherwise it is not checked. Observed so far: the command's request sequence and key reuse against a synthetic local loopback server in `tests/query.test.ts`. That is a client check only; it is no claim about a live Workspace service beyond what that separate proof shows.

Add `--graph-context` to a local or path query (and repeat it on `--resume`)
for typed graph structure and its exact Claim-anchor Evidence. In a refinement,
set `projection` to `"graph_context"` in the complete JSON input. A path or
navigation link is not Evidence. To reread a previously delivered Claim anchor
on the same request and Published Version, use
`/workspace-query --key K --read-passage E --read-key R` by itself. A retry of
`R` returns metadata only; a distinct read key deliberately requests the text
again, subject to current authorization and the service limits. Pi does not
reread automatically. With Entra, use the same `plan_knowledge` action through
the registered authenticated MCP tool.

For a basic, local, or path request, add `--entity-resolution lexical|semantic`
to opt in on start and repeat it on resume. The service returns a resolution
trace with scores or the reason it could not seed; candidates are not Evidence.
Choose a seed explicitly in `--refine JSON`, which can include
`entity_resolution` and aligned supplied query vectors. Pi never encodes,
chooses a model, or refines automatically. Semantic resolution has no default
policy and is a synthetic qualification route only, not enabled for ordinary use.

Use `--mode global --scope canonical` for thematic retrieval when the
operator has activated reports for the shared view. Global assessment takes
`--assess ID,ID --report-citations '[{"report_set_id":"…","report_id":"…","section_id":"…"}]'`.
Check every report-derived statement against its member passages; keep its
`generated-unverified` status and do not infer exhaustive counts or rankings.
Reopen an exact section with the registered `read_report` MCP tool. Supply
the same query's `request_key` and a deliberate `read_key`; no automatic reread
or key reset occurs. The same disclosure rule applies to these tools.

`read_knowledge` and `retrieve_knowledge` results carry every authored source attribution with a version-qualified reference action URL. That action is not a bearer link and grants nothing by itself: a human opens it in their own authenticated browser, where current membership and the separate `inspect_source` capability are re-checked before the exact admitted original is delivered as a safe attachment. There is no MCP tool that fetches originals: Pi never receives original bytes, pending-review candidates, or private availability metadata, and opening originals is outside the model surface by design.

The disclosure guard is **OFF by default**: the status reads "Disclosure guard OFF — model recipient not checked; workspace content/history may be sent" and nothing is denied for its model, even if `LUMIO_WORKSPACE_ALLOWED_MODELS` is set. A Pi admin enables it with the exact value `LUMIO_WORKSPACE_DISCLOSURE_GUARD=enforce` in the Pi environment (not W server config). Read permission is not recipient approval. With the guard ON, workspace reads are blocked before the MCP call when `LUMIO_WORKSPACE_ALLOWED_MODELS` does not contain the exact current `provider/model`, including after a model change. Once a workspace result enters the session, a provider request carrying that retained history is aborted before network I/O for a nonallowed model, including after switching or resuming. A persistent disclosure marker retains that protection when compaction removes the original tool result; unrelated clean conversations are not blocked. Manual/automatic compaction and branch summarization are cancelled before their separate provider requests for a nonallowed model with retained workspace material; allowed-model and unrelated-conversation summarization remain available. This is trusted-client disclosure policy, not remote attestation.

A compatible local build check using the installed Bun runtime is:

```sh
bun build index.ts --target=node \
  --external @earendil-works/pi-coding-agent \
  --outdir /tmp/lumio-pi-workspace-build
```
