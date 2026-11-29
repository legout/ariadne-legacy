---
status: accepted
amends: ADR-0007, ADR-0026
---

# ADR-0034: OKF Exchange Profile 3 for OKF v0.3

_Accepted (owner, 2026-11-28)._

**Identity.** Pin open-knowledge-format/open-knowledge-format SPEC.md at
527e81aff55992be21507e97004286789126f88c. Export explicitly: `okf-3` / SDK
`export_okf_profile3`. Write `okf_version: "0.3"` in the bundle-root index.md.
On import an explicit reader wins. For automatic selection use the root declaration:
"0.3" → P3, "0.2" → P2, "0.1" → P1; absent → recognized root profile marker,
else existing P1 default. Conflicting/unknown markers give a generic preview
and diagnostic, not trusted Lumio fields. No marker is required for generic v0.3.
The explicit P3 reader can also consume earlier/unversioned bundles (§12.1).
P1 (ee67a5c) and P2 (3fcbb9f) retain their pins, APIs, defaults, bare `lumio` blocks and export bytes.

**Export.** Deterministic for the same authorized pages and reviewed exchange metadata.

| Lumio input | OKF v0.3 output |
|---|---|
| Plain Compiled Page | Same path and body; `type: Lumio Compiled Page`. No type inferred from folder or Entity Types. |
| Valid ariadne_profile v1 | Use kind verbatim for dataset, table, reference, metric, policy, skill, answer_example. Use canonical display fields, Sources, review_after and lifecycle; do not copy the native envelope, governance or receipts. |
| Ariadne computation | Normally `type: computation`. Use `type: Attested Computation` only with a named runtime, an explicit portable resource for a deterministic checker, and the sanctioned computation (§10.3: file or fenced block under a Computation heading). Map native.runtime → runtime and native.attester (resource string) → attester.resource. A label, missing runtime/checker, or `attestation: pending` means ordinary concept: no runtime, attester, executor, computation, parameters or attestation fields. Never assert a run succeeded. |
| title / summary / tags | title / description / ordered tags; omit absent optional fields. |
| Described asset | No plain-page field: omit resource. Use validated ariadne_profile.native.resource or a reviewed imported resource if supplied. Never substitute a provenance URL. |
| Source(id,title,url) | sources[].id, title and resource = URL/reference, else ID as scope descriptor (title fallback as in P2). No canonical credibility signals. Retain supplied source author, usage_count, last_modified and shared/per-entry usage_window on reviewed imports; otherwise omit. No inferred score or private registry lookup. |
| Generation / verification | Plain CompiledPage has no event ledger. Use dated ariadne_profile.native.generated and native.verified, or reviewed imported equivalents bound to that content. generated.by/at describes the last meaningful edit; verified is a list of dated {by,at} checks, **including older history**. No invented events from lifecycle, Git, mtime, admission or export; no exported tier. |
| Actors / currency (§5.3, §7) | For generated.by, verified[].by and sources[].author use producer/version or scheme:id; warn on malformed actors, never relabel them human. Accept quoted or YAML-native RFC 3339 dates/timestamps; compare instants (date = midnight UTC). Only at ≥ generated.at counts; if generated is absent all valid events count. None → unverified; any current human:<id> → human-reviewed; otherwise machine-confirmed (including team:, process:, tools and other schemes). Malformed generated is not absence. After a rewrite with no reliable new generation boundary, retain old evidence in exchange metadata and withhold standard verified rather than falsely make it current. |
| lifecycle / review_after | draft, review or unset → draft; approved → stable; deprecated → deprecated. review_after → quoted stale_after date; absent → omit, no guessed expiry. |
| Rename, merge, removal | **No native superseded_by export.** ProposedPage.rename_from/move_from_path are edit directives; a title rename need not move the file. EntityMerge and ontology.redirects (EntityRedirect.from_id → to_id) identify Entities, not an old authorized file/visibility. PageRemoval has no successor. Do not infer a path from aliases, Git or a superseded Claim. A retained deprecated page may emit its *explicit reviewed exchange* superseded_by pointing to an included replacement concept; otherwise omit it. Do not synthesize deleted pages. |
| Bundle title / description / license | None exists in KnowledgeBaseControlFile today. Propose optional `lumio.yaml` mapping `okf_exchange.bundle`: its title, description and license supply the same-named root keys, passed as export configuration alongside the pages. Omit each absent key; no folder-name default or software-license inheritance. License is a content SPDX expression or a path to an included license file. |
| Paths (§6) | Write percent-encoded **file-relative** references for in-bundle resource, sources[].resource, computation, executor.resource, attester.resource, superseded_by, path-valued license and generated links. Keep absolute URIs and non-path scope descriptors unchanged. |
| Typed Relationships | From accepted entity-to-entity Claims with included targets, append one ordinary link per target not already linked (inline or reference-style). Export only; canonical prose unchanged. Links and path fields resolving to concepts are untyped edges, never imported Claims. |
| Extension / indexes | One top-level key, **x-lumio-profile**, replaces Lumio's bare lumio. Nested: profile = "Lumio OKF Exchange Profile 3", profile_version = integer 3, okf_version = "v0.3", okf_pin = full SHA above; aliases, lifecycle, visibility, synthetic, sources, relationships as in P2. Root may carry artifact/version in that block. Regenerate index bodies from included pages only; preserve reviewed root frontmatter. Subdirectory indexes have **no frontmatter**. No generated log. |

