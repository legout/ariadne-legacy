# Compiled Page Format

The canonical reference for a Lumio **Compiled Page**: the Markdown + YAML
frontmatter shape the Core SDK loads, validates, indexes, and retrieves from.

This document mirrors the validation rules enforced in
`products/lumio/packages/lumio-wiki/src/lumio_wiki/knowledge_base.py` and the record
types in `products/lumio/packages/lumio-wiki/src/lumio_wiki/records.py`. When they disagree, **the code
is correct** — update this page to match.
For the *language* behind these terms (what a
Compiled Page, Source, or Claim *means*), see
[`CONTEXT.md`](../CONTEXT.md) and
[ADR-0021](../project/adr/0021-entity-claim-ontology-and-progressive-graph-materialization.md).

## Git authoring metadata

Git authoring additionally adopts `.lumio-authoring.yaml` version 1 beside
`lumio.yaml`: a stable non-empty `namespace`, declared `sources` with
`active`/`retired` intent, and `bindings` mapping stable Entity IDs and Source
IDs to exact lowercase SHA-256 digests. The four top-level keys (`version`,
`namespace`, `sources`, `bindings`) are required; maps may be empty. See the
[normative shape and validation](../project/specs/2026-10-15-0008-git-native-knowledge-authoring.md#31-source-reference-manifest).

This manifest is reviewed authoring input, not deployment configuration or
Reader content. Keep the private Source Registry, raw originals, transcripts,
object keys and credentials outside Git/public KB content. A new private
Source Version never silently replaces a reviewed binding. The manifest is
excluded from public exports/retrieval and bound separately to publication;
plain filesystem/S3 reads and validation do not require Git.

## File shape

Every Compiled Page is one `.md` file with a YAML frontmatter block delimited
by `---`, followed by a Markdown body. In a categorized Knowledge Base
(Control File v2) every page declares **exactly one stable Entity** and owns
its subject **Claims**:

```markdown
---
id: "entity:lumio"
title: "Lumio"
entity_types:
  - software-system
aliases:
  - "Lumio Knowledge Platform"
tags:
  - "product"
summary: "Deployable chat for trusted knowledge and data."
lifecycle: "approved"
visibility: "public"
sources:
  - id: "lumio-product"
    title: "Lumio product overview"
claims:
  - id: "claim:lumio-uses-lancedb"
    predicate: "uses"
    object: "entity:lancedb"
    status: "accepted"
    evidence:
      - section: "Retrieval"
  - id: "claim:lumio-first-released"
    predicate: "first-released"
    value: 2025
    value_type: number
    status: "accepted"
    evidence:
      - lines: [3, 4]
---

# Lumio

Lumio is a deployable chat platform for trusted knowledge and data.

## Retrieval

Lumio uses LanceDB for optional enhanced retrieval.
```

A Knowledge Base is a directory tree of such files. Lumio loads every `.md`
file under the root path and validates them together.

The **Entity ID** (`id`) is the semantic identity: stable, Knowledge-Base-wide,
and independent of the page's title and path. A title rename changes a label,
never identity. The **Canonical Page Title** remains the human-readable lookup
surface (with `aliases`); traversal results are reported as titles.

## Frontmatter fields

| Field | Required | Type | Rules |
|---|---|---|---|
| `id` | yes (v2) | string | Stable Entity ID (conventionally `entity:<slug>`). Unique across the Knowledge Base. Titles and paths are not identity. |
| `entity_types` | yes (v2) | list\[string\] | Non-empty; every type must be declared in the Control File's `ontology.entity_types`. |
| `title` | yes | string | Non-empty. The **Canonical Page Title**; unique across the Knowledge Base. |
| `tags` | yes | list\[string\] | Non-empty. Controlled organization labels. |
| `lifecycle` | yes | string | One of `draft`, `review`, `approved`, `deprecated`. |
| `visibility` | yes | string | One of `public`, `internal`, `restricted`. |
| `review_after` | no | date (ISO 8601) | Optional review schedule (ADR-0023). Due when `today >= review_after`; surfaced as advisory warnings in `validate`/`lint`/`dream`/`status`, never blocking. Absent means no freshness opinion. |
| `aliases` | no | list\[string\] | Alternate lookup phrases. Each must be **unique across the Knowledge Base**. |
| `summary` | no | string | Human-readable one-line summary. **Recommended for new pages** — cheap retrieval depends on it. |
| `sources` | conditional | list\[mapping\] | **Required unless `synthetic: true`.** A non-synthetic page must declare at least one. |
| `claims` | no | list\[mapping\] | The subject Claims this page owns (see below). |
| `synthetic` | no | boolean | Default `false`. Declares the page is generated from other compiled knowledge; a synthetic page may omit `sources`. |
| `okf_exchange` | no | mapping | Passive reviewed OKF exchange metadata (ADR-0034); data, never authority. Its `frontmatter` mapping holds explicit exchange keys, e.g. `superseded_by: /new/a.md` on a retained deprecated page. Loading keeps it; `export_okf_profile3` (`okf-3`) writes `superseded_by` only when the page is deprecated and the pointer resolves, without leaving the bundle root, to an exported file. A non-mapping `okf_exchange` or `frontmatter` is a validation warning and is ignored. |

**OKF Exchange Profile 3 export.** `export_okf_profile3(pages, *, bundle=None)` serializes already-authorized pages for OKF v0.3 (pin `527e81a`): one top-level `x-lumio-profile` extension key, `okf_version: "0.3"` only in the root `index.md`, subdirectory indexes without frontmatter, and percent-encoded file-relative in-bundle paths. `bundle` (the reviewed `okf_exchange.bundle` mapping) supplies optional root `title`, `description` and `license`; absent keys are omitted; `license` passes unchanged as a URI, becomes a file-relative path when it names an exported file, otherwise passes unchanged as an SPDX expression, checked by syntax only (no SPDX list is embedded): a bare identifier ending in a dot and a letter then letters or digits, such as `TERMS.md`, is a file name and not an SPDX id (`LicenseRef-`/`DocumentRef-` ids are exempt); known limit: an invented name such as `Nonsense-1.0`, or a name whose extension starts with a digit, still passes; anything else (including a conventional `LICENSE`/`LICENCE`/`COPYING`/`NOTICE` file name that is not exported) is omitted with a `license` diagnostic; other root keys are written with every string and key double-quoted so YAML 1.2 readers keep their types. Only `generated`/`verified` events with an RFC 3339 timestamp (seconds and offset) or a date are exported; when `generated` is declared but unusable, checks stay in `x-lumio-profile.verified` instead of the standard `verified`, and malformed events or actors are reported in the Profile 3 result's `diagnostics` (the Profile 1/2 result has no such field). On load, an unquoted `generated.at`/`verified[].at` such as `+01:60` (which YAML decoding would normalise to `+02:00`) is read as authored and withheld, except in rare forms the loader cannot re-read (for example an explicit `!!timestamp` tag with an invalid offset), which keep the normalised value. A `computation` page exports as `Attested Computation` only with a named runtime, an http(s) or included in-bundle `attester` resource, and a fenced block inside a `Computation` section; cautiously, a line of only `=` or only `-` between the heading and that fence (outside any code fence) could be a Setext underline that moved the fence out of the section, so the page exports as plain `computation`, at the price that a horizontal rule `---` there does the same. No verification tier or event is invented. Profiles 1 and 2 are unchanged. See [ADR-0034](../project/adr/0034-okf-exchange-profile-3.md).

**Reviewed exchange values on Profile 3 export.** When the page holds no native `ariadne_profile` value, `export_okf_profile3` emits the reviewed standard values in `okf_exchange.frontmatter`: `resource`, dated `generated`/`verified` (the same strict timestamp rules; a declared but unusable `generated` withholds standard `verified`), per-source `author`, `usage_count`, `last_modified`, `usage_window` and other extras attached to the source with the same persisted `id` (never by list position; extras matching more than one source stay in the exchange data with a `sources` diagnostic), foreign page keys, foreign children of `verified` entries, `generated`, and (on an exported Attested Computation only) `attester`/`executor`, and nested `x-lumio-profile` extras. A malformed source `author` gets the `actor` diagnostic and is kept verbatim. Imported `generated`/`verified` are standard fields only while `okf_exchange.content_sha256` equals the SHA-256 hex digest of the page body's UTF-8 bytes (the body exactly as the page loader returns it). After any body change, or without a digest, they go under `x-lumio-profile` and a `binding` diagnostic is reported (owner decision 2026-11-29). The digest is never exported. The root map never emits `tier` or another reserved Lumio key; its `x-lumio-profile` foreign children are re-emitted in the root block. Trust tiers and reserved Lumio keys (`tier`, `lifecycle`, `visibility`, `aliases`, `synthetic`, `claims`, ...) in that block are never emitted; `status` and `x-lumio-profile` lifecycle/visibility always come from the page itself.

**OKF Exchange Profile 3 import.** `import_okf_profile3(bundle_path, bundle_origin=None)` returns an `OkfProfile3Import` (the Profile 1/2 import fields plus `bundle`, the proposed root exchange map). `import_okf(bundle_path, bundle_origin=None)` selects the reader from the bundle-root `okf_version`: `"0.3"` Profile 3, `"0.2"` Profile 2, `"0.1"` Profile 1; absent, the root `x-lumio-profile`/`lumio` `profile_version` marker, else Profile 1. An unknown or conflicting declaration, a root `index.md` whose frontmatter cannot be decoded, a non-scalar `okf_version`, a marker that is present but not an integer `profile_version`, or `x-lumio-profile` and `lumio` markers that disagree give a generic Profile 3 preview with a blocking `profile` diagnostic. Profile 3 import rules:

- Frontmatter decodes by the YAML 1.2 core schema (`on`, `yes` stay strings; dates stay strings, so `x-part-number: 2026-02-30` is retained as text); only `generated.at`, `verified[].at` and `stale_after` are read as dates or instants and validated there. A page whose frontmatter cannot be decoded is not proposed and gets one `frontmatter` warning naming the file and the reason. Profiles 1/2 and native pages are unchanged.
- Untrusted exchange data is bounded per document (a page, or the root index) before anything is copied or serialised: nesting depth `P3_EXCHANGE_MAX_DEPTH = 32` and `P3_EXCHANGE_MAX_NODES = 10000` nodes, where every mapping key, every value and every list item is one node, counted once per occurrence (an aliased node counts each time it appears). A key whose value is cyclic or over the budget is not retained, and one warning `exchange` diagnostic names it; the page is still proposed. Export applies the same bound to the reviewed exchange data and the root map.

- Only the safe inventory is scanned (no index entries trusted). A non-reserved `.md` with a non-empty string `type` is a concept; typeless Markdown, `index.md`, `log.md`, dot paths and assets are never pages.
- `/paths` resolve from the bundle root, bare paths from the containing directory. Only for `okf_version` <= 0.2 or undeclared bundles, and only for bare path fields (`resource`, `sources[].resource`, `executor.resource`, `attester.resource`, `superseded_by`), a miss falls back to the bundle root; never for v0.3 or body links. A missing target is a warning and keeps its file-relative meaning. Lookup is lexical against the inventory (assets included), and path values and body links are percent-decoded once (a file literally named `a%20b.md` is `a%2520b.md`, and export encodes it the same way again). A `sources[].resource` is a path only when it is a URI or resolves to a file of the bundle inventory (after percent-decoding, with the <=0.2 root fallback); any other value is a scope descriptor, kept as given and re-exported verbatim (never percent-encoded, never dropped, also without `id` or `title`). An id-less descriptor's source id is its own text, or, when another source of the page already has that id (explicit or derived), the first free `<text>#<n>` with n >= 2, allocated in the order of the retained source identity (text, title, remaining fields) so the bundle order never changes an id; the import records every generated id in the list `okf_exchange.generated_source_ids` (next to `content_sha256`, outside the retained frontmatter) and export omits the id of a listed source and writes its `resource` verbatim; any other id-less source (URL or file) is exported without an `id` too (the list is never exported and a bundle cannot set it; a page without it exports its ids as before; a bundle's own per-source `generated_id` is ordinary retained metadata); validation warns once per listed id that names no source without a URL, so a reviewer who reuses a generated id removes its list entry; two id-less sources with the same text keep both resources and attach their other metadata to neither (one warning). For `okf_version` <= 0.2 or undeclared bundles, a missing descriptor that looks like a path (contains `/` or ends in a file extension, i.e. the last dot followed only by letters and digits with at least one letter, so `archive.7z` yes and `release-1.2` no; a value with any whitespace, also leading or trailing, is never path-like and the value is kept as given) is kept unchanged with one warning naming the page and the value; free descriptors such as `sales_*` are silent. With v0.3, a resource that resolves only from the root is a warning and is not retargeted. a pointer leaving the root, also after percent-decoding, is dropped with a warning; an outside symlink rejects the bundle. Nothing is fetched or executed.
- OKF v0.3 §11.2: `null`, `""` and `[]` are absent; a single tag/source/check/parameter is a one-item list and a tag is never split on commas; source entries without `resource`, checks without `by`/`at` and parameters without `name`/`type` are ignored with a warning. An unknown `status` is kept raw and non-current. A plain date `stale_after` is proposed as `review_after`; a full instant or malformed value is kept as exchange data only.
- Every proposal is `draft`/`internal`/non-synthetic with deterministic `okf-profile3:<bundle digest>:<path>` provenance first. `x-lumio-profile` lifecycle, visibility and synthetic and any reserved Lumio key (`lifecycle`, `visibility`, `claims`, ...) grant nothing; no approval, publication, accepted Claim, rename or removal is proposed.
- Retention: every other key and typed value goes into the page's `okf_exchange.frontmatter` (sources extras keyed by the persisted string `id`, so `7` and `"7"` are one identity; an extra on an id-less or duplicate-id source is kept unattached with a review warning), plus `okf_exchange.content_sha256`, the SHA-256 of the proposed body; a bundle-supplied `okf_exchange` cannot set it. The root frontmatter minus serializer-owned keys (with foreign `x-lumio-profile` children kept in that block) is returned as `result.bundle`. `map_external_import_categories` proposes it as `okf_exchange.bundle` on `extension_control_file` for a destination with a Control File (all other settings preserved; an existing key whose typed value differs, compared recursively with `true` != `1` != `1.0` != `"1"`, is kept and reported as a `bundle` diagnostic). The merged root map is held to the same node budget: imported keys that do not fit are not added and get an `exchange` warning; existing reviewed keys are never removed to make room. Flat Mode creates nothing.

