"""Read-only MCP server (PRD-0007).

``lumio-wiki mcp <location>`` serves ONE Knowledge Base Location — a local
path or an ``s3://`` object-store URI — over MCP stdio through the official
``mcp`` SDK's high-level server API. Every tool call resolves a fresh
immutable Snapshot through :func:`lumio_wiki.location.open_knowledge_base`;
tools are pure reads and never write Knowledge Base content.

The v1 tool surface is the contract table in ``project/plans/06-mcp-server.md``:
``search``, ``page``, ``related``, ``paths``, ``hot``, ``index``, ``health``,
and ``status``. Retrieval tools project Snapshot/CLI behavior verbatim
(``search_pages``, ``lookup_by_title``/``lookup_by_alias``, ``related_pages``,
``shortest_path``, ``generate_hot_index``, ``generate_navigation_indexes``);
diagnostics derive only from in-memory Snapshot data — never
``KnowledgeBase.health_report()`` (its filesystem revalidation is invalid for
S3 Snapshots) and never a derived-index directory or graph materialization.

The SDK lives behind the optional ``[mcp]`` extra and is imported lazily here,
so importing ``lumio-wiki`` never pulls it in; a missing installation produces
the exact install command instead of a bare ``ModuleNotFoundError``.

SDK API name note: ``mcp`` 2.x renamed the high-level ``FastMCP`` class to
``MCPServer`` (``mcp.server.mcpserver``) with the decorator API unchanged.
Plan 06's ``mcp.server.fastmcp`` module path was stale at approval time; the
lane decision (2026-09-15, M1) floors the dependency at the current stable
2.x and uses ``MCPServer``. Tool names, arguments, results, stdio transport,
and ``[mcp]`` packaging are unchanged.
"""

from pathlib import Path
from typing import Annotated, Any, Literal

import msgspec

from lumio_wiki.embeddings import Embedder
from lumio_wiki.entity_resolution import entity_candidates as resolve_entity_candidates
from lumio_wiki.knowledge_base import (
    DEFAULT_GRAPH_MAX_DEPTH,
    DEFAULT_GRAPH_MAX_RESULTS,
    NAV_INDEX_BASENAME,
    KnowledgeBaseError,
    _health_report,
    generate_hot_index,
    generate_navigation_indexes,
)
from lumio_wiki.location import (
    FILESYSTEM_LOCATION_KIND,
    LOCAL_PUBLISHED_LOCATION_KIND,
    KnowledgeBaseLocation,
    KnowledgeBaseSnapshot,
    open_knowledge_base,
)
from lumio_wiki.records import EntityPolicy, EntityQueryVector
from lumio_wiki.s3_location import S3Location

__all__ = [
    "build_server",
    "health_rows",
    "hot_rows",
    "index_rows",
    "page_rows",
    "path_rows",
    "related_rows",
    "run_server",
    "search_rows",
    "status_rows",
]

GraphScope = Literal["canonical", "discovery"]
GraphDirection = Literal["outgoing", "incoming", "both"]
Projection = Literal["graph_context"]


def _import_server() -> Any:
    """Import and return the SDK server class, or raise the missing-extra error.

    Mirrors the ``[s3]`` extra's guard in ``s3_location._require_obstore``:
    the caller gets the exact install command, never a raw import traceback.
    """
    try:
        from mcp.server.mcpserver import MCPServer
    except ImportError as exc:
        raise KnowledgeBaseError(
            "the MCP server requires the optional '[mcp]' extra; "
            "install it with:\n  pip install 'lumio-wiki[mcp]'"
        ) from exc
    return MCPServer


# ---------------------------------------------------------------------------
# The v1 tool projections. Each takes one Snapshot and returns the exact
# JSON shape from the contract table; the registered tools resolve a fresh
# Snapshot per call and delegate here.
# ---------------------------------------------------------------------------


def search_rows(snapshot: KnowledgeBaseSnapshot, query: str, limit: int = 20) -> dict[str, Any]:
    """Answer the v1 ``search`` contract from one Snapshot.

    Returns ``{"results": [{"title", "path", "passage"}]}`` — the citation
    data the guardrails require. ``passage`` is the deterministic matched
    excerpt from ``Snapshot.search_pages``; ``limit`` is forwarded unchanged.
    """
    results = snapshot.search_pages(query, limit=limit)
    return {
        "results": [
            {"title": result.page.title, "path": result.page.path, "passage": result.snippet}
            for result in results
        ]
    }