**Import.**
- Scan the safe inventory, not index entries. Only non-reserved .md with nonempty string type is a concept. Skip typeless Markdown, dot paths and assets as pages. Index/log are never concepts or inventory/audit authorities; neither needs a native Lumio marker at this exchange boundary. Keep native reserved-destination checks. Missing indexes, optional families, unknown types or broken links do not reject concepts.
- Resolve /paths from bundle root, bare references from the containing directory. Only for ≤0.2 or no declaration, and only if file-relative lookup of a bare **path field** misses, try bundle root; never for v0.3 or body links. Include assets in lookup. Do not fetch URIs or read outside the root, including via percent decoding or symlinks.
- §11.2: null, "" and [] mean absent. Accept one tag/source/verifier/parameter as a singleton; never split a tag on commas. Ignore/warn on entries missing required keys (source.resource, verified.by/at, parameter.name/type). Keep/show unknown status as non-current, not stable; absent status means OKF stable, **not** Lumio approval. Malformed stale_after is not fresh. Propose valid dates as review_after; retain a full instant as exchange data, don't truncate it.
- Import proposes title (else first H1/filename), summary, tags, body, Sources and deterministic bundle-document provenance. Generic defaults: draft/internal/non-synthetic. Recognized extension values also require review; top-level resource never becomes provenance. Missing required Lumio metadata remains a review/validation issue. No automatic visibility grant, approval, accepted Claim, rename/removal, execution or publication. Accepting a candidate means reviewable Git changes, never automatic Publication Admission.
- **Retention proposed for P3 only:** passive authored `okf_exchange.frontmatter` on the page; root frontmatter in `okf_exchange.bundle` in the Control File. They hold data, not authority, and survive review, admission and reload. In flat mode return the proposed root map to the caller for explicit retention and reuse as export configuration; never silently create a Control File.
- Re-emit unknown keys and typed values at their original level, including inside sources, verified, executor/attester, x-lumio-profile and the root index. Overlay current mapped fields; attach extras to the same surviving entry, not its list position. If ambiguous, ask for review rather than lose or misattach them. Page data follows moves, retires on deletion, never silently migrates to a merge survivor. Review opaque metadata for the page/root's export audience; the serializer must not see a broader scope. No promise about comments, YAML spelling or lossless native Ariadne interchange.

**Non-goals.** A pinned best-effort exchange, not unqualified OKF compliance or canonical OKF storage. No new verification ledger, attestation runtime/ABI, numerical guarantee, or standardized typed relationships (deferred upstream, §12.2).

**Acceptance examples**

