"""Deterministic community topology over an already authorized Published Snapshot."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any

from lumio_wiki.knowledge_base import GRAPH_DIRECTION_OUTGOING, KnowledgeBaseError
from lumio_wiki.location import KnowledgeBaseSnapshot


def community_algorithm(seed: int, resolution: float) -> dict[str, Any]:
    try:
        from networkx import __version__
    except ImportError as exc:
        raise KnowledgeBaseError(
            "community preparation needs the optional lumio-wiki[communities] extra"
        ) from exc
    return {
        "name": "networkx-louvain",
        "version": __version__,
        "seed": seed,
        "resolution": resolution,
        "matching": "greedy-overlap-v1",
    }


def partition(
    snapshot: KnowledgeBaseSnapshot,
    scope: str,
    *,
    seed: int,
    resolution: float,
    check: Callable[[], None],
    reserve_page: Callable[[], None],
    reserve_edge: Callable[[], None],
) -> tuple[list[tuple[int, tuple[str, ...]]], set[str]]:
    from networkx import Graph
    from networkx.algorithms.community import louvain_partitions

    graph = Graph()
    for page in sorted(snapshot.pages, key=lambda p: p.id or ""):
        reserve_page()
        if page.id:
            graph.add_node(page.id)
    neighbors = snapshot.knowledge_base._graph_neighbor_fn(GRAPH_DIRECTION_OUTGOING, scope)
    for node in graph:
        check()
        for edge in neighbors(node):
            target = edge.endpoint
            if node != target and target in graph and not graph.has_edge(node, target):
                reserve_edge()
                graph.add_edge(node, target, weight=1)
    isolates = {node for node, degree in graph.degree if not degree}
    groups = []
    for level, parts in enumerate(louvain_partitions(graph, seed=seed, resolution=resolution)):
        check()
        groups.extend((level, members) for members in sorted(tuple(sorted(p)) for p in parts))
    return groups, isolates


def match_ids(
    groups: list[tuple[int, tuple[str, ...]]],
    previous: list[dict[str, Any]],
    *,
    namespace: str,
    scope: str,
    digest: Callable[[object], str],
) -> dict[tuple[int, tuple[str, ...]], str]:
    by_member = {
        (c["level"], member["entity_id"]): c["community_id"]
        for c in previous
        for member in c["members"]
    }
    pairs = []
    for level, members in groups:
        overlaps = Counter(by_member.get((level, member)) for member in members)
        pairs.extend((-count, old, members, level) for old, count in overlaps.items() if old)
    used: dict[int, set[str]] = defaultdict(set)
    assigned = {}
    for _, old, members, level in sorted(pairs):
        if old not in used[level] and (level, members) not in assigned:
            used[level].add(old)
            assigned[level, members] = old
    for level, members in sorted(groups):
        if (level, members) in assigned:
            continue
        candidate = digest([scope, level, members])
        counter = 0
        while candidate in used[level]:
            counter += 1
            candidate = digest([namespace, scope, level, members, counter])
        used[level].add(candidate)
        assigned[level, members] = candidate
    return assigned