def page_rows(snapshot: KnowledgeBaseSnapshot, title: str) -> dict[str, Any]:
    """Answer the v1 ``page`` contract: canonical lookup, then alias fallback.

    Mirrors the CLI's plain ``page`` output for one page (the first match of
    ``lookup_by_title`` / ``lookup_by_alias``); an unknown title is the honest
    ``{"found": false}``, never an error.
    """
    pages = snapshot.lookup_by_title(title)
    if not pages:
        pages = snapshot.lookup_by_alias(title)
    if not pages:
        return {"found": False}
    page = pages[0]
    return {
        "found": True,
        "title": page.title,
        "path": page.path,
        "summary": page.summary,
        "markdown": page.body,
    }


def related_rows(
    snapshot: KnowledgeBaseSnapshot,
    title: str,
    *,
    relationship_type: str | None = None,
    depth: int = 1,
    scope: str = "canonical",
    direction: str = "outgoing",
    max_edges: int | None = None,
    max_results: int = DEFAULT_GRAPH_MAX_RESULTS,
) -> dict[str, Any]:
    """Answer the v1 ``related`` contract: sorted title rows plus the echo.

    Forwards the CLI's ``related`` arguments to ``Snapshot.related_pages``
    unchanged; the CLI's Entity-ID suffixes are display only and are not data.
    """
    titles = snapshot.related_pages(
        title,
        direction=direction,
        scope=scope,
        relationship_type=relationship_type,
        max_depth=depth,
        max_edges=max_edges,
        max_results=max_results,
    )
    return {"results": sorted(titles), "scope": scope, "direction": direction}


def path_rows(
    snapshot: KnowledgeBaseSnapshot,
    source: str,
    target: str,
    *,
    scope: str = "canonical",
    direction: str = "outgoing",
    max_depth: int = DEFAULT_GRAPH_MAX_DEPTH,
    max_edges: int | None = None,
) -> dict[str, Any]:
    """Answer the v1 ``paths`` contract from ``Snapshot.shortest_path``.

    Both the found and not-found shapes echo the requested scope/direction;
    a missing path is ``{"found": false, ...}``, never an error.
    """
    path = snapshot.shortest_path(
        source,
        target,
        direction=direction,
        scope=scope,
        max_depth=max_depth,
        max_edges=max_edges,
    )
    if path is None:
        return {"found": False, "scope": scope, "direction": direction}
    return {"found": True, "path": list(path), "scope": scope, "direction": direction}


def hot_rows(snapshot: KnowledgeBaseSnapshot) -> dict[str, Any]:
    """Answer the v1 ``hot`` contract: the in-memory Hot Index.

    ``generate_hot_index`` returns ``None`` when no pins are configured; that
    is the honest ``{"markdown": null}``, never an error.
    """
    knowledge_base = snapshot.knowledge_base
    return {"markdown": generate_hot_index(knowledge_base.control, knowledge_base.pages)}


def index_rows(snapshot: KnowledgeBaseSnapshot) -> dict[str, Any]:
    """Answer the v1 ``index`` contract: the ROOT Navigation Index only.

    The root ``index.md`` entry of ``generate_navigation_indexes`` — the
    ``lumio-wiki index`` default view — not the per-directory set.
    """
    indexes = generate_navigation_indexes(snapshot.pages)
    return {"markdown": indexes[NAV_INDEX_BASENAME]}