### `sources` entries

| Key | Required | Type | Notes |
|---|---|---|---|
| `id` | no | string | Stable provenance identifier. |
| `title` | no | string | Human-readable provenance title. |
| `url` | no | string | Optional URL. |

### `claims` entries

A **Claim** is a stable, reviewed proposition owned by its subject Entity's
page. The page's Entity ID is the subject; the Claim carries **exactly one
object**: another Entity ID (`object`) **or** a typed literal (`value` plus
`value_type`). Both, or neither, is a validation error.

| Key | Required | Type | Notes |
|---|---|---|---|
| `id` | yes | string | Stable Claim ID (conventionally `claim:<slug>`). Unique across the Knowledge Base. |
| `predicate` | yes | string | A Predicate ID declared in the Control File's `ontology.predicates`. |
| `object` | conditional | string | The object Entity ID. Must reference a live page's Entity. Forbidden when the Predicate declares `literal_kind`. |
| `value` + `value_type` | conditional | scalar + string | A typed literal object. `value_type` must equal the Predicate's declared `literal_kind` (`string`, `number`, or `boolean`) and match the value's kind. |
| `status` | yes | string | One of `accepted`, `disputed`, `superseded`. `proposed`/`rejected` are invalid and cannot be admitted, even from an unadmitted Git revision. |
| `confidence` | no | float | Optional reviewer confidence. |
| `origin` | no | string | `authored` (default) or `migrated`. Model-assisted origins require separately approved behavior. |
| `valid_from` / `valid_to` | no | string | Optional ISO 8601 valid-time bounds. |
| `evidence` | yes | list\[mapping\] | At least one **Claim Evidence** anchor into this page's published content (see below). |

