"""Retained report behavior on an independently authored published graph (#119)."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import lumio_wiki as lw
import msgspec
import pytest
from lumio_wiki.knowledge_base import _FilesystemKbSource, canonical_content
from lumio_wiki.location import (
    MANIFEST_OBJECT,
    PublishedFilesystemLocation,
    published_pointer_path,
    published_version_path,
)
from lumio_wiki.s3_location import S3Pointer, build_published_manifest


def _field(record, name):
    return record[name] if isinstance(record, dict) else getattr(record, name)


def _publication(
    root: Path,
    version: str = "v1",
    *,
    namespace: str = "fixture-kb",
    cliques: tuple[str, ...] | None = None,
):
    target = published_version_path(root, version)
    target.mkdir(parents=True)
    (target / "lumio.yaml").write_text(
        "version: 2\nmode: categorized\ncategories:\n  - name: concepts\n"
        "ontology:\n  entity_types:\n    concept: {}\n  predicates:\n"
        "    related-to:\n      subject_types: [concept]\n      object_types: [concept]\n",
        encoding="utf-8",
    )
    pages = {}
    for name in "".join(cliques) if cliques else "abcdef":
        neighbors = (
            [other for group in cliques if name in group for other in group if other > name]
            if cliques
            else {"a": ["b"], "c": ["d"]}.get(name, [])
        )
        claim = "claims:\n" if neighbors else ""
        for other in neighbors:
            claim += (
                f"  - id: claim:{name}-{other}\n    predicate: related-to\n"
                f'    object: "entity:{other}"\n    status: accepted\n'
                "    evidence:\n      - lines: [3, 3]\n"
            )
        link = " See [C](c.md) and [E](e.md)." if name == "b" and not cliques else ""
        page = (
            f'---\nid: "entity:{name}"\ntitle: "{name.upper()}"\n'
            'entity_types: [concept]\ntags: [test]\nsummary: "Fixture"\n'
            "lifecycle: approved\nvisibility: public\nsources:\n"
            "  - id: fixture\n    title: Fixture\n"
            f"{claim}---\n# {name.upper()}\n\nAlex proposed 30-day retention.{link}\n"
        )
        path = target / "concepts" / f"{name}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(page, encoding="utf-8")
        line = page.splitlines().index(f"Alex proposed 30-day retention.{link}") + 1
        pages[f"entity:{name}"] = (
            f"concepts/{name}.md#L{line}-{line}",
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
    return _finish_publication(root, version, namespace), pages


def _finish_publication(root: Path, version: str, namespace: str):
    target = published_version_path(root, version)
    content = canonical_content(_FilesystemKbSource(target))
    manifest = build_published_manifest(
        version, lw.fingerprint_sources(target).digest, content, namespace=namespace
    )
    (target / MANIFEST_OBJECT).write_bytes(msgspec.json.encode(manifest))
    published_pointer_path(root).write_bytes(msgspec.json.encode(S3Pointer(version=version)))
    snapshot = PublishedFilesystemLocation(root, version=version).resolve()
    assert snapshot.validation_report.is_valid, str(snapshot.validation_report)
    return snapshot


def test_published_snapshot_keeps_original_namespace_when_root_is_replaced(tmp_path):
    root = tmp_path / "published"
    original, _ = _publication(root)
    root.rename(tmp_path / "original")
    replacement, _ = _publication(root, namespace="other-kb")
    assert original.published_version == replacement.published_version
    assert original.fingerprint == replacement.fingerprint
    assert original.namespace == "fixture-kb"
    assert replacement.namespace == "other-kb"
    assert original.audience_identity == replacement.audience_identity == "full-publication"
    with pytest.raises(AttributeError):
        original.namespace = "other-kb"  # type: ignore[misc]


def test_legacy_publication_refuses_community_preparation_without_changing_reads(tmp_path):
    root = tmp_path / "published"
    legacy, _ = _publication(root, namespace="")
    assert legacy.lookup_by_title("A")[0].id == "entity:a"
    planner = lw.QueryPlanner(PublishedFilesystemLocation(root), tmp_path / "requests")
    for mode, seeds in (("basic", []), ("local", ["entity:a"]), ("path", ["entity:a", "entity:b"])):
        options = {"seeds": seeds} if seeds else {}
        assert planner.start(
            f"legacy-{mode}", {"question": "retention", "mode": mode, **options}
        ).evidence

    def prepare(snapshot):
        return lw.prepare_communities(
            snapshot,
            store=tmp_path / "reports",
            scope="canonical",
            request_key="same-key",
            seed=17,
            resolution=1.0,
            generator={"host": "fixture", "model": "synthetic", "parameters": {}},
        )

    with pytest.raises(lw.KnowledgeBaseError, match="namespace"):
        prepare(legacy)
    named, _ = _publication(root, version="v2")
    assert prepare(named)["namespace"] == "fixture-kb"


def test_community_ids_survive_merge_split_and_break_overlap_ties(tmp_path):
    root = tmp_path / "published"

    def ids(version, groups):
        snapshot, _ = _publication(root, version, cliques=groups)
        manifest = lw.prepare_communities(
            snapshot,
            store=tmp_path / "reports",
            scope="canonical",
            request_key=version,
            seed=17,
            resolution=1.0,
            generator={"host": "fixture", "model": "synthetic", "parameters": {}},
        )
        result = {
            "".join(member["entity_id"].removeprefix("entity:") for member in c["members"]): c[
                "community_id"
            ]
            for c in manifest["communities"]
            if c["level"] == 0
        }
        assert set(result) == set(groups)
        assert len(set(result.values())) == len(groups)
        return result

    before = ids("v1", ("ab", "c", "d", "e"))
    merged = ids("v2", ("abcde",))
    # AB's overlap of two beats each isolate's one.
    assert merged["abcde"] == before["ab"]
    split = ids("v3", ("ab", "cde"))
    # CDE now wins the old AB ID by 3:2, so the new AB needs a different ID.
    assert split["cde"] == before["ab"]
    assert split["ab"] != before["ab"]
    tied = ids("v4", ("ac", "b", "de"))
    # DE wins the old CDE ID by overlap of two. AC and B tie for the other ID;
    # the sorted new membership (A,C) sorts before (B,).
    assert tied["de"] == split["cde"]
    assert tied["ac"] == split["ab"]


@pytest.mark.parametrize("stage", ["prepare", "activate"])
def test_preparation_budget_is_optional_separate_and_preserves_active_set(
    tmp_path, monkeypatch, stage
):
    root = tmp_path / "published"
    snapshot, pages = _publication(root, cliques=("ab",))
    store = tmp_path / "reports"
    clock = [1000.0]
    monkeypatch.setattr("lumio_wiki.community_reports.time", SimpleNamespace(time=lambda: clock[0]))
    budget = {
        "enabled": True,
        "max_pages": 2,
        "max_edges": 1,
        "max_report_bytes": 1000,
        "deadline_seconds": 2.0,
    }

    def prepare(key, policy):
        return vars(lw)["prepare_communities"](
            snapshot,
            store=store,
            scope="canonical",
            request_key=key,
            seed=17,
            resolution=1.0,
            generator={"host": "fixture", "model": "synthetic", "parameters": {}},
            preparation_budget=policy,
        )

    def reports(manifest):
        evidence_id, digest = pages["entity:a"]
        return {
            "reports": [
                {
                    "report_id": "ab",
                    "community_id": manifest["communities"][0]["community_id"],
                    "sections": [
                        {
                            "section_id": "summary",
                            "text": "Thème retention\n",
                            "member_evidence": [
                                {"evidence_id": evidence_id, "sha256": digest},
                            ],
                        }
                    ],
                }
            ]
        }

    def activate(manifest, expect, policy, content=None):
        return vars(lw)["activate_community_reports"](
            snapshot,
            store=store,
            request_key=manifest["request_key"],
            manifest_id=manifest["manifest_id"],
            reports=content or reports(manifest),
            expected_active=expect,
            preparation_budget=policy,
        )

    def no_clock():
        pytest.fail("a disabled preparation budget must not consult the clock")

    with monkeypatch.context() as patch:
        patch.setattr("lumio_wiki.community_reports.time", SimpleNamespace(time=no_clock))
        off = prepare("off", {"enabled": False})
        assert "budget" not in off
        a = activate(off, None, None)
        assert "budget" not in a
    with pytest.raises(ValueError, match="max_edges"):
        prepare("invalid", {"enabled": True, "max_pages": 2})
    with pytest.raises((ValueError, lw.KnowledgeBaseError), match="max_pages"):
        prepare("too-many-pages", {**budget, "max_pages": 1})
    triangle, _ = _publication(tmp_path / "triangle", cliques=("abc",))
    with pytest.raises((ValueError, lw.KnowledgeBaseError), match="max_edges"):
        vars(lw)["prepare_communities"](
            triangle,
            store=store,
            scope="canonical",
            request_key="too-many-edges",
            seed=17,
            resolution=1.0,
            generator={"host": "fixture", "model": "synthetic", "parameters": {}},
            preparation_budget={**budget, "max_pages": 3},
        )

    # Exactly two pages and one undirected edge fit. Host drafting takes much
    # longer than either operation's independent deadline.
    b = prepare("on", budget)
    assert b["budget"]["consumed"] == {"pages": 2, "edges": 1}
    clock[0] += 100
    assert prepare("on", budget) == b
    too_large = reports(b)
    too_large["reports"][0]["sections"][0]["text"] = "é" * 501
    serialized = json.dumps(too_large, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    assert len(serialized) < 1000 < len(serialized.encode("utf-8"))
    with pytest.raises((ValueError, lw.KnowledgeBaseError), match="max_report_bytes"):
        activate(b, a["report_set_id"], budget, too_large)
    global_query = {"question": "retention", "mode": "global"}
    planner = lw.QueryPlanner(
        PublishedFilesystemLocation(root), tmp_path / "queries", report_store=store
    )
    context = planner.start("after-refusal", global_query).plan["global_context"]
    assert isinstance(context, dict) and context["report_set_id"] == a["report_set_id"]
    clock[0] += 3
    with pytest.raises((ValueError, lw.KnowledgeBaseError), match="deadline"):
        activate(b, a["report_set_id"], budget)
    c = prepare("new-key", budget)
    clock[0] += 100
    accepted = activate(c, a["report_set_id"], budget)
    clock[0] += 100
    assert activate(c, a["report_set_id"], budget) == accepted

    late_manifest = prepare("slow-activation", budget) if stage == "activate" else None
    authored_page = snapshot.knowledge_base.canonical_pages["concepts/a.md"]
    sha256 = hashlib.sha256
    start = clock[0]

    def slow_sha256(raw=b"", **kwargs):
        if raw == authored_page:
            clock[0] = start + 3  # whole-page binding consumes more than the two-second budget
        return sha256(raw, **kwargs)

    def operation():
        if late_manifest is None:
            return prepare("slow-preparation", budget)
        return activate(late_manifest, accepted["report_set_id"], budget)

    with monkeypatch.context() as patch:
        patch.setattr(hashlib, "sha256", slow_sha256)
        with pytest.raises(ValueError, match="deadline"):
            operation()
    assert clock[0] == start + 3
    with pytest.raises(ValueError, match="deadline"):
        operation()  # a now-fast retry cannot obtain a fresh deadline
    after_timeout = planner.start("after-timeout", global_query).plan["global_context"]
    assert isinstance(after_timeout, dict)
    assert after_timeout["report_set_id"] == accepted["report_set_id"]


def test_named_flat_publication_discloses_authorized_idless_page(tmp_path):
    root = tmp_path / "published"
    target = published_version_path(root, "v1")
    target.mkdir(parents=True)
    (target / "legacy.md").write_text(
        '---\ntitle: "Legacy"\ntags: [fixture]\nsummary: "Fixture"\n'
        "lifecycle: approved\nvisibility: public\nsources:\n  - id: fixture\n    title: Fixture\n"
        "---\n# Legacy\n\nRetain exact passages.\n"
    )
    snapshot = _finish_publication(root, "v1", "fixture-kb")
    store = tmp_path / "reports"
    manifest = lw.prepare_communities(
        snapshot,
        store=store,
        scope="canonical",
        request_key="flat",
        seed=17,
        resolution=1.0,
        generator={"host": "fixture", "model": "synthetic", "parameters": {}},
    )
    assert manifest["unclustered"] == [{"page_ref": "page:legacy.md", "title": "Legacy"}]
    assert manifest["communities"] == []
    lw.activate_community_reports(
        snapshot,
        store=store,
        request_key="flat",
        manifest_id=manifest["manifest_id"],
        expected_active=None,
        reports={"reports": []},
    )
    planner = lw.QueryPlanner(
        PublishedFilesystemLocation(root), tmp_path / "plans", report_store=store
    )
    result = planner.start("flat", {"mode": "global", "question": "retain passages"})
    context = result.plan["global_context"]
    assert isinstance(context, dict) and context["coverage"] == {
        "eligible_pages": ["page:legacy.md"],
        "selected_pages": [],
        "omitted_pages": ["page:legacy.md"],
        "isolates": [],
        "unclustered": ["page:legacy.md"],
        "overlap": False,
    }
    assert result.outcome == "unsupported"
    assert result.evidence == context["sections"] == []


def test_report_sets_preserve_exact_bundles_and_history(tmp_path, capsys, monkeypatch):
    import anyio
    from lumio_wiki import mcp_server
    from lumio_wiki.cli import main
    from mcp.server.mcpserver.exceptions import ToolError

    snapshot, pages = _publication(tmp_path / "published")
    store = tmp_path / "reports"
    generator = {"host": "fixture", "model": "synthetic", "parameters": {}}
    assert hasattr(lw, "prepare_communities"), "community preparation is not available"
    prepare = vars(lw)["prepare_communities"]
    activate = vars(lw)["activate_community_reports"]
    read = vars(lw)["read_report"]

    def preparation(scope, key):
        return prepare(
            snapshot,
            store=store,
            scope=scope,
            request_key=key,
            seed=17,
            resolution=1.0,
            generator=generator,
        )

    canonical = preparation("canonical", "prepare-a")
    retry = preparation("canonical", "prepare-a")
    assert _field(canonical, "manifest_id") == _field(retry, "manifest_id")
    discovery = preparation("discovery", "prepare-discovery")
    assert _field(canonical, "scope") == "canonical"
    assert _field(discovery, "scope") == "discovery"
    communities = _field(canonical, "communities")
    discovered = _field(discovery, "communities")

    def members(community):
        return frozenset(_field(m, "entity_id") for m in _field(community, "members"))

    assert any(members(c) == {"entity:e"} and _field(c, "isolate") for c in communities)
    assert any(members(c) == {"entity:f"} and _field(c, "isolate") for c in discovered)
    assert any("entity:e" in members(c) for c in discovered)
    assert all(not _field(c, "isolate") for c in discovered if "entity:e" in members(c))
    assert all(
        not ({"entity:a", "entity:b"} & members(c) and {"entity:c", "entity:d"} & members(c))
        for c in communities
    )
    assert {_field(c, "community_id") for c in communities}.isdisjoint(
        {_field(c, "community_id") for c in discovered}
    )

    def reports(manifest, text):
        result = []
        for community in _field(manifest, "communities"):
            cid = _field(community, "community_id")
            entity = sorted(members(community))[0]
            evidence_id, digest = pages[entity]
            result.append(
                {
                    "report_id": f"report-{cid}",
                    "community_id": cid,
                    "sections": [
                        {
                            "section_id": "summary",
                            "text": text,
                            "member_evidence": [{"evidence_id": evidence_id, "sha256": digest}],
                        }
                    ],
                }
            )
        return {"reports": result}

    a_text = "The company adopted 30-day retention.\n"
    a_reports = reports(canonical, a_text)
    a = activate(
        snapshot,
        store=store,
        request_key="prepare-a",
        manifest_id=_field(canonical, "manifest_id"),
        reports=a_reports,
        expected_active=None,
    )
    a_id = _field(a, "report_set_id")
    same = activate(
        snapshot,
        store=store,
        request_key="prepare-a",
        manifest_id=_field(canonical, "manifest_id"),
        reports=a_reports,
        expected_active=None,
    )
    assert _field(same, "report_set_id") == a_id
    first = a_reports["reports"][0]

    def read_a():
        return read(
            snapshot,
            store=store,
            report_set_id=a_id,
            report_id=first["report_id"],
            section_id="summary",
        )

    observed = read_a()
    assert _field(observed, "text") == a_text
    assert _field(observed, "sha256") == hashlib.sha256(a_text.encode()).hexdigest()
    assert _field(observed, "status") == "generated-unverified"
    args = [
        "read-report",
        str(tmp_path / "published"),
        "--store",
        str(store),
        "--report-set",
        a_id,
        "--report-id",
        first["report_id"],
        "--section-id",
        "summary",
        "--published-version",
        "v1",
    ]
    assert main(args) == 0
    readback = json.loads(capsys.readouterr().out)
    assert readback["text"] == a_text
    assert readback["coverage"]["eligible_pages"] == [f"entity:{name}" for name in "abcdef"]
    assert main([*args, "--max-characters", "2"]) == 0
    bounded = json.loads(capsys.readouterr().out)
    assert "text" not in bounded and bounded["omitted"][0]["reason"] == "max_characters"
    location = PublishedFilesystemLocation(tmp_path / "published", version="v1")
    server = vars(mcp_server)["build_server"](location, report_store=store)

    async def open_stdio(version):
        return await server.call_tool(
            "read_report",
            {
                "report_set_id": a_id,
                "report_id": first["report_id"],
                "section_id": "summary",
                "published_version": version,
            },
        )

    tool_result = anyio.run(open_stdio, "v1")
    assert not tool_result.is_error
    assert json.loads(tool_result.content[0].text)["text"] == a_text
    with pytest.raises(ToolError, match="pinned version"):
        anyio.run(open_stdio, "v2")
    refs = _field(observed, "member_evidence")
    expected_refs = first["sections"][0]["member_evidence"]
    assert [(_field(ref, "evidence_id"), _field(ref, "sha256")) for ref in refs] == [
        (ref["evidence_id"], ref["sha256"]) for ref in expected_refs
    ]

    planner = vars(lw)["QueryPlanner"](
        PublishedFilesystemLocation(tmp_path / "published"),
        tmp_path / "requests",
        report_store=store,
    )
    query = {"question": "retention", "mode": "global", "scope": "canonical", "limit": 40}
    pinned = planner.start("pinned-a", query)
    context = _field(_field(pinned, "plan"), "global_context")
    assert context["report_set_id"] == a_id
    section = context["sections"][0]
    citation = {
        name: _field(section, name) for name in ("report_set_id", "report_id", "section_id")
    }
    member = _field(_field(section, "member_evidence")[0], "evidence_id")
    with pytest.raises((ValueError, lw.KnowledgeBaseError)):
        planner.assess("pinned-a", supporting=[], report_citations=[citation])
    with pytest.raises((ValueError, lw.KnowledgeBaseError)):
        planner.assess("pinned-a", supporting=["unknown#L1-1"], report_citations=[citation])
    assessed = planner.start("assess-a", query)
    assert _field(_field(assessed, "plan"), "global_context")["report_set_id"] == a_id
    assert planner.assess("assess-a", supporting=[member], report_citations=[citation]).outcome == (
        "sufficient"
    )
    wrong_scope = planner.start("wrong-scope", {**query, "scope": "discovery"})
    assert _field(wrong_scope, "outcome") == "capability_unavailable"
    _publication(tmp_path / "other-published", version="v2")
    other_planner = vars(lw)["QueryPlanner"](
        PublishedFilesystemLocation(tmp_path / "other-published"),
        tmp_path / "other-requests",
        report_store=store,
    )
    wrong_version = other_planner.start("wrong-version", query)
    assert _field(wrong_version, "outcome") == "capability_unavailable"

    b_manifest = preparation("canonical", "prepare-b")
    assert {members(c): _field(c, "community_id") for c in communities} == {
        members(c): _field(c, "community_id") for c in _field(b_manifest, "communities")
    }
    b_reports = reports(b_manifest, "A different report for the same graph.\n")
    tampered = copy.deepcopy(b_reports)
    tampered["reports"][0]["sections"][0]["member_evidence"][0]["sha256"] = "0" * 64
    with pytest.raises((ValueError, lw.KnowledgeBaseError)):
        activate(
            snapshot,
            store=store,
            request_key="prepare-b",
            manifest_id=_field(b_manifest, "manifest_id"),
            reports=tampered,
            expected_active=a_id,
        )
    invalid = {"reports": b_reports["reports"][:-1]}
    with pytest.raises((ValueError, lw.KnowledgeBaseError)):
        activate(
            snapshot,
            store=store,
            request_key="prepare-b",
            manifest_id=_field(b_manifest, "manifest_id"),
            reports=invalid,
            expected_active=a_id,
        )
    assert _field(read_a(), "text") == a_text
    after_failure = planner.start("after-failure", query)
    assert _field(_field(after_failure, "plan"), "global_context")["report_set_id"] == a_id
    b = activate(
        snapshot,
        store=store,
        request_key="prepare-b",
        manifest_id=_field(b_manifest, "manifest_id"),
        reports=b_reports,
        expected_active=a_id,
    )
    assert _field(b, "report_set_id") != a_id
    assert _field(read_a(), "text") == a_text
    resumed = planner.resume("pinned-a", query)
    assert _field(_field(resumed, "plan"), "global_context")["report_set_id"] == a_id
    fresh = planner.start("fresh-b", query)
    assert _field(_field(fresh, "plan"), "global_context")["report_set_id"] == _field(
        b, "report_set_id"
    )

    hierarchy = prepare(
        snapshot,
        store=store,
        scope="discovery",
        request_key="frontier",
        seed=17,
        resolution=0.5,
        generator=generator,
    )
    groups = hierarchy["communities"]
    connected = {f"entity:{name}" for name in "abcde"}
    parent = next(c for c in groups if members(c) == connected)
    assert any(members(c) < connected and c["level"] < parent["level"] for c in groups)
    submission = reports(hierarchy, "Other topic.\n")
    parent_id = parent["community_id"]
    preferred = next(r for r in submission["reports"] if r["community_id"] == parent_id)
    preferred["sections"][0]["text"] = "Retention themes.\n"
    activated = activate(
        snapshot,
        store=store,
        request_key="frontier",
        manifest_id=hierarchy["manifest_id"],
        reports=submission,
        expected_active=None,
    )
    result = planner.start("frontier", {**query, "scope": "discovery"})
    frontier = result.plan["global_context"]
    assert frontier["report_set_id"] == activated["report_set_id"]
    assert frontier["sections"][0]["report_id"] == preferred["report_id"]
    assert frontier["coverage"]["selected_pages"] == ["entity:a", "entity:f"]
    assert [s["coverage"]["selected_pages"] for s in frontier["sections"]] == [
        ["entity:a"],
        ["entity:f"],
    ]
    assert frontier["coverage"]["omitted_pages"] == [f"entity:{name}" for name in "bcde"]
    assert not frontier["coverage"]["overlap"]
    assert len(result.evidence) == 2
    assert any(item["reason"] == "overlapping-community" for item in frontier["omitted"])

    clock = [1000.0]

    def cross_deadline(rows):
        if len(rows) == 2:  # the first section already fit; processing the second takes time
            clock[0] = 1090.0
        return rows, []

    with monkeypatch.context() as patch:
        patch.setattr("lumio_wiki.query_planning.time", SimpleNamespace(time=lambda: clock[0]))
        limited = lw.QueryPlanner(
            location,
            tmp_path / "timed-requests",
            report_store=store,
            config={"query_plan": {"work_budget_enabled": True}},
            bound=cross_deadline,
        )
        timed = limited.start("late", {**query, "scope": "discovery"})
    assert clock[0] == 1090.0
    assert timed.outcome == "budget_exhausted" and "deadline" in (timed.reason or "")
    timed_context, ledger = timed.plan["global_context"], timed.plan["budget"]
    assert isinstance(timed_context, dict) and isinstance(ledger, dict)
    assert timed.evidence == [] and timed_context["sections"] == []
    assert ledger["consumed"]["evidence_characters"] == 0
    assert ledger["consumed"]["knowledge_operations"] == 3
    assert any(
        item.get("report_id") == preferred["report_id"]
        and item.get("section_id") == "summary"
        and item["reason"] == "budget_exhausted"
        for item in timed_context["omitted"]
    )
    assert planner.refine("wrong-scope", {**query, "scope": "discovery"}).outcome == (
        "capability_unavailable"
    )
