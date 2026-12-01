"""Retained report behavior on an independently authored published graph (#119)."""

from __future__ import annotations

import copy
import hashlib
from pathlib import Path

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


def _publication(root: Path, version: str = "v1", *, namespace: str = "fixture-kb"):
    target = published_version_path(root, version)
    target.mkdir(parents=True)
    (target / "lumio.yaml").write_text(
        "version: 2\nmode: categorized\ncategories:\n  - name: concepts\n"
        "ontology:\n  entity_types:\n    concept: {}\n  predicates:\n"
        "    related-to:\n      subject_types: [concept]\n      object_types: [concept]\n",
        encoding="utf-8",
    )
    pages = {}
    for name in "abcdef":
        claim = ""
        if name in "ac":
            other = "b" if name == "a" else "d"
            claim = (
                f"claims:\n  - id: claim:{name}-{other}\n    predicate: related-to\n"
                f'    object: "entity:{other}"\n    status: accepted\n'
                "    evidence:\n      - lines: [3, 3]\n"
            )
        link = " See [C](c.md) and [E](e.md)." if name == "b" else ""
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
    content = canonical_content(_FilesystemKbSource(target))
    manifest = build_published_manifest(
        version, lw.fingerprint_sources(target).digest, content, namespace=namespace
    )
    (target / MANIFEST_OBJECT).write_bytes(msgspec.json.encode(manifest))
    published_pointer_path(root).write_bytes(msgspec.json.encode(S3Pointer(version=version)))
    snapshot = PublishedFilesystemLocation(root, version=version).resolve()
    assert snapshot.validation_report.is_valid, str(snapshot.validation_report)
    return snapshot, pages


def test_published_snapshot_keeps_original_namespace_when_root_is_replaced(tmp_path):
    root = tmp_path / "published"
    original, _ = _publication(root)
    root.rename(tmp_path / "original")
    replacement, _ = _publication(root, namespace="other-kb")
    assert original.published_version == replacement.published_version
    assert original.fingerprint == replacement.fingerprint
    assert original.namespace == "fixture-kb"
    assert replacement.namespace == "other-kb"
    with pytest.raises(AttributeError):
        original.namespace = "other-kb"  # type: ignore[misc]


def test_report_sets_preserve_exact_bundles_and_history(tmp_path):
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