### Claim Evidence anchors

An anchor identifies a supporting section heading, a bounded 1-based line
range within the page body, or both:

```yaml
evidence:
  - section: "Retrieval"
  - lines: [3, 4]
```

A Claim and its graph edge are **not Evidence by themselves** — answers cite
page Evidence. Evidence anchors never expose private Source Artifact
coordinates (ADR-0014, ADR-0021).

## Validation rules (the contract)

Lumio collects every issue across the whole Knowledge Base rather than failing
on the first one. A Knowledge Base is **valid** when the report contains no
error-severity issues.

Per page:

1. `title` is present and non-empty.
2. `id` is present (v2) and `entity_types` is a non-empty list of declared types.
3. `lifecycle` and `visibility` are present and allowed.
4. `tags` is present, a list, and non-empty.
5. If the page is **not** synthetic, `sources` is present with at least one entry.
6. `claims` entries are mappings with non-empty `id` and `predicate`.

Across pages:

1. **Entity IDs are unique** — no two pages may declare the same `id`.
2. **Canonical titles are unique**; **aliases are unique** across the Knowledge Base.
3. **Claim IDs are unique** across the Knowledge Base.
4. **Claim objects resolve** — an `object` must equal a live page's Entity ID
    (a *dangling object entity* is a blocking error).

