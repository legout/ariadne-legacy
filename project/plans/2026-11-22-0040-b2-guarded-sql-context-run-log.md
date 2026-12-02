# Plan 0040-B2: guarded SQL, context pack and run log

**Revision 2 proposed 2026-12-02** against [spec 0040 r4](../specs/2026-11-22-0040-one-cli-simple-governance.md) (proposed). r2 replaces the function table with the owner-approved broader list (decision 2026-12-02 on #338), adds the system-origin and spelling rules to T1, Workspace `sql` to T2 and T5, the context-pack switch to T4, and a separate candidate S for Saved Queries after B2. Until the owner approves r2 as written, revision 1 below this line remains the approved text for the parts r2 does not change. Base: refresh from `main` before execution (`2de3a10` at r2).

**Revision 1 status: owner-approved for ticketization, 2026-12-01; not execution authority.** Owner chose “Freigeben” after the plan and its explicit function table were presented. Base: `9042ff313367cbf9f94db53cf7e10625464d884d`. Behavioral source: [spec 0040 r3](../specs/2026-11-22-0040-one-cli-simple-governance.md), §§4–6, 8–9, owner-approved 2026-11-22; B1 landed via #130/#135. This plan covers B2 only. The approved function table is a **bounded B2 subset**, not an assertion that all Ossie expressions are valid DuckDB SQL. No writer dispatch, source/provider access, integration, deployment or release is authorized by this plan approval.

## Goal and boundaries

Deliver `ariadne sql` and `ariadne context` through CLI and MCP; log the named operations without caller secrets; replace `define_metric` and `query_records` in the same candidate, including the Workspace cutover. SQL and context are always `governed:false`. Source Approval, served-revision pinning, Policy disclosure, existing audience/data grants and the governed route remain binding. The query executes as checked, with no rewrite between authorization and execution. B3/C, automatic authoring and new providers are out of scope. r2: Workspace `sql` behind the caller's data grant is in scope (T2/T5); Saved Queries are candidate S after B2.

**Capture checkpoint:** Ariadne `CONTEXT.md` currently lacks Ad-hoc Query, Context Pack and Run Log; T5 adds them as required by spec §7 and reconciles the remaining changed terms. The decision for `products/ariadne/project/adr/0030-guarded-ad-hoc-sql.md` is already specified in §7 and its text is proposed, not accepted until owner approval. The spec leaves the exact §4.1 function allow-list to this plan: the table below is the owner-approved bounded decision. Planning Contract v1; installed provenance unknown.

**Evidence and safety boundary:** a normal analyst or agent supplies SQL and a question; the protected assets are approved data, credentials, the served release and the private run log. DuckDB's lock alone is insufficient: [the local probe](../research/2026-11-19-lockdown-spike.md) recorded scan, S3 and Postgres gaps; its live S3/Postgres cases were not repeated under DuckDB 2.x. Never trust a catalog-defined macro, table function, arbitrary path or unapproved relation. S3 containment is not inferred from `lock_down`.

**Candidate and parallel ownership:** B2 is one isolated integration candidate; never ship an intermediate revision-5 selector while old dispatch is present or remove old operations before their replacement/refusal exists. Stages below are ordered contracts, not separately mergeable PRs. A single writer owns shared Core files. G3/#119 may work independently in a separate worktree, but `lumio_workspace/analytics.py`, any shared Workspace test, root `uv.lock`, and `.github/workflows/ci.yml` must have a single owner at a time; before integration inspect actual diffs and serialize overlapping edits. B2's Workspace cutover is explicitly in `analytics.py`; #119 has merged (`075451a`), so B2 starts from that state; it changed `ci.yml` and `uv.lock`, which B2 must refresh rather than overwrite. Do not copy a stale checkout or overwrite another candidate. The existing user modification in the main checkout is not part of this work.

## Approved function allow-list and parser policy

The tables below are the entire named-call allow-list (r2: owner-approved broader list, 2026-12-02). Names are compared under DuckDB 2.0.0's **serialized** spelling, case-insensitively. A name counts only when, in the executing session, it resolves to the **internal function of the `system` catalog**; a same-named user or catalog macro shadows a built-in (observed locally) and is refused. All r2 entries were checked to exist as internal built-ins on DuckDB 2.0.0. `UNNEST`, every table function, `read_*`, `glob`, `query`, `postgres_query`, metadata functions and every non-system macro stay refused at any depth. Do not consult a live catalog to enlarge the list.

| Class | Allowed names (serialized spelling) | Focused independent example |
|---|---|---|
| Operators | `+`, `-` (also unary), `*`, `/`, `//`, `%`, `\|\|`, `~~` (LIKE), `~~*` (ILIKE), `!~~`, `!~~*` | `a + b` for 2 and 3 is 5; `'abc' LIKE 'a%'` is true. |
| Aggregate | `sum`, `count`, `count_star`, `avg`, `min`, `max`, `median`, `stddev`, `stddev_pop`, `stddev_samp`, `variance`, `string_agg`, `count_if`, `approx_count_distinct`, `quantile_cont`, `quantile_disc`, `mode`, `any_value`, `arg_max`, `arg_min`, `bool_and`, `bool_or`, `corr`, `covar_pop`, `regr_slope` | `COUNT(*)` over 3 rows is 3; `string_agg` of `a`,`b` with `,` is `a,b`; `quantile_cont(x, 0.5)` of 1,2,3 is 2. |
| Window | `row_number`, `rank`, `dense_rank`, `ntile`, `lag`, `lead`, `first_value`, `last_value`, `nth_value`, `cume_dist`, `percent_rank` | `ROW_NUMBER() OVER (ORDER BY x)` returns 1, 2 for x=10, 20. |
| Math | `abs`, `ceil`, `floor`, `round`, `trunc`, `sign`, `sqrt`, `exp`, `ln`, `log`, `power`, `greatest`, `least` | `ABS(-3)` returns 3. |
| Date/time | `year`, `quarter`, `month`, `day`, `hour`, `minute`, `second`, `date_part` (also `EXTRACT`), `date_trunc`, `datediff`, `date_diff`, `date_sub`, `epoch`, `epoch_ms`, `make_date`, `make_time`, `make_timestamp`, `now`, `today`, `age`, `last_day`, `dayofweek`, `isodow`, `week`, `to_days`, `to_months`, `to_years` (the `INTERVAL` literal forms); `CURRENT_DATE` (a column reference; spec §4.1.3.2 rule) | `YEAR(DATE '2024-01-02')` is 2024; `DATE '2024-01-31' - INTERVAL 1 DAY` is 2024-01-30. |
| String | `length`, `upper`, `lower`, `trim`, `substring`, `left`, `right`, `concat`, `replace`, `contains`, `starts_with`, `ends_with`, `regexp_matches`, `regexp_extract`, `regexp_replace`, `strftime`, `strptime`, `string_split` (with list indexing `[n]`), `lpad`, `rpad`, `strpos`, `position` | `UPPER('ab')` is `AB`; `string_split('a,b', ',')[2]` is `b`. |
| System macros | `nullif`, `if`, `date_add`, `split_part` — only when resolved to DuckDB's internal `system` macro | `nullif(0, 0)` is NULL; `split_part('a,b', ',', 2)` is `b`; a user macro named `nullif` is refused. |

Syntax nodes accepted with every operand walked: `CASE`, `CAST`/`TRY_CAST` (`OPERATOR_CAST`), `COALESCE` (`OPERATOR_COALESCE`), `IS [NOT] NULL`, `BETWEEN`, `IN`, comparisons, `AND`/`OR`/`NOT`, list indexing (`ARRAY_EXTRACT`), constants, column references, `FILTER (WHERE …)` and window frames. Any other node type is refused. Use the pinned [Ossie expression-language source at `4d70c2a`](https://github.com/apache/ossie/blob/4d70c2a1e8ad6675fa8d0819a7c8bf061997e3d1/core-spec/expression_language.md) as language context only. Existing `sql_authority.py` names are sqlglot canonical names, not this list. If an entry is not safely bindable under the execution interpreter, stop for a plan amendment rather than silently dropping it. No compatibility alias is implied.

## Requirement map and validation

| Spec | Owning stage and evidence |
|---|---|
| AC12–13: statement/tree/identity guard, supported query | T1–T2: focused guard tests and CLI/MCP SQL journey |
| AC14–15: warnings, caps and advisory Policy ambiguity | T2: hand-worked join/Policy examples and typed-refusal check |
| AC16: G1/G3/G4/G5 and lock defense | T1–T2 focused denial tests; V's required existing CI S3 journey extended with Postgres service |
| AC17: run-log privacy and failure | T3: focused persisted-state readback including refusals and unavailable log |
| AC18: served-only context pack | T4: focused CLI/MCP pack and no-source-read proof |
| AC19 and §3.7: revision-4 upgrade and removed Workspace operations | T5: existing upgrade/Workspace tests extended; final assembled journey |
| AC20 (r4): function spelling and system origin | T1: focused guard tests |
| AC21 (r4): Workspace `sql` behind the data grant | T2 seam, T5 Workspace dispatch |
| AC22–AC24 (r4): Saved Queries | Candidate S: S1–S2, S-V |
| §4.6 and §7: safety-test migration, artifacts, vocabulary, guidance | T1 and T5; V stale-reference search and CI |

**Testing policy:** standard/deep behavior is test-first per root `AGENTS.md`: extend an existing behavior test before creating a new one; one failing independent oracle for each uncovered criterion, then green. The table's one test per function class is explicitly required by spec §9. Tests assert public behavior, not source text or private helpers. Run Core focused tests serially from `products/ariadne/packages/ariadne-data` as `PYTHONPATH=../../../.. uv run pytest -q --basetemp=/tmp/0040-b2-<stage>-bt tests/<file>.py`, deleting the basetemp after each; Workspace focused checks from `products/lumio` use `uv run pytest -q packages/lumio-workspace/tests/<file>.py`. Lint touched areas with their own `uv run ruff check .` configuration (Core with `--extra dev`). Required `.github/workflows/ci.yml` remains the full gate; do not run the full suite locally. Reuse matching prior results; rerun only for relevant deltas. One independent review before final acceptance; one fix pass and one delta-only recheck.

## Ordered stages in the one candidate

### T1 — Qualified statement and tree guard (AC12, AC16; `new-test`)

- **Files:** add `products/ariadne/packages/ariadne-data/src/ariadne/adhoc_sql.py`; extend `tests/test_query_containment.py` and migrate still-applicable authority tests from `tests/test_query_records.py`. Consume `execution.py`'s existing statement-count/type seam and the approved `sources.py` catalog/lock contract; no source is read during rejection.
- Build the statement guard (`duckdb.extract_statements`: exactly one SELECT) and DuckDB `json_serialize_sql` walker with a positive node allow-list, qualified registered relations, CTE lexical/declaration-order visibility and case rules, and the exact named-call table above. Resolve each called name in the executing session and require the internal `system` catalog function (r2); apply the `CURRENT_DATE` column-reference rule. Refuse all AC12 forms before binding; tree serialization failure fails closed. Resolve each checked qualified relation against the same locked served catalog before execution; never treat an engine lock as sole containment.
- **Red → green:** extend the existing containment test using independently authored literal-path, `postgres_query`, nested table-function, projection `UNNEST`, user macro, recursive CTE, later sibling, second statement and unknown relation examples. Also prove a valid `QUALIFY` and a valid set operation are accepted. One focused check per table class uses the specified expected value. AC20: a session `CREATE MACRO upper(…)` makes `upper()` refuse; a user macro `nullif` refuses while the system `nullif` answers; `current_date` refuses when a relation in scope has that column. Include the local fault-injected lock-only outside-path refusal for AC16. **Done:** accepted statements bind only the exact registered identity; every named refusal is classified without echoing caller text.

### T2 — `sql` end-to-end, disclosures and caps (AC13–15; `new-test`)

- **Files:** `src/ariadne/{adhoc_sql,query,execution,sources,cli,serve,lumio_context}.py`; extend `tests/{test_query_containment,test_query_results,test_cli,test_serve,test_contracts}.py` as applicable. Consume T1 and the pinned served release. Add CLI/MCP `sql`; the Workspace `sql` dispatch itself lands in T5 (r2).
- Return approved relation identities, served revision, `governed:false`, advisory Policies, and specified warnings. Different Policy bindings on datasets backed by one physical source give `policy_applicability: unknown` and both candidates; never assert enforcement. Respect only enabled deadline/row/byte ceilings and return typed refusal rather than partial-success rows. Classify declared fan-out versus undeclared join/grain unknown using the served semantic graph. Spec §4.2.3's Workspace audience boundary remains binding. r2: expose the guard's resolved table set so the Workspace (T5) can check the caller's data grant **before binding** (spec §4.2.4).
- **Red → green:** hand-worked FROM-first and cohort/window queries, 1:N aggregate fanout, undeclared join, ambiguous policies, and capped-result refusal at existing CLI/MCP seams. **Done:** exact checked SQL runs against the same resolved catalog, rows and caveats match the examples, and denial doesn't stage or execute.

### T3 — Private run log (AC17; `new-test`)

- **Files:** add `src/ariadne/run_log.py`; integrate `query.py`, `preview.py`, `cli.py`, `serve.py`, and existing profile configuration in `profile_pair.py`; extend `tests/{test_query_results,test_preview,test_cli,test_serve}.py` or an existing log behavior test if present. Reuse `run_log.enabled` and `retention_days` profile fields; `.ariadne/runs.duckdb` is outside registered sources, mode 0600 and git-ignored.
- Append outcomes for `query`, `detail`, `preview`, `sql`, `context`, including early and late refusals. Refusals store no caller text. Success may store only DuckDB-normalized SQL with literals replaced by `?`, aliases/CTEs replaced by `a1`/`c1` and comments removed; if safe normalization cannot be established, store no SQL. Do not use the log as query authority or change executed SQL. Serialize writes via lock; 90-day default retention is applied on the first write of each day. `run_log.enabled: false` stops all writes. Failure to write returns the original result with `run_log: unavailable`.
- **Red → green:** inspect the actual file after the four AC17 examples and assert DSN/password/name/alias/comment/literal/result values are absent, expected safe placeholders present, and permissions 0600. Assert the question is represented only by its length and SHA-256, and the required operation/time, served and draft revisions, resolved relations, outcome, warning classes, row count and duration are recorded where applicable. Exercise unavailable log without changing the query result. **Done:** persisted bytes and response meet the contract without claiming secure erase.

### T4 — Served-only context pack (AC18; `new-test`)

- **Files:** `src/ariadne/{context,discovery,query,cli,serve}.py`, `tests/{test_context_browsing,test_context_signals,test_cli,test_serve}.py`. Consume the admitted release and published knowledge only; use existing discovery and Answer Example records, never profile or open a source to fill a gap.
- Emit scoped datasets/columns, observed values with age, relationships/cardinality, advisory rules/Policies, near metrics and in-scope Answer Example summaries; exact Example SQL appears only for explicit `--include-sql`/`include_sql=true`. Report omissions and the served revision. r2: no context-pack switch exists yet; add `context.pack_budget_enabled` (off by default, the pattern of the other `*_budget_enabled` switches) and apply the 16,000-character ceiling only when it is on.
- **Red → green:** a hand-authored publication with dated observed values, relationship and one example yields its known pack and no SQL by default, SQL on opt-in, explicit omissions under a small allowed cap and no source access. **Done:** the same CLI/MCP contract returns only authorized published material.

### T5 — Revision 5 and atomic cutover (AC19, §3.7, §4.6–§7; `new-test`)

- **Files:** `src/ariadne/{lumio_context,query,approve,cli,serve,discovery,answer_examples}.py`, affected skill guidance in `src/ariadne/skill_assets/`, `products/lumio/packages/lumio-workspace/src/lumio_workspace/analytics.py`, and their existing `tests/{test_context_admission,test_git_admission,test_cli,test_serve,test_query_records}.py` and `products/lumio/packages/lumio-workspace/tests/test_workspace_analytics.py`. Reconcile actual callers before deletion; preserve historical Answer Example records without exposing removed operations as active.
- Add `support_revision` 5 with `sql`/`context` and without the retired operations or `adhoc.*` catalog entries. Existing revision-4 bound releases retain their identity and are refused by the new build until the normal migration/draft/validate/approve flow. Reject removed-operation Policy Bindings by name. Retired CLI/MCP/Python and Workspace routes return `operation_removed` as specified, never silently dispatch to `sql`; retire old paths and migrate their source-containment/caps/deadline/redaction checks. r2: the Workspace dispatches `sql` itself, refusing `data_grant_missing` before binding when the caller's grant does not cover every resolved table (AC21). Do not regress Workspace audience, private originals or caller grants.
- Add the approved-in-principle Ariadne ADR-0030 text for owner review, the minimum §7 supersession headers and Context vocabulary reconciliation; do not overwrite the distinct **shared** `project/adr/0030-hosts-and-product-work-budgets.md`. Update skill and CLI guidance to match the final behavior.
- **Red → green:** revision-4 refusal/status, named removed binding rejection, revision-5 approval and working governed/SQL queries; existing Workspace role-separation journey shows removed operations refused and AC21's granted/ungranted `sql`. **Done:** all cutover consumers move together, no implicit authority or stale shipped route remains.

### V — Integrated proof and delivery gate (AC12–19)

- On the exact assembled candidate, use the public CLI/MCP on synthetic data for one bounded journey: approved source → supported SQL with advisory Policy and fanout warning → denied unsafe SQL with no caller text in the log → context pack default/opt-in → revision-4 to revision-5 upgrade. Read the actual persisted log and served state. Derive expected rows and flags from the fixture, not implementation output. No live production sources or credentials.
- Extend the existing `onboarding-s3-compat-journey` in `.github/workflows/ci.yml` with the spec-required synthetic Postgres service and G1/G3/G4/G5 denial checks under intact guards. G1 is guarded by relation identity, G3 by function/relation, G4/G5 by statement type. Preserve the existing S3 job and all CI permissions/secrets; this is a workflow change, not authority to change repository settings. Report unsupported external service setup rather than substituting a local claim.
- Run the documented scoped checks and repository PR CI on the exact candidate; inspect retired-route callers and docs; conduct the required independent review of the unreviewed safety/integration effects. One fix and one delta recheck maximum. Merge only with explicit execution/integration authority and the factory's gate. No release or live rollout is implied.

## Candidate S — Saved Queries (spec §4.7; after B2 lands)

A separate isolated candidate that starts from the `main` B2 landed on. It consumes B2's `sql` entry point, guard, run log and Workspace grant check as stable interfaces and changes none of them. Single writer; one independent review; one fix pass and one delta recheck.

### S1 — Private store and run-by-name (AC22, AC23; `new-test`)

- **Files:** add `src/ariadne/saved_queries.py`; extend `cli.py` (`sql --save/--replace/--saved`, `queries list|show|delete`), `serve.py` (`sql(save_as=…, saved=…)`, `list_queries`, `delete_query`), `run_log.py` (`saved_scope`, name hash); `.gitignore` handling in `init.py`; tests extend `tests/{test_cli,test_serve}.py` and B2's SQL test file.
- Save only after a successful run, exact text, mode 0600, project lock, `name_exists`/`--replace`, name pattern. `--saved` re-enters the ordinary `sql` path with the stored text; no stored authority is consulted.
- **Red → green:** AC22 private rows, refused-run saves nothing, `name_exists`, run log has no name; AC23 `relation_not_served` after the served release drops the table.

### S2 — Shared queries and Workspace per caller (AC21–AC24; `new-test`)

- **Files:** `authoring_edits.py` (`saved_query`, `saved_query_remove` kinds), `approve.py` (calculation content; static guard check; summary shows exact SQL), `validate.py`, `saved_queries.py` (served lookup, shadowing), `cli.py` (`queries share`); `products/lumio/packages/lumio-workspace/src/lumio_workspace/analytics.py` (per-caller private store, shared run with grant check) and its existing analytics test.
- **Red → green:** AC24 share → approve shows SQL → another checkout runs it; ungranted source blocks approval naming the query; AC22 workspace isolation between callers; AC23 revoked grant refuses a shared run.

### S-V — Journey

On the assembled candidate, through the public CLI and MCP on synthetic data: save → list → run → share → approve → run from a second checkout → drop the table by approval → run refuses. Read back the private file mode and the run log. Required PR CI is the gate.

## Handoff

The owner approved revision 1 and its function table for ticketization on 2026-12-01; revision 2 is proposed and awaits approval of the written text. Execution is not authorized. On approval, amend #338 and #339 to r2 and file candidate S as its own deep-lane issue with a blocked-by edge to #338. Reconcile any material issue in the spec/ADR before dispatch. Create GitHub task records only under the repository factory's issue/edge contract, with a coherent single-candidate cutover and clear file ownership. G3's NetworkX and `query_planning.py` decisions are recorded on #119, but do not grant G3 execution. Installed/live qualifications of #85/#107 and Epic #116 V remain separate.
