"""Typed Graph Context over one resolved, authorized Published Snapshot (spec 0012 §6).

The record is derived in memory from the pages of the view it is given: accepted
entity-to-entity Claims and discovery links stay distinct edges, accepted literal
Claims are node attributes, and Claim Evidence anchors resolve to exact spans of the
subject's own Compiled Page. Passage text appears only in ordinary ``RetrievalResult``
rows; the graph record carries locators. A path is never Evidence.
"""

from __future__ import annotations

import heapq
from collections import deque
from collections.abc import Iterator, Sequence
from typing import TYPE_CHECKING, Any

import msgspec

from lumio_wiki.evidence import markdown_section_ranges, retrieval_result_from_evidence
from lumio_wiki.knowledge_base import (
    DEFAULT_GRAPH_MAX_DEPTH,
    DEFAULT_GRAPH_MAX_RESULTS,
    GRAPH_DIRECTION_INCOMING,
    GRAPH_DIRECTION_OUTGOING,
    GRAPH_SCOPE_CANONICAL,
    GRAPH_SCOPE_DISCOVERY,
    KnowledgeBase,
    KnowledgeBaseError,
    _graph_limit,
    _require_graph_direction,
    _require_graph_scope,
    _require_non_negative_limit,
)
from lumio_wiki.records import (
    CLAIM_STATUS_ACCEPTED,
    GRAPH_EDGE_ORIGIN_CLAIM,
    ClaimEvidence,
    CompiledPage,
    Evidence,
    GraphEdge,
    RetrievalResult,
    RetrievalTrace,
    TraceStage,
)

if TYPE_CHECKING:
    from lumio_wiki.location import KnowledgeBaseSnapshot

__all__ = ["GraphContext", "GraphContextResult", "PassageReadback", "render_graph_context"]

GRAPH_CONTEXT_PROJECTION = "graph_context"
FRESHNESS = "from-pinned-pages"
_MODES = ("local", "path")


class GraphContext(msgspec.Struct, frozen=True):
    """Typed graph structure for one request; navigation, never Evidence."""

    published_version: str | None
    visible_set: str | None
    mode: str
    seed_ids: list[str]
    scope: str
    direction: str
    relationship_type: str | None
    bounds: dict[str, Any]
    freshness: str
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    paths: list[list[str]]
    omitted: list[dict[str, Any]]


class GraphContextResult(msgspec.Struct, frozen=True):
    """A Graph Context and the exact Compiled Page Evidence of its anchors."""

    graph_context: GraphContext
    evidence: list[RetrievalResult]


class PassageReadback(msgspec.Struct, frozen=True, omit_defaults=True):
    """One explicit ``read_passage`` result; ``budget`` only when the request budget is on."""

    key: str
    read_key: str
    published_version: str | None
    visible_set: str | None
    status: str
    reason: str
    evidence: list[RetrievalResult]
    budget: dict[str, Any] | None = None
    locator: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Exact anchor spans.
# ---------------------------------------------------------------------------


def _anchor_range(page: CompiledPage, anchor: ClaimEvidence) -> tuple[int, int] | None:
    """Resolve file coordinates without materializing the passage."""
    lines = page.body.splitlines()
    start = end = None
    if anchor.line_start is not None or anchor.line_end is not None:
        start = anchor.line_start if anchor.line_start is not None else anchor.line_end
        end = anchor.line_end if anchor.line_end is not None else start
        if start is None or end is None or not 1 <= start <= end <= len(lines):
            return None
    if anchor.section is not None:
        sections = [
            (first, last)
            for name, first, last in markdown_section_ranges(lines)
            if name == anchor.section
        ]
        if start is None or end is None:
            if len(sections) != 1:
                return None
            start, end = sections[0]
        else:
            lo, hi = start, end
            if len([1 for first, last in sections if first <= lo and hi <= last]) != 1:
                return None
    if start is None or end is None:
        return None
    first = page.body_start_line + start - 1
    return first, page.body_start_line + end - 1