Ontology conformance (validated against the Control File):

1. **Unknown Entity Types and Predicates are blocked** — every used type and
    predicate must be declared.
2. **Domain/range** — a Claim's subject page must carry one of the
    Predicate's `subject_types`; an entity object must carry one of its
    `object_types` (violations are blocking errors).
3. **Literal kinds** — a `literal_kind` Predicate accepts only `value`+
    `value_type` objects of that kind; an entity-object Predicate accepts only
    `object` objects.
4. **Claim Evidence is present and anchored** — every Claim has at least one
    anchor; a `section` must exist in the page body; `lines` must be a bounded
    2-list inside the body.
5. **Published lifecycle only** — `accepted`, `disputed`, or `superseded` on
    active pages.
6. **Redirects** — every `ontology.redirects` source must be a retired
    (page-less) Entity ID, its chain must terminate at a live Entity, and no
    cycle is allowed (merge-cycle failures block publication).

Only `accepted` entity-to-entity Claims enter the canonical traversal
projection. Disputed and superseded Claims stay inspectable but never select
supporting context. Extracted References (deterministic internal body links)
remain non-canonical Discovery Graph edges and never become Claims.

## Internal Markdown links

A body link `[label](target)` resolves as follows (fragments and queries are
ignored; percent-encoding is decoded once):

