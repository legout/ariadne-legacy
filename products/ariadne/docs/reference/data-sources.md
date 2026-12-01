# Data source reference

Ariadne reads from named entries in a `sources:` registry, usually `ariadne.yaml`. The source name is the stable alias used to address its tables; it need not match the database or file name.

## Supported source types

| `type` | Required field | Notes |
| --- | --- | --- |
| `sqlite` | `path` | SQLite database file. |
| `duckdb` | `path` | DuckDB database file or operator-trusted DuckDB catalog. |
| `csv` | `path` | CSV file; glob paths require an explicit `table`. |
| `json` | `path` | JSON file; glob paths require an explicit `table`. |
| `parquet` | `path` | Parquet file; glob paths require an explicit `table`. |
| `delta` | `path` | Delta Lake source. |
| `iceberg` | `path` | Iceberg source. |
| `ducklake` | `path` | DuckLake source. |
| `postgres` | `connection_env` | Name of an environment variable containing the DSN; credentials are not stored inline. |

Source names must be unique lowercase slugs. A glob is accepted only for CSV, JSON, and Parquet sources and must use one explicit table name for the glob result.

## Registry example

```yaml
sources:
  - name: shop
    type: sqlite
    path: data/shop.db

  - name: warehouse
    type: duckdb
    path: data/warehouse.duckdb

  - name: events
    type: parquet
    path: data/events/*.parquet
    table: events

  - name: finance
    type: postgres
    connection_env: ARIADNE_FINANCE_DSN
```

For PostgreSQL, set the DSN in the environment and put only its variable name in the registry:

```bash
export ARIADNE_FINANCE_DSN='postgresql://…'
```

When an admitted source's binding cannot be resolved (for example, its `connection_env` variable is unset) or now resolves to a different endpoint, the served release skips that source: reads of it refuse by name, and other sources keep answering. Limit: a source that resolves but is physically unavailable (a moved file or an offline server) still makes the query runtime fail at open, even when no query reads it.

Inline connection strings and URL credentials are rejected. Relative paths resolve according to the registry/project route; URI paths such as `https://` or `s3://` are not treated as current-directory-relative paths.

## Storage profiles

> Named storage profiles are available in Core 0.6.0. Appropriate DuckDB
> extensions and operator-supplied environment values are required. This is
> data-source access, separate from the local-only integrated knowledge binding.
> See [Multiple S3 storages](../how-to/multiple-s3-storages.md).

An optional top-level `storages:` block maps profile names to S3 declarations. Values are **environment-variable names**: the executing host process supplies the values, and only the profiles referenced by sources are ever resolved or installed.

| Field | Required | Default / contract |
| --- | --- | --- |
| `type` | yes | exactly `s3` |
| `access_key_id_env` | yes | environment-variable name holding the access key ID |
| `secret_access_key_env` | yes | environment-variable name holding the secret access key |
| `endpoint_url_env` | yes | variable holding an absolute `http(s)://` endpoint URL (host + optional port, root path only; no userinfo/query/fragment) |
| `region_env` | no | explicit `us-east-1` when omitted; if declared but unset/blank, setup refuses |
| `session_token_env` | no | if declared but unset/blank, setup refuses; no automatic token refresh |
| `url_style` | no | `path` (or `vhost`) |
| `scopes` | yes | nonempty list of unique literal `s3://bucket/` or directory-prefix URIs ending in `/`; no globs, credentials, query or dot-segment navigation |

A source selects a profile with `storage: <name>` — allowed for `csv`, `json`, `parquet`, `duckdb`, `delta`, `iceberg` and `ducklake` only (never SQLite/PostgreSQL). A profile-based `s3://` path must fall inside at least one scope of its selected profile, and used profiles must not declare intersecting scopes (equal or nested prefixes refuse). A profile-free direct S3 path that would fall under an installed profile's scope also refuses instead of silently inheriting its secret. A source with a local metadata/catalog path (for example a local DuckLake catalog or native DuckDB view catalog) may reference a profile for its remote backing data.

Profile identity is deterministic and credential-free: source digests include the complete referenced profile declaration (names and scopes, never values), while approvals, evidence and admitted records additionally bind the resolved **effective** endpoint/region/URL-style/scopes — so a changed endpoint needs its own human approval and fresh evidence, while key rotation does not. Temporary scoped secrets are created only inside the connection being set up, never in public plans or stored artifacts. See the [how-to](../how-to/multiple-s3-storages.md) for environment delivery, rotation/restart behavior and the human gates.

## Remote and native DuckDB paths

Remote-path support depends on the source type and DuckDB runtime configuration. Native DuckDB catalogs may use local files, HTTPS, or S3-compatible paths when the required extensions and runtime credentials are available. Remote catalogs are attached read-only.