def span_evidence(
    page: CompiledPage, line_start: int, line_end: int, section: str | None
) -> Evidence | None:
    """Evidence for file lines ``line_start..line_end`` of ``page``'s body."""
    lines = page.body.splitlines(keepends=True)
    first, last = line_start - page.body_start_line, line_end - page.body_start_line
    if first < 0 or last < first or last >= len(lines):
        return None
    # Keep authored separators inside the range, but not after its final line.
    text = "".join(lines[first:last]) + lines[last].splitlines()[0]
    if not text.strip():
        return None
    return Evidence(
        id=_span_id(page, line_start, line_end),
        source_type="compiled_markdown",
        page_path=page.path,
        page_title=page.title,
        section_title=section,
        line_start=line_start,
        line_end=line_end,
        text=text,
    )


def anchor_row(page: CompiledPage, evidence: Evidence) -> RetrievalResult:
    """A citation-ready row for one exact anchor span on its owning page."""
    stage = TraceStage(
        name="graph-context",
        detail="exact accepted-Claim Evidence anchor on the owning Compiled Page",
    )
    return retrieval_result_from_evidence(
        evidence,
        source=page.sources[0].id if page.sources else None,
        score=1.0,
        reason="claim evidence anchor",
        trace=RetrievalTrace(stages=[stage], candidates_seen=1, results_returned=1),
    )


# ---------------------------------------------------------------------------
# Traversal.
# ---------------------------------------------------------------------------


def _span_id(page: CompiledPage, start: int, end: int) -> str:
    return f"{page.path}#L{start}-{end}"


class _Unit(msgspec.Struct):
    id: str
    page: CompiledPage
    line_start: int
    line_end: int
    section: str | None
    anchors: list[tuple[str, dict[str, Any]]]

    def materialize(self) -> Evidence | None:
        return span_evidence(self.page, self.line_start, self.line_end, self.section)

    def set_delivery(self, status: str) -> None:
        for _, anchor in self.anchors:
            anchor["delivery"] = status

    def omit_unavailable(self, omissions: list[dict[str, Any]]) -> None:
        for claim_id, anchor in self.anchors:
            anchor["delivery"] = "omitted"
            anchor["evidence_id"] = None
            omissions.append({"reason": "anchor_unavailable", "claim_id": claim_id})