1. A target with a URI scheme (`https:`, `mailto:`, ...) or `//host` is external.
2. A leading `/` resolves from the Knowledge Base root.
3. Any other target resolves from the **containing page's directory**, with
   `.` and `..` segments normalised, so `../metrics/event-count.md` in
   `computations/x.md` names `metrics/event-count.md`.

Compatibility fallback: if the file-relative path names no page and the same
string resolves from the Knowledge Base root, the root page is used (the
file-relative page wins when both exist). A target that normalises outside the
Knowledge Base root is rejected and never read; normalisation is lexical only.

A target naming an existing page file always reaches that file, even when
another page's title or alias equals the target; title/alias lookup is only the
fallback when no such file exists. A target ending in `/` names a directory and
never a page. Wikilinks `[[Title]]` keep title/alias resolution. The file wins
the lookup, but the link is ambiguous (no edge) unless the named file's Canonical
Title is unique under the Knowledge Base's case-insensitive title matching, so a
file titled `Beta` beside a page titled `BETA` is ambiguous.

## Knowledge Base Control File (v2)

A categorized Knowledge Base carries a versioned root **Control File** named
`lumio.yaml`. It is canonical Knowledge Base content — it travels with the KB,
is validated and fingerprinted, and declares the KB-local content controls
**including the ontology**:

