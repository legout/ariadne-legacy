# Specification 0012: Bounded agentic graph retrieval and Global Search

Status: **owner-approved behavioral specification, revision 2**.
Original date: 2026-11-11. Written revision 2 approved: 2026-11-12.

**Written approval — 2026-11-12:** “ok. create the plan” approves the presented
written revision 2 and authorizes implementation-plan drafting. This includes
its request-wide defaults, exploratory-only global conclusions, and exact
report-retention/readback contract. That approval granted no implementation,
issue mutation, commit/push, integration, deployment, release, or production/model access.

**Ticket publication — 2026-11-12:** “ok. ticketize” subsequently approves plan0012
revision 1 and its named epic/issues/source snapshots and cross-reference
comments. The canonical tickets are [epic #116](https://github.com/legout/ariadne/issues/116)
and [G1 #117](https://github.com/legout/ariadne/issues/117),
[G2 #118](https://github.com/legout/ariadne/issues/118),
[G3 #119](https://github.com/legout/ariadne/issues/119),
[G4 #120](https://github.com/legout/ariadne/issues/120); V belongs to the epic.
It changes no behavior in this specification and grants no execution,
commit/push, integration, deployment, or release authority.

**Approval history — 2026-11-11:** “approved” accepted the revision-1 shaping
direction: bounded planning, Graph Context, citable Community Reports with
Evidence Bundles, both graph scopes, optional capabilities, and conservative
Entity resolution. A critical review then found six contract gaps. The owner
requested “ok. lets fix this” and selected **Host agent** orchestration and
**Unverified synthesis** reports. Revision 2 reconciles those selections with
query-time embedding, enforceable request budgets, limited global conclusions,
and exact report readback/retention. Its numerical defaults and remaining
operational refinements were proposed for written review, then approved by the
2026-11-12 decision above; the earlier approval was not used retroactively. No implementation, execution, issue mutation, integration,
deployment, release, or production-data authority is granted.

Architecture: [ADR-0033](../adr/0033-agentic-graph-retrieval-and-community-evidence.md).
Vocabulary: [Lumio `CONTEXT.md`](../../CONTEXT.md). Planning Contract version 1;
installed contract provenance `unknown`.

## 1. Purpose

Add four progressively enhanced retrieval capabilities to Lumio:

1. an agentic Query Planner with an optional service budget over basic, local, path, and global modes;
2. a structured Graph Context serializer for multi-hop reasoning;
3. derived community hierarchies, citable Community Reports, and Global Search;
4. conservative semantic Entity resolution for query planning and review.

The design closes graph-retrieval capability gaps without weakening Lumio's
canonical Compiled Pages, reviewed Claims, authorized visibility, exact
Published Versions, or citation/refusal boundary.

## 2. Authoritative context and tracker reconciliation

This specification is a follow-up, not an expansion of existing approved work:

- Open [#103](https://github.com/legout/ariadne/issues/103) owns scoped Evidence,
  exact Published Versions, stable identity/readback, and operator-prepared
  retrieval caches; it explicitly excludes graph/ontology tool expansion. The
  Query Planner consumes that boundary rather than modifying it.
- Open [#112](https://github.com/legout/ariadne/issues/112) owns ordinary-page
  navigation and stable Entity ID/exact revision follow-ups. New retrieval
  operations use stable Entity IDs and exact versions, never title-derived
  identity or mutable-latest substitution.
- Open [#107](https://github.com/legout/ariadne/issues/107) owns the installed
  journey and Zero-Index/BM25 evaluation. Semantic Entity resolution is a later
  evaluated enhancement, not a hidden expansion of that evaluation into an
  embeddings mandate.
- Closed [#95](https://github.com/legout/ariadne/issues/95) preserves bounded,
  source-supported, human-reviewed enrichment. Retrieval and resolution never
  merge Entities, accept Claims, or publish content.
- Closed [#167](https://github.com/legout/lumio/issues/167) through
  [#173](https://github.com/legout/lumio/issues/173) established the Entity /
  Claim graph, projections, claim-aware traces, and lexical Entity-resolution
  candidates. This specification enhances that foundation rather than creating
  a parallel graph or identity system.
- Open epics [#85](https://github.com/legout/ariadne/issues/85) and
  [#108](https://github.com/legout/ariadne/issues/108) retain their approved
  bodies and ordering. Later planning creates a separate follow-up epic and
  cross-references it; no existing ticket is silently repurposed.

ADR-0010's progressive packaging, ADR-0011's canonical/discovery distinction,
ADR-0021's Entity/Claim model, ADR-0029's exact publication admission, and
ADR-0032's on-request human-reviewed enrichment remain binding. Shared
[ADR-0028](../../../../project/adr/0028-agent-first-shared-workspaces.md) and
[spec0034 §§1–2](../../../../project/specs/2026-11-04-0034-agent-first-shared-workspaces.md)
retain host-agent model orchestration; this work adds tools and optional
retrieval capabilities, not a server-side answer runtime. Query-time embedding
in §8 is an explicitly opted-in follow-up capability and does not change #103's
initial no-embedding path or #107's baseline evaluation.

## 3. Scope and non-goals

### Included

- deterministic Core-owned plan records, execution, Graph Context, derived
  artifact loading, validation, and candidate resolution;
- selected host-agent question understanding, bounded follow-up generation,
  Community Report drafting, member-passage checking, and cited answer synthesis;
- Workspace-owned authenticated tools, scoped preparation/publication of derived
  artifacts, and exact report/Evidence readback, without a new model runtime;
- canonical and discovery community artifact families from the first release;
- operator-side preparation of community and semantic derived artifacts;
- standalone Knowledge Base use without Ariadne analytics.

### Not included

- raw Knowledge Source/TextUnit RAG or raw-source citations;
- a new Workspace/server agent runtime, mandatory provider service, or a
  free-form autonomous tool loop;
- automatic Entity merges, Claim mutations, enrichment, or publication;
- Community Reports as self-supporting truth or canonical Synthetic Pages;
- a graph database, a fourth distribution, or a base model/embedding dependency;
- new SQL, join, metric, source-access, or Ariadne execution authority;
- production migration, autonomous scheduling, or universal model-quality
  claims;
- modification of the approved behavior owned by #85, #103, #107, #108, or #112.

## 4. Shared invariants

1. Compiled Pages and `lumio.yaml` remain canonical. Graphs, communities, reports,
   and vectors are derived. Unlike disposable search indexes, cited report bytes
   must be retained: regenerating model prose cannot reproduce a historical
   citation. New generation never replaces exact report readback.
2. Every Reader retrieval operation binds one exact Published Version and one
   authorized visible-set identity. Candidate review operations retain their
   exact Authoring Revision where applicable. Mutable latest state never
   replaces either binding.
3. Authorization applies before lookup, community detection, report generation,
   vector construction, graph expansion, ranking, counts, snippets, traces, and
   citations.
4. Graph Context and Extracted References are navigation, not Evidence.
5. Evidence and Citations continue to resolve to Compiled Pages. A Community
   Report is citable only through the new Evidence Bundle contract in §7.
6. Existing basic retrieval remains available without optional extras. A global
   request never silently becomes a local answer, and a semantic-resolution
   request never silently becomes an unsupported top-1 guess.
7. The selected host agent may propose understanding, follow-ups, and reports,
   but cannot widen visibility, change the bound version, bypass enabled product budgets,
   create accepted Claims, or supply publication admission. Workspace and Core
   enforce their tools' structural/authorization checks, not semantic truth.
8. Every result discloses capability use, fallbacks, omissions, ambiguity, and
   artifact freshness through its existing or extended Retrieval Trace.

## 5. Bounded Agentic Query Planner

### 5.1 Query modes

The planner supports exactly four modes:

| Mode | Required behavior |
| --- | --- |
| `basic` | Retrieve citation-ready Evidence using the configured zero-index, BM25, semantic, or hybrid adapter. |
| `local` | Resolve Entity seeds, perform authorized graph expansion within the requested scope and any enabled graph limits, then rank Evidence from the eligible Compiled Pages. |
| `path` | Resolve path endpoints, perform path discovery within the requested scope and any enabled graph limits, then retrieve Evidence supporting the selected path and answer. |
| `global` | Rank Community Reports, inspect selected report sections and their Evidence Bundles, then synthesize a corpus-level answer. |

Core accepts explicit mode/seed inputs and executes deterministic plan steps
without a model. Natural-language mode selection and structured
`QueryUnderstanding` come from the selected host agent; Core validates them and
rejects malformed or unauthorized fields. No deterministic natural-language
intent or entailment oracle is promised.

Pi is a reference client, not a prerequisite; any client may use the same authorized operations. Local SDK/CLI use needs neither Workspace nor a model. The SDK does not answer autonomously or add a Workspace provider runtime.

### 5.2 Query Plan

A Query Plan records at least:

- original question and selected mode;
- exact Published Version and visible-set identity;
- resolved Entity IDs, match kinds, scores, and ambiguity state;
- graph seeds, scope, direction, and depth where applicable;
- selected community IDs and exact report-set/artifact IDs for global mode;
- global coverage class and included/omitted member-page identities;
- request identity, progress and outcome; only when enabled, the service’s consumed/reserved/remaining request budget;
- used capabilities, fallbacks, omissions, and Retrieval Trace.

A Query Plan is a retrieval strategy, not Evidence, source access, query
execution authority, or publication approval.

### 5.3 Bounded refinement

There is no request work budget unless the administrator enables it. When enabled, one initial retrieval plus at most two refinements and the following service limits apply cumulatively across all stages:

| Resource | Service limit when enabled |
| --- | --- |
| Knowledge-tool operations, including reads, graph steps, and follow-ups | 16 |
| Product-issued query-embedding requests | 6, at most 2,000 input tokens each |
| Selected Community Reports across all levels/rounds | 6 distinct reports |
| Member Evidence supplied to the host | 32 distinct units / 48,000 text characters cumulatively; a fresh §6 reread of the same delivered unit adds no distinct unit but charges its delivered text again |
| Deadline for product work from original request start | 90 seconds |

Per-operation work caps (including graph caps, enabled by `LUMIO_RETRIEVAL_GRAPH_BUDGET_ENABLED`; the fixed maintenance-report slices (Dream duplicate/synthesis lists of 10, 8 source suggestions and ambiguity candidates), enabled by `LUMIO_MAINTENANCE_REPORT_BUDGET_ENABLED`; and #103’s text cap) apply only under their own admin switches. A caller may narrow scope but cannot raise an enabled ceiling; these fixed cutoffs are ceilings, not the SDK defaults of the omitted diagnostic samples, source-coverage sample, or impact depth/pages, which keep their values in both modes. Reserve before product work and debit retries and failures only when the request budget is on. Preparation requires separate operator authorization; only product-run jobs with their own budget enabled have input, call/token and deadline limits. Readers cannot start or borrow such jobs.

With the request budget off, persist only request facts needed for scoped readback, progress, idempotency and outcome; do not reserve, count, start a clock or stop for amount or time. With it on, Core/Workspace own the service ledger and deadline across retry/resume; a new request requires a distinct user action. Neither mode measures, limits or cancels a host call.

**Owner decision 2026-12-01 — soft time limits.** Work and quantity limits are optional and off by default. When an administrator enables a time limit, check it at suitable checkpoints before starting new product work; once expired, do not start a new work step and report the limit. Work already started may finish safely, including an atomic storage operation; its completed result may be returned after expiry. This is not a hard real-time guarantee. Retries and resumes retain the original deadline and debits; an exhausted allowance does not authorize new expensive work. Authorization, visibility, admission/version binding, exact report integrity and atomic consistent storage remain mandatory with or without budgets. This decision applies to both request work and §7.6 preparation/activation and supersedes stricter before-delivery or before-commit deadline wording. [Owner approval](https://github.com/legout/ariadne/issues/119#issuecomment-7324905978).

For a projected local/path step, keep G1's reservation for load, resolution and ranking, plus one per local seed walk or one for the path search. Derive structure during those walks. Reserve one additional operation before first materializing a distinct anchor span for this step (including an attempted read that fails or is later omitted); duplicate locators do not incur duplicate reads. For an explicit `read_passage` with a new read key, reserve one operation covering the pinned load and the one span; it is not a refinement. Reserve before work even if that work fails. Charge Evidence characters only for complete text supplied. Record delivery and debit before returning text. Returning stored retry metadata performs no retrieval and adds no debit. Do not start work that cannot fit the remaining allowance; check the original deadline at suitable checkpoints before starting new work, as specified above. No read resets the policy, ledger or clock.

Apply the requested result count once. Independently, when the Workspace per-call retrieval budget is on, keep its 1–20 input limit and single 16,000-character pool for Evidence text, including anchor text; omit an indivisible span rather than truncate it under its complete citation. The graph ceiling, per-call budget and cumulative request budget retain their separate trusted switches. A per-call omission is not request exhaustion. With the request budget off there is no request ledger or clock; authorization, format checks, requested scope and omitted-argument defaults still bind.

A refinement may resolve an additional Entity, narrow or expand graph context,
reformulate retrieval, select another community, or fetch member Evidence. It
must preserve the original question's meaning and exact authorization/version
binding.

Planning stops with one explicit outcome:

- `sufficient` — the host found support for the bounded proposed answer and
  supplied matching Evidence/Bundles; this is not an SDK-certified truth label;
- `unsupported` — no support was established within the disclosed searched
  scope; it does not prove absence throughout the Knowledge Base;
- `needs_clarification` — an entity-critical ambiguity prevents a truthful plan;
- `capability_unavailable` — a required optional capability is not prepared;
- `budget_exhausted` — the enabled product work budget ended before adequate support.

Stop on no new Evidence or graph context in either mode; unresolved support yields `unsupported` with reason `no-progress`, not a corpus-wide negative. Before exceeding an enabled allowance, stop with `budget_exhausted` and report the binding limit; do not start that operation. A supported partial answer
may be returned only with its limited scope explicit, not as a complete answer.
Global mode returns `capability_unavailable` with preparation guidance when its
required artifact is missing; it does not silently answer from a few local
pages.

## 6. Graph Context Serializer

Core exposes a read-only Graph Context operation over stable Entity IDs, exact
Published Versions, authorized visible pages, and requested graph scope and any enabled graph bounds.

A Graph Context contains:

- resolved seed Entities and page references;
- nodes, edges, paths, and hop distances for the requested scope;
- accepted entity-to-entity Claims with Claim ID and Predicate;
- accepted literal Claims attached as node attributes when relevant;
- Claim Evidence anchors and corresponding Compiled Page Citations;
- Extracted References explicitly marked `navigation-only`;
- exact graph scope, direction, bounds, omissions, and freshness.

Disputed and superseded Claims do not enter ordinary Reader Graph Context.
Maintainer diagnostics may inspect them through existing explicit review
surfaces, not by silently adding them to Reader context.

Structured records are canonical for this derived view. JSON and human-readable
renderings serialize the same information; a renderer cannot upgrade an
Extracted Reference into semantic Claim wording.

Graph Context is not Evidence and cannot support an answer without the linked
Compiled Page Evidence.

Graph Context is opt-in on the existing keyed local or path step, not another planning mode or an independent managed walk. Resolve seeds and build the entire projection inside the same authorized Published Version and visible set as G1, before lookup, traversal, ranking, counts, omissions, traces or citations. A hidden endpoint must look missing, including in diagnostics. On an incoming hop the Claim and its anchors still belong to the subject page. Keep accepted Claim and discovery-link origins distinct even for the same pair; a link-only hop has no Claim support. Attach accepted literals to their returned node, respecting any requested Predicate filter. Do not fetch extra edges past a cutoff to fill the record: a cutoff means incomplete coverage, not “no path”. JSON and text use the same record and same page Citations.

Do not change the Claim format or admission checks. An authored anchor uses `section`, `lines: [start, end]` or both on the owning Compiled Page. Lines are inclusive, 1-based in its body: file line = body start line + body line − 1. For a section alone use its unique fence-aware Markdown heading range, including the heading; with both, use exactly the lines if one matching section contains them. On an otherwise readable view, an ambiguous, invalid, empty or unavailable span yields an explicit in-view omission for that anchor and no supporting passage or Citation for it. Never substitute frontmatter, the other endpoint, a link, raw source, or a ranked hit on the same page. This is a read-time omission, not permission to serve a publication that failed validation.

For the opted-in step select exact Claim-anchor Evidence first, then ordinary eligible results in their existing rank order under **one** requested Evidence limit (G1 default when omitted). Visit returned Claim edges in traversal order, then relevant literal Claims on returned nodes in stable node/Claim-ID order; within each Claim use authored anchor order. Deduplicate identical Evidence IDs before selection; ordinary planning does not redeliver text already supplied by this request. Return passage text only in the existing Evidence rows with page Citations. Distinguish an actually delivered anchor, one previously delivered, an invalid anchor and a valid unit omitted by a limit. A locator alone never makes a unit assessable. A new authorized structural fact may advance a refinement without new Evidence; repeating the same facts is not progress, and structure alone cannot set `sufficient`.

The public Snapshot read uses one resolved, valid publication view for identifiers, graph and passages; a loose-directory fingerprint is not a Published Version. In managed use retain G1's workspace, authenticated actor, action/key, destination, admitted version and authorized view. On every action enforce current membership, shared audience and the configured pin; integrated workspaces still refuse this route. Never accept a caller-supplied view or file path. On fresh work check the recorded content and visible-set bindings before disclosure; advancing the current pointer does not advance this request.

## 7. Derived Communities and Global Search

### 7.1 Separate artifact families

The first release supports both:

- **canonical communities**, derived only from accepted Claims;
- **discovery communities**, derived from accepted Claims plus Extracted
  References.

The two families have separate community IDs, reports, caches, plans, and
traces. No operation merges them silently or describes an Extracted Reference
as an accepted relationship. Canonical is the default for citable report
preparation; discovery is an explicit broader-coverage selection.

Unconnected pages remain singleton or explicitly unclustered entries. Global
Search discloses whether those entries were searched; it never implies complete
corpus coverage after silently omitting them.

### 7.2 Operator-side preparation

A preparation operation binds:

- exact Published Version and visible-set identity;
- canonical or discovery graph scope;
- community algorithm identity and version;
- report generator/host/model identity and generation parameters affecting meaning;
- operator preparation request key and job authorization and any enabled preparation budget;
- exact input manifest and output content digests.

Core performs hierarchical community detection and matches communities to the
previous preparation by membership overlap for stable IDs. The selected host
agent drafts reports from the exact authorized selection. Workspace or the
local operator path validates bundle structure and activates one complete
versioned report set; it does not generate report prose itself. Activation is
an operator-authorized derived-artifact action, not Publication Admission of
canonical content and not endorsement of report meaning. Partial sets never
activate.

An identical preparation request key and descriptor resume/reuse recorded
outputs. Once output bytes are accepted for that request, retries do not
regenerate them. An explicit regeneration uses a new request key even when the
other settings match, producing a new report set without overwriting prior
citations. Generator identity alone is not a claim of reproducible prose.

The community algorithm is an optional extra. Report prose comes from the operator-selected author; Lumio does not police its model or add a Workspace model client/runtime.
The model-free base can load and validate previously prepared artifacts.

### 7.3 Community Reports and Evidence Bundles

A Community Report is a derived aggregate artifact, not a canonical Synthetic
Page and not raw-source Claim lineage. Each citable report section has an
Evidence Bundle containing:

- the Community Report Citation, including exact community/report/section and
  artifact identity;
- one or more exact Compiled Page Evidence references offered as that section's
  supporting material;
- `generated-unverified` status, generation origin, and coverage/omissions.

Activation validates required references, exact version/visible-set binding,
section identity, digests, format validity and any enabled service limits. Missing/mismatched references reject
the entire set; sections are not silently dropped to force success. These
checks do **not** establish that prose follows from the referenced passages.
Reports remain generated, unverified synthesis, labeled as such in every read
and retrieval result. There is no new entailment oracle or human report-review
lifecycle.

For a supported report-based answer, check each assertion against its cited member passages for meaning, attribution, exceptions and scope; omit, narrow or refuse what the passages do not support. For example, “Alex proposed 30-day retention” cannot support “the company
adopted 30-day retention,” even when the report makes that assertion and all
anchors resolve. Generation and answer-time checks by a model are not
independent proof of truth; a small independently annotated host evaluation
checks this specific failure without claiming universal entailment.

An answer using a report section must cite both that exact section and the
member Evidence supporting each used assertion, and retain the generated status.
Core/Workspace can reject report-only or mismatched citations; they cannot
certify semantic support merely from their presence. The report remains
citable as synthesis, never as self-supporting domain truth.

Raw Source Artifacts, private source coordinates, and unadmitted candidates do
not enter reports or Evidence Bundles.

### 7.4 Global Search

Global Search:

1. ranks relevant Community Reports for the question;
2. selects a set within the requested scope and any enabled service allowance of communities and report sections;
3. inspects their Evidence Bundles and retrieves the exact member Evidence;
4. synthesizes per-community partial answers using only authorized material;
5. reduces those partial answers into one cited aggregate answer;
6. cites report sections and supporting Compiled Page Evidence together.

The first release provides **exploratory thematic synthesis**, not exhaustive
corpus aggregation. The plan/result reports the authorized page count and the
included/omitted report and distinct member-page sets, including singleton or
unclustered coverage. Disclosure describes what was inspected; it does not
license universal conclusions from a ranked sample.

Questions requiring “all,” “none,” exact corpus counts, “most common,” or a
complete ranking cannot be answered from selected Community Reports. A supported product answer offers a narrower thematic conclusion or refuses the exhaustive claim.
An admitted passage explicitly stating a domain-wide rule may still support
that rule; this prohibition concerns unsupported corpus-coverage/aggregation
claims. No new exhaustive aggregation engine is introduced by this revision.

Parent and child reports are overlapping views. Count each member page and
Evidence identity once in coverage and, if enabled, service budget accounting, preserve canonical
and discovery scope separation, and never treat repeated summaries or citations
as independent corroboration or additive incident counts. The plan prefers a
non-overlapping frontier and discloses any necessary overlap. Insufficient
support produces an appropriately scoped stop/follow-up under §5.3.

### 7.5 Exact report readback, selection, and retention

Every activated report set has an immutable ID/digest binding the Knowledge
Base Namespace, Published Version, visible-set identity, graph scope, input
manifest, algorithm, generator, and exact report/bundle bytes. Community IDs
alone never identify a citation. A new query resolves the operator-selected
active report-set ID for that exact tuple once, then pins it for all rounds.
A later preparation cannot change that request's report selection.

Core exposes exact report/section readback; Workspace exposes the same authorized, optionally work-limited operation through its existing read-only tool boundary. Inputs name
the report-set ID, report ID, section ID, and optional read bounds. Outputs
carry those identities, stored generated prose/status, digest, exact member
Evidence references, and omissions. Reads verify identity/digests and recheck
current authorization; an old citation grants no access. Reopening a citation
selects its stored artifact, not the currently active report set.

Store report sets in the configured derived-artifact location outside immutable
Published Version trees. Activation conditionally changes the separate active
report-set pointer only after a complete set validates, preserving prior state
on handled failure. It neither mutates canonical publication nor claims a new
cross-store atomicity guarantee. Local and managed paths use the same identity
and readback contract; no new canonical content registry is introduced.

Activated report bytes, bundles, and selection metadata are included in the
existing configured backup/restore scope and retained by default until explicit
operator deletion. Ordinary disposable-index cleanup must not remove them. An
explicit deletion previews affected report citations, removes active selection
as needed, and returns a truthful `artifact_unavailable` on later authorized
readback. It does not delete Compiled Pages or authorize regeneration under the
old ID. Restore verifies digests and restores exact bytes; a missing historical
artifact remains unavailable rather than being regenerated or rebound.

### 7.6 G3 interface contract (owner-approved 2026-12-01)

**Owner-approved 2026-12-01:** the complete G3 interface proposal in [#119](https://github.com/legout/ariadne/issues/119#issuecomment-7314751253), including separate `read_report`, budgeted reopening and Community ID matching, is approved for #119. It does not authorize #120/V, deployment or release. Core consumes an already authorized Published Snapshot; Workspace chooses its own configured destination and shared audience. No agent can prepare, activate or delete reports through a Reader tool. NetworkX remains an optional extra, already specifically authorized.

#### Operator preparation and activation

A preparation takes an exact valid Published Snapshot, a trusted configured report store, `scope=canonical|discovery`, operator request key, algorithm configuration (fixed seed and resolution), and explicit generator metadata (host/model identity and parameters; metadata, not permission to call it). **Owner decisions 2026-12-01:** G3 preparation and report access require a verifiable nonempty Knowledge Base Namespace bound by the publication. The existing filesystem and S3 resolvers capture the verified manifest namespace on the resolved Snapshot as immutable read-only publication metadata; G3 uses that captured value, never a later location lookup or caller override. A legacy publication without a namespace refuses G3 with a readable unavailable explanation; never infer one from a path, fingerprint, caller input or shared default. Existing page reads and basic/local/path retrieval on such publications remain unchanged. It returns an immutable preparation manifest with namespace/version/stable audience/visible-set identity, input content digest, scope, algorithm name/version/settings, deterministic hierarchy/community IDs and authorized member IDs/titles, including isolates. A same-key retry with the exact descriptor returns the same manifest; conflicting reuse refuses. A new key starts a separate preparation. No Report or Claim is synthesized by Core.

**Owner decision 2026-12-01 — stable audience identity.** At the trusted Snapshot/view boundary, bind a stable identity for the authorization policy, separately from the exact per-version visible-set digest. Standalone published full-view resolution uses its full-publication audience; Workspace uses its existing shared `internal,public` audience identity. A Reader or citation cannot choose or override it. If a custom view has no trustworthy stable audience identity, G3 refuses rather than deriving one from page contents or a storage path. Preparation history, community matching, immutable report-set identity and active selection are partitioned by namespace, audience identity and graph scope; cross-version matching also reapplies current authorization. Identical current pages do not make two different audience policies equivalent, and membership changes under one policy do not by themselves change its audience identity.

For each scope independently, construct the undirected graph from distinct accepted eligible node pairs (plus navigation links only for discovery), unit edge weights and no self-loops; preserve isolates as singleton communities. For stable IDs, compare same-scope/same-level prior and new communities, rank pairs by descending shared-member count, then old ID and sorted new member IDs, and greedily accept only pairs with a nonzero intersection whose old and new sides are both unmatched. New unmatched communities get IDs derived deterministically from the scope, level and sorted member IDs; no cross-scope reuse. If that base ID is already assigned in the new same-scope/level hierarchy, keep the greedy winner's ID and allocate a different deterministic SHA-256 ID from the namespace, scope, level, sorted member IDs and the smallest positive counter that yields an unused ID. Process unmatched communities in sorted member-ID order. Compare previous preparations only in the same Knowledge Base namespace, scope and authorized audience; cross-version matching is allowed, but overlap is computed only from currently authorized members, without revealing members no longer visible. Algorithm/library version, seed and resolution are recorded. This tie rule is not a claim that overlap proves semantic identity.

The host supplies report sections as UTF-8 bytes plus an Evidence Bundle per section: `report_id`, `community_id`, `section_id`, report prose bytes, and exact member Evidence references identifying published page and line range/digest. The manifest binds the allowed members. Raw Source Artifacts and unadmitted/private material are not bundled. Activation accepts a complete manifest-bound report set; it verifies current authorized pin, manifest, membership, section identity, referenced page bytes/digests and enabled product limits. It atomically installs immutable set bytes and conditionally switches the active pointer only after full validation; failed/stale activation leaves the prior pointer/bytes intact. The set ID/digest binds the namespace, version, stable audience, visible set, scope, manifest, algorithm, generator and exact report/bundle bytes. Same-key/same-input retry reuses recorded output; conflicting bytes refuse; regeneration is a new key and a new set, never overwriting an old set.

Core public facade:

```python
prepare_communities(snapshot, *, store, scope, request_key, seed, resolution, generator, preparation_budget=None) -> PreparationManifest
activate_community_reports(snapshot, *, store, request_key, manifest_id, reports, expected_active, preparation_budget=None) -> ReportSetReceipt
preview_delete_report_set(*, store, report_set_id) -> DeletePreview
delete_report_set(*, store, report_set_id, expected_preview) -> DeleteReceipt
```

Operator commands are `lumio-wiki communities prepare ROOT --store STORE --scope S --key K --seed N --resolution R --generator-json FILE`, `communities activate ROOT --store STORE --key K --manifest-id ID --reports-json FILE --expected-active ID|none`, and `communities delete --store STORE --report-set ID --preview` followed by `--confirm PREVIEW_DIGEST` instead of `--preview`. Managed `lumio-workspace communities prepare|activate|delete` accepts the corresponding scope/key/algorithm/generator, manifest/report, or delete-preview inputs but resolves publication, store and audience from operator configuration; it accepts no remote agent-selected filesystem path or credentials. Operator files are local explicit inputs, not an MCP upload route. No second service or provider framework.

`generator-json` is `{ "host": "...", "model": "...", "parameters": {} }`, with explicit non-secret identity/configuration; Core does not call that model. `reports-json` is an object `{ "reports": [{ "report_id": "...", "community_id": "...", "sections": [{ "section_id": "...", "text": "...", "member_evidence": [{ "evidence_id": "page.md#L1-2", "sha256": "..." }] }] }] }`; IDs are unique in their containing set/report. `text` encodes as UTF-8 bytes exactly and each section has at least one member reference. Each Evidence ID is resolved only against the pinned authorized manifest and its digest, never opened as a caller-chosen filesystem path. The manifest/receipt expose `manifest_id`, `request_key`, `published_version`, stable `audience_identity`, `visible_set`, `scope`, algorithm/version/settings, generator metadata, authorized communities/member IDs and `report_set_id` where activated; section digests are SHA-256 of exact UTF-8 bytes; set IDs are SHA-256 of canonical UTF-8 JSON (sorted keys, compact separators, no ASCII escaping) containing the descriptor, ordered report/community/section IDs, ordered section byte digests, and the complete ordered member Evidence references and page digests for every bundle, not a model's assertion. Rejected unknown/missing fields or duplicate IDs cannot mutate the active set.

#### Report readback

```python
read_report(snapshot, *, store, report_set_id, report_id, section_id, bounds=None) -> ReportReadback
```

A successful read returns exact set/report/section IDs, pinned version and scoped view, exact stored section text and digest, `generated-unverified`, generator/coverage facts, member Evidence locators and honest omissions. It verifies artifact digests and current authorization before lookup or disclosure, including on historical set A after current selection becomes B. Missing, deleted, mismatched and unauthorized artifacts fail closed without leaking hidden membership; deleted/missing otherwise-authorized bytes return `artifact_unavailable`, never B or regenerated text. Read bounds and any enabled service caps are explicit; no silent truncation under a full-section citation.

Workspace adds exactly one separate **read-only** `read_report(report_set_id, report_id, section_id, published_version=None, bounds=None, request_key=None, read_key=None, new_request=False)` MCP tool, using the existing authenticated member/shared-view boundary and integrated-mode refusal. It never accepts a path, view, credentials or write operation. Within an existing global query the caller supplies both `request_key` and `read_key`: the report set must match the request pin, a fresh read is charged to its enabled cumulative allowance, and an exact completed retry is metadata-only. Supplying only one key is refused; changed inputs on a used read key conflict. With the request budget enabled, Workspace refuses unkeyed reads rather than bypassing an existing request allowance; to reopen a historical citation outside a query, an explicit new user action supplies fresh `request_key` and `read_key` with `new_request=true`; this creates an actor-bound report-read request pinned to the named historical set and its own configured allowance. An unknown request key with `new_request=false`, or `new_request=true` with an existing key, refuses. With that budget disabled, an unkeyed explicit citation read is permitted and still enforces current authorization and the independent Workspace per-call bound. No automatic new key or read is issued on exhaustion. Standalone SDK/CLI supports the same explicit store; standalone stdio may expose the same read-only tool only against an operator-pinned published version and explicitly configured report store, with the caller's matching version and startup fingerprint, as in G2. Untyped existing calls remain unchanged. No authorization derives from possession of a citation.

#### Global planning and citations

`plan_knowledge(action="start", key=K, understanding={"question": Q, "mode": "global", "scope": S, "limit": N})` retains the existing envelope and actor/workspace/request pin. The standalone SDK constructs `QueryPlanner(location, state_dir, *, report_store=STORE, ...)`, where `report_store` is an explicit trusted local store path or `None` (default); Workspace supplies its own configured private report store through that same constructor, never a caller-provided path. With no store or matching active set, global mode returns `capability_unavailable`; basic/local/path behavior is unchanged. A new global start resolves the active report set once for the exact authorized namespace/version/view/scope; resume/refine/assess retain that set even after activation of B. If none matches, `capability_unavailable` with no fallback to a local answer. Rank reports lexically on authorized report text; ties break by stable IDs. Select a non-overlapping frontier first, deduplicate page/Evidence IDs across hierarchy levels, return selected generated-unverified report sections plus their exact member Evidence and coverage: eligible/selected/omitted authorized pages and isolates, any overlap and effective bounds. Do not count hidden pages or repeated parent/child summaries as separate corroboration.

For global mode, `plan_knowledge(action="assess", key=K, supporting=[EVIDENCE_ID,...], report_citations=[{"report_set_id":ID,"report_id":ID,"section_id":ID},...])` accepts explicit report-section references and delivered member Evidence IDs for the same pinned request and validates their bundle binding; the SDK uses the equivalent `QueryPlanner.assess` arguments. It must reject report-only, foreign-request, hidden, mismatched, omitted or stale citations; it never judges whether generated prose is true. Existing basic/local/path inputs and outputs remain unchanged. The host drafts/reduces an answer and must check each assertion against member passages; partial samples cannot support 'all', exact counts or 'most common'. Planner discloses coverage and does not claim semantic or exhaustive certainty; it does not invent an NLP intent classifier.

Graph limits, request budget, Workspace per-call limits and product preparation limits remain independent switches. Product work is reserved/debited only under the applicable enabled policy; host drafting is never charged. Replayed request metadata contains no report prose or passage text; an explicit fresh read follows the appropriate authorized pinned operation and debit policy.

**Owner decision 2026-12-01 — preparation budget.** The product preparation budget is off by default. When an administrator enables it, trusted configuration must explicitly provide positive finite `max_pages`, `max_edges`, `max_report_bytes`, and `deadline_seconds`; there are no invented default ceilings. The limits bind authorized input pages, distinct eligible undirected graph edges, submitted report JSON UTF-8 bytes, and product processing time for preparation/activation respectively. Count pages and graph pairs incrementally before adding them to the clustering input; count report bytes from the same canonical compact/sorted-key UTF-8 JSON representation used by the SDK and CLI before activation work. Preparation and activation have separate processing deadlines; time spent by the host drafting reports between them is not product work and is not counted. Check/reserve before starting the corresponding product work. An exceeded amount bound, or an expired deadline before a new work step, returns an explicit refusal without activating a partial set or changing the old pointer. Already-started work may finish as specified in §5.3, including an atomic activation; if it commits, report the committed result honestly rather than rolling it back solely because the deadline elapsed during that operation. A completed same-key retry returns recorded metadata without new work; a failed/unfinished same-key attempt retains its applicable debit and deadline, rather than obtaining a fresh allowance. With the budget off there are no preparation-budget counters, deadline or amount/time-based exhaustion. Core receives the trusted policy as an optional `preparation_budget` argument on preparation/activation. Standalone operator CLI accepts `--preparation-budget-json FILE`; Workspace reads the operator-owned file named by `LUMIO_WORKSPACE_COMMUNITIES_BUDGET_PATH`. An absent file/argument or `{ "enabled": false }` means off; `{ "enabled": true, "max_pages": N, "max_edges": N, "max_report_bytes": N, "deadline_seconds": N }` requires all four finite positive numeric values. Page, edge and byte limits are integers. Invalid enabled configuration refuses before work. These are trusted operator settings, never Reader arguments. This policy does not charge host model calls, tokens, drafting or elapsed host time.

#### Retention and safe deletion

Store immutable report sets and selection pointers under a configured retained-report subtree outside Published Versions and disposable indexes. Reuse existing Workspace mutation locking and backup/restore manifests so both bytes and pointers are included and digest-checked; cleanup of disposable indexes never deletes them. Operator deletion reports affected citations, validates the selected preview, removes affected active selection if necessary, and makes later authorized reads `artifact_unavailable`, without touching Compiled Pages or silently regenerating under old IDs.

#### Public records and operator flags (owner clarification 2026-12-01)

The `sha256` in each `member_evidence` input is the SHA-256 of the **entire exact published Compiled Page file bytes**, including frontmatter and original line endings, from the pinned version; `evidence_id` separately identifies the cited inclusive line range. Resolve the ID within the authorized manifest, not by opening a caller-provided path. A changed page, even outside the cited range, invalidates the digest; no normalized text or re-encoded page is substituted.

The SDK records expose the same names as their JSON serialization. `PreparationManifest` has the previously specified descriptor fields and `communities`, an array of `{ "community_id": ID, "level": N, "members": [{ "entity_id": ID, "title": TITLE }], "isolate": BOOL }`. Members contain only authorized stable Entity IDs and their titles; an isolate is a one-member community with no eligible graph edge in that scope. In an otherwise named publication, an authorized page lacking an Entity ID is not a community member and never receives a fabricated ID: the manifest exposes it separately as `unclustered: [{ "page_ref": "page:<relative_path>", "title": TITLE }]`. A successful activation receipt contains `{ "manifest_id": ID, "request_key": K, "report_set_id": ID, "published_version": V, "audience_identity": AUDIENCE, "visible_set": VIEW, "scope": S }`.

`ReportReadback` exposes `{ "report_set_id": ID, "report_id": ID, "community_id": ID, "section_id": ID, "published_version": V, "visible_set": VIEW, "status": "generated-unverified", "text": TEXT, "sha256": DIGEST, "member_evidence": [{ "evidence_id": ID, "sha256": PAGE_DIGEST }], "omitted": [] }`, plus the already specified generator, coverage and enabled-budget facts. `text` is exact stored UTF-8 section prose on delivery; on metadata-only retry the field is omitted and no snippet or other prose field is returned. A missing/unauthorized artifact follows §7.6's refusal rules, not a fabricated success record.

A successful global `QueryPlanResult` retains its existing `plan`, `evidence`, `outcome`, and `reason` envelope. Its `plan.global_context` exposes `{ "report_set_id": ID, "scope": S, "sections": [REPORT_READBACK, ...], "coverage": { "eligible_pages": [ID_OR_PAGE_REF, ...], "selected_pages": [ID_OR_PAGE_REF, ...], "omitted_pages": [ID_OR_PAGE_REF, ...], "isolates": [ID, ...], "unclustered": [PAGE_REF, ...], "overlap": BOOL }, "omitted": [] }`, where sections use the readback fields above and `evidence` contains the delivered member `RetrievalResult` rows. The plan reports only authorized Entity IDs or scoped `page:<relative_path>` references and the selected pinned set. ID-less authorized pages appear in eligible, omitted and unclustered coverage, never as selected report members. On completed metadata replay, remove section `text` and any other report/passage prose; preserve locators and disposition only after current authorization and binding are rechecked. Existing basic/local/path JSON shapes do not gain this field.

Managed operator commands use the standalone command's flags except that the configured publication and store replace `ROOT` and `--store`: `lumio-workspace communities prepare --scope S --key K --seed N --resolution R --generator-json FILE`, `communities activate --key K --manifest-id ID --reports-json FILE --expected-active ID|none`, and `communities delete --report-set ID --preview` or `--confirm PREVIEW_DIGEST`. These commands are local operator actions, not Reader MCP operations.

#### Verification and representation

VG3 extends the behavior named on #119: two accepted components, one discovery-only link, one isolate, hand-authored A/B report bytes and exact citations; retry/new-key, rejected partial activation, binding mismatches, false-retention remains unverified, old A readback after B, backup/restore/explicit delete and managed hidden/missing/other-actor denial. Existing command surfaces and wheel isolation remain as specified; no new installed/live journey before epic V.

`bounds` is omitted or `{ "max_characters": N }` with positive integer N; an indivisible section that does not fit is omitted with its binding reason, never truncated and presented as complete. This contract fixes the public operation boundaries and essential JSON fields, not internal msgspec/dataclass representation, JSON field order or a new general storage abstraction. No field grants source/authoring authority.

## 8. Conservative Semantic Entity Resolution

### 8.1 Resolution ladder

Resolution uses:

1. exact unique Entity ID, Canonical Page Title, or Alias;
2. existing lexical FTS candidates;
3. optional semantic vector candidates through `lumio-lancedb`.

**Corpus vectors and indexes** are prepared operator-side over the authorized
visible set. A Reader request never rebuilds them or includes hidden pages in
vector statistics. Missing corpus vectors produce an explicit unavailable
capability, not a fake empty candidate set.

**Query vectors** are computed for new question/entity text at request time.
A configured local adapter or expressly authorized remote provider may encode query text. Only product-issued encoding debits an enabled §5.3 budget; a supplied vector is checked for compatibility without metering its creator. Provider failure or denied query processing is
`capability_unavailable`, not an empty result. No provider is enabled by default;
no credentials come from model output. Corpus content is not uploaded merely
to embed a query.

Core/LanceDB validate query-vector dimension and embedding identity against the
prepared index, including the document/query encoding roles and preprocessing
contract for that model. A mismatched model refuses semantic resolution rather
than comparing incompatible vectors or rebuilding on demand. Query vectors may
be supplied through the existing Embedder/caller boundary; this needs no
Workspace agent runtime. Matching and scoring remain deterministic after
encoding.

### 8.2 Automatic seeding and ambiguity

- Exact unique matches resolve directly.
- FTS candidates alone never auto-seed by rank; they inform candidate review,
  clarification, or the subsequent semantic-resolution step.
- Semantic seeding requires both a configured score threshold and a configured
  margin over the runner-up.
- Entity-critical local/path queries return `needs_clarification` when those
  conditions are not met.
- When an Entity is incidental, basic retrieval may proceed with the unresolved
  Entity disclosed rather than forcing graph expansion.
- Every candidate and rejected ambiguity is traced with match kind, scores,
  thresholds, and fallback.
- No resolution merges Entities, mutates Claims, publishes content, or grants
  access to another Entity.

Thresholds are operator configuration recorded in the plan and evaluation; no
universal threshold is asserted by this specification.

### 8.3 Adoption evaluation

Semantic resolution is compared with exact/alias/FTS behavior on independently
authored aliases, paraphrases, similar names, ambiguous questions, negative
queries, and hidden Entities. Evaluation reports wrong automatic resolution,
correct ambiguity refusal, candidate recall, coverage, latency, and cost.

The existing Zero-Index/BM25 evaluation informs the decision. Semantic adoption
requires an independently reviewed benefit without an unacceptable wrong-seed
or disclosure regression; deterministic embedding fixtures prove mechanics,
not production semantic quality.

## 9. Failure, freshness, and retry behavior

- A Community Report whose artifact identity does not match the requested
  Published Version, visible set, graph scope, algorithm, or generator contract
  is not Evidence for that request. An exactly bound historical report remains
  valid for historical queries while retained.
- A historical Published Version never consumes reports generated from a newer
  one. Unavailable exact report readback returns `artifact_unavailable`; global
  planning maps a missing required set to `capability_unavailable`, never to a
  report from another publication or generation.
- Visibility-specific communities, reports, vectors, and caches are separate.
  Hidden pages cannot influence membership, labels, statistics, counts, traces,
  omissions, or citations.
- Model structures that are malformed, exceed format or enabled service bounds, reference unknown
  Entities, or have missing/mismatched Evidence bindings are rejected.
  Semantically unsupported report prose is not guaranteed to fail structural
  activation; it remains unverified and must not be repeated as truth.
- Missing optional capabilities name the preparation/install action. Existing
  basic behavior continues unchanged where that does not alter the requested
  mode's meaning.
- Preparation keys preserve recorded report bytes. Planning retries preserve pinned inputs, outcomes and any enabled ledger, but do not promise identical host prose or replace citation targets.
- `read_passage` reopens one exact Claim-anchor Evidence ID previously delivered as an anchor to this request, on its original Published Version and visible set. Use its recorded owning page and range, not a path parsed from the caller's ID. Unknown, omitted, ordinary-only and other-request passages are unavailable without an existence distinction. No search, new supporting ID, assessment or change of outcome results.
- Bind a read key within the original request to one Evidence ID. A new read key requests fresh work. The same completed read key and ID return only the recorded status and locator metadata, never text or snippets; reusing the key for another ID conflicts. If work was interrupted after reservation and delivery cannot be confirmed, do not send text on that key: report indeterminate delivery and require a deliberate new key. Retain the work debit. A new read is allowed on an open or host-assessed sufficient request, not on other terminal outcomes; it remains subject to current authorization, applicable per-call bounds and the original remaining allowance. Refusal or exhaustion on a read does not overwrite the plan outcome. If an enabled per-call or cumulative character cap cannot fit the complete passage, return no text; report per-call omission or the binding request limit, respectively.
- A completed G1 replay does not rerun retrieval. Persist/replay only scoped plan/graph and delivery facts: no passage text, snippets or literal values copied into a second channel. Mark an omitted replay value as not replayed, not as an authored null. Recheck the actor, access and enforced version/view binding before returning even metadata; refuse if that binding cannot be established. An unfinished planning step retains G1's retry semantics.

## 10. Compatibility and migration

Existing Compiled Pages, Claims, Source Versions, Published Versions, Evidence,
and Citations remain valid. The change adds derived records and operations; it
does not require a canonical Markdown migration or automatic community build.

Existing `KnowledgeBase.retrieve` behavior remains available. New planned
results carry Query Plan and optional Graph Context alongside existing
citation-ready Evidence rather than redefining existing results as graph truth.

Without the projection, G1 keeps its existing inputs, result fields (including its title lists), ranking, citation identities, key/replay rules and outcomes. Among standalone stdio tools, only `related` and `paths` gain an optional typed projection. It requires a local published or S3 server location explicitly pinned by the operator and the caller's matching version; no unpinned server, loose directory, caller-selected history or silent latest. Resolve one fresh exact Snapshot for the whole tool call. All eight untyped v1 tool forms, including negative shapes and existing location behavior, stay unchanged.

Community Report Citation is an additive aggregate citation form. Existing page
citations remain unchanged. Evidence Bundle requirements apply only to the new
Community Report capability, not retroactively to ordinary Evidence.

Base `lumio-wiki` remains model-free and cloud-free. Optional community and
embedding capabilities load lazily and produce actionable `doctor`/error
guidance. The selected host supplies report drafting and answer synthesis; no
new LLM extra is required for this path, and the existing optional unattended
Distiller is unchanged. `lumio-lancedb` remains the only enhanced persisted
Entity/Claim projection; traversal stays in memory, within requested scope and any enabled graph limits.

No existing GitHub issue body is rewritten by this specification. Later planning
and ticket updates must preserve the dependencies and tracker boundaries in §2.

## 11. Observable acceptance criteria

| ID | Independently authored scenario and required outcome |
| --- | --- |
| AC1 | Explicit basic/local/path/global inputs and validated host interpretations produce the expected plans naming exact publication, visible set, requested scope and any enabled limits, stable Entity IDs, and pinned report-set IDs. Model-free use makes no natural-language classification claim. |
| AC2 | An initial local retrieval misses a known supporting page; one refinement finds it. A subsequent refinement yielding no new Evidence stops with a truthful outcome rather than looping. |
| AC3 | A global question without prepared reports returns `capability_unavailable` and preparation guidance; it does not return a local-only answer. |
| AC4 | Graph Context renders an accepted `operated-by` Claim with its Claim ID and Evidence anchors, while a body link remains explicitly navigation-only. Disputed/superseded Claims are absent from ordinary Reader context. |
| AC5 | Structured and human-readable Graph Context contain the same nodes, edges, scope, omissions, and citations. |
| AC6 | Canonical and discovery preparations over one authored graph produce separate artifacts. A discovery-only connection never appears as an accepted Claim in either artifact. |
| AC7 | Unconnected pages remain disclosed singleton/unclustered entries. Selected parent/child reports share a page; coverage counts it once, with included/omitted sets and any overlap disclosed. |
| AC8 | Two authored communities support an exploratory thematic answer. It cites exact report sections and independently expected member passages, retaining the generated-unverified report status rather than claiming exhaustive coverage. |
| AC9 | A missing/mismatched bundle or cross-version anchor rejects the whole report set. A structurally valid report falsely turns an authored proposal into adopted policy: activation labels it unverified, and the reference journey checks the passage and omits/corrects/refuses that assertion. Structural fixtures do not stand in for the separate real-host semantic example. |
| AC10 | Report-only citations and mismatched member references fail deterministic validation. A citation-bearing answer is not labeled semantically verified solely because those checks pass. |
| AC11 | A restricted marker cannot affect an unauthorized Reader's community membership, report text, entity vectors, counts, snippets, traces, omissions, or citations. |
| AC12 | For one publication, activate report set A then B. An in-flight request/citation pinned to A reads A's exact stored section, not B; neither can bind to a different publication or visible set. |
| AC13 | An identical preparation key resumes/reuses recorded output; explicit regeneration gets a new key/set even with the same model/settings. Handled activation failure leaves the previous selection usable. |
| AC14 | Exact alias resolution wins. A paraphrase resolves only above both configured thresholds, and two close Entities cause clarification for an entity-critical query. No candidate merges or publishes anything. |
| AC15 | A hidden Entity cannot be returned as a candidate or influence semantic candidates, scores, thresholds, traces, or fallback disclosures. Missing semantic capability is distinguished from zero candidates. |
| AC16 | The base wheel imports and performs existing basic/local/path operations without community or LLM extras. Optional capabilities fail with actionable guidance, not import-time failure. |
| AC17 | A previously unseen paraphrase invokes the configured compatible query encoder without rebuilding corpus vectors. Denied/mismatched encoding reports unavailable. Independent evaluation distinguishes wrong automatic resolution, correct ambiguity refusal, and negatives against exact/alias/FTS; deterministic embeddings prove mechanics only. |
| AC18 | Page-only retrieval preserves ranking, visibility and citation identity, subject to the independently configured work limits when no optional capability is selected. No raw source, unadmitted candidate, or graph edge becomes Evidence. |
| AC19 | By default a progressing plan can pass the former quantity and time thresholds with no ledger, deadline or amount/time exhaustion. With the service budget enabled, reserve before product work, debit failures and retries cumulatively, refuse new work after exhaustion and preserve counters and the original deadline on resume. Work begun before a time limit expires may finish and return its result; a begun atomic activation may commit and must be reported honestly. Neither mode counts host calls or tokens. |
| AC20 | A ranked sample suggests deployment errors, while omitted authored pages contain more authentication incidents. “Most common cause” is refused or explicitly narrowed to selected themes; parent/child repetitions cannot inflate counts. |
| AC21 | Backup/restore preserves exact report bytes and bundle IDs. Disposable-index cleanup preserves them; explicit authorized deletion previews affected citations and later exact read returns unavailable without regeneration. |
| AC22 | Demonstrate the optional Pi journey and model-free local SDK/CLI plan/readback separately. Report the observed synthesis and disclosure mode, not host qualification or a host budget; no server agent runtime. |

## 12. Capture and planning handoff

- **Vocabulary:** Query Plan, Graph Context, Community, Community Report,
  Evidence Bundle, Global Search, and Semantic Entity Resolution are captured in
  `products/lumio/CONTEXT.md`; Evidence and Citation are scoped to include the
  new aggregate form.
- **Decision:** ADR-0033 records the durable ownership, planner, derived
  community, Evidence Bundle, packaging, and conservative-resolution choices.
- **Behavior:** this approved revision owns scope, interfaces, failures, and
  AC1–AC22, including the six review corrections. ADR-0033 and the glossary are
  reconciled to the host-agent and unverified-synthesis owner selections.
- **Approval/qualification:** the request-wide numerical defaults, first-release
  exploratory-only global conclusions, and exact report-retention contract are
  covered by written revision-2 approval. Algorithm/library selection belongs
  to planning.
  Report observed adapter, optional disclosure and semantic-example behavior separately from service budget tests; none qualifies a host for access. No
  universal entailment or semantic-quality claim is made.
- **Next gate:** the owner-approved [plan0012](../plans/2026-11-11-0012-agentic-graph-retrieval.md)
  maps this behavior to its four canonical feature issues and epic-owned final
  verification. Ticket publication is authorized; cross-references do not change
  §2's existing approved task bodies or dependencies. Execution, integration,
  and publication of product artifacts require separate authority.