| Given | Observable result |
|---|---|
| Public approved concepts/a.md: summary A, tag ops, review_after 2027-01-01, accepted Claim to public sibling b.md, no link. Bundle title Ops only. | Root index: okf_version "0.3", title Ops, no description/license. concepts/index.md starts with body text. a.md: description A, tags [ops], status stable, stale_after "2027-01-01", x-lumio-profile, one link to b.md; no invented verified. |
| P3 reads "0.2": metrics/a.md has sources: {resource: refs/r.md}; only /refs/r.md exists. | Proposed Source refers to /refs/r.md; re-export writes ../refs/r.md. Add metrics/refs/r.md and local wins. With "0.3" and only the root target, warn, don't retarget. |
| A dated human:ann check on 2026-06-01; writer/1 rewrote the page at 2026-06-02T00:00:00Z, recorded in native.generated.at. | Export June 1 in verified and June 2 in generated: tier unverified. Add {by: team:finance, at: "2026-06-02"} at the generation instant → machine-confirmed, not human-reviewed. |
| Retained deprecated old/a.md has a reviewed forwarding address after a move to new/a.md. | old/a.md: status deprecated, superseded_by: ../new/a.md; exclude the replacement → omit pointer. Native move or deletion alone → no invented old/a.md. |
| Import root x-vendor-catalog: ops and source s with x-vendor-rank: 7; review, admit, reload, reorder sources, export. | Regenerated root retains x-vendor-catalog: ops; integer 7 remains on source s alone. |
| Computation with runtime duckdb, attestation: pending vs one with runtime duckdb, a sanctioned Computation fence and a declared checker URI instead. | First: type computation, no attestation fields. Second: type Attested Computation, runtime and attester.resource. Neither executes or attests a result. |
| README.md has no type; typed page has tags: "ops,qa", status: paused, verified: null. | Only typed page proposed: one tag "ops,qa", raw paused non-current, no verification, draft/internal. |

**Files:** products/lumio/ — packages/lumio-wiki/src/lumio_wiki/{okf,__init__,records,knowledge_base,ingest,publish}.py; packages/lumio-wiki/tests/test_okf.py, tests/test_okf_consumer_tolerance.py; docs/kb-format.md, project/adr/, project/research/okf-comparison.md.
**Owner decisions:** see below before implementation.
**Risks:** stale trust, attaching nested data to the wrong source, and leaking excluded paths/metadata; never guess a timestamp, successor or scope.

## Owner decisions (2026-11-28)

- Exchange metadata survives in two reviewed blocks, per-page `okf_exchange.frontmatter` and `okf_exchange.bundle` in `lumio.yaml`; all new fields are optional; there is no separate history store.
- No automatic forwarding files: `superseded_by` is written only for explicitly retained deprecated pages with a reviewed pointer.
- A computation exports as Attested Computation only with an explicit deterministic checker resource plus the sanctioned computation and runtime; a label or `attestation: pending` never qualifies.
- **Deferred (owner, 2026-11-29):** the sanctioned-computation file alternative (OKF `computation:` path) and a runnable CLI selector for `okf-3` are not part of the first Profile 3 implementation; tracked in #236.
- **Content binding (owner, 2026-11-29, #230):** a Profile 3 import records `okf_exchange.content_sha256`, the SHA-256 of the proposed page body. Export emits imported `generated`/`verified` as standard fields only while the page body still has that digest; otherwise they stay in the exchange data and a diagnostic is reported. Any body change, including a typo fix, ends the binding.
- **Generated source ids (owner, 2026-11-29, #254):** a Profile 3 import records the ids it generated for sources that had no id of their own in the list `okf_exchange.generated_source_ids`, next to `content_sha256`; export omits the id of a listed source and writes its `resource` verbatim. Pages without the list are unchanged. The list is never exported and a bundle cannot set it.

Source: issue #215; research note [project/research/2026-11-28-okf-v0.3-and-ossie-core-spec.md](../../../../project/research/2026-11-28-okf-v0.3-and-ossie-core-spec.md)