```yaml
version: 2
mode: "categorized"
categories:
  - name: concepts
    description: "Core ideas, definitions, and mental models."
  - name: entities
hot_index:
  - title: "Lumio"
ontology:
  entity_types:
    software-system:
      description: "A deployed software product or platform."
    library: {}
    concept: {}
  predicates:
    uses:
      subject_types: [software-system]
      object_types: [library, software-system]
      inverse: used-by
      synonyms: [depends-on]
    described-as:
      literal_kind: string
  redirects:
    entity:legacy-wiki: entity:sage-wiki
```

| Field | Required | Type | Rules |
|---|---|---|---|
| `version` | yes | integer | Currently `2`. Unsupported versions are a blocking error (v1 is unsupported — no compatibility loader exists). |
| `mode` | no | string | `categorized` (default). |
| `categories` | no | list\[mapping\|string\] | The complete Content Category catalog (see ADR-0009). Absent/empty applies the seeded default. |
| `hot_index` | no | list\[mapping\|string\] | Pinned titles; every `title` must resolve to an existing Canonical Page Title. |
| `ontology` | no | mapping | The controlled vocabulary (below). Present in every v2 Knowledge Base that models Claims. |
| `okf_exchange` | no | mapping | Passive reviewed OKF exchange data (ADR-0034); data, never authority. Its `bundle` mapping is the retained OKF root frontmatter (`title`, `description`, `license` and foreign root keys such as `x-vendor-catalog`), passed by the caller as `export_okf_profile3(pages, bundle=control.okf_exchange["bundle"])`. A non-mapping `okf_exchange` (including an explicit `null`) or `bundle` is a validation warning and is ignored; an explicit empty mapping survives `write_control_file`. Only the reviewed `extension_control_file` from `map_external_import_categories` proposes it; nothing creates a Control File. |

### `ontology.entity_types`

A mapping of Entity Type ID to an optional definition (`description`). Pages
declare these IDs in `entity_types`. There is no type inheritance.