def _graph_disclosure(snapshot: KnowledgeBaseSnapshot) -> tuple[dict[str, Any], bool, str | None]:
    """Return ``(graph, derived_available, derived_kind)`` without writing.

    Filesystem Locations probe the derived index directory only after it is
    known to exist, then use the read-only ``graph_health``; a materialized,
    fresh artifact is ``source: "derived"``, everything else honestly reports
    ``source: "zero-index"`` with the actual state. S3 Locations use the
    read-only ``graph_state_with_source`` seam. Nothing here creates a
    derived-index directory or materializes a graph artifact.
    """
    location = snapshot.location
    if isinstance(location, S3Location):  # narrowing: the S3-only read seam
        state, source_label, note = location.graph_state_with_source(snapshot)
        if source_label == "published artifact":
            graph = {
                "materialized": True,
                "fresh": True,
                "edges": state.edge_count,
                "source": "derived",
                "disclosure": "published graph artifact (manifest digest-verified)",
            }
        else:
            graph = {
                "materialized": False,
                "fresh": None,
                "edges": state.edge_count,
                "source": "zero-index",
                "disclosure": note or "graph derived in memory",
            }
        descriptor = snapshot.remote_derived_index
        return graph, descriptor is not None, "remote-lancedb" if descriptor else None

    from lumio_wiki.cli import default_index_dir

    # A published version's graph lives in its own immutable ``derived/``.
    derived_dir = (
        snapshot.root / "derived"
        if snapshot.location.kind == LOCAL_PUBLISHED_LOCATION_KIND
        else default_index_dir(snapshot.root)
    )
    if derived_dir.is_dir():
        report = snapshot.knowledge_base.graph_health(derived_dir)
        if report.materialized and report.graph_fresh:
            graph = {
                "materialized": True,
                "fresh": True,
                "edges": report.edge_count,
                "source": "derived",
                "disclosure": "graph artifact is materialized and fresh",
            }
        else:
            state = "stale" if report.materialized else "missing"
            graph = {
                "materialized": report.materialized,
                "fresh": report.graph_fresh,
                "edges": report.edge_count,
                "source": "zero-index",
                "disclosure": f"graph artifact is {state}; serving from the in-memory graph",
            }
        return graph, True, "filesystem"
    return (
        {
            "materialized": False,
            "fresh": None,
            "edges": None,
            "source": "zero-index",
            "disclosure": "no derived index directory",
        },
        False,
        None,
    )


def health_rows(snapshot: KnowledgeBaseSnapshot) -> dict[str, Any]:
    """Answer the v1 health contract from Snapshot data, never live validation."""
    knowledge_base = snapshot.knowledge_base
    report = snapshot.validation_report
    health = _health_report(knowledge_base.pages, report)
    graph, derived_available, derived_kind = _graph_disclosure(snapshot)
    return {
        "valid": report.is_valid,
        "pages": len(knowledge_base.pages),
        "issues": len(report.issues),
        "broken_relationships": health.broken_relationships,
        "unknown_relationship_types": health.unknown_relationship_types,
        "invalid_fields": health.invalid_fields,
        "duplicate_aliases": health.duplicate_aliases,
        "missing_summaries": health.missing_summaries,
        "graph": graph,
        "derived_index": {"available": derived_available, "kind": derived_kind},
    }


def _installed_extras() -> list[str]:
    """Installed optional extras, detected exactly like ``lumio-wiki doctor``."""
    from lumio_wiki.cli import _detect_module

    extras = []
    if all(_detect_module(module) for module in ("liteparse", "markitdown", "anydoc")):
        extras.append("documents")
    if _detect_module("openai"):
        extras.append("llm")
    if _detect_module("obstore"):
        extras.append("s3")
    if _detect_module("lancedb"):
        extras.append("lancedb")
    return extras


def status_rows(snapshot: KnowledgeBaseSnapshot) -> dict[str, Any]:
    """Answer the v1 ``status`` contract from one Snapshot.

    ``retrieval`` is ``"zero-index"`` unconditionally: the server binds no
    remote retrieval adapter; a remote derived index is disclosed separately.
    """
    return {
        # v1 contract (plan 06): only ``filesystem`` or ``s3``.
        "location": {
            "kind": (
                FILESYSTEM_LOCATION_KIND
                if snapshot.location.kind == LOCAL_PUBLISHED_LOCATION_KIND
                else snapshot.location.kind
            )
        },
        "fingerprint": snapshot.fingerprint.digest,
        "pages": len(snapshot.pages),
        "valid": snapshot.validation_report.is_valid,
        "retrieval": "zero-index",
        "remote_derived_index": {"available": snapshot.remote_derived_index is not None},
        "extras": _installed_extras(),
    }


# ---------------------------------------------------------------------------
# Server assembly.
# ---------------------------------------------------------------------------


def _tool_error(message: str) -> Exception:
    """A bounded, credential-free MCP tool error (``isError``), never a traceback."""
    from mcp.server.mcpserver.exceptions import ToolError

    return ToolError(message)


def _typed_snapshot(
    location: KnowledgeBaseLocation,
    startup: tuple[str, str] | None,
    projection: str | None,
    published_version: str | None,
) -> KnowledgeBaseSnapshot | None:
    """The one fresh Snapshot for a typed call, or ``None`` for the untyped v1 form.

    The typed form needs the operator's startup pin (version and content fingerprint)
    and the caller's matching version: an equality check, never a selector.
    """
    if projection is None and published_version is None:
        return None
    if projection != "graph_context" or published_version is None:
        raise _tool_error(
            "the typed projection needs projection='graph_context' and published_version together"
        )
    if startup is None:
        raise _tool_error(
            "typed Graph Context needs a server started with --published-version on a "
            "published or S3 location"
        )
    return _pinned_snapshot(location, startup, published_version)