class GraphBuilder:
    """Collect typed structure during the walks themselves (no second traversal)."""

    def __init__(
        self,
        kb: KnowledgeBase,
        *,
        mode: str,
        scope: str,
        direction: str,
        max_depth: int,
        max_edges: int | None,
        max_results: int | None = None,
        relationship_type: str | None = None,
    ) -> None:
        _require_graph_scope(scope)
        _require_graph_direction(direction)
        for name, value in (
            ("max_depth", max_depth),
            ("max_edges", max_edges),
            ("max_results", max_results),
        ):
            _require_non_negative_limit(name, value)
        self.kb, self.mode = kb, mode
        self.scope, self.direction = scope, direction
        self.relationship_type = relationship_type
        self.max_depth, self.max_results = max_depth, max_results
        self.requested_edges = max_edges
        self.max_edges = _graph_limit(max_edges)
        self.index = kb._knowledge_index()
        self.seed_keys: list[str] = []
        self.hops: dict[str, int | None] = {}
        self.edges: list[dict[str, Any]] = []
        self._edge_ids: set[tuple[Any, ...]] = set()
        self.paths: list[list[str]] = []
        self.omitted: list[dict[str, Any]] = []
        self._expanded = 0

    # -- graph keys ---------------------------------------------------------

    def page(self, key: str) -> CompiledPage | None:
        page = self.index.by_entity_id.get(key)
        if page is None:
            pages = self.index.by_title.get(key) or []
            page = pages[0] if len(pages) == 1 else None
        return page

    def node_key(self, key: str) -> str:
        page = self.page(key)
        if page is None or page.id:
            return key
        return f"page:{page.path}"  # a reached legacy page has no Entity ID

    def title(self, key: str) -> str:
        return self.index.title_by_graph_key.get(key, key)

    def _neighbors(self, key: str) -> Iterator[tuple[GraphEdge, bool]]:
        if self.scope == GRAPH_SCOPE_DISCOVERY:
            outgoing, incoming = self.index.discovery_adjacency, self.index.discovery_incoming
        else:
            outgoing, incoming = self.index.adjacency, self.index.incoming
        forward = ((edge, False) for edge in outgoing.get(key, ()))
        backward = ((edge, True) for edge in incoming.get(key, ()))
        if self.direction == GRAPH_DIRECTION_OUTGOING:
            return forward
        if self.direction == GRAPH_DIRECTION_INCOMING:
            return backward
        return heapq.merge(forward, backward, key=lambda item: item[0].sort_key)

    def _eligible(self, current: str, edge: GraphEdge) -> bool:
        if self.relationship_type is not None and edge.predicate != self.relationship_type:
            return False
        return edge.endpoint != current and edge.endpoint in self.index.title_by_graph_key

    def _spend(self) -> bool:
        """Debit one inspected eligible edge; ``False`` once the ceiling is passed."""
        if self.max_edges is None:
            return True
        self._expanded += 1
        if self._expanded > self.max_edges:
            if {"reason": "edge_limit"} not in self.omitted:
                self.omitted.append({"reason": "edge_limit"})
            return False
        return True

    def _record(self, current: str, edge: GraphEdge, reversed_: bool) -> None:
        source, target = (edge.endpoint, current) if reversed_ else (current, edge.endpoint)
        identity = (source, target, edge.origin, edge.claim_id, edge.source_path, edge.line_start)
        if identity in self._edge_ids:
            return
        self._edge_ids.add(identity)
        entry: dict[str, Any] = {"from": self.node_key(source), "to": self.node_key(target)}
        if edge.origin == GRAPH_EDGE_ORIGIN_CLAIM:
            entry.update(origin="claim", claim_id=edge.claim_id, predicate=edge.predicate)
            entry["_subject"] = source
        else:
            entry.update(
                origin="extracted-reference",
                role="navigation-only",
                source_path=edge.source_path,
                line_start=edge.line_start,
                line_end=edge.line_end,
                extractor_version=edge.extractor_version,
            )
        self.edges.append(entry)

    def walk_local(self, seed: str) -> list[str]:
        """Walk like ``related_pages``; return its sorted, capped titles."""
        self._expanded = 0  # each seed walk has its own edge ceiling
        self.seed_keys.append(seed)
        self.hops[seed] = 0
        distances = {seed: 0}
        seen: list[tuple[str, GraphEdge, bool]] = []
        frontier: deque[tuple[str, int]] = deque([(seed, 0)])
        stop = False
        while frontier and not stop:
            current, depth = frontier.popleft()
            if depth >= self.max_depth:
                continue
            for edge, reversed_ in self._neighbors(current):
                if not self._eligible(current, edge):
                    continue
                if not self._spend():
                    stop = True
                    break
                seen.append((current, edge, reversed_))
                if edge.endpoint in distances:
                    continue
                distances[edge.endpoint] = depth + 1
                frontier.append((edge.endpoint, depth + 1))
        limit = DEFAULT_GRAPH_MAX_RESULTS if self.max_results is None else self.max_results
        ordered = sorted((key for key in distances if key != seed), key=self.title)
        if len(ordered) > limit and {"reason": "result_limit"} not in self.omitted:
            self.omitted.append({"reason": "result_limit"})
        kept = {seed, *ordered[:limit]}
        for key in kept:
            hops = self.hops.get(key)
            self.hops[key] = distances[key] if hops is None else min(hops, distances[key])
        for current, edge, reversed_ in seen:
            if current in kept and edge.endpoint in kept:
                self._record(current, edge, reversed_)
        return [self.title(key) for key in ordered[:limit]]

    def walk_path(self, source: str, target: str) -> list[str] | None:
        """Walk like ``shortest_path``; return its title path or ``None``."""
        self.seed_keys = [source, target]
        self.hops = {target: None, source: 0}
        if source == target:
            self.paths.append([self.node_key(source)])
            return [self.title(source)]
        visited = {source}
        queue: deque[list[str]] = deque([[source]])
        found: list[str] | None = None
        inspected: dict[tuple[str, str], list[tuple[GraphEdge, bool]]] = {}
        while queue and found is None:
            path = queue.popleft()
            current = path[-1]
            if len(path) - 1 >= self.max_depth:
                continue
            for edge, reversed_ in self._neighbors(current):
                # Parallel edges are contiguous in endpoint order.
                if found is not None and edge.endpoint != target:
                    break
                if not self._eligible(current, edge):
                    continue
                if not self._spend():
                    if found is None:
                        return None
                    break
                inspected.setdefault((current, edge.endpoint), []).append((edge, reversed_))
                if edge.endpoint == target:
                    found = [*path, target]
                elif edge.endpoint not in visited:
                    visited.add(edge.endpoint)
                    queue.append([*path, edge.endpoint])
        if found is None:
            return None
        for hops, (current, following) in enumerate(zip(found, found[1:], strict=False)):
            self.hops[current] = hops
            for edge, reversed_ in inspected[current, following]:
                self._record(current, edge, reversed_)
        self.hops[found[-1]] = len(found) - 1
        self.paths.append([self.node_key(key) for key in found])
        return [self.title(key) for key in found]

    # -- the record ---------------------------------------------------------

    def units(self) -> list[_Unit]:
        """Anchors in selection order: Claim edges, then node literals (§6)."""
        units: dict[str, _Unit] = {}
        ordered: list[_Unit] = []

        def add(page: CompiledPage, claim_id: str, anchors: Sequence[ClaimEvidence]) -> list:
            entries = []
            for anchor in anchors:
                coords = _anchor_range(page, anchor)
                evidence_id = _span_id(page, *coords) if coords is not None else None
                entry = {
                    "section": anchor.section,
                    "body_lines": (
                        [anchor.line_start, anchor.line_end or anchor.line_start]
                        if anchor.line_start is not None
                        else None
                    ),
                    "evidence_id": evidence_id,
                    "delivery": "omitted",
                }
                entries.append(entry)
                if coords is None or evidence_id is None:
                    self.omitted.append({"reason": "anchor_unavailable", "claim_id": claim_id})
                    continue
                unit = units.get(evidence_id)
                if unit is None:
                    unit = units[evidence_id] = _Unit(
                        evidence_id, page, *coords, anchor.section, []
                    )
                    ordered.append(unit)
                unit.anchors.append((claim_id, entry))
            return entries

        for edge in self.edges:
            subject = edge.pop("_subject", None)
            if subject is None:
                continue
            page = self.page(subject)
            claim = _claim(page, edge["claim_id"])
            edge["anchors"] = add(page, claim.id, claim.evidence) if page and claim else []
        self._nodes = []
        has_reached_nodes = self.mode == "local" or bool(self.paths)
        for key in sorted(self.hops, key=self.node_key):
            page = self.page(key)
            attributes = []
            if page is not None and has_reached_nodes and self.hops[key] is not None:
                for claim in sorted(page.claims, key=lambda item: item.id):
                    if claim.status != CLAIM_STATUS_ACCEPTED or claim.object is not None:
                        continue
                    if claim.value is None:
                        continue
                    if (
                        self.relationship_type is not None
                        and claim.predicate != self.relationship_type
                    ):
                        continue
                    attributes.append(
                        {
                            "claim_id": claim.id,
                            "predicate": claim.predicate,
                            "value_type": claim.value_type,
                            "value": claim.value,
                            "anchors": add(page, claim.id, claim.evidence),
                        }
                    )
            self._nodes.append(
                {
                    "key": self.node_key(key),
                    "entity_id": (page.id or None) if page is not None else None,
                    "title": self.title(key),
                    "page_path": page.path if page is not None else None,
                    "hops": self.hops[key],
                    "attributes": attributes,
                }
            )
        return ordered

    def record(self, *, published_version: str | None, visible_set: str | None) -> GraphContext:
        effective_results = None
        if self.mode == "local":
            effective_results = (
                DEFAULT_GRAPH_MAX_RESULTS if self.max_results is None else self.max_results
            )
        return GraphContext(
            published_version=published_version,
            visible_set=visible_set,
            mode=self.mode,
            seed_ids=[self.node_key(key) for key in self.seed_keys],
            scope=self.scope,
            direction=self.direction,
            relationship_type=self.relationship_type,
            bounds={
                "requested": {
                    "max_depth": self.max_depth,
                    "max_edges": self.requested_edges,
                    "max_results": self.max_results,
                },
                "effective": {
                    "max_depth": self.max_depth,
                    "max_edges": self.max_edges,
                    "max_results": effective_results,
                },
            },
            freshness=FRESHNESS,
            nodes=list(getattr(self, "_nodes", [])),
            edges=self.edges,
            paths=self.paths,
            omitted=self.omitted,
        )


