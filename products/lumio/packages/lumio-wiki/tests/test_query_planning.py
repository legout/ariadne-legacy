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
    publication, tmp_path, mode, extra, titles, ids
):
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


def test_refinement_finds_new_support_without_changing_question(publication, tmp_path):
    planner = _planner(publication, tmp_path)
    initial = _input("local", seeds=["Alpha"], scope="discovery", direction="outgoing", depth=0)
    first = planner.start("refine", initial)
    assert _titles(first) == {"Alpha"}
    follow_up = {**initial, "depth": 1}
    second = planner.refine("refine", follow_up)
    assert "Beta" in _titles(second)
    assert second.plan["question"] == "beacon"
    assert second.plan["published_version"] == "v1"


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


def test_enabled_evidence_accounting_is_cumulative_per_distinct_unit(tmp_path):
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
    tmp_path, monkeypatch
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