def _pinned_snapshot(
    location: KnowledgeBaseLocation, startup: tuple[str, str], published_version: str
) -> KnowledgeBaseSnapshot:
    if published_version != startup[0]:
        raise _tool_error("published_version does not match this server's pinned version")
    try:
        snapshot = _fresh_typed_snapshot(location)
    except (KnowledgeBaseError, OSError) as exc:
        raise _tool_error("the pinned Published Version is unavailable or invalid") from exc
    if (snapshot.published_version, snapshot.fingerprint.digest) != startup:
        raise _tool_error(
            "the pinned Published Version no longer matches the content validated at startup"
        )
    return snapshot


def _fresh_typed_snapshot(location: KnowledgeBaseLocation) -> KnowledgeBaseSnapshot:
    if isinstance(location, S3Location):
        # Typed calls must revalidate stored bytes, even when the version label is unchanged.
        location = S3Location(
            location.store, location.prefix, version=location.version, max_cached_versions=0
        )
    snapshot = open_knowledge_base(location)
    _reject_invalid_snapshot(snapshot)
    return snapshot


def _startup_pin(
    location: KnowledgeBaseLocation, snapshot: KnowledgeBaseSnapshot | None
) -> tuple[str, str] | None:
    """The operator's explicit pin: a pinned published/S3 location and its fingerprint."""
    if location.kind == FILESYSTEM_LOCATION_KIND or getattr(location, "version", None) is None:
        return None
    if snapshot is None:
        snapshot = _fresh_typed_snapshot(location)
    if snapshot.published_version is None:
        return None
    return snapshot.published_version, snapshot.fingerprint.digest


def typed_related_rows(snapshot: KnowledgeBaseSnapshot, title: str, **options: Any) -> dict:
    """``related`` plus the typed ``graph_context`` and ``evidence`` from one Snapshot."""
    from lumio_wiki.graph_context import project, resolve_seed

    result, titles = project(
        snapshot,
        [resolve_seed(snapshot.knowledge_base, title)],
        mode="local",
        **options,
    )
    return {
        "results": titles,
        "scope": options["scope"],
        "direction": options["direction"],
        **msgspec.to_builtins(result),
    }


def typed_path_rows(
    snapshot: KnowledgeBaseSnapshot, source: str, target: str, **options: Any
) -> dict:
    """``paths`` plus the typed ``graph_context`` and ``evidence`` from one Snapshot."""
    from lumio_wiki.graph_context import project, resolve_seed

    kb = snapshot.knowledge_base
    result, path = project(
        snapshot, [resolve_seed(kb, source), resolve_seed(kb, target)], mode="path", **options
    )
    rows: dict[str, Any] = {"found": path is not None}
    if path is not None:
        rows["path"] = path
    rows.update(scope=options["scope"], direction=options["direction"])
    return {**rows, **msgspec.to_builtins(result)}