def _claim(page: CompiledPage | None, claim_id: str):
    if page is None:
        return None
    return next((claim for claim in page.claims if claim.id == claim_id), None)


def visible_set_identity(pages: Sequence[CompiledPage]) -> str:
    """The visible-set identity G1 uses: a digest of the served page paths."""
    import hashlib

    paths = "\n".join(sorted(page.path for page in pages))
    return "sha256:" + hashlib.sha256(paths.encode("utf-8")).hexdigest()


def project(
    snapshot: KnowledgeBaseSnapshot,
    seeds: Sequence[str | None],
    *,
    mode: str,
    scope: str = GRAPH_SCOPE_CANONICAL,
    direction: str = GRAPH_DIRECTION_OUTGOING,
    max_depth: int | None = None,
    max_edges: int | None = None,
    max_results: int | None = None,
    relationship_type: str | None = None,
) -> tuple[GraphContextResult, list[str] | None]:
    """Project one Snapshot; ``None`` seeds are unresolved (no walk, disclosed).

    Returns the result and the v1 title selection (path or sorted neighbours).
    """
    if mode not in _MODES:
        raise ValueError("mode must be local or path")
    if mode == "path" and len(seeds) != 2:
        raise ValueError("path mode needs exactly two seed IDs (source, target)")
    if mode == "path" and (max_results is not None or relationship_type is not None):
        raise ValueError("max_results and relationship_type apply only to local mode")
    if not seeds:
        raise ValueError("local mode needs at least one seed ID")
    default_depth = 1 if mode == "local" else DEFAULT_GRAPH_MAX_DEPTH
    builder = GraphBuilder(
        snapshot.knowledge_base,
        mode=mode,
        scope=scope,
        direction=direction,
        max_depth=default_depth if max_depth is None else max_depth,
        max_edges=max_edges,
        max_results=max_results,
        relationship_type=relationship_type,
    )
    titles: list[str] | None
    resolved: list[str] = [seed for seed in seeds if seed is not None]
    if len(resolved) != len(seeds):
        builder.omitted.append({"reason": "unresolved_seed"})
        titles = None if mode == "path" else []
    elif mode == "path":
        titles = builder.walk_path(resolved[0], resolved[1])
    else:
        titles = []
        for seed in resolved:
            titles.extend(t for t in builder.walk_local(seed) if t not in titles)
        titles = sorted(titles)
    rows = []
    for unit in builder.units():
        evidence = unit.materialize()
        if evidence is None:
            unit.omit_unavailable(builder.omitted)
        else:
            unit.set_delivery("delivered")
            rows.append(anchor_row(unit.page, evidence))
    record = builder.record(
        published_version=snapshot.published_version,
        visible_set=visible_set_identity(snapshot.pages),
    )
    return GraphContextResult(graph_context=record, evidence=rows), titles


