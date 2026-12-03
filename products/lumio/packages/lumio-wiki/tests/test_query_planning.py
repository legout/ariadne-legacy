"""Model-free query planning contract for #259.

Proposed public seam: ``lumio_wiki.QueryPlanner(location, state_dir, *, config=None)``
accepts a PublishedFilesystemLocation and a private request-state directory.
``start(key, understanding)`` and ``resume(key, understanding)`` take structured
mappings with question, mode, optional seeds, scope, direction, depth and limit;
``refine(key, understanding)`` runs a follow-up with the original question.
Results expose ``plan`` (a mapping), ``evidence`` (RetrievalResult records),
``outcome`` and ``reason``. ``read(key)`` returns persisted request facts as a
mapping; request identity conflicts raise ValueError. Operator config is a mapping
with ``query_plan.work_budget_enabled``; it is never a request field. The CLI
seam is ``query-plan ROOT --state-dir DIR --key KEY --input JSON [--resume]``
and emits the same result as JSON. These names fix the otherwise unspecified
interface for the builder, not a model or an executable tool language.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import lumio_wiki as lw
import msgspec
import pytest
from lumio_wiki.cli import main
from lumio_wiki.knowledge_base import _FilesystemKbSource, canonical_content
from lumio_wiki.location import (
    MANIFEST_OBJECT,
    PublishedFilesystemLocation,
    published_pointer_path,
    published_version_path,
)
from lumio_wiki.s3_location import S3Pointer, build_published_manifest


def _publish(root: Path, version: str, pages: dict[str, str]) -> None:
    target = published_version_path(root, version)
    target.mkdir(parents=True)
    for name, body in pages.items():
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        (target / name).write_text(body, encoding="utf-8")
    content = canonical_content(_FilesystemKbSource(target))
    manifest = build_published_manifest(version, lw.fingerprint_sources(target).digest, content)
    (target / MANIFEST_OBJECT).write_bytes(msgspec.json.encode(manifest))
    published_pointer_path(root).write_bytes(msgspec.json.encode(S3Pointer(version=version)))


def _page(title: str, entity: str, body: str, *, alias: str = "") -> str:
    aliases = f'aliases: ["{alias}"]\n' if alias else "aliases: []\n"
    return (
        f'---\ntitle: "{title}"\nid: "entity:{entity}"\n{aliases}'
        'tags: []\nsummary: "Test page"\nlifecycle: approved\nvisibility: public\n'
        'sources:\n  - id: "fixture"\n    title: "Fixture"\n---\n\n'
        f"# {title}\n\n{body}\n"
    )


# Graph Context fixture (spec 0012 §6): an accepted operated-by Claim A -> B and a typed
# literal on A, each anchored to one body line, beside an independent body link A -> B.
# Hand-counted: the closing fence is file line 26 (body line 1), so body line 5 is
# file line 30 and body line 6 is file line 31.
_CLAIM_CONTROL = (
    "version: 2\nmode: categorized\ncategories:\n  - name: concepts\n"
    "ontology:\n  entity_types:\n    concept: {}\n  predicates:\n"
    "    operated-by:\n      subject_types: [concept]\n      object_types: [concept]\n"
    "    capacity:\n      subject_types: [concept]\n      literal_kind: string\n"
)


def _claim_alpha(operator: str = "Team B") -> str:
    return (
        '---\nid: "entity:a"\ntitle: "A"\nentity_types: [concept]\ntags: [test]\n'
        'summary: "A summary"\nlifecycle: approved\nvisibility: public\n'
        "sources:\n  - id: fixture\n    title: Fixture\nclaims:\n"
        "  - id: claim:a-operated-by-b\n    predicate: operated-by\n"
        '    object: "entity:b"\n    status: accepted\n    evidence:\n      - lines: [5, 5]\n'
        "  - id: claim:a-capacity\n    predicate: capacity\n"
        '    value: "large"\n    value_type: string\n    status: accepted\n'
        "    evidence:\n      - lines: [6, 6]\n"
        f"---\n# A\n\nbeacon A. See [B](beta.md).\n{operator} operates A.\nCapacity is large.\n"
    )


assert _claim_alpha().splitlines()[25] == "---"
assert _claim_alpha().splitlines()[29] == "Team B operates A."
assert _claim_alpha().splitlines()[30] == "Capacity is large."
OPERATOR_ID = "concepts/alpha.md#L30-30"
CAPACITY_ID = "concepts/alpha.md#L31-31"
OPERATOR_TEXT = "Team B operates A."  # 18 characters


def _publish_claims(
    root: Path, version: str = "v1", operator: str = "Team B", *, empty_anchor: bool = False
) -> Path:
    beta = (
        '---\nid: "entity:b"\ntitle: "B"\nentity_types: [concept]\ntags: [test]\n'
        'summary: "B summary"\nlifecycle: approved\nvisibility: public\n'
        "sources:\n  - id: fixture\n    title: Fixture\n---\n# B\n\nbeacon B.\n"
    )
    alpha = _claim_alpha(operator)
    if empty_anchor:
        # Body line 3 is blank. The added frontmatter line moves the passage to file line 31.
        alpha = alpha.replace(
            "      - lines: [5, 5]\n", "      - lines: [3, 3]\n      - lines: [5, 5]\n"
        )
    pages = {
        "lumio.yaml": _CLAIM_CONTROL,
        "concepts/alpha.md": alpha,
        "concepts/beta.md": beta,
    }
    _publish(root, version, pages)
    return root


# One path search, anchor first at limit one (spec 0012 §6).
_TYPED_PATH = {
    "question": "beacon",
    "mode": "path",
    "seeds": ["A", "B"],
    "scope": "discovery",
    "limit": 1,
    "projection": "graph_context",
}


@pytest.fixture
def publication(tmp_path: Path) -> Path:
    root = tmp_path / "published"
    _publish(
        root,
        "v1",
        {
            "alpha.md": _page(
                "Alpha", "alpha", "beacon Alpha. See [Beta](beta.md).", alias="shared"
            ),
            "beta.md": _page("Beta", "beta", "beacon Beta. See [Gamma](gamma.md).", alias="shared"),
            "gamma.md": _page("Gamma", "gamma", "beacon Gamma."),
            "delta.md": _page("Delta", "delta", "beacon Delta."),
        },
    )
    return root


@pytest.fixture
def valid_publication(publication: Path, tmp_path: Path) -> Path:
    source = published_version_path(publication, "v1")
    pages = {
        "lumio.yaml": (
            "version: 2\nmode: categorized\ncategories:\n  - name: concepts\n"
            "ontology:\n  entity_types:\n    concept: {}\n"
        ),
        **{
            f"concepts/{path.name}": path.read_text(encoding="utf-8")
            .replace('aliases: ["shared"]\n', "aliases: []\n", 1)
            .replace("tags: []\n", "entity_types: [concept]\ntags: [test]\n", 1)
            for path in source.glob("*.md")
        },
    }
    root = tmp_path / "valid-published"
    _publish(root, "v1", pages)
    report = PublishedFilesystemLocation(root, version="v1").resolve().validation_report
    assert report.is_valid, str(report)
    return root


def _planner(publication: Path, tmp_path: Path, *, enabled: bool = False):
    config = {"query_plan": {"work_budget_enabled": True}} if enabled else None
    planner = importlib.import_module("lumio_wiki.query_planning").QueryPlanner
    assert getattr(lw, planner.__name__) is planner
    return planner(PublishedFilesystemLocation(publication), tmp_path / "requests", config=config)


def _input(mode: str, **kwargs):
    return {"question": "beacon", "mode": mode, "limit": 40, **kwargs}


def _titles(result):
    return {row.evidence.page_title for row in result.evidence}


@pytest.mark.parametrize(
    ("mode", "extra", "titles", "ids"),
    [
        ("basic", {}, {"Alpha", "Beta", "Gamma", "Delta"}, []),
        (
            "local",
            {"seeds": ["Alpha"], "scope": "discovery", "direction": "outgoing", "depth": 1},
            {"Alpha", "Beta"},
            ["entity:alpha"],
        ),
        (
            "path",
            {
                "seeds": ["Alpha", "Gamma"],
                "scope": "discovery",
                "direction": "outgoing",
                "depth": 2,
            },
            {"Alpha", "Beta", "Gamma"},
            ["entity:alpha", "entity:gamma"],
        ),
    ],
)
def test_explicit_plans_return_scoped_compiled_page_evidence(
    publication, tmp_path, request, mode, extra, titles, ids
):
    if mode == "local":
        publication = request.getfixturevalue("valid_publication")
    result = _planner(publication, tmp_path).start("plan", _input(mode, **extra))
    assert result.plan["published_version"] == "v1"
    assert result.plan["visible_set"]
    assert result.plan["mode"] == mode
    assert result.plan["resolved_entity_ids"] == ids
    for name in ("scope", "direction", "depth"):
        if name in extra:
            assert result.plan[name] == extra[name]
    assert _titles(result) == titles
    assert all(row.evidence.source_type == "compiled_markdown" for row in result.evidence)
    assert all(row.citation.page_title == row.evidence.page_title for row in result.evidence)
    if mode == "local":
        projected = _planner(publication, tmp_path).start(
            "projected", _input(mode, **extra, projection="graph_context")
        )
        assert projected.plan["typed_graph_context"]
        assert projected.plan["graph_context"] == result.plan["graph_context"]
        assert all(row.evidence.source_type == "compiled_markdown" for row in projected.evidence)


def test_structured_input_rejects_tool_script_and_request_budget_override(publication, tmp_path):
    planner = _planner(publication, tmp_path)
    for value in (
        {
            "question": "beacon",
            "mode": "basic",
            "tools": [{"name": "page", "arguments": {"title": "Delta"}}],
        },
        {"question": "beacon", "mode": "basic", "work_budget_enabled": False},
    ):
        with pytest.raises(ValueError):
            planner.start("invalid", value)


def test_ambiguous_seed_requires_clarification(publication, tmp_path):
    result = _planner(publication, tmp_path).start("ambiguous", _input("local", seeds=["shared"]))
    assert result.outcome == "needs_clarification"
    assert not result.evidence


def test_global_requires_prepared_reports_not_local_fallback(publication, tmp_path):
    result = _planner(publication, tmp_path).start("global", _input("global"))
    assert result.outcome == "capability_unavailable"
    assert "prepar" in result.reason.lower()
    assert not result.evidence


def test_refinement_finds_new_support_without_changing_question(
    publication, valid_publication, tmp_path
):
    planner = _planner(publication, tmp_path)
    initial = _input("local", seeds=["Alpha"], scope="discovery", direction="outgoing", depth=0)
    first = planner.start("refine", initial)
    assert _titles(first) == {"Alpha"}
    follow_up = {**initial, "depth": 1}
    second = planner.refine("refine", follow_up)
    assert "Beta" in _titles(second)
    assert second.plan["question"] == "beacon"
    assert second.plan["published_version"] == "v1"

    # No Claim anchors. The two beacon hits tie and alpha.md ranks before beta.md.
    planner = _planner(valid_publication, tmp_path)
    projected = {**initial, "projection": "graph_context", "limit": 1}
    first = planner.start("projected-refine", projected)
    assert [row.evidence.page_title for row in first.evidence] == ["Alpha"]
    second = planner.refine("projected-refine", {**projected, "depth": 1})
    assert [row.evidence.page_title for row in second.evidence] == ["Beta"]


def test_no_progress_stops_as_unsupported(publication, tmp_path):
    planner = _planner(publication, tmp_path)
    request = _input("basic")
    planner.start("no-progress", request)
    result = planner.refine("no-progress", request)
    assert result.outcome == "unsupported"
    assert result.reason == "no-progress"


def test_default_off_persists_request_facts_without_ledger_and_allows_33_evidence(tmp_path):
    root = tmp_path / "many"
    _publish(
        root,
        "v1",
        {f"p{i:02}.md": _page(f"Page {i:02}", f"p{i:02}", "beacon evidence") for i in range(33)},
    )
    planner = _planner(root, tmp_path)
    request = _input("basic")
    result = planner.start("many", request)
    assert len(result.evidence) == 33
    facts = _planner(root, tmp_path).read("many")
    assert facts["key"] == "many"
    assert facts["input"] == request
    assert facts["published_version"] == "v1"
    assert facts["visible_set"] == result.plan["visible_set"]
    assert facts["progress"]
    assert facts["outcome"] == result.outcome
    assert not ({"ledger", "deadline", "started_at", "counters", "budget"} & facts.keys())
    assert result.outcome != "budget_exhausted"


@pytest.mark.parametrize("enabled", [False, True])
def test_changed_input_with_same_key_conflicts(publication, tmp_path, enabled):
    planner = _planner(publication, tmp_path, enabled=enabled)
    planner.start("same", _input("basic"))
    with pytest.raises(ValueError, match="(?i)conflict"):
        _planner(publication, tmp_path, enabled=enabled).resume(
            "same", {"question": "different", "mode": "basic"}
        )


def test_enabled_budget_reserves_debits_failure_and_preserves_deadline_on_resume(
    publication, tmp_path, monkeypatch
):
    planner = _planner(publication, tmp_path, enabled=True)
    request = _input("basic")
    original = lw.KnowledgeBase.retrieve
    calls = []

    def failing_once(kb, *args, **kwargs):
        calls.append(planner.read("metered")["ledger"]["knowledge_operations"])
        if len(calls) == 1:
            raise RuntimeError("adapter failed")
        return original(kb, *args, **kwargs)

    monkeypatch.setattr(lw.KnowledgeBase, "retrieve", failing_once)
    with pytest.raises(RuntimeError, match="adapter failed"):
        planner.start("metered", request)
    before = planner.read("metered")
    assert calls == [1]
    assert before["ledger"]["knowledge_operations"] == 1
    resumed = _planner(publication, tmp_path, enabled=True)
    resumed.resume("metered", request)
    after = resumed.read("metered")
    assert calls == [1, 2]
    assert after["ledger"]["knowledge_operations"] == 2
    assert after["deadline"] == before["deadline"]


def test_enabled_operation_budget_stops_before_seventeenth_attempt(
    publication, tmp_path, monkeypatch
):
    planner = _planner(publication, tmp_path, enabled=True)
    request = _input("basic")
    calls = []

    def fail(kb, *args, **kwargs):
        calls.append(1)
        raise RuntimeError("adapter failed")

    monkeypatch.setattr(lw.KnowledgeBase, "retrieve", fail)
    with pytest.raises(RuntimeError, match="adapter failed"):
        planner.start("exhaust", request)
    for _ in range(15):
        with pytest.raises(RuntimeError, match="adapter failed"):
            _planner(publication, tmp_path, enabled=True).resume("exhaust", request)
    result = _planner(publication, tmp_path, enabled=True).resume("exhaust", request)
    assert len(calls) == 16
    assert result.outcome == "budget_exhausted"
    assert "operation" in result.reason.lower()


def test_enabled_budget_refuses_excess_before_retrieval(tmp_path):
    root = tmp_path / "many"
    _publish(
        root,
        "v1",
        {f"p{i:02}.md": _page(f"Page {i:02}", f"p{i:02}", "beacon evidence") for i in range(33)},
    )
    planner = _planner(root, tmp_path, enabled=True)
    result = planner.start("limited", _input("basic"))
    assert len(result.evidence) <= 32
    assert result.outcome == "budget_exhausted"
    assert "evidence" in result.reason.lower()


def test_entity_resolution_query_embedding_budget(valid_publication, tmp_path):
    from typing import Any

    from lumio_wiki import (
        EntityEncoding,  # type: ignore[attr-defined]
        EntityPolicy,  # type: ignore[attr-defined]
        EntityQueryVector,  # type: ignore[attr-defined]
        prepare_entity_vectors,  # type: ignore[attr-defined]
    )

    class Interrupted(BaseException):
        pass

    class Embedder:
        model_info = lw.EmbeddingModelInfo("fixture-v1", 2)

        def __init__(self):
            self.calls = []
            self.planner: Any = None

        def embed(self, texts):
            if self.planner is not None:
                issued = self.planner.read("query")["ledger"]["query_embedding_requests"]
                self.calls.append(issued)
                if issued == 2:
                    raise Interrupted  # The host stopped after dispatch, before saving a result.
                if issued == 3:
                    raise RuntimeError("fixture encoder failure")
            return [[1.0, 0.0] if "Alpha" in text else [0.0, 1.0] for text in texts]

    embedder = Embedder()
    encoding = EntityEncoding(
        embedder.model_info, "document:encode", "query:encode", "entity-title-alias-summary-v1"
    )
    policy = EntityPolicy(encoding, 0.6, 0.1, allow_query_encoding=True)
    location = PublishedFilesystemLocation(valid_publication)
    store = tmp_path / "entity-vectors"
    prepare_entity_vectors(location.resolve(), store=store, encoding=encoding, embedder=embedder)
    kwargs: Any = dict(
        config={"query_plan": {"work_budget_enabled": True}},
        entity_store=store,
        entity_policy=policy,
        entity_embedder=embedder,
    )
    planner_class: Any = lw.QueryPlanner
    planner = planner_class(
        location, tmp_path / "metered", entity_token_count=lambda _: 10, **kwargs
    )
    embedder.planner = planner
    req = _input("local", seeds=["new wording"], entity_resolution={"mode": "semantic"})
    planner.start("query", req)
    assert embedder.calls == [1]
    assert planner.read("query")["ledger"]["query_embedding_requests"] == 1
    planner.start("exact", _input("local", seeds=["Alpha"], entity_resolution={"mode": "semantic"}))
    assert planner.read("exact")["ledger"].get("query_embedding_requests", 0) == 0
    vector = msgspec.to_builtins(EntityQueryVector(encoding, [1.0, 0.0]))
    planner.start(
        "supplied",
        _input(
            "local",
            seeds=["new wording"],
            entity_resolution={"mode": "semantic", "query_vectors": [vector]},
        ),
    )
    assert planner.read("supplied")["ledger"].get("query_embedding_requests", 0) == 0
    assert embedder.calls == [1]
    over = planner_class(location, tmp_path / "over", entity_token_count=lambda _: 2001, **kwargs)
    assert over.start("over", req).outcome == "budget_exhausted"
    no_tokenizer = planner_class(location, tmp_path / "no-tokenizer", **kwargs)
    unavailable = no_tokenizer.start("unavailable", req)
    assert unavailable.outcome == "capability_unavailable"
    assert unavailable.reason == "tokenizer_unavailable"
    assert embedder.calls == [1]

    completed = planner.resume("query", req)
    assert completed.plan["entity_resolution"][0]["query_source"] == "product"
    assert embedder.calls == [1]
    follow_up = {**req, "seeds": [f"new wording {n}" for n in range(5)]}
    with pytest.raises(Interrupted):
        planner.refine("query", follow_up)
    assert embedder.calls == [1, 2]
    exhausted = planner.resume("query", req)
    assert exhausted.outcome == "budget_exhausted"
    assert "embedding" in exhausted.reason
    assert exhausted.plan["entity_resolution"][0]["reason"] == "query_encoding_failed"
    assert planner.read("query")["ledger"]["query_embedding_requests"] == 6
    assert planner.resume("query", req).plan == exhausted.plan
    assert embedder.calls == [1, 2, 3, 4, 5, 6]


def test_entity_resolution_opt_in_and_cli_trace(publication, tmp_path, capsys):
    planner = _planner(publication, tmp_path)
    unchanged = planner.start("plain", _input("local", seeds=["Alpha"]))
    assert "entity_resolution" not in unchanged.plan
    request = _input("local", seeds=["Alpha"], entity_resolution={"mode": "lexical"})
    resolved = planner.start("opt-in", request)
    (trace,) = resolved.plan["entity_resolution"]
    assert (trace["outcome"], trace["reason"], trace["seeded_entity_id"]) == (
        "seeded_exact",
        "canonical-title",
        "entity:alpha",
    )
    assert resolved.plan["resolved_entity_ids"] == ["entity:alpha"]
    args = [
        "query-plan",
        str(publication),
        "--state-dir",
        str(tmp_path / "cli"),
        "--key",
        "one",
        "--input",
        json.dumps(request),
    ]
    assert main(args) == 0
    assert (
        json.loads(capsys.readouterr().out)["plan"]["entity_resolution"][0]["seeded_entity_id"]
        == "entity:alpha"
    )


def test_cli_resumes_pinned_local_publication_not_current(publication, tmp_path, capsys):
    state = tmp_path / "requests"
    request = json.dumps(_input("basic"))
    args = [
        "query-plan",
        str(publication),
        "--state-dir",
        str(state),
        "--key",
        "cli",
        "--input",
        request,
    ]
    assert main(args) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["plan"]["published_version"] == "v1"
    assert {row["evidence"]["page_title"] for row in first["evidence"]} == {
        "Alpha",
        "Beta",
        "Gamma",
        "Delta",
    }
    _publish(publication, "v2", {"new.md": _page("New", "new", "beacon new version")})
    assert main([*args, "--resume"]) == 0
    resumed = json.loads(capsys.readouterr().out)
    assert resumed["plan"]["published_version"] == "v1"
    assert {row["evidence"]["page_title"] for row in resumed["evidence"]} == {
        "Alpha",
        "Beta",
        "Gamma",
        "Delta",
    }

    # Graph Context: anchor first at limit one; an exact reread stays on pinned v1.
    claims = _publish_claims(tmp_path / "claims")
    typed_args = ["query-plan", str(claims), "--state-dir", str(state), "--key", "typed"]
    assert main([*typed_args, "--input", json.dumps(_TYPED_PATH)]) == 0
    typed = json.loads(capsys.readouterr().out)
    assert typed["plan"]["path"] == ["A", "B"]
    assert typed["plan"]["typed_graph_context"]
    assert [row["evidence"]["id"] for row in typed["evidence"]] == [OPERATOR_ID]
    assert typed["evidence"][0]["evidence"]["text"] == OPERATOR_TEXT
    _publish(claims, "v2", {"other.md": _page("Other", "other", "beacon other")})
    read = [*typed_args, "--read-passage", OPERATOR_ID, "--read-key", "r1"]
    assert main(read) == 0
    passage = json.loads(capsys.readouterr().out)
    assert (passage["key"], passage["read_key"]) == ("typed", "r1")
    assert (passage["status"], passage["published_version"]) == ("delivered", "v1")
    assert passage["visible_set"] == typed["plan"]["visible_set"]
    (row,) = passage["evidence"]
    assert row["evidence"]["text"] == OPERATOR_TEXT
    assert row["citation"]["relative_path"] == "concepts/alpha.md"
    assert (row["citation"]["line_start"], row["citation"]["line_end"]) == (30, 30)
    assert "budget" not in passage
    assert main(read) == 0
    retry = json.loads(capsys.readouterr().out)
    assert (retry["status"], retry["reason"], retry["evidence"]) == ("replayed", "delivered", [])
    retry_metadata = json.dumps(retry)
    assert OPERATOR_ID in retry_metadata and OPERATOR_TEXT not in retry_metadata
    assert main([*typed_args, "--input", json.dumps(_TYPED_PATH), "--resume"]) == 0
    replay = json.loads(capsys.readouterr().out)
    assert OPERATOR_TEXT not in json.dumps(replay)
    assert main([*typed_args, "--input", json.dumps({**_TYPED_PATH, "limit": 2}), "--refine"]) == 0
    refined = json.loads(capsys.readouterr().out)
    # Anchors first, then ordinary rows, under one limit; delivered units are not resent.
    refined_ids = [row["evidence"]["id"] for row in refined["evidence"]]
    assert refined_ids[0] == CAPACITY_ID and len(refined_ids) == 2
    assert OPERATOR_ID not in refined_ids
    assert main([*typed_args, "--input", json.dumps(_TYPED_PATH), "--resume", "--refine"]) == 2


def test_existing_retrieve_and_stdio_tool_surface_unchanged(publication):
    pytest.importorskip("mcp")
    import anyio
    from lumio_wiki.mcp_server import build_server

    snapshot = PublishedFilesystemLocation(publication).resolve()
    assert {r.evidence.page_title for r in snapshot.retrieve("beacon", limit=10)} == {
        "Alpha",
        "Beta",
        "Gamma",
        "Delta",
    }
    server = build_server(PublishedFilesystemLocation(publication))
    tools = anyio.run(server.list_tools)
    assert [tool.name for tool in tools] == [
        "search",
        "page",
        "related",
        "paths",
        "hot",
        "index",
        "health",
        "status",
    ]


# --- #313 review fix pass: one focused test per accepted finding. ---


def _fail_retrieve_once(monkeypatch):
    original = lw.KnowledgeBase.retrieve
    calls = []

    def failing_once(kb, *args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("adapter failed")
        return original(kb, *args, **kwargs)

    monkeypatch.setattr(lw.KnowledgeBase, "retrieve", failing_once)


def test_resume_against_other_root_or_content_conflicts(tmp_path, monkeypatch):
    first, other = tmp_path / "first", tmp_path / "other"
    _publish(first, "v1", {"runbook.md": _page("Runbook", "runbook", "beacon first KB")})
    _publish(other, "v1", {"runbook.md": _page("Runbook", "runbook", "beacon other KB")})
    request = _input("basic")
    _planner(first, tmp_path).start("kb", request)
    with pytest.raises(ValueError, match="(?i)conflict"):
        _planner(other, tmp_path).resume("kb", request)
    # Same root and version label, different content: an unfinished request conflicts.
    _fail_retrieve_once(monkeypatch)
    with pytest.raises(RuntimeError):
        _planner(first, tmp_path).start("swap", request)
    import shutil

    shutil.rmtree(first)
    _publish(first, "v1", {"runbook.md": _page("Runbook", "runbook", "beacon swapped")})
    with pytest.raises(ValueError, match="(?i)conflict"):
        _planner(first, tmp_path).resume("swap", request)
    # Same label, replaced content: a fresh exact reread refuses rather than serve new bytes.
    claims = _publish_claims(tmp_path / "claims")
    planner = _planner(claims, tmp_path)
    planner.start("label", _TYPED_PATH)
    original = planner.read_passage("label", evidence_id=OPERATOR_ID, read_key="r0")
    assert original.status == "delivered"
    metered = _planner(claims, tmp_path, enabled=True)
    delivered = metered.start("spent-label", _TYPED_PATH)
    assert [row.evidence.id for row in delivered.evidence] == [OPERATOR_ID]
    deadline = metered.read("spent-label")["deadline"]
    shutil.rmtree(claims)
    _publish_claims(claims, operator="Team C")
    with pytest.raises(ValueError, match="(?i)conflict"):
        planner.read_passage("label", evidence_id=OPERATOR_ID, read_key="r1")
    with pytest.raises(ValueError, match="(?i)conflict"):
        planner.resume("label", _TYPED_PATH)
    with pytest.raises(ValueError, match="(?i)conflict"):
        planner.read_passage("label", evidence_id=OPERATOR_ID, read_key="r0")

    # No pinned load is allowed after expiration; report the deadline without old scope.
    def unexpected_load(_location):
        pytest.fail("a spent read must not load a pinned publication")

    qp = importlib.import_module("lumio_wiki.query_planning")
    unknown_id = "concepts/alpha.md#L1-1"
    with monkeypatch.context() as expired:
        expired.setattr(qp.time, "time", lambda: deadline + 1)
        expired.setattr(PublishedFilesystemLocation, "resolve", unexpected_load)
        spent = metered.read_passage("spent-label", evidence_id=OPERATOR_ID, read_key="r1")
        unknown = metered.read_passage("spent-label", evidence_id=unknown_id, read_key="r2")
        assert unknown == msgspec.structs.replace(spent, read_key="r2")
        retry = metered.read_passage("spent-label", evidence_id=unknown_id, read_key="r2")
        assert retry == msgspec.structs.replace(unknown, status="replayed", reason=unknown.status)
        with pytest.raises(ValueError, match="(?i)conflict"):
            metered.read_passage("spent-label", evidence_id=OPERATOR_ID, read_key="r2")
    assert (spent.status, spent.evidence) == ("budget_exhausted", [])
    assert "deadline" in spent.reason
    assert (spent.published_version, spent.visible_set, spent.budget, spent.locator) == (None,) * 4


def test_same_key_requests_are_serialized_across_writers(publication, tmp_path, monkeypatch):
    import threading

    entered, release = threading.Event(), threading.Event()
    original = PublishedFilesystemLocation.resolve

    def slow_first(location):
        if not entered.is_set():
            entered.set()
            release.wait(5)
        return original(location)

    monkeypatch.setattr(PublishedFilesystemLocation, "resolve", slow_first)
    errors = []

    def run(question):
        try:
            _planner(publication, tmp_path).start("race", {"question": question, "mode": "basic"})
        except ValueError as exc:
            errors.append(str(exc))

    first = threading.Thread(target=run, args=("beacon",))
    first.start()
    assert entered.wait(5)
    second = threading.Thread(target=run, args=("different",))
    second.start()
    second.join(1)
    release.set()
    first.join(5)
    second.join(5)
    assert len(errors) == 1
    assert "conflict" in errors[0]


def test_enabled_budget_reserves_before_loading_and_resume_checks_deadline_first(
    publication, tmp_path, monkeypatch
):
    qp = importlib.import_module("lumio_wiki.query_planning")
    calls = []

    def failing_resolve(location):
        calls.append(1)
        raise lw.KnowledgeBaseError("load failed")

    monkeypatch.setattr(PublishedFilesystemLocation, "resolve", failing_resolve)
    request = _input("basic")
    with pytest.raises(lw.KnowledgeBaseError):
        _planner(publication, tmp_path, enabled=True).start("early", request)
    facts = _planner(publication, tmp_path, enabled=True).read("early")
    assert facts["ledger"]["knowledge_operations"] == 1
    deadline = facts["deadline"]
    monkeypatch.setattr(qp.time, "time", lambda: deadline + 1)
    result = _planner(publication, tmp_path, enabled=True).resume("early", request)
    assert result.outcome == "budget_exhausted"
    assert "deadline" in result.reason
    assert calls == [1]


def test_enabled_budget_policy_is_pinned_to_the_request(publication, tmp_path):
    request = _input("basic")
    _planner(publication, tmp_path, enabled=True).start("pinned", request)
    result = _planner(publication, tmp_path).refine("pinned", request)
    facts = _planner(publication, tmp_path).read("pinned")
    assert facts["ledger"]["refinements"] == 1
    assert "budget" in result.plan


def test_enabled_evidence_accounting_is_cumulative_per_distinct_unit(tmp_path, monkeypatch):
    big = tmp_path / "big"
    _publish(big, "v1", {"big.md": _page("Big", "big", "beacon " + "x" * 25_000)})
    planner = _planner(big, tmp_path, enabled=True)
    request = _input("basic")
    steps = [planner.start("big", request), planner.refine("big", request)]
    supplied = sum(len(row.evidence.text) for step in steps for row in step.evidence)
    assert supplied <= 48_000
    assert planner.read("big")["ledger"]["evidence_characters"] == supplied
    many = tmp_path / "many"
    _publish(
        many,
        "v1",
        {f"p{i:02}.md": _page(f"Page {i:02}", f"p{i:02}", "beacon evidence") for i in range(33)},
    )
    planner = _planner(many, tmp_path, enabled=True)
    planner.start("fits", {**request, "limit": 31})
    result = planner.refine("fits", {**request, "limit": 32})
    assert result.outcome != "budget_exhausted"
    assert len(planner.read("fits")["ledger"]["evidence_ids"]) == 32

    # §5.3: load/rank + path search + one new anchor = 3 operations, 1 unit, 18 chars.
    claims = _publish_claims(tmp_path / "claims")
    planner = _planner(claims, tmp_path, enabled=True)

    def ledger(key):
        facts = planner.read(key)["ledger"]
        counts = facts["knowledge_operations"], len(facts["evidence_ids"])
        return (*counts, facts["evidence_characters"])

    typed = planner.start("typed", _TYPED_PATH)
    assert [row.evidence.id for row in typed.evidence] == [OPERATOR_ID]
    assert ledger("typed") == (3, 1, 18)
    # A fresh reread: +1 operation, no distinct unit, its text charged again.
    read = planner.read_passage("typed", evidence_id=OPERATOR_ID, read_key="r1")
    assert read.status == "delivered"
    assert [row.evidence.text for row in read.evidence] == [OPERATOR_TEXT]
    assert read.budget["consumed"]["knowledge_operations"] == 4
    assert ledger("typed") == (4, 1, 36)
    retry = planner.read_passage("typed", evidence_id=OPERATOR_ID, read_key="r1")
    assert (retry.status, retry.evidence) == ("replayed", [])
    assert ledger("typed") == (4, 1, 36)
    with pytest.raises(ValueError, match="(?i)conflict"):
        planner.read_passage("typed", evidence_id=CAPACITY_ID, read_key="r1")
    # The capacity anchor fell beyond the limit: a locator, never readable or assessable.
    with pytest.raises(ValueError, match="(?i)unavailable") as omitted:
        planner.read_passage("typed", evidence_id=CAPACITY_ID, read_key="r2")
    with pytest.raises(ValueError, match="(?i)unavailable") as unknown:
        planner.read_passage("typed", evidence_id="concepts/alpha.md#L1-1", read_key="r3")
    assert str(omitted.value) == str(unknown.value)
    with pytest.raises(ValueError):
        planner.assess("typed", supporting=[CAPACITY_ID])
    assert ledger("typed") == (4, 1, 36)
    # Off: no ledger at all, the reread still delivers.
    off = _planner(claims, tmp_path)
    off.start("off", _TYPED_PATH)
    unmetered = off.read_passage("off", evidence_id=OPERATOR_ID, read_key="r1")
    assert (unmetered.status, unmetered.budget) == ("delivered", None)
    assert "ledger" not in off.read("off")
    # Per-call omission: the indivisible anchor is omitted, disclosed, never delivered.
    hook = importlib.import_module("lumio_wiki.query_planning").QueryPlanner

    def omit_all(rows):
        return [], [{"reason": "per-call cap", "evidence_id": r.evidence.id} for r in rows]

    capped = hook(PublishedFilesystemLocation(claims), tmp_path / "requests", bound=omit_all)
    result = capped.start("capped", _TYPED_PATH)
    assert result.evidence == []
    graph = result.plan["typed_graph_context"]
    assert {"reason": "per_call_text_limit", "evidence_id": OPERATOR_ID} in graph["omitted"]
    with pytest.raises(ValueError, match="(?i)unavailable"):
        capped.read_passage("capped", evidence_id=OPERATOR_ID, read_key="r1")
    late = capped.read_passage("off", evidence_id=OPERATOR_ID, read_key="r2")
    assert (late.status, late.evidence) == ("omitted", [])

    # An attempted empty span still consumes work, not an Evidence slot or character.
    empty = _publish_claims(tmp_path / "empty-anchor", operator="  Team B", empty_anchor=True)
    planner = _planner(empty, tmp_path, enabled=True)
    result = planner.start("empty-anchor", _TYPED_PATH)
    assert [row.evidence.id for row in result.evidence] == ["concepts/alpha.md#L31-31"]
    assert {"reason": "anchor_unavailable", "claim_id": "claim:a-operated-by-b"} in (
        result.plan["typed_graph_context"]["omitted"]
    )
    assert result.evidence[0].evidence.text == "  Team B operates A."
    assert ledger("empty-anchor") == (4, 1, 20)  # includes the authored indentation

    # A failed load occurs after reservation. Retry reports indeterminate instead of resending.
    planner = _planner(claims, tmp_path, enabled=True)
    planner.start("interrupted-anchor", _TYPED_PATH)

    def interrupted(_location):
        raise OSError("fixture interruption after admission")

    with monkeypatch.context() as broken:
        broken.setattr(PublishedFilesystemLocation, "resolve", interrupted)
        with pytest.raises(OSError, match="fixture interruption"):
            planner.read_passage("interrupted-anchor", evidence_id=OPERATOR_ID, read_key="lost")
    indeterminate = planner.read_passage(
        "interrupted-anchor", evidence_id=OPERATOR_ID, read_key="lost"
    )
    assert (indeterminate.status, indeterminate.evidence) == ("indeterminate", [])
    assert ledger("interrupted-anchor") == (4, 1, 18)
    fresh = planner.read_passage("interrupted-anchor", evidence_id=OPERATOR_ID, read_key="new")
    assert [row.evidence.text for row in fresh.evidence] == [OPERATOR_TEXT]
    assert ledger("interrupted-anchor") == (5, 1, 36)


def test_resume_replays_completed_outcome_and_local_context_counts_as_progress(tmp_path):
    root = tmp_path / "ctx"
    _publish(
        root,
        "v1",
        {
            "alpha.md": _page("Alpha", "alpha", "lighthouse. See [Beta](beta.md)."),
            "beta.md": _page("Beta", "beta", "harbour"),
        },
    )
    planner = _planner(root, tmp_path)
    basic = {"question": "lighthouse", "mode": "basic"}
    planner.start("replay", basic)
    stalled = planner.refine("replay", basic)
    assert stalled.reason == "no-progress"
    replayed = planner.resume("replay", basic)
    assert (replayed.outcome, replayed.reason) == ("unsupported", "no-progress")
    assert len(planner.read("replay")["progress"]) == 2
    local = {"question": "lighthouse", "mode": "local", "seeds": ["Alpha"], "depth": 0}
    planner.start("context", local)
    deeper = planner.refine("context", {**local, "depth": 1})
    assert deeper.reason != "no-progress"

    claims = _publish_claims(tmp_path / "claims")
    planner = _planner(claims, tmp_path)
    canonical = {**_TYPED_PATH, "scope": "canonical", "limit": 20}
    discovery = {**canonical, "scope": "discovery"}
    first = planner.start("structure", canonical)
    assert {row.evidence.id for row in first.evidence} >= {OPERATOR_ID, CAPACITY_ID}
    navigation = planner.refine("structure", discovery)
    assert not navigation.evidence and navigation.outcome is None
    assert {edge["origin"] for edge in navigation.plan["typed_graph_context"]["edges"]} == {
        "claim",
        "extracted-reference",
    }
    assert planner.refine("structure", discovery).reason == "no-progress"


def test_stable_entity_id_seed_resolves_and_legacy_title_does_not(tmp_path):
    root = tmp_path / "ids"
    legacy = (
        '---\ntitle: "Legacy"\ntags: []\nsummary: "Test page"\nlifecycle: approved\n'
        'visibility: public\nsources:\n  - id: "fixture"\n    title: "Fixture"\n---\n\n'
        "# Legacy\n\nbeacon Legacy.\n"
    )
    _publish(
        root,
        "v1",
        {"alpha.md": _page("Alpha", "alpha", "beacon Alpha."), "legacy.md": legacy},
    )
    planner = _planner(root, tmp_path)
    by_id = planner.start("id", _input("local", seeds=["entity:alpha"], depth=0))
    assert by_id.outcome != "needs_clarification"
    assert by_id.plan["resolved_entity_ids"] == ["entity:alpha"]
    by_title = planner.start("legacy", _input("local", seeds=["Legacy"], depth=0))
    assert by_title.plan["resolved_entity_ids"] == []
    assert not by_title.evidence


@pytest.mark.parametrize(
    "bad",
    [
        {"question": "beacon", "mode": "basic", "limit": None},
        {"question": "beacon", "mode": "local", "seeds": ["Alpha"], "scope": []},
        {"question": "beacon", "mode": "local", "seeds": ["Alpha"], "direction": 1},
        {"question": "beacon", "mode": "local", "seeds": ["Alpha"], "depth": None},
    ],
)
def test_malformed_present_fields_rejected_before_state(publication, tmp_path, capsys, bad):
    state = tmp_path / "requests"
    args = ["query-plan", str(publication), "--state-dir", str(state), "--key", "bad"]
    assert main([*args, "--input", json.dumps(bad)]) == 2
    assert capsys.readouterr().err.startswith("error:")
    assert not list(state.glob("*.json"))


def test_hit_leaves_request_open_until_host_assesses_delivered_evidence(
    publication, tmp_path, capsys
):
    planner = _planner(publication, tmp_path)
    request = _input("local", seeds=["Alpha"], depth=0)
    hit = planner.start("assess", request)
    assert hit.evidence and hit.outcome is None
    facts = planner.read("assess")
    assert facts["outcome"] is None
    assert facts["progress"][-1]["status"] == "evidence_returned"
    delivered = hit.evidence[0].evidence.id
    with pytest.raises(ValueError, match="(?i)not delivered"):
        planner.assess("assess", supporting=[delivered, "evidence:elsewhere"])
    assert planner.read("assess") == facts
    done = _planner(publication, tmp_path).assess("assess", supporting=[delivered])
    assert done.outcome == "sufficient"
    assert done.plan["supporting_evidence_ids"] == [delivered]
    assert _planner(publication, tmp_path).resume("assess", request).outcome == "sufficient"
    state = tmp_path / "requests"
    args = ["query-plan", str(publication), "--state-dir", str(state), "--key", "assess"]
    assert main([*args, "--assess-sufficient", delivered]) == 0
    assert json.loads(capsys.readouterr().out)["outcome"] == "sufficient"


# --- #313 delta recheck: one focused test per surviving finding. ---


def _ctx_publication(tmp_path: Path) -> Path:
    root = tmp_path / "ctx"
    _publish(
        root,
        "v1",
        {
            "alpha.md": _page("Alpha", "alpha", "lighthouse. See [Beta](beta.md)."),
            "beta.md": _page("Beta", "beta", "harbour"),
        },
    )
    return root


def test_enabled_budget_reserves_each_graph_call_and_checks_deadline_before_retrieval(
    valid_publication, tmp_path, monkeypatch
):
    qp = importlib.import_module("lumio_wiki.query_planning")
    root = tmp_path / "seeds"
    _publish(
        root,
        "v1",
        {f"p{i:02}.md": _page(f"Page {i:02}", f"p{i:02}", "beacon seed") for i in range(17)},
    )
    graph_calls, retrieve_calls = [], []
    original_related = lw.KnowledgeBase.related_pages
    original_retrieve = lw.KnowledgeBase.retrieve

    def counted_related(kb, *args, **kwargs):
        graph_calls.append(1)
        return original_related(kb, *args, **kwargs)

    def counted_retrieve(kb, *args, **kwargs):
        retrieve_calls.append(1)
        return original_retrieve(kb, *args, **kwargs)

    monkeypatch.setattr(lw.KnowledgeBase, "related_pages", counted_related)
    monkeypatch.setattr(lw.KnowledgeBase, "retrieve", counted_retrieve)
    seeds = [f"Page {i:02}" for i in range(17)]
    planner = _planner(root, tmp_path, enabled=True)
    result = planner.start("seventeen", _input("local", seeds=seeds, depth=1))
    # One operation covers loading + retrieval; each graph call needs its own.
    assert result.outcome == "budget_exhausted"
    assert len(graph_calls) == 15
    assert planner.read("seventeen")["ledger"]["knowledge_operations"] == 16
    assert not retrieve_calls
    # A graph call that crosses the deadline stops before the retrieval starts.
    clock = [qp.time.time()]
    monkeypatch.setattr(qp.time, "time", lambda: clock[0])

    def slow_related(kb, *args, **kwargs):
        clock[0] += qp.DEADLINE_SECONDS + 1
        return original_related(kb, *args, **kwargs)

    monkeypatch.setattr(lw.KnowledgeBase, "related_pages", slow_related)
    late = planner.start("late", _input("local", seeds=["Page 00"], depth=1))
    assert late.outcome == "budget_exhausted"
    assert "deadline" in late.reason
    assert not retrieve_calls
    # A slow successful load in basic mode stops before retrieval too.
    monkeypatch.setattr(lw.KnowledgeBase, "related_pages", original_related)
    original_visible = qp._visible_set

    def slow_visible(snapshot):
        clock[0] += qp.DEADLINE_SECONDS + 1
        return original_visible(snapshot)

    monkeypatch.setattr(qp, "_visible_set", slow_visible)
    slow = planner.start("slow-basic", _input("basic"))
    assert slow.outcome == "budget_exhausted"
    assert "deadline" in slow.reason
    assert not retrieve_calls

    # The per-call boundary can finish after the deadline, even after the anchor was read.
    monkeypatch.setattr(qp, "_visible_set", original_visible)
    claims = _publish_claims(tmp_path / "claims")

    def slow_bound(rows):
        clock[0] += qp.DEADLINE_SECONDS + 1
        return rows, []

    typed = qp.QueryPlanner(
        PublishedFilesystemLocation(claims),
        tmp_path / "requests",
        config={"query_plan": {"work_budget_enabled": True}},
        bound=slow_bound,
    ).start("late-typed", _TYPED_PATH)
    assert typed.outcome == "budget_exhausted" and "deadline" in typed.reason
    assert not typed.evidence
    consumed = typed.plan["budget"]["consumed"]
    assert (consumed["knowledge_operations"], consumed["evidence_characters"]) == (3, 0)

    # Alpha has 1,000 parallel Claims plus its authored link to Beta. Its cutoff
    # must not suppress the independent Delta -> Gamma walk.
    source = published_version_path(valid_publication, "v1")
    pages = {
        f"concepts/{path.name}": path.read_text(encoding="utf-8")
        for path in (source / "concepts").glob("*.md")
    }
    claims = "".join(
        f"  - id: claim:alpha-beta-{i}\n    predicate: operated-by\n"
        '    object: "entity:beta"\n    status: accepted\n    evidence:\n      - lines: [5, 5]\n'
        for i in range(1000)
    )
    pages["concepts/alpha.md"] = pages["concepts/alpha.md"].replace(
        "\n---\n", f"\nclaims:\n{claims}---\n", 1
    )
    pages["concepts/delta.md"] += "See [Gamma](gamma.md).\n"
    root = tmp_path / "two-walks"
    _publish(root, "v1", {"lumio.yaml": _CLAIM_CONTROL, **pages})
    monkeypatch.setenv("LUMIO_RETRIEVAL_GRAPH_BUDGET_ENABLED", "true")
    planner = _planner(root, tmp_path, enabled=True)
    local = _input("local", seeds=["Alpha", "Delta"], depth=1)
    original = planner.start("two-walks-unprojected", local)
    projected = planner.start("two-walks-projected", {**local, "projection": "graph_context"})
    assert original.plan["graph_context"] == ["Beta", "Gamma"]
    assert projected.plan["graph_context"] == ["Beta", "Gamma"]
    assert {"reason": "edge_limit"} in projected.plan["typed_graph_context"]["omitted"]
    assert projected.plan["budget"]["consumed"]["knowledge_operations"] == 4


def test_enabled_replay_does_not_redeliver_evidence_text(tmp_path, capsys):
    big = tmp_path / "big"
    _publish(big, "v1", {"big.md": _page("Big", "big", "beacon " + "x" * 25_000)})
    request = _input("basic")
    first = _planner(big, tmp_path, enabled=True).start("big", request)
    supplied = sum(len(row.evidence.text) for row in first.evidence)
    assert supplied > 25_000
    args = ["query-plan", str(big), "--state-dir", str(tmp_path / "requests"), "--key", "big"]
    assert main([*args, "--input", json.dumps(request), "--resume"]) == 0
    replayed = json.loads(capsys.readouterr().out)
    assert [row["evidence"]["id"] for row in replayed["evidence"]] == [
        row.evidence.id for row in first.evidence
    ]
    assert all(not row["evidence"]["text"] and not row["snippet"] for row in replayed["evidence"])
    assert _planner(big, tmp_path).read("big")["ledger"]["evidence_characters"] == supplied

    # Graph replay keeps locators, never literal payloads or passage text.
    claims = _publish_claims(tmp_path / "claims")
    planner = _planner(claims, tmp_path)
    local = {
        "question": "beacon",
        "mode": "local",
        "seeds": ["A"],
        "depth": 0,
        "limit": 40,
        "projection": "graph_context",
    }
    live = planner.start("literal", local)
    assert live.evidence[0].evidence.id == CAPACITY_ID  # the only anchor at depth 0
    assert "large" in json.dumps(live.plan["typed_graph_context"])
    replay = planner.resume("literal", local)
    stored = json.dumps(replay.plan["typed_graph_context"])
    assert "large" not in stored and "claim:a-capacity" in stored
    assert "literal_value_not_replayed" in stored
    # Terminal outcomes: unsupported refuses a new read, a sufficient assessment allows it.
    stalled = planner.refine("literal", local)
    assert (stalled.outcome, stalled.reason) == ("unsupported", "no-progress")
    with pytest.raises(ValueError):
        planner.read_passage("literal", evidence_id=CAPACITY_ID, read_key="r1")
    planner.start("assessed", local)
    planner.assess("assessed", supporting=[CAPACITY_ID])
    after = planner.read_passage("assessed", evidence_id=CAPACITY_ID, read_key="r1")
    assert [row.evidence.text for row in after.evidence] == ["Capacity is large."]
    assert planner.resume("assessed", local).outcome == "sufficient"


def test_resume_retries_unfinished_refinement_with_its_own_input(
    publication, tmp_path, monkeypatch
):
    planner = _planner(publication, tmp_path, enabled=True)
    initial = _input("local", seeds=["Alpha"], depth=0)
    first = planner.start("pending", initial)
    assert _titles(first) == {"Alpha"}
    _fail_retrieve_once(monkeypatch)
    with pytest.raises(RuntimeError, match="adapter failed"):
        planner.refine("pending", {**initial, "depth": 1})
    resumed = _planner(publication, tmp_path, enabled=True).resume("pending", initial)
    assert "Beta" in _titles(resumed)
    assert resumed.plan["depth"] == 1
    facts = planner.read("pending")
    assert [step["step"] for step in facts["progress"]] == ["initial", "refinement"]
    assert facts["ledger"]["refinements"] == 1
    assert facts["ledger"]["knowledge_operations"] == 2 + 2 + 2


def test_completed_assessment_cannot_be_overwritten_by_refinement(publication, tmp_path):
    planner = _planner(publication, tmp_path)
    request = _input("local", seeds=["Alpha"], depth=0)
    hit = planner.start("final", request)
    planner.assess("final", supporting=[hit.evidence[0].evidence.id])
    with pytest.raises(ValueError, match="(?i)conflict"):
        planner.refine("final", request)
    with pytest.raises(ValueError, match="(?i)conflict"):
        planner.start("final", {**request, "depth": 1})
    assert planner.resume("final", request).outcome == "sufficient"


@pytest.mark.parametrize("enabled", [False, True])
def test_no_progress_drops_delivered_rows_and_new_neighbour_keeps_request_open(tmp_path, enabled):
    root = _ctx_publication(tmp_path)
    planner = _planner(root, tmp_path, enabled=enabled)
    basic = {"question": "lighthouse", "mode": "basic"}
    planner.start("stall", basic)
    stalled = planner.refine("stall", basic)
    assert (stalled.outcome, stalled.reason) == ("unsupported", "no-progress")
    assert not stalled.evidence
    local = {"question": "lighthouse", "mode": "local", "seeds": ["Alpha"], "depth": 0}
    hit = planner.start("neighbour", local)
    deeper = planner.refine("neighbour", {**local, "depth": 1})
    assert "Beta" in deeper.plan["graph_context"]
    assert deeper.outcome is None
    done = planner.assess("neighbour", supporting=[hit.evidence[0].evidence.id])
    assert done.outcome == "sufficient"