A read-only attachment is not a sandbox, snapshot, or guarantee that a view is safe. It protects the catalog file from writes, but does not isolate filesystem/network access or freeze remote backing data. Ariadne does not repair publisher-supplied absolute paths or fully qualified URLs. See [How Ariadne works](../explanations/how-ariadne-works.md#source-access-is-not-metric-governance) for the authority distinction and [Docker MCP](../how-to/docker-mcp.md) for explicitly mounting external data.

## Data Contracts do not grant access

[Data Contracts](data-contracts.md) declare expected structure/quality separately
from `contract_bindings.yaml`, which selects an existing exact approved asset
and OSI dataset. A contract server address, variable or binding never registers
a source, supplies credentials, changes an endpoint or expands S3 scopes.
SQL-quality execution supports only an approved native DuckDB source, not every
source type above. Native DuckDB’s trusted-backing boundary is unchanged.

`discover` / `ariadne search` reads pinned admitted metadata without opening
sources. `list_datasets` / `ariadne datasets` still constructs the approved
live catalog, returns actual columns and retains ordinary admission/approval
refusals. Its matching contract annotation comes from the pinned snapshot and
adds no source read or second contract inspection; it is not a health check.

## Imported XLSX is a derived DuckDB source

XLSX is not a native runtime `type` and has no workbook query adapter. The optional
`ariadne-data[spreadsheets]` extra imports explicitly selected sheets into a private,
immutable DuckDB artifact; the resulting registry entry has `type: duckdb` and uses the
native read-only attachment path. CSV, JSON, and Parquet uploads continue to use their
existing native `csv`, `json`, and `parquet` handlers.

The importer reads stored cells and formula presence without executing macros, fetching
external links, or recalculating formulas. Formula and cached-value views are compared;
missing/error caches, external links, unsupported stored types, and incomplete conversion
are refused before activation. Cache freshness is **unknown**. Sheet, row, cell, header,
column-type, date-format, source-digest, and derived-artifact provenance is retained with
the private source state, not committed as workbook or DuckDB bytes in authored Git.

Input and conversion bounds are 25 MiB compressed input, 64 MiB expanded archive, 200,000
selected nonempty cells, and a 20-second worker deadline. Header/column normalization is
reported in conversion provenance. Units, currencies, row meanings, and joins are not
inferred. Excluding a problem cell or sheet requires a new explicit reviewed selection.

Source version plus sheet selection determines import idempotency. Explicit refresh creates
a new immutable derived artifact and native approval/admission candidate; it never overwrites
the currently admitted source. A failed refresh leaves prior data and knowledge active.
Conversion alone grants neither source/data access nor business approval.

## Document inputs are different

Documents supplied as authoring context are not query sources. Markdown and text are handled natively; the optional `ariadne-data[documents]` extra adds supported PDF, Office, and HTML converters for bounded Seed-Notes document parts. Documents are onboarded through Lumio's native intake (spec0035) — there is no separate ingest command or second Ariadne store. See the [CLI reference](cli.md#document-onboarding-and-static-validation).

## Query output limits

The optional `query:` section of `ariadne.yaml` tightens the host's query limits (`max_rows`, `response_bytes`, `mcp_response_bytes`, `execution_seconds`, and the cell limit). The row, cell and byte limits apply only when `query.output_budget_enabled: true` is set; the default is `false`, so results return complete and the numeric amounts are only validated. A non-boolean value is a configuration error. The execution deadline (`execution_seconds`, 20 s at most) applies only when `query.deadline_budget_enabled: true` is set (default `false`: no clock or watchdog runs, and the key is only validated); when on, one clock covers source setup, bind, audits and fetch, and interrupts the owned connection. The requested top-N ceilings (10,000 for a metric `limit`, 1,000 for a record `limit`, tightened by `max_rows`) apply only when `query.top_n_budget_enabled: true` is set (default `false`: any valid positive N is honoured, an omitted N keeps its default of 10 for records, and an enabled output budget still applies separately). The `data_signals` quality view (64 metrics, 64 assets, 128 reports and 64 KiB) is bounded only when `query.quality_view_budget_enabled: true` is set (default `false`: every metric, asset and report is returned; on, the former bounds apply and elided coverage is disclosed under `omitted` with `truncated: true`). The per-page `ariadne_quality` profile format limits stay enforced in both modes. All four switches must be booleans. Failure diagnostics stay bounded in both modes. The setting is read from the operator's `ariadne.yaml`, never from a request or draft.

## Validation rounds

Only with `authoring.validation_round_budget_enabled: true` in the operator's `ariadne.yaml` does a proposal get three bounded validation/repair rounds; a third failed round then stays `review_needed` and needs human resolution. The default is `false`: no round is counted, so an explicit repair may pass round three (never an implicit retry, and a passing validation is not an admission). A stored `review_needed` state still refuses validation and is never erased by the switch. The switch must be a boolean, is read only from the operator's `ariadne.yaml` (never a request or draft) and a candidate's own `authoring:` section is inert.

## Authoring document responses

Only with `authoring.document_response_budget_enabled: true` in the operator's `ariadne.yaml` does `authoring_inputs` refuse more than 16 documents per call. The default is `false`: any number may be requested, and each document still comes in stable numbered 20,000-character parts with its sha256 digest and an honest completeness flag, inside the permitted input roots. The switch must be a boolean and is read only from the operator's `ariadne.yaml` (never a request or draft).

## Profiling limits

The optional `profiling:` section of `ariadne.yaml` sets the host's work ceilings for agent-facing `inputs`, schema refresh, `ariadne approve` live checks and `ariadne profile`: `execution_seconds` (20 s), `sample_rows` (1,000, for an explicit requested sample only) and `response_bytes` (64 KiB, the complete serialized profile). They apply only when `profiling.work_budget_enabled: true` is set; the default is `false`, so no clock, row ceiling or byte ceiling runs, an explicit `sample_rows` of any size is honoured, an omitted one still profiles every row, and the numeric keys are only validated. When on, a request may lower but not raise the ceilings. The switch must be a boolean, is read only from the operator's `ariadne.yaml` (never a request or draft) and a candidate's own `profiling:` section is inert.