def snapshot_graph_context(
    snapshot: KnowledgeBaseSnapshot, seed_ids: Sequence[str], **options: Any
) -> GraphContextResult:
    """The public Snapshot read: stable Entity IDs only, on a Published Snapshot."""
    if snapshot.published_version is None:
        raise KnowledgeBaseError(
            "Graph Context needs a resolved Published Version, not a loose directory"
        )
    if not snapshot.validation_report.is_valid:
        raise KnowledgeBaseError("Graph Context needs a valid Published Version")
    if isinstance(seed_ids, str) or not all(isinstance(seed, str) for seed in seed_ids):
        raise ValueError("seed_ids must be a sequence of stable Entity IDs")
    index = snapshot.knowledge_base._knowledge_index()
    for seed in seed_ids:
        if seed not in index.by_entity_id:
            raise KnowledgeBaseError(f"seed is not an Entity ID in this view: {seed}")
    return project(snapshot, list(seed_ids), **options)[0]


def resolve_seed(kb: KnowledgeBase, name: str) -> str | None:
    """A unique in-view Entity ID for an ID, title or alias; ``None`` otherwise."""
    resolution = kb.resolve_entity(name)
    return resolution.entity.id if resolution.entity is not None else None


# ---------------------------------------------------------------------------
# Replay: locators stay, literal payloads do not (spec 0012 §9).
# ---------------------------------------------------------------------------