def build_server(
    location: KnowledgeBaseLocation,
    *,
    startup: KnowledgeBaseSnapshot | None = None,
    report_store: Path | None = None,
    entity_store: Path | None = None,
    entity_policy: EntityPolicy | None = None,
    entity_embedder: Embedder | None = None,
) -> Any:
    """Build the stdio MCP server bound to ONE Knowledge Base Location.

    A pinned published or S3 location retains its validated startup version and
    fingerprint for the typed ``related``/``paths`` projection.
    """
    server_factory = _import_server()
    server = server_factory("lumio-wiki")
    if (report_store is not None or entity_store is not None) and startup is None:
        startup = _fresh_typed_snapshot(location)
    pin = _startup_pin(location, startup)
    if report_store is not None:
        if pin is None or startup is None or not startup.namespace:
            raise KnowledgeBaseError(
                "--report-store needs --published-version on a named Published Version"
            )
        _register_report_tool(server, location, pin, startup.namespace, report_store)
    if entity_store is not None:
        if pin is None or startup is None:
            raise KnowledgeBaseError(
                "--entity-store needs --published-version on a Published Version"
            )
        _register_entity_tool(
            server, location, pin, startup.namespace, entity_store, entity_policy, entity_embedder
        )

    @server.tool()
    def search(query: str, limit: int = 20) -> dict[str, Any]:
        """Search the Knowledge Base; returns title/path/passage rows."""
        return search_rows(open_knowledge_base(location), query, limit=limit)

    @server.tool()
    def page(title: str) -> dict[str, Any]:
        """Read one Compiled Page by Canonical Page Title (or alias)."""
        return page_rows(open_knowledge_base(location), title)

    @server.tool()
    def related(
        title: str,
        relationship_type: str | None = None,
        depth: int = 1,
        scope: GraphScope = "canonical",
        direction: GraphDirection = "outgoing",
        max_edges: int | None = None,
        max_results: int = DEFAULT_GRAPH_MAX_RESULTS,
        projection: Projection | None = None,
        published_version: str | None = None,
    ) -> dict[str, Any]:
        """List pages related to a title; sorted rows with scope/direction.

        ``projection="graph_context"`` with the server's pinned ``published_version``
        adds the typed Graph Context and exact anchor Evidence.
        """
        typed = _typed_snapshot(location, pin, projection, published_version)
        if typed is not None:
            return typed_related_rows(
                typed,
                title,
                scope=scope,
                direction=direction,
                max_depth=depth,
                max_edges=max_edges,
                max_results=max_results,
                relationship_type=relationship_type,
            )
        return related_rows(
            open_knowledge_base(location),
            title,
            relationship_type=relationship_type,
            depth=depth,
            scope=scope,
            direction=direction,
            max_edges=max_edges,
            max_results=max_results,
        )

    @server.tool()
    def paths(
        source: str,
        target: str,
        scope: GraphScope = "canonical",
        direction: GraphDirection = "outgoing",
        max_depth: int = DEFAULT_GRAPH_MAX_DEPTH,
        max_edges: int | None = None,
        projection: Projection | None = None,
        published_version: str | None = None,
    ) -> dict[str, Any]:
        """Find the shortest directed path between two titles.

        ``projection="graph_context"`` with the server's pinned ``published_version``
        adds the typed Graph Context and exact anchor Evidence.
        """
        typed = _typed_snapshot(location, pin, projection, published_version)
        if typed is not None:
            return typed_path_rows(
                typed,
                source,
                target,
                scope=scope,
                direction=direction,
                max_depth=max_depth,
                max_edges=max_edges,
            )
        return path_rows(
            open_knowledge_base(location),
            source,
            target,
            scope=scope,
            direction=direction,
            max_depth=max_depth,
            max_edges=max_edges,
        )

    @server.tool()
    def hot() -> dict[str, Any]:
        """Read the Maintainer-pinned Hot Index (null when no pins exist)."""
        return hot_rows(open_knowledge_base(location))

    @server.tool()
    def index() -> dict[str, Any]:
        """Read the root Navigation Index (the full page catalog)."""
        return index_rows(open_knowledge_base(location))

    @server.tool()
    def health() -> dict[str, Any]:
        """Report validation, page, and graph state. Read-only; writes nothing."""
        return health_rows(open_knowledge_base(location))

    @server.tool()
    def status() -> dict[str, Any]:
        """Report the bound Location, fingerprint, and retrieval state."""
        return status_rows(open_knowledge_base(location))

    return server


