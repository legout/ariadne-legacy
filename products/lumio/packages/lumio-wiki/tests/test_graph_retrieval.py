"""Graph expansion into retrieval over the in-memory Discovery Graph (#112).

These tests prove the Knowledge Base can select eligible page identities via
Discovery Graph expansion (canonical Relationships + Extracted References) and
hand ONLY those pages to the retrieval adapter for Evidence ranking. The graph
selects page identities; the adapter ranks citation-ready Evidence from them.

All tests are zero-index: no LanceDB is built, proving the in-memory Discovery
Graph and zero-index agent workflow remain usable without LanceDB (#112
criterion: removing ``lumio-lancedb`` requires no migration).

Acceptance criteria covered:

* Graph expansion restricts ranked Evidence to eligible pages.
* An Extracted Reference is never returned as Evidence.
* Retrieval Traces carry a truthful ``graph-expansion`` stage when expansion
  runs and never fabricate one when it does not.
* ``retrieve`` with no graph params behaves exactly as before.
* An empty eligible set returns ``[]`` without falling back to all pages.
* Expansion respects ``max_depth`` and authorization (loaded pages only).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import lumio_wiki as lw
import msgspec
import pytest
from lumio_wiki import fingerprint_sources
from lumio_wiki.cli import main
from lumio_wiki.knowledge_base import (
    GRAPH_DIRECTION_BOTH,
    GRAPH_DIRECTION_OUTGOING,
    GRAPH_SCOPE_CANONICAL,
    GRAPH_SCOPE_DISCOVERY,
    KnowledgeBase,
    _FilesystemKbSource,
    canonical_content,
)
from lumio_wiki.location import (
    MANIFEST_OBJECT,
    PublishedFilesystemLocation,
    published_pointer_path,
    published_version_path,
)
from lumio_wiki.records import (
    CLAIM_STATUS_ACCEPTED,
    Claim,
    CompiledPage,
    Evidence,
    Relationship,
    RetrievalResult,
    RetrievalTrace,
    Source,
)
from lumio_wiki.s3_location import S3Pointer, build_published_manifest

COMMON = "Lumio common term"


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def _claims_from(source_title: str, relationships: list[Relationship] | None) -> list[Claim]:
    """Convert title-level test edges to accepted entity-to-entity Claims."""
    return [
        Claim(
            id=f"claim:{_slug(source_title)}-{_slug(rel.target)}-{n}",
            predicate=rel.type,
            object=f"entity:{_slug(rel.target)}",
            status=CLAIM_STATUS_ACCEPTED,
        )
        for n, rel in enumerate(relationships or [])
    ]


def _page(
    title: str,
    body: str,
    *,
    path: str | None = None,
    relationships: list[Relationship] | None = None,
    extra_claims: list[Claim] | None = None,
) -> CompiledPage:
    return CompiledPage(
        path=path or f"{title.lower()}.md",
        title=title,
        id=f"entity:{_slug(title)}",
        entity_types=["concept"],
        aliases=[],
        tags=["test"],
        summary=f"{title} summary",
        lifecycle="approved",
        visibility="public",
        sources=[Source(id=f"src-{title.lower()}", title=title)],
        claims=[*_claims_from(title, relationships), *(extra_claims or [])],
        body=body,
        body_start_line=1,
    )


def _kb(pages: list[CompiledPage]) -> KnowledgeBase:
    return KnowledgeBase(root=Path("."), pages=pages)


def _graph_kb() -> KnowledgeBase:
    """A four-page Knowledge Base with discovery adjacency A -> B -> C and D isolated.

    Every page's body contains ``COMMON`` so an unexpanded query matches all
    four; graph expansion from seed ``A`` is the only thing that narrows it.
    """
    a = _page(
        "A",
        f"{COMMON}. Alpha details.\nSee [b](beta.md).\n",
        relationships=[Relationship(target="B", type="relates-to")],
        path="alpha.md",
    )
    b = _page("B", f"{COMMON}. Beta details.\nSee [g](gamma.md).\n", path="beta.md")
    c = _page("C", f"{COMMON}. Gamma details.\n", path="gamma.md")
    d = _page("D", f"{COMMON}. Delta details.\n", path="delta.md")
    return _kb([a, b, c, d])


def _titles(results: list[RetrievalResult]) -> set[str]:
    return {r.evidence.page_title for r in results}


# ---------------------------------------------------------------------------
# 1. Graph expansion restricts ranked Evidence to eligible pages.
# ---------------------------------------------------------------------------


def test_graph_expansion_restricts_results_to_eligible_pages():
    kb = _graph_kb()
    # Without graph expansion, the common term matches all four pages.
    unexpanded = kb.retrieve(COMMON, limit=10)
    assert _titles(unexpanded) == {"A", "B", "C", "D"}

    # With graph expansion from seed A at depth 1, only A and its discovery
    # neighbors (B) are eligible. C and D must never appear.
    expanded = kb.retrieve(
        COMMON,
        limit=10,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_direction=GRAPH_DIRECTION_OUTGOING,
        graph_max_depth=1,
    )
    assert _titles(expanded) <= {"A", "B"}
    assert _titles(expanded) == {"A", "B"}


def test_graph_expansion_respects_max_depth():
    kb = _graph_kb()
    # A -> B (depth 1), B -> C (depth 2). D is never reachable from A.
    depth1 = kb.retrieve(
        COMMON,
        limit=10,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=1,
    )
    assert _titles(depth1) == {"A", "B"}

    depth2 = kb.retrieve(
        COMMON,
        limit=10,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=2,
    )
    assert _titles(depth2) == {"A", "B", "C"}
    assert "D" not in _titles(depth2)


def test_graph_expansion_includes_seeds_in_eligible_set():
    kb = _graph_kb()
    # Seed C has no outgoing discovery neighbors; it must still be eligible
    # for its own Evidence to be ranked.
    results = kb.retrieve(
        COMMON,
        limit=10,
        graph_seed_titles=["C"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=2,
    )
    assert _titles(results) == {"C"}


def test_graph_expansion_preserves_configured_limit():
    kb = _graph_kb()
    results = kb.retrieve(
        COMMON,
        limit=2,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=2,
    )
    # Three eligible pages (A, B, C) but limit caps the returned Evidence.
    assert len(results) <= 2
    assert _titles(results) <= {"A", "B", "C"}


def test_graph_expansion_authorization_excludes_unloaded_pages():
    # Only A and B are loaded; C and D exist on disk (via links) but are not
    # loaded Compiled Pages. Expansion must never surface an unloaded page.
    a = _page(
        "A",
        f"{COMMON}. See [b](beta.md) and [g](gamma.md).\n",
        relationships=[Relationship(target="B", type="relates-to")],
        path="alpha.md",
    )
    b = _page("B", f"{COMMON}.\n", path="beta.md")
    kb = _kb([a, b])
    results = kb.retrieve(
        COMMON,
        limit=10,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=3,
    )
    assert _titles(results) <= {"A", "B"}
    # The broken/unloaded link target produces a diagnostic, not Evidence.
    assert "C" not in _titles(results)


# ---------------------------------------------------------------------------
# 2. An Extracted Reference is never Evidence.
# ---------------------------------------------------------------------------


def test_extracted_reference_never_becomes_evidence():
    kb = _graph_kb()
    # C is reachable from A only through B's body link (an Extracted Reference).
    results = kb.retrieve(
        COMMON,
        limit=10,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=2,
    )
    assert results, "expected eligible Evidence"
    for r in results:
        assert isinstance(r.evidence, Evidence)
        # Evidence is always derived from a Compiled Page, never from an edge.
        assert r.evidence.source_type == "compiled_markdown"
        assert r.evidence.page_title in {"A", "B", "C"}


def test_extracted_reference_alone_cannot_cover_unsupported_query():
    # Every page is graph-reachable from A, but none mention "zebra".
    kb = _graph_kb()
    results = kb.retrieve(
        "zebra",
        limit=10,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=2,
    )
    assert results == []


# ---------------------------------------------------------------------------
# 3. Truthful Retrieval Traces.
# ---------------------------------------------------------------------------


def test_trace_carries_graph_expansion_stage_when_expanded():
    kb = _graph_kb()
    results = kb.retrieve(
        COMMON,
        limit=5,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_direction=GRAPH_DIRECTION_BOTH,
        graph_max_depth=1,
    )
    assert results
    for r in results:
        assert isinstance(r.trace, RetrievalTrace)
        names = [s.name for s in r.trace.stages]
        assert "graph-expansion" in names, names
        stage = next(s for s in r.trace.stages if s.name == "graph-expansion")
        assert "discovery" in stage.detail
        assert "eligible" in stage.detail


def test_trace_does_not_fabricate_graph_stage_when_unused():
    kb = _graph_kb()
    results = kb.retrieve(COMMON, limit=5)
    assert results
    for r in results:
        names = {s.name for s in r.trace.stages}
        assert "graph-expansion" not in names
        assert "search" in names


# ---------------------------------------------------------------------------
# 5. Empty eligible set returns [] without falling back to all pages.
# ---------------------------------------------------------------------------


def test_empty_eligible_set_returns_empty_no_fallback():
    kb = _graph_kb()
    # An unknown seed expands to nothing; retrieve must not fall back to all
    # pages even though every page matches the common query.
    results = kb.retrieve(
        COMMON,
        limit=10,
        graph_seed_titles=["Nonexistent"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=2,
    )
    assert results == []


def test_explicit_empty_seed_list_returns_empty():
    kb = _graph_kb()
    results = kb.retrieve(
        COMMON,
        limit=10,
        graph_seed_titles=[],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=2,
    )
    assert results == []


# ---------------------------------------------------------------------------
# 7. Claim-aware trace metadata (issue #172, ADR-0021).
# ---------------------------------------------------------------------------


def _expansion_stage(results: list[RetrievalResult]):
    return next(s for r in results for s in r.trace.stages if s.name == "graph-expansion")


def test_trace_distinguishes_claim_and_extracted_origins(tmp_path, capsys):
    kb = _graph_kb()
    discovery = kb.retrieve(
        COMMON,
        limit=5,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=2,
    )
    stage = _expansion_stage(discovery)
    assert "claim" in stage.detail
    assert "extracted-reference" in stage.detail

    canonical = kb.retrieve(
        COMMON,
        limit=5,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_CANONICAL,
        graph_max_depth=1,
    )
    # Canonical scope follows only the accepted claim edge A -> B; the
    # extracted-reference-only neighbor C stays ineligible.
    assert _titles(canonical) == {"A", "B"}

    root = tmp_path / "published"
    version = published_version_path(root, "v1")
    version.mkdir(parents=True)
    (version / "lumio.yaml").write_text(
        "version: 2\nmode: categorized\ncategories:\n  - name: concepts\n"
        "ontology:\n  entity_types:\n    concept: {}\n  predicates:\n"
        "    operated-by:\n      subject_types: [concept]\n      object_types: [concept]\n"
        "    capacity:\n      subject_types: [concept]\n      literal_kind: string\n",
        encoding="utf-8",
    )
    pages = version / "concepts"
    pages.mkdir()
    alpha = (
        '---\nid: "entity:a"\ntitle: "A"\nentity_types: [concept]\ntags: [test]\n'
        'summary: "A summary"\nlifecycle: approved\nvisibility: public\n'
        "sources:\n  - id: fixture\n    title: Fixture\nclaims:\n"
        "  - id: claim:a-operated-by-b\n    predicate: operated-by\n"
        '    object: "entity:b"\n    status: accepted\n    evidence:\n'
        "      - lines: [5, 5]\n"
        "  - id: claim:a-capacity\n    predicate: capacity\n"
        '    value: "large"\n    value_type: string\n    status: accepted\n    evidence:\n'
        "      - lines: [5, 5]\n"
        "---\n# A\n\nSee [B](beta.md).\nTeam B operates A.\nAlso see [AA](extra.md).\n"
    )
    (pages / "alpha.md").write_text(alpha, encoding="utf-8")
    (pages / "beta.md").write_text(
        '---\nid: "entity:b"\ntitle: "B"\nentity_types: [concept]\ntags: [test]\n'
        'summary: "B summary"\nlifecycle: approved\nvisibility: public\n'
        "sources:\n  - id: fixture\n    title: Fixture\nclaims:\n"
        "  - id: claim:b-disputed\n    predicate: operated-by\n"
        '    object: "entity:a"\n    status: disputed\n    evidence:\n      - lines: [3, 3]\n'
        "  - id: claim:b-superseded\n    predicate: operated-by\n"
        '    object: "entity:a"\n    status: superseded\n    evidence:\n      - lines: [3, 3]\n'
        "---\n# B\nSee [A](alpha.md) and [AA](extra.md).\n",
        encoding="utf-8",
    )
    (pages / "extra.md").write_text(
        '---\nid: "entity:c"\ntitle: "AA"\nentity_types: [concept]\ntags: [test]\n'
        'summary: "AA summary"\nlifecycle: approved\nvisibility: public\n'
        "sources:\n  - id: fixture\n    title: Fixture\n---\n# AA\n",
        encoding="utf-8",
    )
    content = canonical_content(_FilesystemKbSource(version))
    manifest = build_published_manifest("v1", fingerprint_sources(version).digest, content)
    (version / MANIFEST_OBJECT).write_bytes(msgspec.json.encode(manifest))
    published_pointer_path(root).write_bytes(msgspec.json.encode(S3Pointer(version="v1")))
    snapshot = PublishedFilesystemLocation(root, version="v1").resolve()
    assert snapshot.validation_report.is_valid, str(snapshot.validation_report)
    assert snapshot.lookup_by_title("A")[0].body_start_line == 26

    args = [
        "paths",
        str(root),
        "A",
        "B",
        "--published-version",
        "v1",
        "--scope",
        "discovery",
        "--graph-context",
    ]
    assert main([*args, "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    graph = json.dumps(payload["graph_context"], sort_keys=True)
    for fact in ("entity:a", "entity:b", "operated-by", "claim:a-operated-by-b", "large"):
        assert fact in graph
    assert "claim" in graph.lower()
    assert "extract" in graph.lower() or "markdown-link" in graph.lower()
    typed_graph = payload["graph_context"]
    assert typed_graph["paths"] == [["entity:a", "entity:b"]]
    assert {(node["entity_id"], node["hops"]) for node in typed_graph["nodes"]} == {
        ("entity:a", 0),
        ("entity:b", 1),
    }
    assert {edge["origin"] for edge in typed_graph["edges"]} == {"claim", "extracted-reference"}
    assert "omitted" in typed_graph
    evidence = payload["evidence"]
    assert len(evidence) == 1
    assert evidence[0]["evidence"]["text"] == "Team B operates A."
    assert evidence[0]["citation"]["page_title"] == "A"
    assert evidence[0]["citation"]["relative_path"] == "concepts/alpha.md"
    assert evidence[0]["citation"]["line_start"] == 30
    assert evidence[0]["citation"]["line_end"] == 30

    sdk = snapshot.graph_context(["entity:a", "entity:b"], mode="path", scope="discovery")
    assert isinstance(sdk, lw.GraphContextResult)
    assert isinstance(sdk.graph_context, lw.GraphContext)
    assert json.loads(lw.render_graph_context(sdk, format="json")) == {
        "graph_context": payload["graph_context"],
        "evidence": evidence,
    }
    self_path = snapshot.graph_context(["entity:a", "entity:a"], mode="path").graph_context
    assert self_path.paths == [["entity:a"]]
    assert [node["hops"] for node in self_path.nodes] == [0]
    # A keeps AA (before B); B keeps A (before AA). The later walk cannot drop A's neighbor.
    local = snapshot.graph_context(
        ["entity:a", "entity:b"], mode="local", scope="discovery", max_results=1
    ).graph_context
    assert {node["key"]: node["hops"] for node in local.nodes} == {
        "entity:a": 0,
        "entity:b": 0,
        "entity:c": 1,
    }
    with pytest.raises(lw.KnowledgeBaseError, match="Entity ID"):
        snapshot.graph_context(["A", "B"], mode="path")
    loose = lw.open_filesystem_knowledge_base(version)
    with pytest.raises(lw.KnowledgeBaseError, match="Published Version"):
        loose.graph_context(["entity:a", "entity:b"], mode="path")

    assert main(args) == 0
    rendered = capsys.readouterr().out
    for fact in (
        "A",
        "B",
        "operated-by",
        "large",
        "Team B operates A.",
        "concepts/alpha.md",
        "30",
        "v1",
    ):
        assert fact in rendered
    assert "claim" in rendered.lower() and "navigation" in rendered.lower()
    assert "omit" in rendered.lower()
    assert "entity:a -> entity:b" in rendered and "scope=discovery" in rendered
    assert "string" in rendered and "fixture" in rendered

    # The independent B -> A link finds a path without supporting the disputed/superseded Claims.
    assert main([args[0], args[1], "B", "A", *args[4:], "--json"]) == 0
    link = json.loads(capsys.readouterr().out)
    assert link["graph_context"]["paths"] == [["entity:b", "entity:a"]]
    (navigation,) = link["graph_context"]["edges"]
    assert navigation["role"] == "navigation-only" and not navigation.get("anchors")
    assert "claim:b-disputed" not in json.dumps(link)
    assert "claim:b-superseded" not in json.dumps(link)

    # Incoming traversal: the Claim and its anchor still belong to the subject page A.
    incoming = ["paths", str(root), "B", "A", "--published-version", "v1", "--graph-context"]
    assert main([*incoming, "--direction", "incoming", "--json"]) == 0
    back = json.loads(capsys.readouterr().out)
    assert [row["citation"]["relative_path"] for row in back["evidence"]] == ["concepts/alpha.md"]
    assert back["evidence"][0]["citation"]["line_start"] == 30
    # A complete search with no path in depth is not a cutoff; an edge cutoff is disclosed.
    assert main([*args, "--max-depth", "0", "--json"]) == 1
    miss = json.loads(capsys.readouterr().out)
    assert (miss["evidence"], miss["graph_context"]["paths"]) == ([], [])
    assert miss["graph_context"]["omitted"] == []
    assert main([*args, "--max-edges", "0", "--json"]) == 1
    cut = json.loads(capsys.readouterr().out)
    assert (cut["evidence"], cut["graph_context"]["paths"]) == ([], [])
    assert {"reason": "edge_limit"} in cut["graph_context"]["omitted"]
    # The first eligible edge finds B, but the parallel edge is beyond the ceiling.
    assert main([*args, "--max-edges", "1", "--json"]) == 0
    partial = json.loads(capsys.readouterr().out)["graph_context"]
    assert partial["paths"] == [["entity:a", "entity:b"]]
    assert len(partial["edges"]) == 1
    assert {"reason": "edge_limit"} in partial["omitted"]
    capsys.readouterr()
    # The untyped command keeps its exact output.
    assert main(args[:-1]) == 0
    assert capsys.readouterr().out == "A (entity:a) -> B (entity:b)\n"

    # An internally consistent manifest does not authorize an invalid publication.
    (pages / "alpha.md").write_text(alpha.replace("[5, 5]", "[99, 99]"), encoding="utf-8")
    invalid_content = canonical_content(_FilesystemKbSource(version))
    invalid = build_published_manifest("v1", fingerprint_sources(version).digest, invalid_content)
    (version / MANIFEST_OBJECT).write_bytes(msgspec.json.encode(invalid))
    assert main([*args, "--json"]) != 0
    invalid_output = json.loads(capsys.readouterr().out)
    assert invalid_output["ok"] is False and "graph_context" not in invalid_output
    assert "evidence" not in invalid_output
    assert main(args) != 0
    invalid_text = capsys.readouterr()
    assert not invalid_text.out and "valid Published Version" in invalid_text.err


def test_trace_discloses_lifecycle_filter_and_excludes_disputed_claims():
    disputed = Claim(
        id="claim:a-d-disputed",
        predicate="relates-to",
        object="entity:d",
        status="disputed",
    )
    a = _page(
        "A",
        f"{COMMON}. Alpha details.\n",
        relationships=[Relationship(target="B", type="relates-to")],
        path="alpha.md",
        extra_claims=[disputed],
    )
    b = _page("B", f"{COMMON}. Beta details.\n", path="beta.md")
    d = _page("D", f"{COMMON}. Delta details.\n", path="delta.md")
    kb = _kb([a, b, d])
    results = kb.retrieve(
        COMMON,
        limit=10,
        graph_seed_titles=["A"],
        graph_scope=GRAPH_SCOPE_DISCOVERY,
        graph_max_depth=1,
    )
    stage = _expansion_stage(results)
    assert "lifecycle=accepted" in stage.detail
    # The disputed Claim never traversed and never enters the trace.
    assert "claim:a-d-disputed" not in stage.detail
    assert "D" not in _titles(results)