def strip_for_replay(graph: dict[str, Any]) -> dict[str, Any]:
    """A deep copy of a serialized Graph Context without literal values."""
    copy = msgspec.json.decode(msgspec.json.encode(graph))
    for node in copy.get("nodes", []):
        for attribute in node.get("attributes", []):
            if attribute.pop("value", None) is not None:
                copy["omitted"].append(
                    {"reason": "literal_value_not_replayed", "claim_id": attribute["claim_id"]}
                )
    return copy


# ---------------------------------------------------------------------------
# Rendering: JSON and text serialize the same record.
# ---------------------------------------------------------------------------


def render_graph_context(result: GraphContextResult, *, format: str = "text") -> str:
    """Render a Graph Context result as ``json`` or human-readable ``text``."""
    if format == "json":
        return msgspec.json.encode(result).decode("utf-8")
    if format != "text":
        raise ValueError("format must be text or json")
    graph = result.graph_context
    lines = [
        f"Graph Context @ {graph.published_version} (visible set {graph.visible_set})",
        f"mode={graph.mode} scope={graph.scope} direction={graph.direction} "
        f"freshness={graph.freshness}"
        + (f" relationship_type={graph.relationship_type}" if graph.relationship_type else ""),
        "bounds: "
        + " ".join(
            f"{kind}.{name}={'unbounded' if value is None else value}"
            for kind, values in graph.bounds.items()
            for name, value in values.items()
        ),
        "seeds: " + (", ".join(graph.seed_ids) or "none"),
        "nodes:",
    ]

    def anchors(entries: list[dict[str, Any]]) -> str:
        if not entries:
            return "no anchors"
        return "; ".join(
            f"{entry['evidence_id'] or 'unavailable'} ({entry['delivery']}, "
            f"section={entry['section']!r}, body lines={entry['body_lines']})"
            for entry in entries
        )

    for node in graph.nodes:
        lines.append(
            f"  {node['key']}  {node['title']}  page={node['page_path']}  hops={node['hops']}"
        )
        for attribute in node["attributes"]:
            value = attribute.get("value", "<not replayed>")
            lines.append(
                f"    literal {attribute['predicate']} ({attribute['value_type']}) = {value!r} "
                f"[accepted claim {attribute['claim_id']}] anchors: {anchors(attribute['anchors'])}"
            )
    lines.append("edges:")
    for edge in graph.edges:
        if edge["origin"] == "claim":
            lines.append(
                f"  {edge['from']} -[{edge['predicate']}]-> {edge['to']}  accepted claim "
                f"{edge['claim_id']}  anchors: {anchors(edge.get('anchors', []))}"
            )
        else:
            lines.append(
                f"  {edge['from']} --> {edge['to']}  extracted reference, navigation-only "
                f"(not a Claim) {edge['source_path']}:{edge['line_start']}-{edge['line_end']} "
                f"extractor={edge['extractor_version']}"
            )
    lines.append("paths:" + ("" if graph.paths else " none"))
    lines.extend("  " + " -> ".join(path) for path in graph.paths)
    lines.append(
        "omitted: "
        + (
            "; ".join(
                " ".join(f"{name}={value}" for name, value in entry.items())
                for entry in graph.omitted
            )
            or "none"
        )
    )
    lines.append("evidence (Compiled Page passages; the graph itself is not Evidence):")
    for row in result.evidence:
        citation = row.citation
        lines.append(
            f"  [{row.evidence.id}] {citation.page_title}, {citation.relative_path}:"
            f"{citation.line_start}-{citation.line_end} @ {graph.published_version} "
            f"(source={citation.source!r}, section={citation.section_title!r})"
        )
        lines.extend("    " + line for line in row.evidence.text.splitlines())
    if not result.evidence:
        lines.append("  none")
    return "\n".join(lines)