def _register_report_tool(server, location, pin, namespace, store):
    from lumio_wiki.community_reports import read_report as read_exact_report

    @server.tool()
    def read_report(
        report_set_id: str,
        report_id: str,
        section_id: str,
        published_version: str,
        bounds: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Read an exact generated-unverified report on the operator's pinned version."""
        snapshot = _pinned_snapshot(location, pin, published_version)
        if snapshot.namespace != namespace:
            raise _tool_error("the pinned publication namespace no longer matches startup")
        try:
            return read_exact_report(
                snapshot,
                store=store,
                report_set_id=report_set_id,
                report_id=report_id,
                section_id=section_id,
                bounds=bounds,
            )
        except (ValueError, KnowledgeBaseError, OSError) as exc:
            raise _tool_error("artifact_unavailable: exact authorized report unavailable") from exc


def _register_entity_tool(
    server: Any,
    location: KnowledgeBaseLocation,
    pin: tuple[str, str],
    namespace: str,
    store: Path,
    policy: EntityPolicy | None,
    embedder: Embedder | None,
) -> None:
    from pydantic import WithJsonSchema

    schema = msgspec.json.schema(EntityQueryVector)
    definitions = schema.pop("$defs")

    def inline_refs(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return inline_refs(definitions[node["$ref"].removeprefix("#/$defs/")])
            return {key: inline_refs(value) for key, value in node.items()}
        if isinstance(node, list):
            return [inline_refs(value) for value in node]
        return node

    # FastMCP builds the enclosing schema; keep msgspec as the vector validator.
    vector_schema = WithJsonSchema(inline_refs(schema))

    @server.tool()
    def entity_candidates(
        published_version: str,
        text: str | None = None,
        mode: Literal["lexical", "semantic"] = "lexical",
        query_vector: Annotated[dict[str, Any], vector_schema] | None = None,
        critical: bool = True,
        limit: int = 5,
    ) -> dict[str, Any]:
        """Resolve Entity candidates on this pinned version. Does not prepare or modify a store.

        On projection unavailability ask an operator to prepare the scoped store.
        For encoder/identity errors configure the optional local extra and a compatible
        policy, or supply a compatible query-role vector when the policy allows semantics.
        """
        snapshot = _pinned_snapshot(location, pin, published_version)
        if snapshot.namespace != namespace:
            raise _tool_error("the pinned publication namespace no longer matches startup")
        try:
            supplied = (
                msgspec.convert(query_vector, EntityQueryVector)
                if query_vector is not None
                else None
            )
            result = resolve_entity_candidates(
                snapshot,
                text,
                store=store,
                mode=mode,
                query_vector=supplied,
                policy=policy,
                embedder=embedder,
                critical=critical,
                limit=limit,
            )
        except ValueError as exc:
            raise _tool_error(str(exc)) from exc
        return msgspec.to_builtins(result)


def _reject_invalid_snapshot(snapshot: KnowledgeBaseSnapshot) -> None:
    """Refuse to serve a Snapshot whose validation report has errors."""
    if not snapshot.validation_report.is_valid:
        raise KnowledgeBaseError(
            "the Knowledge Base is invalid; run 'lumio-wiki validate' and fix "
            "the reported errors before serving it"
        )


def run_server(
    argument: str,
    published_version: str | None = None,
    *,
    report_store: Path | None = None,
    entity_store: Path | None = None,
    entity_policy_path: Path | None = None,
) -> int:
    """Bind ONE Knowledge Base Location, prove it resolves, serve MCP over stdio.

    Filesystem arguments construct a :class:`FilesystemLocation`; ``s3://``
    arguments reuse the CLI's existing resolver (``_resolve_s3_snapshot``,
    which applies the env config and the redacting URI parser) and resolve
    once up front — so invalid paths, unloadable or invalid Knowledge Bases,
    and missing credentials fail with bounded, credential-free errors before
    the server starts, and the supplied URI is never echoed.
    """
    from lumio_wiki.cli import (
        CliError,
        _checked_pin,
        _is_local_published_layout,
        _is_object_store_uri,
        _resolve_s3_snapshot,
    )
    from lumio_wiki.entity_resolution import _entity_query_settings
    from lumio_wiki.location import FilesystemLocation, PublishedFilesystemLocation

    published_version = _checked_pin(published_version)
    if entity_store is not None and published_version is None:
        raise CliError("--entity-store needs --published-version on a Published Version")
    if entity_policy_path is not None and entity_store is None:
        raise CliError("--entity-policy requires --entity-store for the MCP server")
    entity_policy, entity_embedder = _entity_query_settings(entity_policy_path)
    if _is_object_store_uri(argument):
        # One construction + resolution; failures carry the redacted location.
        snapshot = _resolve_s3_snapshot(argument, version=published_version)
        location = snapshot.location
    elif _is_local_published_layout(argument):
        location = PublishedFilesystemLocation(argument, version=published_version)
        snapshot = open_knowledge_base(location)
    else:
        if published_version is not None:
            raise CliError(
                "--published-version is available only for an S3 Knowledge Base "
                "or a local publication root"
            )
        location = FilesystemLocation(argument)
        snapshot = open_knowledge_base(location)
    _reject_invalid_snapshot(snapshot)
    if entity_store is not None:
        server = build_server(
            location,
            startup=snapshot,
            report_store=report_store,
            entity_store=entity_store,
            entity_policy=entity_policy,
            entity_embedder=entity_embedder,
        )
    elif report_store is not None:
        server = build_server(location, startup=snapshot, report_store=report_store)
    elif published_version is not None:
        server = build_server(location, startup=snapshot)
    else:
        server = build_server(location)
    server.run()  # stdio is the SDK default transport
    return 0
