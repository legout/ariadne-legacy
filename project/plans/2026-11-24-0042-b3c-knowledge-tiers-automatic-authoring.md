# Plan 0042-B3C: knowledge tiers and automatic authoring (B3 + C, one candidate)

**Status:** owner-approved revision 1, 2026-12-03 ("approved", Pi conversation, PR #350), with the
integration-branch option of the handoff. Approval covers ticketization, not execution authority.
Sources: [spec 0042 r5](../specs/2026-11-24-0042-knowledge-changes-review-revert.md) (B3) and
[spec 0041 r3](../specs/2026-11-24-0041-automatic-authoring.md) (C), both owner-approved
2026-12-03 (PR #349, `85ee5ff`), with ADR-0031..0034 accepted. Umbrella
[0037 r2](../specs/2026-11-18-0037-simple-ariadne.md), epic #127. Base: `main` **after B2
(#338/#339) and candidate S (#343–#345) land**; refresh before execution.

## Goal and boundaries

Deliver tier K (`publish`, `review`, `revert`, served `knowledge_revision`, `unreviewed`
markers, workspace tiers) and automatic authoring (`draft`, enrichment, `import`,
`save-example`, `promote`, `gaps`) as **one isolated candidate**: one integration branch,
one independent review, one full CI gate (0041 §8, 0042 §10). Governed calculation,
the compiler, grain guard, Policy Closure, `verify_release`, execution identity and B2's
`sql` guard are not weakened. B2 and S code is consumed unchanged except for the
additive §4.8 keys (0042 §3.4.8).

**Capture checkpoint:** decisions are recorded (ADR-0031..0034 accepted; Lumio ADR-0029
and shared ADR-0029 amended in `85ee5ff`). Vocabulary is not yet in `CONTEXT.md`; task D
adds it. Planning Contract v1; installed provenance `unknown`.

**Real callers and environment:** the human operator on a TTY (`publish --grant`,
`review`, `approve`, first publication); coding agents through CLI and MCP (`publish`,
`revert`, `draft`, `import`, `promote`, `gaps`, `save_example`) under the operator's
account; remote MCP clients with a bearer token (`--http-container`); workspace readers,
contributors and reviewers over HTTPS. Untrusted inputs: agent-submitted pages and
Examples, imported files, LLM responses, remote MCP calls. Protected assets: the served
release and record, granted sources, private originals, the private profile (grant,
LLM key, allowlist), the run log.

**Ownership:** single writer per task, tasks strictly sequential on the integration
branch (shared Core files: `cli.py`, `serve.py`, `lumio_context.py`, `admission.py`,
`approve.py`, `draft.py`). `lumio_workspace/*`, root `uv.lock`, Core `pyproject.toml`
and `.github/workflows/ci.yml` have one owner at a time.

## Requirement map

| Spec | Task |
| --- | --- |
| 0042 §11 uncertainties 1–6 | P0 |
| 0042 §3.4, §3.5, §3.4.8 (+ 0040 §4.8 keys), §7.3–4, §7.9–10; AC16, AC17, AC21, AC24 | K1 |
| 0042 §3.2, §3.3, §4.1, §4.4; AC1, AC2, AC7–15, AC22, AC26 | K2 |
| 0042 §4.2, §4.3; AC3–6 | K3 |
| 0042 §5, `status`; AC18–20 | K4 |
| 0042 §4.5, §6; AC23, AC25 | K5 |
| 0041 §3.1–3.3; AC1–5 | C1 |
| 0041 §3.4.1–6; AC6–7 | C2 |
| 0041 §3.5; AC8 | C3 |
| 0041 §3.4.7, §4.0, §4.1; AC9, AC15 | C4 |
| 0041 §4.2; AC10–12, AC16 | C5 |
| 0041 §4.3; AC13, AC17 | C6 |
| 0041 §7, 0042 §9; vocabulary, guidance | D |
| 0041 AC14, 0042 AC27, end-to-end | V |

## Testing policy

Deep lane, test-first per root `AGENTS.md`: for each acceptance example without
coverage one failing test whose expected value comes from the spec's acceptance example
(fixture: 0041 §6.1 `retail.duckdb`, `sum_amount` = **200**), then green. Extend the named
existing test files first. Core focused checks serially from
`products/ariadne/packages/ariadne-data`:
`PYTHONPATH=../../../.. uv run pytest -q --basetemp=/tmp/b3c-<task>-bt tests/<file>.py`,
then delete the basetemp. Workspace from `products/lumio`:
`uv run pytest -q packages/lumio-workspace/tests/<file>.py`. Ruff per touched area. Full
gate: the PR's `CI` and `lumio-lancedb-wheel` workflows; never the full suite locally.
Reuse green evidence across tasks unless the delta touches it.

## Tasks

### P0 — Resolve 0042 §11 against code (read-only; gate)

- [ ] Answer each of 0042 §11.1–6 with file/line evidence in one issue comment:
  1. whether native retrieval (`lumio_wiki/page_search.py`, `knowledge_base.py`,
     `retrieval.py`, `ariadne_context.py`) returns pages of every Lifecycle from a
     Published Version; prove with one throwaway local run over a version holding a
     `review` and an `approved` page;
  2. the countersignature record form (commit trailer vs one record file) and the
     recovery journal form; whether `draft.py`'s source-approval journal
     (`source_txn.json`) can carry the knowledge candidate;
  3. the exact files `git_authoring.py` writes for a page batch and for
     `remove_page_in_worktree`, split into Git deltas and private retention effects
     (0042 §3.3.2);
  4. where the publication commit lands relative to Git HEAD and B1's draft branch;
     where a failed approval's commit ends up;
  5. how the workspace BM25 cache is keyed (`lumio_workspace/app.py`
     `_retrieval_cache_dir(config, published_version)`);
  6. what `lumio_workspace/review.py` `ReviewService.decide` does for a contribution
     task today (#89), so K5 reuses it.
- **Gate:** if item 1 shows a Lifecycle is excluded, stop: a bounded Lumio change and a
  Lumio release are needed before K1 (owner decision, 0042 §11.1). If any answer
  contradicts the spec, stop and post `BLOCKED`. Otherwise record the chosen forms for
  items 2 and 4 in the comment; K1–K4 consume them.
- **Validation:** `no-new-test`; evidence is the comment. **Done:** six answers, gate
  outcome.

### K1 — Served record, journal and floating reads (`new-test`, high risk)

- **Files:** `admission.py` (served record `knowledge_revision`, one atomic rewrite),
  new `knowledge_publication.py` (journal `.ariadne/knowledge_pending.json`, recovery,
  stale set-aside), `lumio_context.py` (pinned pages from the release version, ordinary
  pages from `knowledge_revision`, `knowledge_revision: "unavailable"`), `query.py`,
  `context.py`/`discovery.py` and B2's `sql`/`context` result builders (additive keys),
  `serve.py`, `cli.py` text lines. Tests extend `test_context_admission.py`,
  `test_git_admission.py`, `test_context_browsing.py`, `test_serve.py`, `test_cli.py`.
- [ ] Reader rule: only the committed record is read; a journal never changes readers.
- [ ] Recovery: apply only the journal's own candidate after the three checks; remove a
  journal the record already names; set aside a stale one with a timestamp.
- [ ] `unreviewed` on `query`, `detail`, `context`, `sql`, `search`, `page`, discovery,
  derived from the countersignature match (stub "none countersigned" until K3).
- [ ] Additive 0040 §4.8 keys exactly as 0042 §3.4.8; no other §4.8 change.
- **Red → green:** AC21 (null and out-of-chain revision → no ordinary page,
  `knowledge_revision: "unavailable"`, missing required Policy still refuses before
  SQL); AC17 with a fault injected between native activation and record rewrite;
  AC24 upgrade refusal unchanged; one B2 `sql` and `context` success carries both keys.
- **Done:** readers never observe a mixed release/knowledge state; B2's existing
  `sql`/`context` tests pass with only the two keys added.

### K2 — Classification and `publish` (`new-test`, high risk)

- **Files:** new `knowledge_tiers.py` (pins from served release + active draft via the
  validation binding inventories; page changes; recomputed Git deltas vs P0.3),
  `knowledge_publication.py` (`publish`, named overlay on the knowledge head, unnamed
  whole-tree, Lifecycle demotion, offline validation order of 0042 §4.1.5),
  `profile_pair.py` (publication grant with Git identity and time), `cli.py`
  (`publish [PATH…]`, `--grant`, `--revoke`, TTY checks). Tests: new
  `tests/test_knowledge_publish.py` only if no existing admission test fits; otherwise
  extend `test_git_admission.py`.
- [ ] Original bytes and private stores are verified, never committed (0042 §3.3.2).
- [ ] First publication: TTY, exact page list, record with no release.
- [ ] `calculation_change` names every offending path; nothing is published partially.
- **Red → green:** AC1, AC2, AC7–15, AC22, AC26 with the spec's fixture.
- **Done:** a tier-K publication leaves release, digest, bindings, sources and grants
  byte-identical (0042 §7.1), read back from disk.

### K3 — `review`, `revert`, countersignature record (`new-test`, high risk)

- **Files:** `knowledge_publication.py`, record form from P0.2, `cli.py`
  (`review [PAGE…]`, `revert <PAGE>`), `lumio_context.py` (real countersignature match
  replaces K1's stub). Retire spec 0019's walkthrough name only where code still uses it.
- [ ] Identity = (page ID, content without Lifecycle, source-binding digest).
- [ ] One question per list; change between display and "yes" refuses.
- **Red → green:** AC3–6 (`never_reviewed`, `original_unavailable`, Lifecycle-only
  change stays reviewed).
- **Done:** no shipped agent interface produces a countersignature (MCP tool list and
  packaged skill unchanged except guidance).

### K4 — Calculation drafts coexist with tier K (`new-test`)

- **Files:** `draft.py` (slot pins `knowledge_revision`; automatic disjoint rebase in
  `validate`/`approve`; `stale_knowledge`), `approve.py` (consent display names the
  knowledge revision; single record rewrite with release + knowledge; countersign only
  pages the draft changed), `status.py`. Tests extend `test_draft.py`, `test_approve.py`,
  `test_status.py`.
- **Red → green:** AC18–20.
- **Done:** an approval never publishes a knowledge-stale snapshot.

### K5 — MCP `save_example` per deployment and workspace tiers (`new-test`, high risk)

- **Files:** `serve.py` (local = stdio or loopback `--http` with the private profile;
  remote = `--http-container`, other non-loopback `--http`, workspace-hosted;
  `review_backend_unavailable` when no workspace review backend is bound),
  `lumio_workspace/{review,app,analytics}.py` (served record resolution, markers,
  pending contribution invisible to Readers, `approve` runs the 0042 §3.5 route for
  exactly the reviewed change and countersigns with the reviewer, BM25 cache keyed by
  `knowledge_revision` per P0.5). Tests extend `test_serve.py`,
  `lumio-workspace/tests/test_workspace_review.py`, `test_workspace_retrieval.py`.
- **Red → green:** AC23 including standalone `--http-container` → refusal, working
  tree, record and native current byte-identical; AC25.
- **Done:** no workspace route approves, discards or rebases a calculation draft.

### C1 — Deterministic `draft` (`new-test`)

- **Files:** new `drafter.py` (reuses `profiler.py` SUMMARIZE/key/FK candidates and the
  planner's `relationship_target_audit`), `authoring_edits.py` (one atomic batch via the
  draft slot), `cli.py`. **CLI dispatch (0041 §10):** `ariadne draft` with no
  subcommand drafts all eligible sources; a first token equal to a B1 subcommand
  (`status`, `edit`, `rebase`, `discard`) dispatches to it; a source with such a name is
  drafted with `ariadne draft -- NAME`. Tests extend `test_draft.py`, `test_profiler.py`.
- **Red → green:** AC1 (`preview` **200**, `governed:false`; after approval `query`
  **200**, `governed:true`), AC2 byte-identical repeat and no write, AC3, AC4, AC5 (no
  connection opened for an ungranted source).
- **Done:** a granted source reaches a served metric without hand-written YAML.

### C2 — Optional LLM enrichment (`new-test`, security boundary)

- **Files:** new `enrichment.py` (stdlib `urllib.request`, no new dependency; no
  redirect follow; one retry; bounded bytes/time/tokens; key from the named env var in
  the header only), `profile_pair.py` (`llm.*` and the allowlist, not writable through
  authoring interfaces), `drafter.py` (provenance in edit records; `diff` and
  `draft status --json` heading). Tests: a local stub server in the existing test
  style (`test_draft.py`).
- **Red → green:** AC6, AC7 (no request without allowlist; payload has metadata but no
  one-row numeric value, path, key or unselected notes; changed document bytes refuse
  before a request; invalid proposal dropped; malformed response keeps the
  deterministic draft, exit 0).
- **Done:** captured request bodies contain only 0041 §3.4.3 inputs.

### C3 — `import` (`new-test`; optional extras)

- **Files:** `pyproject.toml` extra `converters` with pinned `apache-ossie-*` versions
  (optional, never base; approved by 0041 §3.5.1 and ADR-0032; root `uv.lock` single
  owner), new `imports.py`, `cli.py`; committed Wide World Importers export fixture;
  `.github/workflows/ci.yml` installs and import-tests the extra (0041 §8).
- **Red → green:** AC8 (whole-import validation; a `semantic_model` key writes
  nothing; missing extra names the `pip install`).
- **Done:** one import is one transaction. If a pinned converter is unavailable or
  needs a non-optional dependency, stop and post `BLOCKED`.

### C4 — `save-example` on tier K, `--saved`, document intake (`new-test`)

- **Files:** `answer_examples.py` (B2 `sql` record; `--saved` copies the exact text
  and reruns it through the ordinary `sql` path; consent and meaning still required),
  `knowledge_publication.py` named mode for the produced page, `cli.py`
  (`save-example [--file] [--saved]`), `serve.py` (`save_example(saved=…)`), `add`
  document route through the named mode. Tests extend `test_answer_examples.py`,
  `test_cli.py`, `test_serve.py`.
- **Red → green:** AC9 (ID in `context`'s `unreviewed`; SQL only with
  `--include-sql`; hidden from an out-of-scope caller; `[]` after `review`), AC15.
- **Done:** no Saved Query is created, changed or read as authority by an Example.

### C5 — `promote` (`new-test`)

- **Files:** new `promote.py` (sqlglot, never executed; planner-reproducible shapes
  only; the refusal table of 0041 §4.2), `cli.py` (`--example | --saved | --last`).
  Tests: new `tests/test_promote.py` (no existing promotion test fits).
- **Red → green:** AC10, AC11 (writes the metric, not the join; NULL group preserved;
  four refusal codes), AC12, AC16.
- **Done:** `promote` writes no relationship, `graph.yml` entry or approval.

### C6 — `gaps` (`new-test`)

- **Files:** new `gaps.py` (read-only over `.ariadne/runs.duckdb`; never creates a log;
  Saved Query coverage by normalized text and relation set at report time), `cli.py`.
  Tests extend B2's run-log test file.
- **Red → green:** AC13, AC17.
- **Done:** served state and run log byte-identical after `gaps`.

### D — Artifacts, vocabulary, guidance (`no-new-test`)

- [ ] `products/ariadne/CONTEXT.md`: 0042 §9 terms and 0041 §7 terms, including Saved
  Query vs Answer Example; Lumio `CONTEXT.md` note on *Published Version*.
- [ ] Specs 0007/0023: old Example write methods marked historical; spec 0024
  onboarding and `skill_assets/` guidance: `publish`/`revert` allowed for agents,
  `review`/`approve` human, `draft`/`import`/`promote`/`gaps`, the outbound allowlist.
- [ ] Comments on #89 and #90 at landing (0042 §9).
- **Validation:** existing `test_skill.py` and root `tests/test_skills_mirror.py`.

### V — Integrated proof and delivery gate

- [ ] On the assembled candidate, through the public CLI and MCP on the 0041 §6.1
  fixture: `init` → `add` → source `approve` → `draft` → `validate` → `preview` (200,
  `governed:false`) → `approve` → `query` (200, `governed:true`, `unreviewed: []`) →
  `publish --grant` → edit guide → `publish` → `search` shows its ID unreviewed →
  `review` → `sql … --save` → `save-example --saved` → `promote --saved` → `gaps`.
  Read back `.ariadne/current.json`, the countersignature record and Git: no original
  bytes committed.
- [ ] Workspace journey over HTTPS with two identities (0042 §10): pending contribution
  invisible → reviewer `approve` → served reviewed; `reject` publishes nothing.
- [ ] 0041 AC14 and 0042 AC27: existing guard, Policy Closure, `verify_release`,
  execution-identity and redaction tests pass untouched (CI).
- [ ] One independent review of the candidate against both specs (dispatch contract
  pasted); one fix pass and one delta recheck. Merge only with the owner's integration
  authority. No release implied; a Lumio release is needed only if P0's gate failed.

## Residual risks

- P0.1 may require a Lumio change and release before K1, which delays the candidate.
- K1 touches every reader; the additive keys change B2/S test expectations.
- C3 depends on published Ossie converter packages and their pins.
- Size: 14 sequential tasks on one branch; the single review at V is large.

## Handoff

On approval: `/to-issues` with one issue per task (P0, K1–K5, C1–C6, D, V), lane
`deep` (P0 `spike`, D `quick`), each `Depends on` its predecessor, all under epic #127,
blocked by #345. **Owner decision 2026-12-03:** task PRs target one integration branch
`candidate/0042-b3c`, created from `main` after #345 lands; only V merges that branch
into `main` (one candidate, one CI gate). Task PRs run CI against the integration
branch; V's PR against `main` is the full gate.

Planning Contract version 1; installed provenance `unknown`.
