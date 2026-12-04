# Specification 0040: One CLI, simple governance, guarded ad-hoc SQL (B1 + B2)

**Status:** owner-approved revision 4, 2026-12-02 ("approved", Pi conversation, after
review of the written text in PR #342). Approval covers the written r4 text and plan
0040-B2 r2 for ticketization; a later [B2 isolated-candidate execution grant](https://github.com/legout/ariadne/issues/338#issuecomment-7356012466) remains in force. Integration and publication still need the owner. r4 changes only B2 (§4.1.3.2, §4.2.3, §4.6, new §4.7,
§5, §6, §7, §8, §9) and leaves B1 untouched.

**Owner decisions 2026-12-02** (Pi conversation; recorded on
[#338](https://github.com/legout/ariadne/issues/338#issuecomment-7353648961)):

- Raw SQL stays fully allowed: agents write any read-only SQL from the Ossie and OKF
  context, including queries that match no metric (confirms §4 and ADR-0030).
- A useful query can be **saved under a name and run again** (§4.7). Agents may save
  without a human step. A private store is usable at once; an explicit sharing path goes
  through the draft and `approve`. No parameters in v1.
- Saving lands with or right after B2, independent of the B3 tier-K review (§8).
- Inside a Lumio workspace, `sql` is available to a caller whose data grant covers every
  table read (§4.2.3); that caller's saved queries are private to them.
- The function allow-list is broadened to the owner-approved table in the B2 plan, and a
  called name must resolve to DuckDB's internal system function (§4.1.3.2).
- The public `sql`/`context` interface contract (§4.8) was approved the same day from
  the oracle proposal on #338.

**Revision 3 status:** owner-approved, with scoped owner decisions recorded below.

Revision 3 was approved 2026-11-22 ("freigabe" after presentation of r3). Approval
covers the B1 plan and supervised B1 execution in an isolated candidate;
integration and publication still need the owner. The r2 recheck
(`s0040-review/recheck.md`) returned five bounded clarifications, all incorporated in
r3: a source grant is separate from release activation, the workspace callers, the r4
upgrade outcome, log refusals carry no text, and the warning example. This is sub-spec B of the
[approved umbrella spec 0037 r2](2026-11-18-0037-simple-ariadne.md).

**Scoped owner decisions, 2026-11-24 (0041 review):** §3.6 allows preview over
exact granted draft identities before calculation approval; §4.4 makes exact Example
SQL opt-in. These amendments do not change governed query or ad-hoc source bindings,
or grant new execution or integration authority.

**Scoped owner decision, 2026-11-25 (#138):** §3.7 states the workspace draft lifecycle (busy-before-reuse, creator-only reject release, a per-project workspace lock with one state store per checkout), drafted by a read-only oracle and approved as written. It grants no new execution or integration authority.

Revision 1 received a design review from `openai-codex/gpt-6.2-sol`, and the verdict
was "revise first". The review is stored at
`~/.local/state/ariadne-runs/s0040-review/review.md`. Revision 2 incorporates all of its
must-fix findings that apply to B1/B2, together with the owner's decisions below. A
short recheck of r2 runs before owner approval.

**Owner decisions, Pi conversation 2026-11-19 to 2026-11-22:**

- **Approval:**
  - single interactive approval;
  - agents never approve;
  - **a new source gets its own first approval before any read** ("Eigene
    Quellen-Freigabe zuerst");
  - TTY approval is a **documented operator-consent convention, not
    authentication** ("Konvention, klar dokumentiert").
- **Ad-hoc SQL:**
  - replaces `define_metric` and `query_records`;
  - fan-out produces a warning, not a refusal.
- **Run log:** stores **normalized SQL with literals removed**, never the question text
  ("SQL normalisiert, Literale entfernt").
- **B3** (tier K, `review`/`revert`, workspace) moves to its **own later spec**
  ("B3 in eigene spätere Spec"). This spec covers B1 and B2. Each gets its own plan,
  candidate and landing, in the order B1 → B2.

**Evidence:**

- `project/research/2026-11-19-lockdown-spike.md`.
- The parent's live DuckDB 2.0.0 probe (run directory
  `d0039-20261119/live-probe-2x.md`; appended to the research note in B2). G1, G3, G4
  and G5 remain open with lock alone. **The lock does not reliably contain G1 without
  the parse guard** (design review, finding 4).
- Landed spec 0039 (`970b9fa`): validation, profiling and inspection connections are
  locked; the governed query path is not.
- The design-review parser observations on DuckDB 2.0.0:
  - `FROM` shorthand is a `SELECT`;
  - `SHOW`, `DESCRIBE` and `SUMMARIZE` are `SELECT` with `SHOW_REF`;
  - simplified `PIVOT` is `MULTI`;
  - `UNNEST` is a `TABLE_FUNCTION` in `FROM` and a `FUNCTION` in the projection;
  - scalar macros appear as `FUNCTION`;
  - single-quoted and unqualified relations can serialize to the same `BASE_TABLE`
    fields;
  - `EXPLAIN` and `EXPLAIN ANALYZE` do not serialize.

## Approved catalog evidence amendment (#338)

Implemented by #368; not part of the B2 candidate.

**Owner-approved:** the [owner decision on #338](https://github.com/legout/ariadne/issues/338#issuecomment-7383322560) approves the complete detailed draft at `53bbf7563f2e3351f8df699784955a19335f4487`, including its format, source binding, authority, review, consistency, inspection and recovery. This is target behavior, not a claim of implementation or authorization for integration or publication. The owner [selected](https://github.com/legout/ariadne/issues/338#issuecomment-7383183712) minimal closed JSON projections for Table identity/declared columns and Overview identity/documented members, excluding rows, statistics, paths, credentials, defaults and view SQL, with unknown types null; local operator capture during an already authorized refresh and explicit review of exact bytes; preserved historical publications with explicit resolution of whole-file bindings and citation collisions; and local backup verification of required bound artifact bytes and hashes, refusing incomplete/corrupt backups. Earlier [direction](https://github.com/legout/ariadne/issues/338#issuecomment-7381833373) retains required retention, private visibility and no source rows. The [oracle](https://github.com/legout/ariadne/issues/338#issuecomment-7382121991) explains the gap: native retention can store supplied bytes but does not produce or validate these originals; required-retention admission currently refuses unbound generated citations. This approved scoped amendment qualifies §§3.4, 3.7, 4.2.2/.4 and AC15/21; existing source grants, SQL scope and retention remain binding.

### Bytes and authority

For generated catalog citations of a v5 integrated required-retention candidate only, capture from the same successful pinned, explicitly selected native refresh that generated the pages. A Table original is its schema report; an Overview original describes its documented membership, not the database. Neither attests row measurements or business meaning. Native baseline onboarding needs the current exact effective Source Approval, not a Workspace task. If acting for a Workspace caller, additionally require that member's current task, project and exact complete effective-source-set grant and explicitly selected, unambiguously matched profiling assets. A profiling selection is not the separately reviewed one-table SQL scope. If no authorized Workspace refresh entry exists, capture stays operator-side; do not insert reads into preparation or profiling routes. Preserve budgets and grant rechecks; no additional connection, enumeration, profile, query or object fetch. Never reconstruct originals from authored Markdown, a later catalog, SQL results, a hash or a model submission.

The v1 encoding is: UTF-8 compact JSON, sorted object keys, `ensure_ascii=False`, ordinary JSON escaping, no BOM, whitespace padding, identifier normalization or trailing newline; SHA-256 lowercase hex over exactly those bytes. Both objects have exactly the keys shown; no optional keys:

- Table: `{asset,columns,kind:"table",source_binding,v:1}`. `asset` is exact decoded `[source,catalog,schema,table]`, catalog null for a file view. `columns` contains `[name,type,nullable]` in physical ordinal order. Copy a type only when its exact catalog tag is one of `BOOLEAN,TINYINT,SMALLINT,INTEGER,BIGINT,HUGEINT,UTINYINT,USMALLINT,UINTEGER,UBIGINT,UHUGEINT,FLOAT,DOUBLE,VARCHAR,BLOB,DATE,TIME,TIMESTAMP,INTERVAL,UUID`; otherwise null means not represented, not a complete physical type. Use declared boolean nullability or null, never inference from rows. Names must be actual reviewed schema identifiers, not sampled values presented as headers.
- Overview: `{asset,kind:"collection",members,source_binding,v:1}`. `asset` is `[source,catalog,schema]`; `members` is unique exact Table tuples for that Overview's documented links, sorted by canonical Table resource URI's ASCII bytes. Carry still-documented members through a narrow refresh without opening them. Do not claim a complete live inventory or include undocumented siblings. If a member would disclose an identity outside the intended audience, stop for a differently curated candidate; do not widen scope, silently redact or present a partial list as complete.
- `source_binding` is the existing `approval_digest(resolved_digest([entry]), own_frozen_storage_bindings)` for the one owning source of the successful refresh; the complete effective source set is independently authorized and reviewed. Do not serialize raw type expressions, enum labels, rows, sampled identifiers or values, counts, statistics, observations, defaults, comments, DDL, view SQL, free text, URLs, paths, credentials, environment names/values, storage keys, source filenames, actor or clock. Only inert catalog identifiers vary as strings beyond fixed fields and the digest. A syntactically valid identifier is not necessarily safe: the operator must inspect exact clear identifiers, including decoded tuples, before durable retention and refuse path/secret-bearing, data-bearing or unverifiable identifiers, not sanitize them into another identity.

### Citation, retention and review

Use each page's actual stable Entity ID and generated citation for its exact `core_ref.id`, requiring agreement between Lumio `sources[]` and native profile. Table binds only its Table report, Overview only its collection report, via `knowledge/.lumio-authoring.yaml` `bindings[entity_id][source_id] = SHA256(original)` and the existing private registry/store. Preserve unrelated citations, model originals, classifications and visibility. Do not use a shared catalog dump or `osi-dataset:` ID as an original.

Keep an existing safe unique catalog citation for the exact resource. Display-label concatenation is not injective; registry IDs are lowercase ASCII and at most 48 characters. For a new citation whose ordinary label is unusable, propose `cat-` plus the first 40 lowercase hex digits of SHA-256 of the UTF-8 canonical resource URI, comparing full resource and kind before reuse. An occupied or ambiguous ID, retired source, invalid existing citation or conflicting historical lineage, including a whole-database original, requires explicit reviewed citation/binding resolution. Do not silently append unrelated bytes, drop authored footnotes, reactivate sources or rewrite old publications; a different lineage may need a new ID. Publication remains blocked until a human explicitly reviews and resolves the identity and, where needed, approves a new Source ID and binding.

The local operator explicitly decides to retain these projections for these exact citations, separately from source access and serving. Display the exact canonical bytes, each Entity/source/resource → digest mapping, effective source and required private profile/namespace binding. Recheck draft generation, candidate and applicable grants before private writes; rejection/cancellation makes no new registration from that decision. Use the existing selected private registry and local/S3 Artifact Store outside Git, safe basename `catalog-evidence.json`, media type `application/json`; register, retain and verify each exact version. Stage both bindings as one candidate change, even if page text is unchanged. An intermediate refresh draft is not a served release. Do not accept caller-supplied digest/store/path or an agent approval.

At joint review/admission, compare each binding with the hash of the same allowlisted projection of the exact candidate facts and current source identity, in addition to native retained coverage; this offline check cannot mint missing bytes. Review mapping and exclusions, scope, revision/finalized tree, source/approval, private profile, destination, expected-current, retention and composite/native review digest. Existing exact human overall confirmation or Workspace one-use browser action remains the publication decision. Changed inputs invalidate consent. The authorized operator reviews private bytes; review alone does not grant private store availability, metadata or content. Existing `ReviewService.inspect_source` refuses AnalyticsReviewContext: do not imply a pending analytics download route or open one. No new public API or Workspace authority is introduced.

### Versioning, failure and recovery

Identical bytes and Source ID reuse a Source Version; identical pages and bindings mean no candidate change. Row-only changes do not churn schema originals, though page validation/review may change. A column/order/nullability or documented-membership change changes the affected original only. Changed effective source requires its own approval, Workspace regrant where applicable and fresh capture/review even if spelling matches; no automatic sibling refresh. A changed private store or destination requires fresh review and verified bytes. Prior releases keep their exact pins.

Missing required members or old bindings, drift, mismatched hashes, failed upload/verification, stale grant/revision/profile or failed retention refuse; never substitute synthetic status, registry-latest or disabled retention. Interruption can leave private append-only/hash-only or uploaded residue: reconcile native state, retry the same reviewed bytes, and accept no half-binding or automatic cleanup. A different payload under a Workspace retry key conflicts. Before publication failure leaves the prior active state; if native publication completed but Core-last activation failed, report that partial outcome, preserve the prior Core release, and recover using the existing receipt/digest/expected-current path, not manual pointer changes.

After admission, current membership, separate `inspect_source`, a visible page and an allowed exact Published Version at the configured destination allow the existing `/original/{published_version}/{entity_id}/{source_id}` route to resolve the sealed exact binding and return size/hash-verified safe attachment bytes. No public object URL, latest lookup, private content in MCP/context, inferred SQL authority or private-store probe before authorization; pending/hidden content is not a published reference. Denied, absent, unavailable and corrupt remain truthful. Retirement or rejection is not erasure.

For stopped-writer Workspace backup/restore, preserve actual artifact versions, registry, authored manifest/shared Git, immutable published bindings/receipts and operational state; a hash/key list is not a backup. The owner selected verification of required bound artifact bytes and hashes for the local backup, with incomplete/corrupt backups refusing. The check verifies all copied required bound originals against their registered exact bindings; missing or corrupt bytes refuse, and local `copytree` alone is not proof. Restore to a fresh root must support historical lookups without the old provider, invalidate stale sessions/actions/drafts, re-establish secrets separately and require owner confirmation and applicable fresh grants, validation and admission for changed targets/sources. No old receipt rewrite or wider readers. This verification does not extend to arbitrary unbound files.

### Independent example and handoff

With Table `["orders","orders","main","orders"]`, declared `id INTEGER NOT NULL`, a one-member Overview and stipulated source-binding digest of 64 `a` characters, the entire originals are these lines **without line terminators**:

```json
{"asset":["orders","orders","main","orders"],"columns":[["id","INTEGER",false]],"kind":"table","source_binding":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","v":1}
{"asset":["orders","orders","main"],"kind":"collection","members":[["orders","orders","main","orders"]],"source_binding":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","v":1}
```

The respective SHA-256 digests are `0a0c57837ece2f1ee2879be0ca203d9ab9b8a605b6a44e18dafad7bf5966a27c` and `9718d75797767d2c14af4e7351283a6e7a82dee10d1559a34c0c106192040e22`. A row-only secret-looking note changes neither. Changing `id` to BIGINT changes only the Table report; the old publication still returns INTEGER. An undocumented sibling is not a member.

**Capture checkpoint:** Planning-contract v1; installed provenance unknown. Existing Source Version, Source Artifact, Source Approval and Bound Release terminology suffices; catalog evidence is a scoped original, not a new domain concept. Shared ADR-0029 and the existing source/retention decisions cover the architecture; this bounded projection and verification refinement does not require a separate ADR. The previously planned Ariadne ADR-0030 and glossary reconciliation remain T5 work (§9). Shared specs 0034 §§12.3–12.5 and 0035 §§2/5 point here for this scoped amendment. Required-retention publication remains blocked until implemented and until any historical identity conflict is explicitly resolved; no dependency, release or implementation authority follows from this approval.

## Approved #338: common retention target

Implemented by #368; not part of the B2 candidate.

The [owner approved](https://github.com/legout/ariadne/issues/338#issuecomment-7384793486) the complete concrete common-target contract below as written at `b651c072410fabc3b701fbc91b1c8efe769c4697`, including selection, identity/equality, operator commands, setup/restore, operation scope and cooperative locking. The owner explicitly accepts stopping legacy/non-cooperating writers and preventing parallel manual configuration edits; cooperative locks do not fence them. Alternative A provides one operator-confirmed target for Core and one designated Workspace, with offline local operation and conflicting Workspace refusal. Operator-originated draft ownership, one Workspace/state store per checkout, and explicit legacy inventory/confirmation remain binding. This is approved target behavior, not a claim of implementation. The prior B2 isolated-candidate execution grant remains; integration, deployment and release remain separately gated.

### Authority and lifecycle

- An explicit private, operator-confirmed selection anchored to the canonical project checkout identifies local-only use or one designated Workspace identity and state store, project/KB and namespace. Missing, invalid, copied, inaccessible or unconfirmed selection authorizes neither mode; an empty service environment, `init`, or `init --yes` is not a standalone declaration. The selection refers to the existing recorded private profile pair, not a second editable registry/store configuration. One checkout cannot be served by independent Workspace state stores or writers; use separate checkouts for independent workspaces. Conforming Core and Workspace writers use the same authority; legacy binaries that ignore it must be stopped, not assumed fenced.
- The target includes the canonical checkout and KB, adopted namespace, resolved Lumio profile locator, required retention, effective registry and artifact-store declaration, and resolved publication destination. The actual audience/scope is separately reviewed: Workspace internal scope must not silently become Core's default public scope. Same path after a declaration edit is not the same target; equal bytes in another store do not transfer consent. Workspace launch/configuration and each affected use compare their actual project, designated identity, profile/resources and destination with the confirmed selection and refuse a conflict before opening an alternate store. Its existing source-bindings file maps data sources, not retention. Use the same selection for integrated publication, original inspection and backup; authenticate and authorize before exposing or probing private facts. Existing Lumio-only behavior is outside this contract.
- Compare credential-free declarations before backend adapters are constructed; pin the actual validated declaration used for writing, and recheck it at commit. A profile path or namespace alone is insufficient. Neither configuration equality nor operator confirmation grants Source Approval, a Workspace member data grant, inspection permission, SQL table scope or publication authority. A local operator can prepare a native baseline before a Workspace starts, without a service witness or inherited service environment; a later conflicting service refuses rather than changing the target.
- Provision a legacy adopted project only after inventory and explicit operator review of its intended existing KB, pair, registry, artifact store, destination, scope and history. Restore a missing pair member or provision a pair for a never-initialized project without overwriting existing state, resetting the KB, inventing an empty registry, changing content or regranting sources. If the intended history or target cannot be established, stop. The current `init` validates an existing selector and is not an adoption procedure.
- Reconfiguration requires quiescing **all** affected writers, explicitly reviewing old and new targets, invalidating outstanding prompts/actions, and confirming a fresh selection before affected writes resume. A changed target, candidate, source or grant invalidates prior consent. No automatic fallback, copy to a new store, republish or rewrite of historical receipts. Serialize configuration changes and check/use with the existing draft/publication locks in a defined order; never hold a mutation lock during a human prompt. If a private side effect already occurred, report and reconcile exact append-only residue, not claim it was undone.

### Concrete selection, setup and concurrency

- **Identity and equality:** retain `.ariadne/profile.json` as the pair locator, and use a separate private, versioned checkout-local selection containing canonical checkout and KB real paths, mode (operator-only or Workspace), and for Workspace a stable generated Workspace ID plus canonical state-store path. The ID is installed in the state store and selection by one operator-confirmed setup, not derived from an environment variable or store contents. It must match at service use; a second ID or state path refuses even with identical resources. Copying a selection to another checkout or restoring it to a new root cannot confirm it. File permissions and atomic no-replace creation follow the existing private pair pattern; no secrets are recorded.
- Resolve and strictly validate both recorded files offline. Compare their canonical real paths, Lumio schema version and namespace, resolved registry path, retention `required`, and complete effective artifact declaration: local real root, or S3 bucket, normalized prefix, endpoint, region, URL style and credential **environment variable names** (never values); compare the resolved publication destination and reviewed actual visibility scope separately. Include effective exchange declaration if used by the affected operation. Compare normalized typed fields, not file bytes, path alone, secret values or registry contents; reject duplicate/invalid fields and unresolved paths. Pin a deterministic digest of this credential-free tuple plus selection generation and scope, and use the exact validated immutable configuration for adapters, not a second file read. Diagnostics must not expose private paths, identifiers or environment names to unauthorized callers. This is a conservative declaration comparison, not proof two aliases point to the same physical store; uncertain equivalence refuses rather than probing an alternate backend.
- **Operator workflow, target spelling:** `ariadne target inspect --project DIR` displays inventory to the local operator without creating state; `ariadne target configure --project DIR` requires a TTY, displays the existing pair, resources, destination, history and scope, and explicitly confirms either operator-only or the single Workspace ID/state path. No `--yes`, agent/MCP entry or automatic mode selection. For a new project, normal init creates its pair but does not confirm the target. For a legacy project, inspect existing selectors, registry, exact published bindings and receipts before confirmation. If the pair is missing, offer explicit no-overwrite restoration of known declarations or creation only for a demonstrably never-initialized project; if provenance or history is uncertain, refuse affected writes and request operator resolution, never manufacture a registry. These are approved target interfaces, not currently available commands.
- **Concurrency:** all conforming processes acquire one checkout-local cross-process target lock before draft lock and publication lock, in that order. Configuration changes require quiesced writers and an exclusive target lock; affected operations acquire it before loading/validating the selection and hold it through each side effect and commit, using pinned adapters. Release all mutation locks before prompting; on reacquisition recheck generation, tuple, candidate, grants and expected-current, and refuse on any change. An external edit that bypasses the protocol is not fenced by a cooperative lock: require protected configuration and operational quiescence, re-read before each irreversible step and stop on drift; legacy/uncooperative binaries must be stopped. The owner accepted this operational exclusion rather than an OS-enforced configuration authority. No assertion that current locks provide that guarantee.
- **Operation boundary:** gate catalog capture/registration and binding staging, affected v5 native and Workspace review/admission/activation including native `approve`, recovery that advances an affected pointer, and integrated backup against the confirmed target. Workspace startup and affected use reject conflicting configured declarations before opening another backend; original inspection retains its existing auth-first checks and resolves the historical sealed binding at the configured destination, not a new grant. Ordinary pinned reads, queries, context, status and inspection of historical releases must not provision, confirm, create a setup row, contact a service, or require a new target merely to read; existing restored-root readiness rules remain. Failed validation or unavailable required target refuses the affected write, with no automatic fallback; after a side effect report exact partial residue and preserve old active pointers where possible.
- **Restore:** stop all writers; verify copied required bound bytes and manifests, restore to a fresh root and preserve historic receipts. Rebase the profile pair to the restored registry, store and destination only after validating their restored identity; never reuse an old absolute locator for new capture. Restore/provision the pair without overwriting existing files, clear selection confirmation and invalidate old prompts/actions and grants as applicable. Explicit inventory and fresh TTY confirmation bind the new root and designated state identity before affected writes; unavailable old provider must not prevent historical reads from verified restored bytes. Older backups lacking sufficient facts remain readable under existing rules but cannot authorize writes until the operator supplies and confirms evidence.

### Capture and admission

Implemented by #368; not part of the B2 candidate.

The local CLI capture is restricted to positively identified **operator-originated** draft generations. The [owner decided](https://github.com/legout/ariadne/issues/338#issuecomment-7385335561) that eligibility requires an explicit, separate TTY confirmation on the first write, recording the origin against the existing draft generation CAS. This confirmation establishes eligibility only: it is neither the later consent to retain exact catalog bytes nor publication approval. Ordinary unattended CLI, MCP and Python edits remain usable but ineligible for local catalog capture. A Workspace creating or joining a generation marks it ineligible before releasing its claim lock, even if it later becomes idle; local capture cannot take it over. Unknown legacy ownership refuses until explicitly resolved. TTY access is an operator-consent convention, not human authentication against an agent sharing OS/PTY privileges; deployment must enforce that boundary as already documented. Preserve §3.7 busy/claim and generation CAS rules; matching targets do not confer ownership. No member-delegated capture is introduced.

Approved target operator-only entry (not yet implemented): `ariadne draft refresh-schema --retain-catalog --asset '{"source":"orders","catalog":"orders","schema":"main","table":"orders"}'`, with repeatable explicit assets (including literal null catalog where applicable). It is not an agent skill command, MCP switch, path/profile selector, unattended yes or publication decision. Require terminal input and display before a source read, the exact current effective Source Approval, eligible draft and confirmed target. From that same successful authorized refresh, display the amendment's exact canonical bytes safely, decoded identifiers, Entity/source/resource-to-digest mappings, effective source and required private target. Ask separately to retain those exact originals for those citations; neither first-write eligibility confirmation nor the existing publication approval substitutes for this retention consent. Decline/EOF creates no registration from that decision; it cannot undo the already authorized source read. Never silently read a source, enumerate siblings, reconstruct originals or grant a source.

Revalidate target, draft generation/candidate/base, exact bytes and source/grants after the prompt and before private write and atomic binding handoff. Register and verify both originals as specified in the approved amendment, stage both bindings or neither, and reconcile partial residue on retry. Every affected v5 native review/admission/recovery entry derives the obligation from the actual candidate, not an optional caller profile flag: check target, exact candidate projections and retained bytes, pin target and scope in review and recheck at commit. Core approve uses the verified recorded profile and keeps its existing publication question; Workspace uses its separately authorized browser review. Preserve expected-current, native publication then Core-last, and truthful partial-outcome recovery.

### Backup, restore and acceptance

Quiesce the local operator as well as the Workspace for backup. Include the validated credential-free pair settings and association provenance with the existing shared repository, registry/store, publications and state; exclude secrets and active permits. Verify required bound originals under the approved local-backup rule. Current Workspace backup copies its selected Lumio profile but does not follow an arbitrary external Ariadne sibling; this contract requires addressing that gap, not assuming it is already covered. Fresh-root restore preserves historical bindings/receipts and readable originals without the old provider, materializes or explicitly provisions a pair pointing only at restored resources, and remains unconfigured for affected writes until fresh operator confirmation and applicable source authorization, validation and admission. Older backups lacking pair facts remain inspectable under existing rules but cannot authorize new affected writes by inference. Restored-root query readiness remains subject to its existing stronger rules.

Prospective acceptance (not tests run): (1) absent selection and empty Workspace environment refuse before source open or registration; explicit operator confirmation works with service stopped; (2) a designated Workspace with a different profile declaration, destination, KB or identity refuses without writing the alternate store; a matching one preserves separately reviewed SQL grants and exact authorized original inspection; (3) member-owned or unknown draft refuses local capture; (4) declined byte review creates no registration, accepted exact hand-worked Table and Overview bytes retain under required policy, and a changed target or draft invalidates the prompt; (5) restore with old provider unavailable preserves old exact originals and receipts but requires fresh write readiness. Existing old-release reads and ordinary non-restored pinned queries remain available without a new setup gate; no new grants, public endpoint, dependency, independent writer, historical rewrite or broad migration is covered.

**Capture checkpoint:** Planning-contract v1; installed provenance unknown. Existing project, Workspace, private profile, Source Approval and Bound Release vocabulary suffices; the common target is an operator selection of existing resources, not a new domain concept. Shared ADR-0029 and existing source/retention decisions cover the architecture; this scoped operational authority requires no separate ADR. The separately planned Ariadne ADR-0030 and glossary reconciliation remain T5 work. The [B2 plan](../plans/2026-11-22-0040-b2-guarded-sql-context-run-log.md#approved-338-common-target-prerequisite) maps implementation and evidence; no current runtime behavior or live qualification is claimed.

> **Amended 2026-12-03 by [spec 0042 r5](2026-11-24-0042-knowledge-changes-review-revert.md) (B3, owner-approved), effective in the B3 + C candidate:** §2 "served state changes only through `approve`" now holds for calculation changes; knowledge changes are served by `publish` (0042 §4.1). §3.3: the draft slot also pins the `knowledge_revision`; a knowledge-stale draft is rebased automatically when disjoint, else refuses `stale_knowledge` (0042 §5). §3.4.1: a calculation approval covers pinned pages and every page edited through the draft. §3.4.2: the approval's single record rewrite also carries the `knowledge_revision`. §3.5/§3.7: the workspace serves the same tiers and its browser review publishes knowledge changes (0042 §6). §4.8: see the note there. B1, B2 and candidate S are unaffected.

## 1. Goal

**Owner path, new data:**

```text
ariadne init
ariadne add data/orders.parquet      # declare a new source in the active draft
ariadne approve                      # sources-only approval: offline identity, TTY
#  … draft the model (by hand now; automatically in sub-spec C) …
ariadne validate
ariadne preview orders.revenue       # governed:false, from the draft
ariadne approve                      # calculation approval
ariadne query orders.revenue         # governed:true
```

For a change that touches no new source, one `approve` suffices. For a metric without a
Policy dependency, no step requires an ID, revision, digest, namespace or selector file. A
Policy-bound metric (one whose page declares `required_policies`) needs a human-authored
binding in `context_integration.yaml`: `validate` refuses "required Policy Closure member
... has no authored policy_bindings classification" until it is bound.

**Agent path:** `ariadne context …` and `ariadne sql …` answer any question over approved
sources with `governed:false` and state what the answer rests on.

## 2. Non-goals

- **Moved to the B3 spec:**
  - knowledge tier K;
  - automatic knowledge publication;
  - unreviewed-knowledge tracking;
  - `review`/`revert`;
  - the workspace server.

  Until then the served state changes only through `approve`.
- **Sub-spec C:** automatic drafting, imports, `save-example`, `promote` and `gaps`.
- **Lumio:** no change to its CLI, SDK, publication formats or ADRs.
- **Not a sandbox:** B does not make `approve` a sandbox against a malicious local
  process with the operator's account (§3.5). It does not protect against malicious
  operator-approved native catalog definitions either (ADR-0022 trust boundary).
- **Backward compatibility:** no aliases for removed executables, tools or flags
  (umbrella §2).

## 3. B1: one CLI, one active draft, approval, preview

### 3.1 Executables and the complete public surface

1. `ariadne-data` ships one console script, `ariadne`. The executables `ariadne-validate`,
   `-serve`, `-analyst-mcp`, `-authoring-mcp`, `-init`, `-skill`, `-profiler`,
   `-authoring` and `-admit` are removed.
2. **The B1 CLI is exhaustive.** Each command prints text by default and JSON with
   `--json`. `serve` is exempt: it is the MCP transport, not a table command. Its
   stdout carries the MCP protocol, and it takes no `--json`. (Owner decision
   2026-11-23 at B1 review R1.)

| Command | Meaning |
|---|---|
| `init [DIR]` | §3.2 |
| `add <path\|url\|dsn> [--name N] [--type T] [--storage S]` | Declare a source in the active draft. No reads. |
| `draft status` | Active draft, generation, base served revision, stale or not, validation state. |
| `draft edit FILE` | Apply one typed edit file (the existing typed edit kinds) to the active draft. |
| `draft rebase` | §3.3.4 |
| `draft discard [--stale]` | Discard the active draft after a confirmation (TTY or `--yes`); `--stale` retires a draft stranded by a moved or copied project, no confirmation. Plain discard keeps its branch as `ariadne/discarded/<generation>`; `--stale` keeps the generation but renames no branch. |
| `validate` | Validate the active draft at its current generation. |
| `diff` | Human-readable summary of the draft against the served state (the former review report). |
| `preview <metric> [--by D…] [--filter F…]` | §3.6 |
| `approve [--confirm-mapping SEL…]` | §3.4–3.5 |
| `status` | Served revision, its approval record, draft state. |
| `query <metric> [--by …] [--filter …]` | Governed query (unchanged semantics of `get_metric`/`query_metrics`). |
| `detail …` | Governed detail query (unchanged semantics of `query_detail`). |
| `metrics`, `datasets`, `search <text>`, `page <path>` | Discovery (unchanged). |
| `serve [--toolset analyst\|authoring\|combined] [--http …]` | MCP transport (optional extra). |
| `skill install\|status\|path` | Unchanged. |
| `profile` | Profile **approved served** sources of a managed project. The old `--db`/`--sources` inputs are not supported on a managed project. |
| `migrate` | Spec 0039 §7, adapted to §3.3 (writes into the active draft). |

`--filter` takes one quoted `FIELD OP VALUE` predicate per flag, e.g. `--filter 'label = a'`; repeat the flag to add predicates. OP is one of `= != < <= > >= in`, split at the first operator token surrounded by whitespace; FIELD and VALUE are trimmed. VALUE is a JSON number, `true`, `false` or `null` if it parses as one, otherwise the literal string (quotes optional: `'label = "a b"'` gives `a b`). For `in`, VALUE is a comma-separated list, each item typed the same way (items split on commas outside double quotes, where `\"` is an escaped quote, and keep their quoting until typed: `label in "Paris, TX",London`; `label in "null",a` gives `"null"` as a string). Only finite JSON numbers convert; `[2024]`, `NaN` and objects stay literal text. A missing operator, empty FIELD or VALUE, or an unknown op refuses with `filter_invalid` before any read; the planner stays the single validator.

3. **MCP surface after B1.** The read tools keep their names:

   - `discover`, `list_metrics`, `search_context`, `list_context_pages`,
     `read_context_page`, `get_metric`, `list_datasets`, `query_metrics`, `query_detail`,
     `save_example`, `search_examples`, `resolve_term`;
   - authoring: `authoring_read_artifact`, `authoring_edit_proposal` (now acting on the
     active draft without IDs), `authoring_inputs`, `authoring_refresh_schema`,
     `authoring_inspect_mapping`, `authoring_resolve_term` (also on the active draft,
     without a proposal ID).

   B1 **adds** `draft_status` and `preview`. B1 **removes** `authoring_propose_sources`;
   agents propose a source by writing the same typed source edit through
   `authoring_edit_proposal`. No MCP tool approves, rejects, discards or grants a
   source. `define_metric`/`query_records` stay until B2 replaces them.

**§3.1 — Changing one declared source.** `ariadne draft edit FILE` accepts the following typed JSON edit. The existing MCP tool `authoring_edit_proposal` accepts the same object as its `edit` argument. No new command, flag or tool is needed. `ariadne add` and `kind: sources` remain append-only: an existing source name is an error, never a request to replace it.

```json
{"kind":"source_change","name":"events","changes":{"path":"data/b/events.parquet"}}
```

`name` selects one existing source in the draft candidate. `changes` sets only the supplied fields: `path` (local path or supported URI), `connection_env` (Postgres DSN **variable name**, never a DSN), or `storage` (a declared Storage Profile name; `null` removes the optional binding). Only fields valid for that source type are allowed. Omitted fields, other sources and profile definitions are unchanged. This cannot rename or retype a source, change `table` or `read_only`, or set any approval or access field.

Apply the change under the ordinary §3.3 draft pin: compare the generation and candidate revision read by the operation under the project lock. On first write, compare against an empty slot and use the normal first-write base. The caller supplies no IDs or revision. Validate the whole resulting registry offline before committing. Refuse an unknown source, an empty change or unchanged resolved declaration, unknown keys, inline credentials, or an invalid registry. A refusal leaves no edit or newly opened draft; a competing write that moved the pin wins and this edit refuses as stale.

### 3.2 `ariadne init`

1. `init` creates a Git repository if none exists. If no Git identity resolves, it
   prompts once and sets a repository-local identity. With `--yes` and no identity, it
   refuses and prints the exact `git config` commands.
2. It generates a random `urn:uuid` namespace and writes the private profile to
   `~/.config/ariadne/<uuid>.json` (the Lumio private-profile schema, unchanged), plus
   an Ariadne-owned sibling `~/.config/ariadne/<uuid>.ariadne.json`. Both are mode 0600,
   created atomically; the sibling has a strict schema, and both paths are recorded under
   `.ariadne/`. (Clarified during B1 execution on 2026-11-22: the Lumio SDK profile
   refuses unknown keys, and B makes no SDK change.) The Ariadne sibling holds:
   - the publication destination (default `~/.local/share/ariadne/published/<uuid>/`);
   - the default Visibility Scope `public`;
   - the run-log settings.
3. It writes `context_integration.yaml` with the highest supported `support_revision`
   and empty bindings, and initializes the native Lumio Knowledge Base.
4. It makes **one commit that contains only the files it created**. Staged or
   unstaged unrelated work in an existing repository is neither committed nor changed.
   If any target file already exists with different content, `init` refuses and names
   it.
5. Re-running `init` on an initialized project validates it and changes nothing.

### 3.3 One active draft: project-wide compare-and-set

1. **The draft slot.** `.ariadne/draft.json` (project-locked) holds `{generation,
   proposal, candidate_revision, base_served_revision}`. The CLI, MCP authoring tools
   and `migrate` all go through this one slot:
   - **The first mutating command creates the slot.** It uses compare-and-set on
     "no slot", so it fails if a slot exists. Two concurrent first writes produce
     exactly one draft; the loser refuses with a stale message and rereads.
   - **Every mutating operation states the generation and candidate revision it read.**
     Mismatches refuse, and nothing is written. Every finalizing operation (`validate`,
     the finalize commit and approval activation) is pinned to that generation and
     candidate revision **and** to the served revision it was based on.
   - **`draft discard`** retires the slot and keeps the branch under
     `ariadne/discarded/<generation>`. A later write never resurrects a discarded
     draft. `draft discard --stale` retires (via `retire_stale`, without loading the
     proposal record, generation kept) an active draft whose record names another project
     path after a move or copy (it keeps the generation but renames no branch), and refuses unless the record is readable, validly identified and names a different path (or the state dir is a symlink).
2. **The existing proposal machinery stays underneath.** One proposal per generation;
   proposal IDs never appear as arguments. MCP authoring tools no longer accept
   proposal or base IDs.
3. **Stale drafts.** When the served revision advances past `base_served_revision`, the
   draft is stale. Then `validate`, `preview` and `approve` refuse until
   `draft rebase` succeeds.
4. **`draft rebase`.**
   - Under the project lock it rebases the clean draft head onto the served revision in
     the proposal worktree. On success it records the new candidate revision and the new
     base, increments the generation, and invalidates any validation and review.
   - On conflict it aborts the rebase. The draft and its branch stay exactly as before,
     and the conflicting files are named.
   - It never auto-resolves conflicts.
5. **No dangling approval.** An approval activation pins the generation, candidate
   revision and served base it displayed. If any of them changes between display and
   "yes", for example through an edit during the prompt, activation refuses and nothing
   changes.

### 3.4 Approval order and source consent

1. **Two kinds of approval content.** A draft whose diff against the served state
   **adds or changes a source identity** is a **source approval**. This covers a new
   source, a changed path, endpoint, DSN destination or storage binding, and a new
   storage profile. A source approval may contain **only** source declarations and
   their storage profiles. If it contains anything else, `approve` refuses and asks the
   user to approve the sources first.

   Every other draft is a **calculation approval**. It covers models, `graph.yml`,
   Policies and bindings, contracts, Computation pages, mapping confirmations and
   Lumio pages. It may only use **already approved** source identities.
2. **Source approval** (no reads before "yes"):
   1. Run offline checks only: registry validation, credential-free resolution of the
      exact effective identity (path or URI, DSN destination without credentials,
      endpoint and region of storage profiles), and scope checks.
   2. Display the exact identities and the delta against the served sources. Disclose
      that live checks are pending.
   3. Ask on the TTY (§3.5).
   4. On "yes", recheck the exact identity against the displayed one. Then open each
      new source **inside the approval transaction** for the bounded live checks
      (attach, catalog enumeration, existing containment checks).
   5. Only after all checks pass, record the **source grant** atomically in
      `.ariadne/source_grants.json`. That file is project-locked and append-only by
      generation. It holds each exact approved identity with its attribution, time and
      approved digest.

      A source grant is **not** a release activation:
      - the served Bound Release, its calculations and its pinned source bindings stay
        unchanged;
      - it authorizes bounded **reads for authoring only**: profiling, inspection,
        schema refresh and preview.

      The grant, the consumed draft generation and the new source baseline form **one
      recoverable transaction with a single commit point**: the approval journal is
      renamed to its committed form and the directory is synced. A failure before that
      point rolls all three back and is reported as a failure; a failure after it is
      cleanup and the approval is reported as successful. If the directory sync after
      the rename fails, the approval stays **pending**: the command reports "recovery
      pending", and a later operation retries the sync. The approval stands once the
      sync is confirmed. While the journal or the committed marker of an unfinished or
      interrupted approval exists, authoring reads that depend on grants refuse with a
      clear message instead of using the grants file. (Owner decision 2026-11-23 at
      B1 review R1; the pending rule for a failed sync was added the same day.)

      An interrupt that arrives while an interrupted approval is being rolled back is
      held until the cleanup has reached its outcome. For the interactive CLI (draft
      commands and the approval prompt) the outcome is reported before the interrupt is
      delivered. In the MCP server transports the interrupt shuts the server down once
      the cleanup has run: the state stays consistent, the reply may be lost, and the
      client runs `draft status` again to see the outcome. The server process exits when
      the client closes or restarts its connection. (Owner decisions 2026-11-24 at
      B1 review R1.)
   6. The approved draft generation is **consumed**. The source declarations it
      contains are committed to the project as the new *approved source baseline*. The
      next edit starts a new draft generation on top of it, so a calculation draft sees
      the granted sources as already approved.
   7. **A changed identity never repoints served calculations.** A granted identity can
      replace the identity of a source that an admitted metric uses (a changed endpoint,
      DSN destination or path). Governed `query`/`detail` then either:
      - keep reading the identity bound by the **served release**, when that identity is
        still resolvable in the current environment; or
      - **refuse with a clear message** naming the source and the pending calculation
        approval, when the environment now resolves only the new identity (for example,
        the operator changed the declaration, for example a `source_change` to another
        `connection_env` variable (§3.1), and retired or repointed the old one, so the
        environment now resolves B only). An environment-only change, where the same
        `connection_env` variable now holds a DSN for B and no declaration field changed,
        opens no draft and is not an operator action staged through the public surface.

      They never silently read the new identity before a calculation approval admits a
      release bound to it. Preview uses the new identity. (Owner decision 2026-11-23 at
      B1 review R1: refusing is acceptable; no dual-credential mechanism is required.)
   8. On any failure, the served state and every grant stay as before. **No grant is
      created by a failed or refused approval.**
   9. Postgres sources are declared with a `connection_env` reference (ADR-0010).
      `add` never accepts an inline DSN with credentials; it refuses them and names the
      variable form.
3. **Calculation approval:**
   1. Validate the exact draft generation on locked connections over approved sources,
      reusing a matching cached validation.
   2. If validation's finalize step changes the candidate, the new revision is what is
      displayed. Nothing is activated under consent given for different bytes.
   3. Build the review summary (the former admission display, including mapping
      selections and the composite digest), print it and ask on the TTY.
   4. On "yes", admit exactly the displayed generation, revision and digest with the
      existing `admit_revision` guarantees, and activate atomically.
4. **Profiling, inspection and preview read only granted sources:** the identities
   bound by the served release, plus those in `source_grants.json`.
   `authoring_inputs`, `refresh_schema`, `inspect_mapping`, `profile` and `preview`
   resolve their grant from these two records, not from a proposal-local approval file.
   A calculation approval admits a release whose bound sources must all be granted;
   admission revalidates against exactly those identities. The proposal-local
   `approve_sources` record and its grant are removed.
5. **Mapping confirmations.** The former `--confirm-mapping` appears as a numbered list
   in the summary and is confirmed with `approve --confirm-mapping SEL…`, under the
   same rules as before. A hypothesis is never confirmable.

**§3.4 — A change is a declaration, not consent (AC4/AC9).** The edit opens no source and grants no read. An old grant for the same name does not cover the new effective identity. Until that exact identity is granted, draft reads (including preview and profiling of that identity) refuse **naming the source**, before opening it; they never substitute the old binding. A sources-only `ariadne approve` shows old and new identities, checks offline before TTY consent and records the grant only after the bounded live checks succeed (§3.4.2). This consumes the draft and updates the source baseline, not the served release. A validated subsequent draft may preview the new binding. Governed `query`/`detail` keep using the served binding if resolvable; otherwise they refuse naming the source and pending calculation approval. Only calculation approval can serve the new binding.

**Observable examples** (independent unless a row says it continues another):

| Given / action | Expected |
|---|---|
| An admitted `event_count = COUNT(*)` uses `events`: A has 3 rows, B has 1, with the same table schema. Only A is granted. Apply the JSON above with `ariadne draft edit change.json`; independently, repeat from A with MCP `authoring_edit_proposal(edit=…)`. | Each stages just `events` at B. Preview refuses naming `events`, with no B read and no fallback to 3. Governed query still returns 3 from A. |
| From A, try `add data/b/events.parquet --name events` or a `sources` edit adding `events`. Separately try `source_change` for a missing name, the current path, or with `type`, `name` or `approved` in `changes`. | Both adds refuse the duplicate. Each change refuses respectively: no such source, no change, or disallowed field. Candidate, grants and served release stay as before. |
| CLI and MCP read generation 7, candidate R. MCP commits a change at R before the CLI can write its different change. | MCP's candidate stands. CLI refuses stale; it neither overwrites the winner nor retries against the new revision. |
| Continue the first row with A still available. Confirm the sources-only `ariadne approve`; open and validate a calculation draft on the new baseline. | Approval showed A → B. Served digest is unchanged. `preview event_count` returns 1 (`governed:false`); `query event_count` still returns 3. After calculation approval, query returns 1 (`governed:true`). |
| Instead change Postgres `events` from `connection_env: EVENTS_A` to `EVENTS_B` and grant B. The old variable is retired; only B resolves. | Governed query refuses naming `events` and the pending calculation approval. It never answers from B on A's release. |

### 3.5 What the interactive confirmation is, and is not

1. `approve` and `draft discard` (unless `--yes`) require a TTY on stdin and stdout and
   ask one question. No flag or environment variable skips the approval prompt. The
   admission record stores the resolved Git identity as an **attribution label**, plus
   the time and the approved digest.
2. **The trust model is stated explicitly.** A process running under the operator's
   account, including a local agent with shell access, is trusted with the operator's
   permissions. The TTY prompt is an operator-consent convention, not authentication
   and not a sandbox.
3. **What B guarantees, and tests:**
   - No **shipped agent interface** can approve, reject, discard, grant a source or
     confirm a mapping. Shipped agent interfaces are the MCP tools, the packaged skill
     and the documented agent CLI commands (`context`, `sql`, `preview`, `query`,
     discovery, and the draft read and edit commands).
   - The packaged skill instructs agents never to run `approve`.
   - The remote alternative is the workspace server's separately authenticated browser
     review. Its credential, capability and one-use action binding stay unchanged and
     out of scope for B.

### 3.6 `preview`

1. `ariadne preview` and MCP `preview` compile and run a metric **from the active draft
   generation**. They use the governed compiler, grain and fan-out guard and any enabled product deadline and caps.
2. **Sources and identity.**
   - Use the source bindings of the exact draft revision. Every identity consumed must
     be granted under §3.4.4 and the connection is sealed with `lock_down`. A completed
     source grant is sufficient even if that identity is not yet served.
   - Refuse and name the source before opening it if the exact draft identity is not
     granted, cannot be matched to its effective destination, or depends on a pending
     approval (§3.4.2). Never substitute the old same-named served source.
   - Before binding, authorize the actual compiled SQL against the granted draft
     registry with the same pre-bind check validation uses (spec 0039). Preview does
     not alter the served release or widen workspace per-caller permissions (§3.7).
3. The result carries `governed:false`, `draft_generation`, `draft_revision` and
   `served_revision`. It is never stored as an Answer Example and never cached.
4. A draft that does not validate, or a stale draft, refuses with the reasons.

### 3.7 Workspace callers (`lumio-workspace` analytics)

B1 moves the workspace source-grant caller to the human-only `grant_candidate` library call in the same candidate that removes `approve_sources`. Source Approval for the exact effective identity and the caller's data grant for the exact complete source set are separate decisions. Neither is admission. Both stay behind the existing browser reviewer capability and one-use action; preparing a task through MCP cannot approve, reject or discard.

**One project, one active draft (§3.3).** A request that opens an empty slot is **creating**; one that continues an existing draft is **joining**. Record which it did and which draft it holds. Reusing an admission does neither. A holder is **pending** through source approval and data grant, or through contribution submission and publication review, including after `request_changes`. A **granted** source request (`data_granted`) is decided, not pending: its draft, if any, stays active for refresh, validation and admission. A terminal reject or successful publication is also **decided**. Ending a request's pending claim is not the same as **releasing** the slot: released means that generation is no longer active.

1. **Check busy first.** For every fresh source request or contribution, check for *any* pending holder of the active draft before choosing admission reuse, join or create. A pending holder wins over any earlier grant on the same proposal, even if its candidate has since advanced. Refuse as `stale`; do not open a review, edit the draft or issue a grant. A pending review of a reused admission alone is not a holder of an active draft.
2. **Select the work.** When not busy, a source request reuses an exact admitted declaration with current Source Approval: bind to the admitted revision and start at `pending_data_grant`, leaving the slot alone. Otherwise, for a non-admitted declaration, create a draft if none is active. Join an idle granted draft only if the declaration *and referenced Storage Profile* already match in its current candidate; add nothing. Both create and join start at `pending_source_approval`. A different declaration cannot be appended to granted work. A contribution requires the caller's own current grant for the project and exact source set: continue the eligible idle granted draft, or create a draft in an empty slot (including after admission). It may stage edits. Neither preparer takes over or discards unrelated active work; if it needs a draft but cannot create or join, it refuses as stale.
3. **Serialize selection and claim.** Use an interprocess lock in workspace state, one per underlying analytics project, shared by source and contribution preparation across callers and retry keys. Under it, reread the active slot and holders, check busy, choose the route and, for a creator or joiner, make the pending holder and its create/join identity durable before unlocking. Do not hold the lock while waiting for human review. A same-key replay remains the same operation; different keys do not get separate chances at the same idle slot. Core's generation/candidate compare-and-set still applies to draft writes (§3.3). The lock assumes one workspace state store per analytics project checkout (owner, 2026-11-25); independent stores serving one checkout are unsupported.
4. **Browser decisions.** Source approval grants only the reviewed identity and advances to `pending_data_grant` (still busy if draft-backed); data approval grants only the caller and ends that pending claim. Neither consumes the draft. Contribution submission approval advances to `pending_publication` (still busy), not to served. Successful admission activates only the reviewed revision and consumes its generation. `request_changes` is not a reject. At either review stage, a terminal **reject** of a creator, source or contribution, discards its exact still-active draft within that one-use action, before recording `rejected`. Match the creating proposal and the generation/candidate under review; never discard a moved or replacement draft. Reject of a joiner or admission-reuse request never discards. Rejection is not admission of staged edits.
5. **Other releases.** Explicit operator `draft discard` retires the exact slot and keeps `ariadne/discarded/<generation>` (§3.3). Restore retires the restored active slot (`retire_stale`, no-op without an active slot) and invalidates outstanding browser actions; it does not rebase or resume the old review.

**AC11a — observable examples** (independent cases; keys below are fresh unless replaying):

| Given / action | Expected |
|---|---|
| Empty slot, `orders_sqlite` not admitted: prepare A, approve Source Approval, then approve its data grant. | A creates D: `pending_source_approval` → `pending_data_grant` → `data_granted`. Between approvals the caller still cannot profile. D stays active, nothing is served by either approval. In separate runs, reject A at either pending stage: D is released, no caller grant. |
| A's idle granted D contains unadmitted `events_s3`. B asks for the same declaration; C asks while B is pending. | B joins the same proposal and candidate without a write; C refuses stale despite A's grant. Reject B at either stage: A's D remains usable for refresh/validate/admit. From idle D, a request for a new, non-admitted `private` declaration refuses stale. |
| `orders_sqlite` is admitted with current Source Approval, slot empty. Reuse it, grant the caller access, then prepare contribution K against that grant. While K awaits submission, request `orders_sqlite` with another key. | Reuse returned `pending_data_grant` on the admitted revision; K **created** a distinct D. The fresh request refuses stale, **not** `pending_data_grant`. Browser-reject K: no active D, admission unchanged. A fresh request now reuses the admission again, without opening a draft. Same creator-release rule if K is rejected at publication review. |
| Instead, prepare K against A's still-active granted D. Request changes; then reject K. Alternatively approve submission, then approve publication. | K **joins** D. After request-changes or submission approval a fresh prepare is still stale. Reject leaves D active and publishes nothing; on the approval path only successful publication serves the reviewed revision and retires D. |
| On A's idle granted D, send two overlapping MCP prepares for its same non-admitted `events_s3` declaration, keys `events-B` and `events-C`. Make no browser decision between them. | Exactly one `pending_source_approval` on D, one stale refusal, either winner. One reviewable task from the pair; candidate unchanged. A retry of the winning key with identical input returns that task, not a second holder. |
| Operator discards generation 7, then opens 8; or restores a backup with 7 active and a browser action outstanding. | Discard keeps `ariadne/discarded/7`; a reject bound to 7 cannot discard 8. On restore, no active draft, old action unusable; the next creation uses a new generation. |

**Owner clarification, 2026-12-03 (#338):** The data-grant review also explicitly shows and authorizes the task's one exact source and table as the Workspace `sql` restriction (§4.2.4); the existing profiling selection alone is not SQL authority. A grant without that explicit review is not sufficient for Workspace `sql`. Governed routes retain the existing complete-source-set grant behavior.

**Owner decision, 2026-12-03:** [#338](https://github.com/legout/ariadne/issues/338#issuecomment-7378614086), following the [builder blocker](https://github.com/legout/ariadne/issues/338#issuecomment-7378392855), adds optional canonical credential-free `sql_table_resource` to Workspace `prepare_data_source` and its MCP adapter (`app.py`). Supplying it alone grants nothing: the existing human data-grant review explicitly displays and binds that exact resource to the task and source. An absent scope grants no SQL. The existing profiling `table` and governed grant behavior remain unchanged; neither pre-grant source opening nor leaf-name inference is permitted.

B1 retains `query_records` and `define_metric`. B2 removes both workspace dispatches in the same candidate that removes the operations and reports `operation_removed`; ~~B adds no workspace `sql`~~ (superseded by r4: the workspace dispatches `sql` behind the caller's data grant, §4.2.4). Keep the workspace journey checks for role separation, private originals and curated scope (shared ADR-0028).

### 3.8 Removals in B1, and the guarantees they keep

The following are removed, along with code and tests that serve only these surfaces:

- the executables listed in §3.1;
- the two-step admission CLI (`--confirm`, `--reviewed-digest`, `--revision`,
  `--proposal`);
- `propose_sources` and `approve_sources` as separate operations, plus the
  proposal-local approval file;
- multi-proposal user workflows;
- Staging/Promotion remnants.

The guarantees these surfaces protected stay tested through `approve`:

- exact-revision and digest binding;
- atomic activation;
- source identity binding, including a changed endpoint or DSN destination needing a
  new source approval;
- validator identity;
- mapping confirmation rules.

## 4. B2: guarded ad-hoc SQL, context pack, run log

### 4.1 `ariadne sql` / MCP `sql`: supported grammar and guards

1. **Scope.** `sql` runs **one** caller-written query over the **served** approved
   sources and returns `governed:false`. It is read-only; work ceilings are optional.
2. **Supported statement subset.** A statement that is not classified as supported is
   refused before binding. Supported in B2:
   - a single `SELECT` statement, including the `FROM`-first shorthand, with `WITH`
     (non-recursive CTEs), joins, subqueries, set operations, `GROUP BY`/`HAVING`,
     window functions, `QUALIFY`, `ORDER BY` and `LIMIT`.

   Refused:

   - any second statement;
   - `EXPLAIN`/`EXPLAIN ANALYZE` (`sql` has no public `EXPLAIN`; the guard
     binds internally);
   - `SHOW`, `DESCRIBE`, `SUMMARIZE` and other metadata forms (`SHOW_REF`);
   - `PIVOT`/`UNPIVOT` (`MULTI`);
   - `WITH RECURSIVE`;
   - every non-`SELECT` statement type.
3. **Guard layers.** All three must pass.
   1. **Statement guard.** `duckdb.extract_statements` must yield exactly one
      statement of type `SELECT`.
   2. **Parse-tree guard** over DuckDB's own `json_serialize_sql`. If serialization
      fails, the statement is refused.
      - The guard walks **every** node, including nested expressions and subqueries.
        Any node type outside an explicit allow-list is refused.
      - **Relations.** Each `BASE_TABLE` must be either an **explicitly qualified**
        approved relation (`catalog.schema.table`, or `schema.table` for the registry's
        file views) or a CTE that is lexically visible. Visibility follows DuckDB's
        declaration order: a CTE is visible to later siblings and the main query, never
        to its own body or earlier siblings, and names compare case-insensitively. An
        unqualified non-CTE relation is refused, which also covers the
        single-quoted-literal ambiguity. `TABLE_FUNCTION` relations are refused,
        including `read_*`, `glob`, `query`, `postgres_query` and `UNNEST` in `FROM`.
      - **Functions.** Every `FUNCTION` node must name a function on the explicit
        allow-list in the B2 plan, compared under DuckDB's own serialized spelling:
        operators appear as functions (`+`, `-`, `*`, `/`, `//`, `%`, `||`; `LIKE` as
        `~~`, `ILIKE` as `~~*`, their negations `!~~`, `!~~*`), `COUNT(*)` as
        `count_star`, an `INTERVAL` literal as `to_days`/`to_months`/`to_years`, and
        `EXTRACT` as `date_part`. `CURRENT_DATE` serializes as a column reference: it
        is accepted only where no relation in scope has a column of that name, and
        refused otherwise.
      - **Origin.** A user or catalog `CREATE MACRO` can shadow a built-in of the same
        name (observed on DuckDB 2.0.0: a memory-catalog `upper` macro replaced the
        result of `upper()`). An allowed name therefore counts only when it resolves
        to the **internal function of DuckDB's `system` catalog** in the session that
        executes the query. Exactly four system macros are allowed this way:
        `nullif`, `if`, `date_add`, `split_part`. Every other macro, every
        catalog-defined function, unknown function and table function is refused, at
        any depth. Projection `UNNEST` is refused in B2.
   3. **Locked connection.** The query runs on a connection built only from the served
      approved registry, sealed with `lock_down`. Before the lock, the session holds no
      secrets beyond the registry's storage profiles. The lock is **defense in depth
      only**; containment is the job of guards 1 and 2.
4. **Authorization and execution use the same resolution.** Workspace may deny an
   ungranted file view from its exact approved declaration before opening it (§4.2.4);
   passing that preflight is not live resolution. After guards 1 and 2, every qualified
   relation that proceeds must resolve against the authorized locked session's catalog
   to exactly the registry entry the guard accepted, with function-origin proof on that
   same session before execution. Before authorization extract the exact
   SELECT source span, excluding only the statement delimiter and trailing trivia;
   authorize that exact inner text. There is no second application-level parse or rewrite
   of the inner SELECT after authorization and no preauthorization bind. When output
   budgets are enabled, a fixed trusted outer DuckDB output projection/limit may wrap
   the authorized text byte-for-byte on the same authorized locked session and resolved
   catalog. DuckDB itself may parse the final wrapper and its inner SELECT. The guard
   bounds oversized variable cells inside DuckDB before transfer to Python and preserves
   output values by position and the distinct presentation labels in §4.8. This exception
   preserves source resolution, all existing limits, typed refusals, authorization and
   deadline requirements; it does not change governed operation contracts. (Owner decision
   2026-12-03, [#338](https://github.com/legout/ariadne/issues/338#issuecomment-7377700719),
   following the [builder report](https://github.com/legout/ariadne/issues/338#issuecomment-7377542819);
   [owner clarification](https://github.com/legout/ariadne/issues/338#issuecomment-7378077861)
   following the [engine-parse blocker](https://github.com/legout/ariadne/issues/338#issuecomment-7377960177).)
5. **Budgets.** An enabled deadline covers parse, guard, bind and fetch. Results use the row and byte caps only when enabled. **When a cap is exhausted, the call returns the existing
   typed refusal**, not a truncated success, and it does not count the full size.
6. **Result.** The result carries:
   - `governed:false`;
   - `served_revision`;
   - `tables` (the approved relations read);
   - `policies` (§4.2);
   - `warnings` (§4.3);
   - the rows within the requested scope and any enabled caps.

### 4.2 Policy and caveat disclosure for `sql`

1. `sql` is a new **operation ID** in the integrated capability table, with a new
   `support_revision` 5 that adds `sql` and `context` and removes `define_metric` and
   `query_records`.
   - Older admitted releases keep their recorded operations.
   - An existing Policy Binding naming `define_metric`/`query_records` is **not**
     silently moved. `approve` on a revision-5 selector refuses bindings that name
     removed operations, and the message names them.
   - **Upgrading an existing revision-4 project to the B2 build:**
     - Its served release was admitted under the old execution build identity.
       `verify_release` checks that identity, so the new build refuses to serve that
       release, as it does today for any build change.
     - `ariadne status` names the cause.
     - The fix is the normal path: `ariadne migrate` (when needed), then a draft that
       moves the selector to `support_revision` 5 and removes or replaces bindings that
       name removed operations, then `validate`, then `approve`.
     - Calls to the removed operations report `operation_removed`, naming `sql` as the
       replacement. They are never silently routed to `sql`.
     - Nothing runs a revision-4 release on the new build.
2. For each table read, `sql` discloses the Policies bound, under the served release,
   to the dataset or resource subjects whose **physical source identity** equals that
   table's resource identity. These are disclosed as **advisory**.
   - If a table backs no dataset, or several datasets with different Policies, the
     disclosure says `policy_applicability: unknown` and lists the candidates.
   - `sql` never claims a filter enforces a Policy. No `enforced` label appears for
     `sql` results.
3. Visibility rules and row boundaries that are independently enforced elsewhere
   (workspace audience) are not weakened.
4. **Workspace `sql`** (owner clarification, 2026-12-03, #338). Retain the caller's
   existing Source Approval and exact complete-effective-source-set grant validation;
   additionally, every resolved table must equal the task's one explicitly reviewed
   SQL source and table. The data-grant review must display this SQL restriction and
   bind it to the decision; the profiling selection is not implicitly a table grant.
   The optional `prepare_data_source` input `sql_table_resource` supplies the exact
   resource for this review (§3.7); input alone is not a grant. Identify the table by
   its canonical credential-free `ariadne://table/…` resource:
   the exact case-sensitive `[source, catalog, schema, table]` tuple (catalog null for
   file views). Display its registry-qualified SQL name as well. If the task selection
   does not identify exactly one such resource, it cannot authorize SQL; do not infer
   a table from a matching leaf name. A changed scope requires a fresh review; a
   missing or stale grant/scope never authorizes SQL. Check the grant and each exact
   resource before binding or reading. A table outside the reviewed scope refuses with
   `data_grant_missing`, naming its registry-qualified name, and reads nothing.
   **Owner decision, 2026-12-03:** [#338](https://github.com/legout/ariadne/issues/338#issuecomment-7379412187),
   following the [builder blocker](https://github.com/legout/ariadne/issues/338#issuecomment-7379382029),
   permits denial from the exact canonical identity in an approved file-view declaration
   before opening or reading the file: a declared but ungranted view returns
   `data_grant_missing` even if unavailable. This neither infers from a leaf name nor
   expands authority. Passing grant and metadata checks is not proof of live availability:
   exact actual resolution and function-origin proof on the same authorized locked session
   remain required before execution. Attached-source catalog lookup is separate; it must
   not open or read an ungranted provider view. Do not assume a lookup mechanism; a
   remaining material choice blocks implementation. `sql` itself creates no grant or review
   task. Governed routes and the audience boundary retain their existing behavior;
   saved queries inside a workspace follow §4.7.6.

### Approved v5 AC15 amendment (#338)

**Status and precedence:** The owner [approved](https://github.com/legout/ariadne/issues/338#issuecomment-7377361702) the detailed spec and plan draft at `95ccbca4eb2100167a454af081e1d15539a9ac5a`, including its grammar, walk, tableless handling and examples, and selected `metadata_unavailable` as specified below. The earlier [owner direction](https://github.com/legout/ariadne/issues/338#issuecomment-7377204913) and [first](https://github.com/legout/ariadne/issues/338#issuecomment-7375462544) and [second](https://github.com/legout/ariadne/issues/338#issuecomment-7375769319) oracle reports retain their provenance. This clause qualifies §4.2.2's physical-source wording and the dataset identity/visibility portions of §§4.4 and 4.8, AC15/18/21 and §7, without changing historical approvals or existing governed operations.

**Identity and binding.** Define `D = "osi-dataset:" + base64url_no_pad(UTF8(compact_JSON([model_name,dataset_name])))`, with `ensure_ascii=False`, exact declared spelling, two nonempty strings, no normalization, and canonical re-encoding plus exact pinned inventory match. D is project/served-commit scoped, not an `ariadne://` resource; do not parse it as one or fall back to a bare name. Renaming or moving models changes D; source changes require renewed reviewed backing, never rebinding old sessions. An optional ordinary, native-valid Lumio Reference carries `ariadne_profile: {version: 1, kind: reference, core_ref: {kind: semantic, id: D}, required_policies: [P,…], native: …}`. Exactly one anchor per D across the entire captured KB; validate even unreferenced anchors. For every Policy in its complete typed transitive closure, require exactly one selector row `{subject:{kind:dataset,identity:D}, policy:{namespace:N,entity_id:E}, operations:[sql], enforcement:null}` in the existing version-1 `policy_bindings` block at `support_revision: 5`. Deduplicate cycles by PolicyRef. Reject duplicate anchors or pairs, stale D, dangling/foreign/non-Policy targets, missing or extra classifications and executable records. Empty closure is valid; no anchor and no binding is known unbound, not an invisible anchor. No inference from metrics, citations, prose or links. This narrow semantic variant does not globally make `sql` an executed-check target. Existing collection dataset, Table, metric and computation subjects and their governed semantics remain distinct.

**Lineage.** For every declared OSI dataset, including metric-less and unannotated ones, derive `L(D)`, the complete set of canonical registry-addressable Table resources its source may statically depend on. Stop at the approved table/view or file-view boundary: not provider view internals, files, columns, graph edges, semantic names or runtime I/O. Use the same source interpretation as model validation, parsed as exactly one supported query; analyze a bare relation as the FROM input of a synthetic SELECT. Reuse T1's parser and qualified-name resolution, never string matching. Check the entire syntax tree, including unused CTEs; refuse unclassified forms, dynamic/replacement scans, file literals, table functions, unproved function or macro origin, multiple statements, recursive/self/forward CTEs, ambiguous/unqualified non-CTEs and unregistered relations. Model validation and lineage interpretation must agree; this is an additional v5 admission gate, not a claim that current grammars coincide.

Collect reachable inputs separately: start at the result query; visit both join sides (including SEMI/ANTI), ON, set arms, derived FROM queries and subqueries in every expression position. Count potential inputs regardless of optimizer pruning. Expand referenced CTEs in definition-time lexical scope with earlier siblings and outer names, respecting nested shadowing; qualified references remain physical. Memoize by definition and scope; an unused CTE is checked but contributes no edge. Reject cycles or incomplete walks, not partial results. Expressions and correlated columns alone add no relation. Preserve identifier components, including quoted dots and escaped quotes; use DuckDB SQL identifier comparison and the exact matched catalog resource, not a leaf or display string. Attached resources are `[source,catalog,schema,table]`, file views `[source,null,source,table]`; zero or multiple matches refuse.

Unknown lineage is not empty. A provably tableless source has no table candidates; a new semantic annotation with no backing is refused. Require a matching readable reviewed Table profile for every distinct backing resource of every v5 dataset. At admission validate integrity against the full captured KB and require each annotation's Reference, all backing Tables and complete transitive Policy closure readable in the actual admission Visibility Scope. Missing one join input, stale or mismatched identities, missing transitive classification, or unsupported lineage blocks the whole admission; refresh missing evidence through the normal approved process. Table and dataset closures remain separate. Use the existing validate → review → approve lifecycle, show D, all backing resources and classifications/delta to the authorized reviewer, and pin models, registry/approval, selector, publication/scope and build together. Derive the reverse index from those reviewed bytes; no extra source discovery, writable shadow map or new public API. Re-admission recomputes; never rebind an old session. Existing v1–4 grammar and build refusal remain unchanged.

**Read and disclosure.** Resolve actual query relations, check the release pin, Source Approval, audience and Workspace complete-source-set grant and exact reviewed SQL table before bind/read. For each authorized queried resource R, candidates are precisely all pinned D with `R ∈ L(D)`. Direct contains only visible exact-R PolicyRefs; each candidate contains only its own refs. No candidate gives `unknown, []` even with direct refs; unequal `direct ∪ refs(D)` sets give `unknown` with all candidates and `policy_unknown` on R; equal sets give `advisory`, including empty. Membership does not mean the dataset was queried, its filter ran, a Policy was enforced, or the candidate's refs became direct. No filters or per-input rules are inferred. Dataset membership grants no data access. Require data-read grants only for actually queried tables; do not open, list in `sql.tables`, warn on, or require data grants for other lineage inputs merely because a candidate joins them. Scope metadata independently: a mandatory candidate or Policy view unavailable to the caller causes a generic `metadata_unavailable` refusal on CLI and MCP before binding or reading, without hidden name, path, count, sibling or source SQL, as specified in §4.8. Do not silently drop it or claim known-empty. `context` uses the same pinned D and L(D), scopes before ranking, omits ineligible optional items whole, and never opens a source; a broken mandatory view is not an empty pack. Metadata visibility grants no execution authority.

**Hand-worked acceptance example, not runtime evidence.** Model `retail`: O=`demo.main.orders` has `(id,cid,paid)` rows `(1,7,true),(2,8,false),(3,7,true)`; C=`demo.main."Customer.Map"` has unique `cid=7,8`. Publish both exact Table pages; each dataset has field `id` and primary key `[id]`. `P(x)={namespace:"retail",entity_id:"entity:"+x}`. Dataset `base` source `demo.main.orders` has L={O}, closure {P(base-rule)}; `paid` source `WITH orders AS (SELECT id FROM demo.main.orders WHERE paid) SELECT id FROM orders` has L={O}, closure {P(paid-rule)}; `enriched` source `SELECT o.id FROM demo.main.orders o JOIN demo.main."Customer.Map" c ON o.cid=c.cid` has L={O,C}, closure {P(join-rule),P(notice)}, where join-rule requires notice. `base` has literal D `osi-dataset:WyJyZXRhaWwiLCJiYXNlIl0`. With direct P(retention) on O, `SELECT count(*) AS n FROM demo.main.orders` returns `rows:[{"n":3}]`, `governed:false`, tables only O, direct retention and all three distinct candidates with their own closures, applicability `unknown`, warning `{code:"policy_unknown",tables:["demo.main.orders"],relationship:null}`; C appears in neither query tables nor warnings. An independently authorized `SELECT count(*) AS n FROM demo.main."Customer.Map"` returns n=2, empty direct, only enriched with join-rule and notice, `advisory` and no policy warning; C does not acquire Table bindings. Equal effective sets on O retain all three candidates but become advisory; an unrelated table with no candidates is unknown even with a direct ref.

**Refusal and regression examples:** hide C's required Table, omit notice's transitive classification, remove a relation, or use opaque/recursive source: admission refuses, never a partial O mapping. A predicate subquery over `archive.main.orders` adds that exact resource; an unused valid CTE over C adds none, and a CTE named `orders` reading only archive does not match O. A draft source change leaves the old served mapping unchanged. With all mandatory metadata visible and only O reviewed for Workspace SQL, the O count succeeds but an actual O–C query refuses `data_grant_missing` naming C before bind/read; unavailable mandatory metadata instead gives `metadata_unavailable` on CLI and MCP before binding or reading, without hidden names, paths or counts. Context works from the verified publication without a data connection.

### 4.3 Warnings (the result is still returned)

| Class | Trigger |
|---|---|
| `undeclared_join` | A join between approved relations not declared in the served model or `graph.yml` |
| `fanout` | A join along a declared one-to-many relationship whose many side feeds an aggregate of the one side |
| `grain_unknown` | An aggregate over a join whose grain cannot be determined from declared relationships |
| `policy_unknown` | §4.2.2 |

An aggregate over an undeclared join returns its rows with both `undeclared_join` and
`grain_unknown`. A join along a declared one-to-many relationship into an aggregate
returns `fanout`. Both are distinct from the cap refusal.

Each warning names the relation or relationship. Cap exhaustion is a refusal (§4.1.5),
not a warning.

### 4.4 `ariadne context` / MCP `context`

Return the in-scope pack with truthful omissions; the 16,000-character ceiling applies only with the context-pack budget enabled. It contains:
   - the relevant datasets and columns with their descriptions;
   - the **already published** observed values, with their visibility, observation
     time and omissions;
   - relationships with cardinality;
   - filter rules and required Policies, as advisory;
   - approved metrics that nearly match, with their identities;
   - the most relevant in-scope Answer Example summaries. Exact saved SQL is returned
     only with CLI `--include-sql` or MCP `include_sql=true` (default false). This
     neither widens visibility nor includes history; absent SQL is not recorded.
2. It reads only the served release and its published knowledge. It never profiles or
   opens a source to fill a gap.
3. It carries the `served_revision` it used. `context` and a later `sql` may use
   different releases if an approval happened in between; each result states its own
   release.

### 4.5 Run log: normalized, without values

1. These operations append one record to `.ariadne/runs.duckdb` (mode 0600, git-ignored,
   outside every registry and therefore unreadable by `sql`): `query`, `detail`,
   `preview`, `sql` and `context`, including refusals.
2. **Stored fields:**
   - time and operation;
   - served and draft revision;
   - the relations read;
   - outcome (`ok`, a refusal class, or `error` with a classified error code);
   - warning classes, row count and duration.
3. **Refusals never store caller text,** whether the refusal happens before or after
   parsing. A refusal record stores only the refusal class and the relation names that
   the guard resolved.

   **A successful query stores normalized SQL only when it is safe to keep:**
   - the text is DuckDB's normalized form;
   - literals are replaced by `?`;
   - comments are removed;
   - every alias and CTE name is replaced by a positional placeholder (`a1`, `c1`, …).

   Only approved relation names and allow-listed function names survive verbatim. If
   this normalization cannot be produced, no text is stored.
4. **What is never stored:**
   - the question text (only its length and a SHA-256);
   - raw caller text;
   - literal values;
   - result values;
   - engine error messages (only classified error codes);
   - credentials.
5. **Writing and retention.**
   - Writes are serialized with a file lock with a short timeout. If the log cannot be
     written, the query result is still returned and carries `run_log: unavailable`.
   - Retention is 90 days (`run_log.retention_days` in the private profile). Old rows
     are deleted on the first write of each day. Deletion is not a secure-erase promise.
   - `run_log.enabled: false` stops all writes.
6. The log is runtime state and never changes retrieval, models or examples by
   itself. C may read it on an explicit `gaps` or `promote --last` invocation; only
   `promote` can propose a calculation draft (0041), never serve it.

### 4.6 Removals in B2

The following are removed:

- `define_metric`, `query_records`, their CLI and MCP surfaces;
- the `adhoc.*` entries of the existing-check catalog;
- Ad-hoc Metric staging and the record-query paths.

Their safety tests (source containment, caps, deadline, redaction) are migrated to
`sql`, including oversized variable cells guarded inside DuckDB before Python transfer
and positional values with duplicate labels under the §4.1.4 outer guard. The workspace keeps an ad-hoc route through `sql` (§4.2.4); only the old
operation names report `operation_removed`.

### 4.7 Saved queries (r4)

A **Saved Query** is a named `sql` statement that can be run again. It is neither an
Answer Example (a method reference, spec 0041) nor a metric, and it never carries
`governed:true`.

1. **Scopes.**
   - **Private:** `.ariadne/saved_queries.json`, mode 0600, git-ignored, outside every
     registry, written under the project lock. Usable immediately.
   - **Shared:** `queries/<name>.sql` plus `queries/<name>.yaml` (description, saved-by
     label, time) in the project's Git content. Proposed through the active draft and
     served only after a calculation `approve`.
2. **Names.** `[a-z][a-z0-9_-]{0,63}`. One name per scope. Saving an existing private
   name refuses with `name_exists` unless `--replace` is given; two concurrent saves of
   one new name produce one winner and one `name_exists`.
3. **Saving (private).** `ariadne sql "<query>" --save NAME [--description D]` and MCP
   `sql(query, save_as=NAME, description=D)` save only after a **successful** run, and
   store the exact submitted text, the tables read, the served revision and the time. A
   refused or failed run saves nothing. Agents may save, list and delete private
   queries; saving grants nothing (item 5).
4. **Sharing.** A typed draft edit `{"kind":"saved_query","name","sql","description"}`
   (`draft edit`, MCP `authoring_edit_proposal`) or `ariadne queries share NAME`
   (copies a private query into the active draft) stages a shared query.
   - It is calculation content (§3.4.1) and uses only already granted sources.
   - At `validate` and `approve` the query passes guards 1 and 2 **statically** against
     the candidate's registry; it is never executed then. The approval summary shows the
     exact SQL that will be committed. A shared query whose guards fail blocks approval
     with its name.
   - Removing a shared query is a draft edit `{"kind":"saved_query_remove","name"}`
     followed by `approve`.
5. **Running.** `ariadne sql --saved NAME` and MCP `sql(saved=NAME)` look up the private
   scope first, then the shared queries of the served release, and run the stored text
   exactly as a fresh `sql` call:
   - guards 1–3, the Policy disclosure, warnings, enabled caps and, in a workspace, the
     data-grant check run **anew** against the **current** served release;
   - nothing from the save time is reused as authority: a table no longer served
     refuses with `relation_not_served`, a function that no longer resolves to the
     system catalog refuses as in §4.1.3.2, a missing grant refuses with
     `data_grant_missing`;
   - the result adds `saved: {name, scope, saved_revision}` next to the current
     `served_revision`, and states when a private query shadows a shared one;
   - an unknown name refuses with `saved_query_unknown`.
6. **Workspace.** Each caller's private saved queries live in workspace state under that
   caller and are invisible to other callers. Every caller may run the shared queries of
   the served release, subject to item 5's grant check. Sharing from inside a workspace
   is out of scope for r4.
7. **Managing.** `ariadne queries list|show NAME|delete NAME|share NAME` (text by
   default, `--json`). MCP adds `list_queries` and `delete_query`; sharing is CLI-only
   because it writes the active draft. `delete` acts on the private scope only.
8. **Run log.** A saved run is logged as operation `sql` with `saved_scope` and the
   SHA-256 of the name, never the name; §4.5 applies unchanged.
9. **Out of scope in r4:** parameters, scheduling, cached results, sharing out of a
   workspace, and turning a saved query into a metric (that is `promote`, spec 0041).

### 4.8 Public interface contract for `sql` and `context` (r4, owner-approved 2026-12-02)

> **Additive amendment 2026-12-03 by [spec 0042 r5](2026-11-24-0042-knowledge-changes-review-revert.md) §3.4.8 (owner-approved), effective in the B3 + C candidate only; B2 and S do not emit these keys:** the `sql` and `context` success objects gain two required keys, `knowledge_revision` (string, or `"unavailable"`) and `unreviewed` (array of page IDs; always `[]` for `sql`), and both text lines append ` knowledge_revision=<s> unreviewed=<a>`. No other key, array, refusal or code below changes.

Approved by the owner on 2026-12-02 with all thirteen open choices as proposed by the read-only oracle on [#338](https://github.com/legout/ariadne/issues/338#issuecomment-7355911323) (attempt `fea9f0c6`, base `40f7d44`). It fixes the CLI arguments, MCP arguments, success envelopes and refusal codes that §4.1–§4.5 left open; it adds no behavior beyond them. Code references are relative to `products/ariadne/packages/ariadne-data/src/ariadne/` at `40f7d44` and are precedents, not requirements. The S-only spellings are reserved for §4.7 and are neither advertised nor accepted in B2.

#### Invocation and transport

| | CLI (flags on the subcommand) | MCP (named JSON arguments) |
|---|---|---|
| B2 SQL | `ariadne sql QUERY [--project DIR] [--json]` | `sql(query: string)` |
| B2 context | `ariadne context QUESTION [--include-sql] [--project DIR] [--json]` | `context(question: string, include_sql: boolean = false)` |
| S only: run and save | `ariadne sql QUERY --save NAME [--description TEXT] [--replace] [--project DIR] [--json]` | extend `sql` with `save_as?: string, description?: string, replace?: boolean = false` |
| S only: rerun | `ariadne sql --saved NAME [--project DIR] [--json]` | `sql(saved: string)`, no `query` |

Workspace's separate MCP `prepare_data_source` adapter accepts the optional canonical credential-free `sql_table_resource` for human review, not as a grant; it is not an argument to `sql` (§3.7, §4.2.4).

QUERY and QUESTION are each **one required string**, quoted by the shell if needed; no file, stdin, second positional, request wrapper or caller-supplied scope. No empty/whitespace-only question. SQL is passed as submitted; the authorized inner span and permitted wrapper follow §4.1.4. A valid terminating semicolon and trailing comment are accepted, while a malicious second statement is refused; zero statements is a refusal below. Project defaults to `.`; MCP gets its project and audience from the server. Both tools are analyst/combined, not authoring-only. In B2 **do not advertise or accept** S flags/arguments, and never silently ignore a save request while running the SQL. In S exactly one of `query` and `saved` is required; description and replacement require save; saved and save are exclusive. S owns §4.7's name grammar, store, lookup, extra `saved` provenance and S-only codes (`name_exists`, `saved_query_unknown`); no success stub in B2.

Success: CLI exit **0**, stdout only; `--json` prints one object. Text mode, one physical line each (values are compact JSON with embedded newlines escaped, not Python repr; brackets below denote conditional suffix):
- `SQL governed=false served_revision=<s> columns=<a> rows=<a> tables=<a> policies=<a> warnings=<a> result=<o> [run_log="unavailable"]`
- `Context governed=false served_revision=<s> datasets=<a> observed_values=<a> relationships=<a> filter_rules=<a> required_policies=<a> near_metrics=<a> examples=<a> omissions=<a> [run_log="unavailable"]`

MCP success: `isError:false`, one text content item whose JSON parses to the same success object; no required `structuredContent` on success. Precedents: `cli.py:105–108,145–148,153–164` (shared flags, positional query/preview/search), `cli.py:56–91,459–461,488–489,518–521` (text vs JSON, same library result). The compact one-line text layout is new; generic `_text` is multiline. `serve.py:486,542,858–883,1055–1087` (toolsets, typed direct arguments, include_sql default, preview success/refusal); `serve.py:307–326` (actual text-only success wire). §4.7.3/.5 already name `query/save_as/description/saved`; MCP `replace` mirrors CLI.

#### SQL success (§§4.1.6, 4.2, 4.3, 4.5.5)

All keys below are present except the explicitly conditional one. Lists may be empty; object key order is immaterial.

| Key | JSON type and meaning |
|---|---|
| `governed`, `served_revision` | Boolean literal **false**; string, full served commit actually used (not current HEAD, a release digest or draft revision). Same pair on context. |
| `columns`, `rows` | Ordered string labels; array of objects, **not tuples or a dataframe**. A row has exactly one key per output column. E.g. `columns:["region","n"], rows:[{"region":"N","n":2}]`; zero rows still has the projection labels. Preserve SQL result order; do not promise ordering SQL did not request. For repeated exact labels, keep the first; give each repeat the first available `<label>_1`, `_2`, … not already used or present in the original labels. Thus projected `x,x,x_1` becomes `x,x_2,x_1`; values `1,2,3` remain `1,2,3` in those respective columns, including with output budgets enabled. Presentation does not rewrite the authorized inner SQL; the trusted outer guard is permitted only as in §4.1.4. Cells: null, boolean, JSON number or string; temporal ISO, decimal exact string, blob base64, UUID canonical text. For non-finite floats propose strings `"NaN"`, `"Infinity"`, `"-Infinity"` rather than invalid JSON or a false null. |
| `tables` | Array of `Table = {name:string, resource:string}`, one per distinct physical relation read, sorted by resource. Name is the registry's SQL-qualified name (catalog.schema.table, schema.table for a file view; quote components as needed); resource is the canonical credential-free `ariadne://table/…` identity. No CTEs, aliases, paths or DSNs. Use resource, not the display string, for equality. |
| `policies` | Array, one entry per table: `{resource, policy_applicability:"advisory"\|"unknown", direct:PolicyRef[], candidates:[{dataset:string, policies:PolicyRef[]}]}`. `PolicyRef={namespace:string,entity_id:string}`. Direct = visible Policies bound to that resource; each candidate gives the actual served dataset identity backed by that resource and **its own** bound Policies. Disclose §4.2.2's matching dataset/resource bindings as advice, not a claim that a check for another operation ran for SQL. Do not select one candidate or flatten competing sets. Zero datasets → unknown and `candidates:[]`; differing effective sets (direct + candidate) → unknown with **all** candidates; otherwise advisory, including a known empty set. All references are advisory even in the unknown case. No `enforced` field or label. |
| `warnings` | Array of `{code:string, tables:string[], relationship:string\|null}`. `tables` names the affected relation(s) by qualified `Table.name`; `relationship` is the served edge name for `fanout`, null if no named edge. `fanout` = declared 1:N feeding an aggregate of the one side; `undeclared_join` = the two joined relations with no declaration; `grain_unknown` = aggregate over a join of indeterminate grain; `policy_unknown` = the single ambiguous/unmapped table. AC14's undeclared aggregate gets **both** join/grain codes; AC15 gets a policy warning, not a refusal. Compare warnings/candidates/policy refs by content, not array order. |
| `result` | Exactly `{status:"complete", complete:true, scope:"requested_query", returned_rows:N}` where N is the nonnegative integer length of rows. An explicit SQL limit is part of the requested scope. An exhausted product cap never returns this object as success. |
| `run_log` | Optional string literal `"unavailable"` **only** on an enabled log's failed write. Absent for written or intentionally disabled; no log path, record, or SQL text. Same convention on context. |

No echoed SQL, draft identity, persistence claim, or compiled metric metadata on B2 success. Precedents: `preview.py:93–109` (columns/rows/revisions/governed), `draft.py:161–165` (served commit), `execution.py:280–289,320–332` (column-keyed encoded cells), `query_results.py:295–319,528–537` and `query.py:526` (scalar codec and nested completeness). Repeated caller-selected labels and non-finite JSON have no safe object-wire convention there; the two rules above make them lossless without a second row format. `query.py:254–277`, `sources.py:1482–1487`, `lumio_context.py:217–235,261–290,350–374,1660–1688` supply qualified identity, dataset/resource matching and Policy references; `context.py:2205–2207` uses warning `code` plus a named target. The **per-table ambiguity and warning objects** are new, not the governed operation's enforcement records. No existing run-log success key to reuse.

#### Context success (§4.4, §5.2, AC18)

Flat object; required `governed:false`, `served_revision:string`, and the eight arrays below (empty = no returned items); same conditional `run_log`. `Subject={kind:"dataset"|"table"|"metric"|"computation", identity:string}` is the served subject, not a title. No question echo or source access.

| Key | One element (all named fields required unless stated) |
|---|---|
| `datasets` | `{identity:string, description:string\|null, tables:Table[], columns:[{name:string,type:string\|null,description:string\|null}]}`. Actual served dataset identity, relevant columns, only published/served descriptions and known physical bindings; missing facts stay unknown. |
| `observed_values` | `{resource:string,column:string,visibility:string,observed_at:string,age_seconds:int\|null,top_values:[{value:scalar,count:int}]}`. Published selected column evidence only, with the publishing page's visibility and actual observation timestamp (ISO with offset), **not** release or pack time. Age = whole seconds since observation at pack time, null for a future timestamp; evidence without a usable observation timestamp is omitted and disclosed. Counts are published observations, not current totals or an exhaustive domain. |
| `relationships` | `{name:string,from:string,from_columns:string[],to:string,to_columns:string[],cardinality:string}`. Dataset identities and paired keys in declared order; cardinality in **declared** direction (e.g. child → parent `many_to_one`, not an invented reverse edge). |
| `filter_rules` | `{subject:Subject,text:string,classification:"advisory"}`; published rule text, not an injected predicate. |
| `required_policies` | `{subject:Subject,policy:PolicyRef,path:string,description:string\|null,classification:"advisory"}`; published Policy identity, readable page path and summary if available. |
| `near_metrics` | `{identity:string,description:string\|null}`, using the full approved `model::metric` identity, not a potentially ambiguous short name or a metric result. |
| `examples` | `{id:string,path:string,question:string,interpretation:string,provenance:object}` from a relevant, visible, stable, non-stale published hit. Project just these summary fields: no historical method arguments, result excerpt or page body containing SQL. Normally `provenance:{}`, **no** `sql` key. Only on opt-in: `provenance.sql = {source:"submitted_result.sql",text:<exact stored string>}` or **null** when no SQL was recorded. No regenerated text; opt-in is neither a history nor a visibility switch. |
| `omissions` | `{section:string,resource:string\|null,column:string\|null,reason:string}`. Section names one of the seven data arrays. For visible missing evidence use its published reason (e.g. `not_in_profile`); `unavailable` for otherwise missing in-scope material, `pack_budget` for deliberately omitted material. Null target = section-level notice. Never enumerate, name or count hidden items; no matches alone is not a budget omission. |

Rank only within authorized served material. The interface does not freeze search scores or impose a new fixed top-N. With `context.pack_budget_enabled=false` (default), no 16k cut; with true, measure the **whole inner pack** as compact, Unicode-preserving JSON characters (no CLI label/newline or MCP escaping); ≤16,000 including omissions and any log notice. Drop whole items and coalesce budget notices per affected section as necessary; never clip an Example's exact SQL or a histogram, or open a source to fill a gap.

Precedents: `discovery.py:455–483,545–551` (source-independent groups/metric identities and descriptions); `lumio_context.py:261–290` (subjects); `context.py:820–834,842–877,1008–1023,1034–1051,1863–1885` (compact codec, published observations, reasons, visibility, time); `semantic_graph.py:44–48,353–371` (direction/keys); `lumio_context.py:1926–1937,1964–1973,1988–2027` (scoped served hits/ranking/provenance), `serve.py:858–883`, `answer_examples.py:49,380–402` (absent vs opt-in object vs legacy null). Do **not** reuse the draft-inclusive search result or live `list_datasets` as a data source (`serve.py:648–654,864–870`). No complete pack schema, elapsed-seconds field or character-budget representation exists on this base.

#### Refusals: same domain failure, two transports

CLI: **exit 1**, empty stdout, one JSON object on stderr **even without** `--json`. MCP: a returned `CallToolResult` with **`isError:true`**, one `content` text item containing JSON of that body, and **`structuredContent` equal to the body**. Never a successful dict containing an error. For the domain refusals below:
```json
{"error":{"code":"result_row_limit","message":"…","exhausted_bound":{"max_rows":2},"observed":{"rows_lower_bound":3}},"result":{"status":"refused","complete":false,"returned_rows":0},"rows":[],"persistence":{"status":"not_saved"}}
```
That example is a limit of 2 with a third row observed, **not** an exact total. Non-cap guards use the same body, with empty `exhausted_bound` and `observed`; safe human-readable message, no raw statement, unresolved name/path, literal, question, DSN or engine diagnostic. Codes are stable, prose is not. Log the class, never the message or submitted text. `not_saved` refers to authored artifacts, not the private run log. Parse/usage errors for malformed *invocations* keep the bounded CLI `{"error":{"type":"UsageError","message":"…"}}` / MCP invalid-arguments failure; they are not classified as SQL statements. If logging this refusal itself fails, the same conditional top-level `run_log:"unavailable"` may accompany the original refusal; it does not change `error.code`. Existing admission/build failures keep their own diagnostics. Precedent: `cli.py:36–45,544–561` distinguishes those paths; `query_results.py:199–233,236–289`, `serve.py:329–351,1086–1091` already implement the domain refusal wire.

| Refused case | Exact `error.code` |
|---|---|
| Zero extracted statements or a second statement (regardless of type) | `not_one_statement` — reuse `planner.py:1917–1923`, not a semicolon test. |
| Invalid/unserializable SQL, non-SELECT (including COPY, ATTACH, SET, CREATE SECRET, EXPLAIN / EXPLAIN ANALYZE); SHOW / DESCRIBE / SUMMARIZE; PIVOT / UNPIVOT; WITH RECURSIVE; other unsupported tree node | `sql_unsupported` — one new unsupported-form code regardless of DuckDB's representation. |
| Single-quoted path relation; unqualified non-CTE relation; unqualified self/forward CTE reference outside lexical scope | `sql_relation_unqualified`. These can be the **same** serialized base reference; do not guess caller quoting. |
| Qualified table not in the served registry or not resolving to the accepted identity, including a formerly served table on an S replay | `relation_not_served` (§4.7.5); never fall back to another table with the same leaf name. |
| Any table function (including read_csv/read_*, postgres_query, glob, query or FROM UNNEST); projection UNNEST; unknown/unlisted function or macro | `sql_function_not_allowed`. Includes an unlisted catalog macro; nesting changes nothing. |
| An otherwise allow-listed name resolves to a user/catalog function or macro, or its internal system origin cannot be proved (including shadowed upper/nullif) | `sql_function_non_system`. No deny-by-name of the four approved system macros. |
| AC20 CURRENT_DATE special reference conflicts with a column of that name in scope | `sql_current_date_ambiguous`. |
| Enabled row, cell, core-response/MCP-wire byte cap, execution deadline; unsupported output type | Reuse **`result_row_limit`, `result_cell_limit`, `result_byte_limit`** (both byte ceilings), **`execution_deadline`, `result_type_unsupported`**, respectively, with their existing bound/observed objects (`query_results.py:76–80,236–289,571–594`). For column-specific refusals use bounded safe names (positional labels for caller-derived expressions), not the raw SQL expression or alias. No partial rows or cap warnings. |
| Old define_metric / query_records call (including Workspace; also on upgrade before a usable v5 release) | **`operation_removed`**, message names the removed operation and `sql`; absent from advertised active operations, never dispatch or run a replacement. Distinct from build-identity/invalid-Policy-binding diagnostics in AC19. |
| Workspace grant does not cover a table | **`data_grant_missing`**, message names the uncovered *registry-qualified* table (not caller text); before bind or data read, no new grant. An exact approved file-view declaration permits this denial before opening the file, even if unavailable (§4.2.4). |
| A mandatory SQL candidate or Policy view is unavailable to the caller (§4.2.2 amendment) | **`metadata_unavailable`**, generic message without hidden names, paths or counts; before binding or reading. Use the same non-cap refusal envelope on CLI and MCP, with empty `exhausted_bound` and `observed`. |

Check count/type, then supported tree/lexical references and call membership; check exact identity/grant before binding. The file-view declaration preflight may deny before live resolution or function-origin proof; any request proceeding to execution still requires both on the same authorized locked session (§4.2.4). E.g. a well-formed multi-statement input gets the count code; an identity absent from the applicable registry/catalog gets `relation_not_served`, not a missing Workspace grant. AC16 G1 is a relation denial, G3 a function/relation denial, G4/G5 statement denials, not engine/lock errors. No precedence promise between unrelated bad nodes in one tree. The three names `relation_not_served`, `operation_removed`, `data_grant_missing` come from **r4**, not existing Python constants. The five new `sql_*` guard codes above have no public wire precedent; `execution.py:151–167` has the statement guard but raises plain ValueError. Do not expose its raw parser text.

## 5. Invariants

1. `governed:true` appears only for `query`/`detail` on approved definitions of the
   served release.
2. `preview`, `sql` and `context` always return `governed:false`.
3. No shipped agent interface can approve, discard, grant a source or confirm a
   mapping.
4. No source is read before the source approval that grants it. A failed approval
   creates no grant. A source grant never changes the served release or repoints a
   served calculation.
5. Every connection over approved sources outside the governed query is locked.
   - Authoring connections (validation, preview, profiling, inspection) are built only
     from granted identities: the served release's bindings plus the source grants.
   - `sql` and `context` use only the served release's bindings.
6. The governed query keeps its compiler-only SQL path and its existing guards.
7. Credentials, literal values and engine messages never reach the run log. Redaction
   holds in every new message.
8. The served state changes only through a calculation `approve`. Activation is atomic,
   and a failure leaves the previous state and grants intact.
9. A saved query is authority for nothing. Each run is checked as a fresh `sql` call
   against the current served release and the runner's grants (§4.7.5). Private saved
   queries never enter Git; shared ones enter only through `approve`.

## 6. Acceptance examples

### B1

1. **Owner path.** In a fresh directory the §1 owner path succeeds:
   - `init`, `add`, then a sources-only `approve` (TTY "yes");
   - `draft edit model.yaml`, `validate`, `preview`;
   - `approve`, then `query` returns `governed:true`.

   For a metric without a Policy dependency, no step takes an ID, revision, digest,
   namespace or selector. A Policy-bound metric needs a human-authored binding.
2. **Source-approval failures.**
   - A source approval that fails its live check after "yes" leaves the served state
     unchanged and creates no grant. `profile` and `authoring_inputs` then refuse that
     source.
   - A refused prompt also leaves no grant.
3. **Mixed drafts.** `approve` of a draft that adds a source **and** a model refuses and
   asks the user to approve the source first.
4. **Changed source identity.** Take a source that an admitted metric uses and change
   its endpoint or DSN destination.
   - It requires a new source approval. Until then, preview and profiling refuse the
     new identity.
   - After the source approval, with the environment now resolving B only (the operator
     changed the declaration through `ariadne draft edit` `source_change` to another
     `connection_env` variable and retired or repointed the old one), governed `query` of that metric **refuses** with a message naming the source and
     the pending calculation approval. It never returns B's data. `preview` reads B.
   - Only after a calculation approval does `query` use the new identity and answer.
   - A test proves this with distinguishable A and B data through the real CLI
     (`ariadne query`) and the real `ariadne approve` path.
   - `add` refuses an inline Postgres DSN with credentials and names the
     `connection_env` form.
   - A sources-only approval leaves the served release digest byte-identical.
5. **No TTY.** `approve` without a TTY refuses and changes nothing. MCP lists no
   approve, discard, source-grant or mapping-confirmation tool. The removed executables
   are absent from the installed wheel.
6. **First-write race.** Two concurrent first writes (CLI `add` and MCP edit) yield one
   draft. The loser refuses as stale.
7. **Edit during the prompt.** An edit between the display and "yes" makes activation
   refuse, and nothing changes.
8. **Rebase.** After the served state advances, `preview` refuses as stale.
   - A clean `draft rebase` succeeds and invalidates validation.
   - A conflicting rebase leaves the draft exactly as before and names the files.
   - A discarded draft is never resurrected.
9. **Preview isolation.** `preview` of an edited metric returns `governed:false` with
   the draft revision, while `query` keeps serving the old definition. Preview refuses
   an ungranted new or changed identity without reading it, then succeeds after its
   exact source grant without serving the new definition.
10. **Migrated admission guarantees** hold through `approve`:
    - exact-revision binding;
    - stale or edited revision refusal;
    - the failed-activation rollback;
    - the validator-identity change;
    - mapping confirmation, including a hypothesis being unconfirmable.
11. **`init` in an existing repository** with unrelated staged and unstaged work commits
    only its own files and leaves the rest untouched. A conflicting existing file
    refuses.
11a. **Workspace cutover.** The existing workspace analytics journeys pass:
    - a source request goes through browser review and grants the source;
    - the separate caller data grant is still required;
    - role separation and private originals are unchanged.

    After B2, the workspace dispatch of the removed operations reports
    `operation_removed`.

### B2

12. **`sql` refusals.** `ariadne sql` refuses each of the following before binding:
    - `read_csv('~/.env')`;
    - a single-quoted path relation;
    - `postgres_query(…)`;
    - `glob(…)`;
    - projection `UNNEST`;
    - a catalog macro call;
    - `SHOW`/`DESCRIBE`/`SUMMARIZE`;
    - `PIVOT`;
    - `WITH RECURSIVE`;
    - `EXPLAIN`/`EXPLAIN ANALYZE`;
    - `COPY`, `ATTACH`, `SET`, `CREATE SECRET`;
    - a second statement;
    - an unqualified non-CTE table;
    - a CTE referencing itself or a later sibling;
    - a table outside the registry.

    Each refusal is logged with its class and without text.
13. **Supported queries answer.** A `FROM`-first query and a window-function cohort
    query over approved sources answer with `governed:false`, `tables` and advisory
    `policies`.
14. **Warnings and caps.**
    - A join that fans a declared one-to-many relationship into a `SUM` returns rows
      plus a `fanout` warning naming the relationship.
    - An aggregate over an undeclared join returns rows plus `undeclared_join` and
      `grain_unknown`.
    - An exhausted row cap returns the typed refusal, not rows.
15. **Policy applicability.** A table backing two datasets with different Policies
    returns `policy_applicability: unknown` with both candidates. No result is labeled
    as enforced. If a mandatory candidate or Policy view is unavailable, CLI and MCP
    instead refuse `metadata_unavailable` before binding or reading, without hidden
    names, paths or counts (§4.8).
16. **Live S3/Postgres (CI S3 job, intact guards).** The following are refused, each by
    the named guard:

    | Case | Refused by |
    |---|---|
    | G1 (`..` traversal, an outside bucket or prefix) | the relation guard |
    | G3 (`postgres_query`) | the function/relation guard |
    | G4 and G5 | the statement guard |

    A separate local test shows the lock refuses a supported-shape read of a file
    outside approved paths when the relation guard is bypassed by a scratch fault.
    S3 containment is **not** claimed from the lock.
17. **Run-log privacy.** None of the following inputs leaves a DSN, password, name,
    alias, comment or literal in `.ariadne/runs.duckdb`:
    - a refused `sql` before parsing, with an inline DSN and password;
    - a refused `sql` after parsing, for example an unapproved table, with a personal
      name in a column alias and in a comment;
    - a successful `sql` with a personal name in an alias, a CTE name and a comment;
    - a `context` question with a personal name.

    The successful query stores normalized SQL with `?`, `a1`/`c1` placeholders and no
    comments. The file mode is 0600. When the log is unavailable, the query result is
    still returned with `run_log: unavailable`.
18. **Context pack.** `ariadne context` returns a pack within any enabled context-pack budget with the relevant
    dataset, relationship, observed values marked with their age, and an authorized
    Answer Example. Exact SQL is absent by default and present on explicit opt-in.
    Omissions are disclosed. No source is opened.
19. **Revision-4 upgrade.** An existing revision-4 project with a Policy Binding on
    `define_metric`, after installing the B2 build:
    - `status` names the build-identity refusal, and governed queries refuse with it;
    - the removed operations report `operation_removed`;
    - a draft moving to `support_revision` 5 that still binds `define_metric` is refused
      by `approve`, with the name;
    - after the binding is removed, `validate` and `approve` admit a revision-5 release,
      and governed queries and `sql` work.
20. **Function origin and spelling (r4).** `SELECT COUNT(*), SUM(a + b) FROM
    c.s.orders WHERE name LIKE 'x%'` answers. After `CREATE MACRO upper(a) AS 'pwned'`
    in the session catalog, `SELECT upper(name) FROM c.s.orders` refuses as a
    non-system function. `nullif(a, 0)` answers; a user macro named `nullif` refuses.
    `SELECT current_date FROM c.s.orders` refuses if `orders` has a `current_date`
    column, and answers otherwise.
21. **Workspace `sql` (owner clarification, #338).** `orders` and `customers` are
    served in one source. Caller W holds a current grant for the exact complete source
    set whose review explicitly restricts SQL to the exact `orders` resource.
    `sql` over `orders` answers `governed:false`; a join with `customers` refuses
    with `data_grant_missing` naming its registry-qualified name before binding or
    reading. A missing, stale or unreviewed SQL scope cannot authorize the query;
    same-named tables in other schemas are not the reviewed resource. The Workspace
    `prepare_data_source` MCP adapter passes the optional canonical `sql_table_resource`;
    input alone cannot authorize SQL. The human review displays and binds it to the task
    and source, and execution rechecks the resolved resource. Missing scope grants no SQL;
    profiling `table` and governed grants are unchanged, with no pre-grant source opening
    or leaf-name inference. For an exact declared but ungranted file view, including an
    unavailable file, refusal is `data_grant_missing` before opening or reading; an
    identity absent from the applicable registry/catalog returns `relation_not_served`.
    A request passing grant and metadata checks still requires exact actual resolution
    and function-origin proof on the same authorized locked session before execution.
    Attached-source lookup must not open or read an ungranted provider view.
22. **Saved query, private (r4).** A successful `sql … --save top_regions` is listed by
    `queries list`; `sql --saved top_regions` returns the same rows as the original run
    on unchanged data. A refused query with `--save` stores nothing. A second
    `--save top_regions` without `--replace` refuses `name_exists`. In a workspace,
    caller V cannot list or run caller W's private query.
23. **Saved query, fresh check (r4).** After a calculation approval removes `orders`
    from the served release, `sql --saved top_regions` refuses `relation_not_served`;
    after V's data grant is revoked, V's run of a shared query refuses
    `data_grant_missing`.
24. **Saved query, shared (r4).** `queries share top_regions` stages it into the active
    draft; `approve` shows its exact SQL and serves it; another checkout (or caller) of
    the same project can run it. A staged shared query that reads an ungranted source
    blocks approval with its name. The private file is mode 0600 and git-ignored; the
    run log holds no query name.

## 7. Artifact reconciliation

- **New ADRs (Ariadne):**
  - **ADR-0029 "Single approval with a source-first gate; consent convention"** replaces
    the gate structure of ADR-0010 (separate source approval), ADR-0016 and ADR-0024
    (multi-proposal CLI) where they conflict, and the two-step CLI part of ADR-0026.
    The Bound Release semantics of ADR-0026 and shared ADR-0029 are **unchanged** in B;
    B3 amends them.
  - **ADR-0030 "Guarded ad-hoc SQL over a supported subset"** supersedes ADR-0005 and
    ADR-0019. It amends spec 0032's operation table through `support_revision` 5. r4
    adds: private saved queries are runtime state (a bounded exception to ADR-0024's
    "explicit persistence goes through authoring edits"); shared saved queries follow
    ADR-0024 through the draft and `approve`.
- **Reconciled umbrella clauses:** 0037's first preview now follows the source grant
  and precedes calculation approval (§3.4, §3.6); its run log and Example SQL rules
  follow §4.5 and §4.4.
- **Other superseded clauses** (one-line headers on the affected sections, with no
  rewriting of history):
  - 0037 §4 B "tier K" (moved to the B3 spec);
  - spec 0039 §7.1 "migrate opens its own proposal" (now the active draft);
  - specs 0009, 0014, 0027 and 0032 in their CLI, ad-hoc and record parts;
  - shared spec 0035 only where the separate source-approval step is named, keeping its
    exact binding and retention guarantees.
- **CONTEXT.md (Ariadne):**
  - Add: Draft, Draft Generation, Source Approval (redefined as the first approval of a
    source identity), Calculation Approval, Preview Query, Ad-hoc Query, Context Pack,
    Run Log, Saved Query (r4).
  - Update: Authoring Proposal and Candidate Revision (now internal to the draft), Git
    Review Admission (now "Approval").
  - Remove: Ad-hoc Metric, Ad-hoc Record Query, Proposal, Staging, Promotion.
- **Lumio:** no change.

## 8. Delivery and verification

- B1 and B2 are separate candidates. Each has its own plan, isolated worktree,
  independent review and full CI gate, and each lands before the next one starts. B2
  depends on B1.
- Live guard checks extend the existing `onboarding-s3-compat-journey` CI job (SeaweedFS)
  and add a Postgres service there.
- r4: Saved Queries (§4.7) are a **separate candidate S directly after B2**; they need
  B2's `sql`, guards and run log, and do not wait for B3/C. The r4 changes to §4.1.3.2
  and §4.2.4 belong to the B2 candidate.
- Sub-agents run as **Herdr panes** in the project's tab (owner instruction,
  2026-11-22).

## 9. Capture checkpoint

- **Vocabulary:** see §7.
- **Decisions:** ADR-0029 and ADR-0030.
- **Behavior:** §3–§5, acceptance examples in §6.
- **Uncertainty:** none blocking. The function allow-list for §4.1.3.2 is written
  out in B2's plan, as a data table with one test per class.
- **r4 checkpoint:** vocabulary adds Saved Query; the decision (private store as runtime
  state) is recorded in ADR-0030, not a new ADR; behavior §4.2.4, §4.7, AC20–AC24; no
  blocking uncertainty. Spec 0041's `save-example` and `promote` are unchanged.
- **AC15 amendment checkpoint:** the approved behavioral contract and examples are in
  §4.2.2 and AC15/18/21. T5 must reconcile the Ariadne glossary's Policy Binding,
  Policy Closure and Dataset Overview with the distinct OSI dataset identity and
  candidate-only lineage, without conflating collection datasets. Capture the consequential
  admission and advisory choice in the planned Ariadne ADR-0030 for owner review;
  it is not the shared ADR-0030. These artifact updates remain T5 work, not a claim
  that they have landed. The owner resolved the detailed choices and diagnostic.

Planning Contract version 1; installed provenance `unknown`.