A freshly initialized Knowledge Base (`lumio-wiki setup`/`init`) seeds a
**valid-empty ontology**: the version-2 Control File is present with the
category catalog, but `entity_types` and `predicates` are empty. That state is
fully valid and sufficient **until the first page declares `entity_types` or
`claims`** — from that moment validation requires every used type and
predicate to be declared, because the vocabulary is KB-local content a
Maintainer declares deliberately. A tested starter ontology (entity types +
an inverse predicate pair + a literal predicate) lives in
[`docs/quickstart.md`](quickstart.md) (issue #180).

### `ontology.predicates`

A mapping of Predicate ID to a definition:

| Key | Type | Notes |
|---|---|---|
| `subject_types` | list\[string\] | Entity Types the subject page may carry. Empty/absent = unconstrained. |
| `object_types` | list\[string\] | Entity Types an entity object may carry. Empty/absent = unconstrained. Mutually exclusive with `literal_kind`. |
| `literal_kind` | string | `string`, `number`, or `boolean` — the Predicate accepts typed-literal objects instead of entities. |
| `inverse` | string | Optional inverse Predicate ID; **must itself be a declared predicate**. Both directions are authored as ordinary Claims. |
| `synonyms` | list\[string\] | Alternate labels for retrieval. |
| `description` | string | Optional. |

The format does **not** support type inheritance, OWL/RDF reasoning,
namespaces, cardinality rules, or automatic ontology induction.

### `ontology.redirects`

Retired Entity IDs from reviewed **Entity Merges**, mapping each retired ID to
its surviving Entity (`from_id -> to_id`). A redirect keeps old references
resolvable (`lumio-wiki entity entity:legacy-wiki` resolves through the chain
to the survivor) while validation guarantees acyclicity and that only retired
IDs redirect. An explicit Git worktree merge retargets Claims and exactly
resolved links, records the redirect, and discloses the impact. Validate the
complete candidate and review/commit it before separate Publication Admission.

### Extensible Content Category catalog (ADR-0009)

The Content Category catalog remains **extensible per Knowledge Base** beyond
the seeded defaults (`concepts`, `entities`, `references`, `procedures`,
`tables`, `datasets`, `synthesis`). A Compiled Page's category is the first
path segment and must be declared. Category is navigation routing only —
semantic typing lives in `entity_types`.

### Legacy Flat Mode

A Knowledge Base with **no Control File** loads in **Legacy Flat Mode**: the
Entity contract (`id`, `entity_types`, `claims`) is optional and no ontology
validation runs. Legacy Flat Mode publishes Navigation Indexes only. There is
no v1→v2 migration command — existing Knowledge Bases update their pages
directly (ADR-0021).

## Known ceilings (deliberate)

ADR-0021 accepts two ceilings explicitly:

1. **One Entity per page.** An Entity important enough to enter the reviewed
   Knowledge Graph has exactly one Compiled Page; there are no hidden entity
   manifests. Revisit only when meaningful entities repeatedly fail to justify
   a page.
2. **In-memory traversal.** Traversal loads the active version's accepted-edge
   adjacency into an in-memory `GraphState` (zero-index MessagePack cache or
   LanceDB projection) and never issues one storage query per hop. Revisit
   only when measured scale exceeds the design.

## Navigation Indexes (reserved derived artifacts)

The case-insensitive basename `index.md` is reserved in every Knowledge Base
directory for a **Navigation Index**: a derived guide to the Compiled Pages
beneath that directory. It is **not** a Compiled Page.

A Navigation Index declares its reserved role with a `lumio` marker:

```yaml
---
lumio:
  artifact: navigation-index
  version: 1
---
```

Publishing regenerates one root `index.md` — an exhaustive catalog of every
Compiled Page grouped by directory — and one `index.md` per directory
containing Compiled Pages. Each page entry carries the Canonical Page Title, a
portable relative Markdown link, and summary. Generated indexes are
deterministic (byte-identical for unchanged content), declare format version
1, and omit timestamps, tags, provenance, claims, and exchange-only metadata.

The Core SDK excludes valid marked Navigation Indexes from Compiled Page
loading, validation, retrieval, Evidence, and the canonical content
fingerprint. An `index.md` (or `INDEX.md`) without the valid marker is a
blocking validation error. Direct edits to a marked index are overwritten on
the next publish. See
[ADR-0007](../project/adr/0007-navigation-indexes-and-okf-exchange-profile.md).

## Checking a Knowledge Base

```bash
uv run lumio-wiki validate path/to/kb
```

Exit code `0` means valid; `1` means one or more issues were found, each
reported as `file: field: message`.

## Reserved published artifacts

A Published Version may carry marked Navigation and Hot Index artifacts beside
Compiled Pages. Each reserved basename is case-insensitive and must carry its
matching `lumio` marker; an unmarked or malformed collision is a blocking
validation error. Valid marked artifacts are excluded from Compiled Page
loading, validation, retrieval, Evidence, Claims, and the canonical content
fingerprint. Direct edits are overwritten on the next publish.

| Basename | Marker | Kind | Generated by |
|---|---|---|---|
| `index.md` | `artifact: navigation-index` | Navigation Index | Regenerated wholesale (root + per directory with Compiled Pages) |
| `hot.md` | `artifact: hot-index` | Hot Index | Regenerated wholesale from the Control File's pinned titles |

```yaml
---
lumio:
  artifact: navigation-index   # or hot-index
  version: 1
---
```

**Navigation Indexes** (`index.md`) were introduced in ADR-0007: an exhaustive
Karpathy-style root catalog plus shallow OKF-style per-directory guides,
deterministic (byte-identical for unchanged content), listing titles, portable
relative links, and summaries.

**Hot Index** (`hot.md`) is the Maintainer-pinned navigation surface. It lists
exactly the Compiled Pages whose Canonical Page Titles the Control File pins,
in pin order, and is regenerated on every publish/sync. It exists only in a
categorized Knowledge Base with at least one pin; when the last pin is removed,
publication prunes it. Hot Index ranking is Maintainer-curated only (ADR-0008).

**Legacy Activity Log** (`log.md`) is recognized only so older Published
Versions continue to load and fingerprint identically. A valid historical file
must carry `lumio.artifact: activity-log`; new publications do not generate or
append it. Unmarked or malformed `log.md` collisions remain blocking
(ADR-0022).
