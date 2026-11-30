from __future__ import annotations

import importlib
import importlib.util
import json
import re
import shutil
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

import pytest
import yaml
from lumio_wiki.knowledge_base import load_knowledge_base

ROOT = Path(__file__).parents[3]
FIXTURES = ROOT / "tests" / "fixtures"


def test_okf_export_and_import_use_only_portable_foundation(tmp_path: Path):
    from lumio_wiki.okf import (
        export_okf_profile1,
        export_okf_profile2,
        import_okf_profile1,
        import_okf_profile2,
    )

    kb, report = load_knowledge_base(FIXTURES / "valid")
    assert report.is_valid
    exported = export_okf_profile1(kb.public_pages())
    assert exported.public_page_count == len(kb.public_pages())
    assert "index.md" in exported.files

    bundle = tmp_path / "bundle"
    for relative, content in exported.files.items():
        target = bundle / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    imported = import_okf_profile1(bundle)
    assert imported.proposed_pages
    assert imported.navigation_index_count >= 1
    assert {page.title for page in imported.proposed_pages} == {
        page.title for page in kb.public_pages()
    }

    exported_v2 = export_okf_profile2(kb.public_pages())
    assert exported_v2.profile_version == 2
    assert "sources:" in exported_v2.files["overview.md"]
    bundle_v2 = tmp_path / "bundle-v2"
    for relative, content in exported_v2.files.items():
        target = bundle_v2 / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    imported_v2 = import_okf_profile2(bundle_v2)
    assert imported_v2.profile_version == 2
    assert {page.title for page in imported_v2.proposed_pages} == {
        page.title for page in kb.public_pages()
    }


def _lumio_core_compat_available() -> bool:
    """ADR-0025: the temporary ``lumio.core`` compatibility surface lives in
    the private application repository; skip these alias checks when it (and
    therefore the application) is not installed."""
    return importlib.util.find_spec("lumio") is not None


@pytest.mark.skipif(
    not _lumio_core_compat_available(),
    reason="lumio.core lives in the private app repo (ADR-0025)",
)
def test_legacy_okf_module_aliases_the_new_owner():
    assert importlib.import_module("lumio.core.okf") is importlib.import_module("lumio_wiki.okf")


def test_okf_percent_encoded_link_to_included_target_is_not_broken():
    from lumio_wiki.knowledge_base import CompiledPage
    from lumio_wiki.okf import export_okf_profile1, export_okf_profile2

    def page(title: str, path: str, body: str = "") -> CompiledPage:
        return CompiledPage(
            path=path,
            title=title,
            id=f"entity:{title.lower().replace(' ', '-')}",
            entity_types=["concept"],
            summary=f"{title} summary",
            lifecycle="approved",
            visibility="public",
            body=body,
        )

    pages = [
        page(
            "X",
            "computations/x.md",
            "[m](../metrics/event%20count.md#top) [g](../gone.md)\n"
            "[n](..%2Fmetrics/event%20count.md#top)\n",
        ),
        page("Event Count", "metrics/event count.md"),
    ]
    for export in (export_okf_profile1, export_okf_profile2):
        broken = export(pages).broken_body_links
        assert [(b.source_path, b.count) for b in broken] == [("computations/x.md", 1)]


def _profile3_pages():
    from lumio_wiki.records import Claim, CompiledPage

    return [
        CompiledPage(
            path="concepts/a.md",
            title="A",
            id="entity:a",
            summary="A",
            tags=["ops"],
            lifecycle="approved",
            visibility="public",
            review_after="2027-01-01",
            claims=[
                Claim(id="claim:a-b", predicate="related_to", object="entity:b", status="accepted")
            ],
            body="\n# A\n",
        ),
        CompiledPage(
            path="concepts/b.md", title="B", id="entity:b", visibility="public", body="\n# B\n"
        ),
    ]


def _frontmatter(markdown):
    _, header, body = markdown.split("---", 2)
    return yaml.safe_load(header), body


def test_profile3_profile2_bytes_unchanged():
    import msgspec
    from lumio_wiki.okf import export_okf_profile1, export_okf_profile2, export_okf_profile3

    pages = _profile3_pages()
    # ADR-0034: the Profile 1/2 result schema is unchanged; only Profile 3 reports diagnostics.
    for exporter in (export_okf_profile1, export_okf_profile2):
        result = exporter(pages)
        assert "diagnostics" not in result.__struct_fields__
        assert b'"diagnostics"' not in msgspec.json.encode(result)
    assert "diagnostics" in export_okf_profile3(pages).__struct_fields__
    # SHA-256 of every Profile 2 output file at the approved base revision.
    assert {
        path: sha256(text.encode()).hexdigest()
        for path, text in export_okf_profile2(pages).files.items()
    } == {
        "concepts/a.md": "ee208bbd8e653bd50284c1295895fa8f988ec9288d4620334aa9288f33a5cb76",
        "concepts/b.md": "1beb16b589e360566d730743e714b388a0629d2403db129a81ed19ad5c061232",
        "concepts/index.md": "2a4565978c03d38883576ccd5e7370b18fa81894401f39730dbc4654fc05df08",
        "index.md": "913376a14106fec3edb26ad4c43604dc9ce1046dbd3fd449c64bcb87f37db2ee",
    }


def test_profile3_export_row1():
    from lumio_wiki.okf import export_okf_profile3
    from lumio_wiki.records import Claim, CompiledPage

    pages = _profile3_pages()
    pages.append(CompiledPage(path="c.md", title="C", body="# C\n"))
    pages.append(
        CompiledPage(
            path="d.md",
            title="D",
            claims=[
                Claim(id="claim:d-b", predicate="related_to", object="entity:b", status="accepted")
            ],
            body="\nSee [B][docs].\n\n[DOCS]: concepts/b.md\n",
        )
    )
    pages.append(
        CompiledPage(
            path="e.md",
            title="E",
            claims=[
                Claim(id="claim:e-b", predicate="related_to", object="entity:b", status="accepted")
            ],
            body="\nSee [B][DOCS].\n\n[DOCS]: concepts/b.md\n[docs]: archive.md\n",
        )
    )
    exported = export_okf_profile3(pages, bundle={"title": "Ops"})
    root, _ = _frontmatter(exported.files["index.md"])
    assert root["okf_version"] == "0.3"
    assert root["title"] == "Ops"
    assert "description" not in root and "license" not in root
    assert not exported.files["concepts/index.md"].startswith("---")
    page_text = exported.files["concepts/a.md"]
    front, body = _frontmatter(page_text)
    assert front["type"] == "Lumio Compiled Page"
    assert front["description"] == "A"
    assert front["tags"] == ["ops"]
    assert front["status"] == "stable"
    assert front["stale_after"] == "2027-01-01"
    assert 'stale_after: "2027-01-01"' in page_text or "stale_after: '2027-01-01'" in page_text
    assert {
        key: front["x-lumio-profile"][key]
        for key in ("profile", "profile_version", "okf_version", "okf_pin")
    } == {
        "profile": "Lumio OKF Exchange Profile 3",
        "profile_version": 3,
        "okf_version": "v0.3",
        "okf_pin": "527e81aff55992be21507e97004286789126f88c",
    }
    assert "lumio" not in front and "verified" not in front
    assert body.count("](b.md)") == 1
    # The closing delimiter is its own line whatever the body starts with.
    c_lines = exported.files["c.md"].split("\n")
    closing = c_lines.index("---", 1)
    assert "\n".join(c_lines[closing + 1 :]) == "# C\n"
    # A case-insensitively matched reference-style link already links B.
    assert "See also" not in exported.files["d.md"]
    # CommonMark: the FIRST of two definitions differing only by case wins.
    assert "See also" not in exported.files["e.md"]


def test_profile3_export_row3_retains_verification_history(tmp_path):
    from lumio_wiki.okf import export_okf_profile3
    from lumio_wiki.records import AriadneProfile, CompiledPage

    events = [{"by": "human:ann", "at": "2026-06-01"}, {"by": "team:finance", "at": "2026-06-02"}]
    page = CompiledPage(
        path="a.md",
        title="A",
        body="\n# A\n",
        ariadne_profile=AriadneProfile(
            version=1,
            kind="reference",
            native={
                "generated": {"by": "writer/1", "at": "2026-06-02T00:00:00Z"},
                "verified": events,
            },
        ),
    )
    front, _ = _frontmatter(export_okf_profile3([page]).files["a.md"])
    assert front["generated"] == {"by": "writer/1", "at": "2026-06-02T00:00:00Z"}
    assert front["verified"] == events
    assert "tier" not in front

    # A declared generation without a usable instant is not absence: the older
    # check stays in the extension and never becomes standard current evidence.
    for generated in (
        {"by": "writer/1"},
        {"by": "writer/1", "at": "2026-06-02T00:00:00"},
        {"by": "writer/1", "at": "yesterday"},
    ):
        rewritten = CompiledPage(
            path="a.md",
            title="A",
            body="\n# A\n",
            ariadne_profile=AriadneProfile(
                version=1,
                kind="reference",
                native={"generated": generated, "verified": events[:1]},
            ),
        )
        exported = export_okf_profile3([rewritten])
        front, _ = _frontmatter(exported.files["a.md"])
        assert "generated" not in front and "verified" not in front
        assert front["x-lumio-profile"]["verified"] == events[:1]
        assert any(d.kind == "generated" for d in exported.diagnostics)

    # Only RFC 3339 timestamps with seconds and offset, or plain dates, count;
    # a malformed actor is kept verbatim and diagnosed.
    mixed = CompiledPage(
        path="a.md",
        title="A",
        body="\n# A\n",
        ariadne_profile=AriadneProfile(
            version=1,
            kind="reference",
            native={
                "verified": [
                    {"by": "Ann Smith", "at": "2026-06-01"},
                    {"by": "human:bo", "at": "2026-06-01T10:00"},
                    {"by": "human:cy", "at": "June 3"},
                    {"by": "human:di", "at": "2026-06-02T10:15:00+01:60"},
                    {"by": "human:ed", "at": "2026-06-02T10:15:00+05:30"},
                ]
            },
        ),
    )
    exported = export_okf_profile3([mixed])
    front, _ = _frontmatter(exported.files["a.md"])
    assert front["verified"] == [
        {"by": "Ann Smith", "at": "2026-06-01"},
        {"by": "human:ed", "at": "2026-06-02T10:15:00+05:30"},
    ]
    assert [d.kind for d in exported.diagnostics].count("actor") == 1
    assert [d.kind for d in exported.diagnostics].count("verified") == 3

    # #270: the same events written UNQUOTED in a loaded page. An out-of-RFC-3339
    # offset (YAML decoding would normalise +01:60 to +02:00) is withheld and
    # diagnosed; valid timestamps and plain dates behave as before.
    def load_overview(generated_at: str):
        kb_dir = tmp_path / f"kb-{len(generated_at)}-{generated_at[-5:]}"
        shutil.copytree(FIXTURES / "valid", kb_dir)
        path = kb_dir / "overview.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                'title: "Lumio Overview"',
                'title: "Lumio Overview"\nariadne_profile:\n  version: 1\n  kind: reference\n'
                "  required_policies: []\n  native:\n    type: reference\n"
                '    title: "T"\n    description: "D"\n    tags: [t]\n'
                "    sources:\n      - { id: s, title: S }\n"
                f"    generated: {{ by: writer/1, at: {generated_at} }}\n"
                "    verified:\n"
                "      - { by: human:ann, at: 2026-06-01 }\n"
                "      - { by: human:di, at: 2026-06-02T10:15:00+01:60 }\n"
                "      - { by: human:ed, at: 2026-06-02T10:15:00+05:30 }\n"
                "      - { by: human:fy, at: 2026-06-02T10:15:00Z }",
                1,
            ),
            encoding="utf-8",
        )
        kb, report = load_knowledge_base(kb_dir)
        assert not [i for i in report.issues if i.severity == "error"]
        pages = [p for p in kb.public_pages() if p.path == "overview.md"]
        exported = export_okf_profile3(pages)
        return _frontmatter(exported.files["overview.md"])[0], exported.diagnostics

    front, diagnostics = load_overview("2026-06-02T10:15:00Z")
    assert front["generated"]["at"] == "2026-06-02T10:15:00+00:00"
    assert front["verified"] == [
        {"by": "human:ann", "at": "2026-06-01"},
        {"by": "human:ed", "at": "2026-06-02T10:15:00+05:30"},
        {"by": "human:fy", "at": "2026-06-02T10:15:00+00:00"},
    ]
    assert [d.kind for d in diagnostics].count("verified") == 1

    front, diagnostics = load_overview("2026-06-02T10:15:00+01:60")
    assert "generated" not in front and "verified" not in front
    assert [d.kind for d in diagnostics].count("generated") == 1

    # #270 fix pass: load an overview whose profile block is arbitrary frontmatter.
    def load_raw(tag: str, profile_yaml: str, extra: str = ""):
        kb_dir = tmp_path / f"raw-{tag}"
        shutil.copytree(FIXTURES / "valid", kb_dir)
        path = kb_dir / "overview.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                'title: "Lumio Overview"',
                'title: "Lumio Overview"\n' + profile_yaml + extra,
                1,
            ),
            encoding="utf-8",
        )
        return load_knowledge_base(kb_dir)

    # A: a malformed native.verified never aborts the load (as on main).
    for tag, verified in (
        ("bool", "true"),
        ("num", "3"),
        ("str", "x"),
        ("null", "null"),
        ("map", "{by: a, at: 2026-06-02T10:15:00+01:60}"),
        ("items", "[1, null, [2]]"),
    ):
        _kb, report = load_raw(
            tag,
            "ariadne_profile:\n  version: 1\n  kind: reference\n  native:\n"
            "    generated: { by: writer/1, at: 2026-06-01T00:00:00Z }\n"
            f"    verified: {verified}\n",
        )
        assert any("verified must be a list" in i.message for i in report.issues), tag
    for tag, native in (("generated-bool", "{generated: true, verified: []}"), ("native-str", "x")):
        load_raw(tag, f"ariadne_profile:\n  version: 1\n  kind: reference\n  native: {native}\n")

    # B + C: an anchored verified entry shared with another field stays untouched,
    # and an `at` inherited through a merge key is still read as authored.
    kb, _report = load_raw(
        "alias",
        "ariadne_profile:\n  version: 1\n  kind: reference\n  required_policies: []\n"
        "  native:\n    type: reference\n    title: T\n    description: D\n    tags: [t]\n"
        "    sources:\n      - { id: s, title: S }\n"
        "    verified:\n"
        "      - &base { by: human:di, at: 2026-06-02T10:15:00+01:60 }\n"
        "      - { <<: *base, by: human:ed }\n"
        "okf_exchange:\n  frontmatter:\n    seen: *base\n",
    )
    (page,) = [p for p in kb.pages if p.path == "overview.md"]
    assert page.okf_exchange is not None and page.ariadne_profile is not None
    assert page.okf_exchange["frontmatter"]["seen"]["at"] == datetime(
        2026, 6, 2, 10, 15, tzinfo=timezone(timedelta(hours=2))
    )
    bad = "2026-06-02T10:15:00+01:60"
    assert [e["at"] for e in page.ariadne_profile.native["verified"]] == [bad, bad]
    exported = export_okf_profile3([page])
    assert "verified" not in _frontmatter(exported.files["overview.md"])[0]
    assert [d.kind for d in exported.diagnostics].count("verified") == 2

    # D: a VALID instant keeps its check as on main even when the authored text
    # cannot be re-read (the second decode fails on the unrelated `!!int 0b10`).
    for tag, at in (
        ("valid-unquoted", "2026-06-02T10:15:00Z"),
        ("valid-tagged", "!!timestamp 2026-06-02T10:15:00Z"),
    ):
        kb, _report = load_raw(
            tag,
            "ariadne_profile:\n  version: 1\n  kind: reference\n  required_policies: []\n"
            "  native:\n    type: reference\n    title: T\n    description: D\n    tags: [t]\n"
            "    sources:\n      - { id: s, title: S }\n"
            f"    verified:\n      - {{ by: human:ann, at: {at} }}\n"
            "okf_exchange:\n  frontmatter:\n    x-mode: !!int 0b10\n",
        )
        (page,) = [p for p in kb.pages if p.path == "overview.md"]
        assert page.ariadne_profile is not None
        assert page.ariadne_profile.native["verified"][0]["at"] == datetime(
            2026, 6, 2, 10, 15, tzinfo=UTC
        ), tag
        exported = export_okf_profile3([page])
        assert _frontmatter(exported.files["overview.md"])[0]["verified"] == [
            {"by": "human:ann", "at": "2026-06-02T10:15:00+00:00"}
        ], tag
        assert not [d for d in exported.diagnostics if d.kind == "verified"], tag


def test_profile3_export_row4_only_explicit_included_forwarding():
    from lumio_wiki.okf import export_okf_profile3
    from lumio_wiki.records import CompiledPage

    old = CompiledPage(
        path="old/a.md",
        title="Old",
        lifecycle="deprecated",
        body="\n# Old\n",
        okf_exchange={"frontmatter": {"superseded_by": "/new/a.md"}},
    )
    new = CompiledPage(path="new/a.md", title="New", body="\n# New\n")
    files = export_okf_profile3([old, new]).files
    assert _frontmatter(files["old/a.md"])[0]["status"] == "deprecated"
    assert _frontmatter(files["old/a.md"])[0]["superseded_by"] == "../new/a.md"
    assert "superseded_by" not in _frontmatter(export_okf_profile3([old]).files["old/a.md"])[0]
    escaping = CompiledPage(
        path="old/a.md",
        title="Old",
        lifecycle="deprecated",
        body="\n# Old\n",
        okf_exchange={"frontmatter": {"superseded_by": "../../n.md"}},
    )
    namesake = CompiledPage(path="n.md", title="N", body="\n# N\n")
    escaped = export_okf_profile3([escaping, namesake]).files
    assert "superseded_by" not in _frontmatter(escaped["old/a.md"])[0]
    moved = export_okf_profile3([new]).files
    assert "old/a.md" not in moved
    assert "superseded_by" not in _frontmatter(moved["new/a.md"])[0]


def test_profile3_export_row6_computation_requires_checker():
    from lumio_wiki.okf import export_okf_profile3
    from lumio_wiki.records import AriadneProfile, CompiledPage

    pending = CompiledPage(
        path="pending.md",
        title="Pending",
        body="\n# Pending\n",
        ariadne_profile=AriadneProfile(
            version=1, kind="computation", native={"runtime": "duckdb", "attestation": "pending"}
        ),
    )
    qualified = CompiledPage(
        path="qualified.md",
        title="Qualified",
        body="\n# Qualified\n\n## Computation\n\n```sql\nSELECT 1\n```\n",
        ariadne_profile=AriadneProfile(
            version=1,
            kind="computation",
            native={"runtime": "duckdb", "attester": "https://example.org/checker"},
        ),
    )
    files = export_okf_profile3([pending, qualified]).files
    first, _ = _frontmatter(files["pending.md"])
    assert first["type"] == "computation"
    assert (
        not {"runtime", "attester", "executor", "computation", "parameters", "attestation"}
        & first.keys()
    )
    second, _ = _frontmatter(files["qualified.md"])
    assert second["type"] == "Attested Computation"
    assert second["runtime"] == "duckdb"
    assert second["attester"]["resource"] == "https://example.org/checker"

    fence = "```sql\nSELECT 1\n```\n"
    url = "https://example.org/checker"

    def exported_type(native, body):
        page = CompiledPage(
            path="c.md",
            title="C",
            body=body,
            ariadne_profile=AriadneProfile(version=1, kind="computation", native=native),
        )
        front, _ = _frontmatter(export_okf_profile3([page]).files["c.md"])
        if front["type"] != "Attested Computation":
            assert (
                not {"runtime", "attester", "executor", "computation", "parameters"} & front.keys()
            )
        return front["type"]

    duckdb = {"runtime": "duckdb"}
    # An actor label is not a checker resource.
    label = {**duckdb, "attester": "expert:dana"}
    assert exported_type(label, "\n## Computation\n\n" + fence) == "computation"
    # A fence in a subsection still belongs to the Computation section.
    in_subsection = "\n# Computation\n\n## Query\n\n" + fence
    assert exported_type({**duckdb, "attester": url}, in_subsection) == "Attested Computation"
    # A sibling section ends Computation; a heading inside a fence is no heading.
    sibling = "\n## Computation\n\nText.\n\n## Notes\n\n" + fence
    assert exported_type({**duckdb, "attester": url}, sibling) == "computation"
    fenced_heading = "\n```md\n## Computation\n```\n\n" + fence
    assert exported_type({**duckdb, "attester": url}, fenced_heading) == "computation"
    # Heading recognition stays ATX-only; comment-like text is no heading either.
    comment = "\nComputation\n<!-- editorial note\n-->\n---\n\n" + fence
    assert exported_type({**duckdb, "attester": url}, comment) == "computation"
    inline = "\n## Computation\n\nText `<!--` here.\n\n## Notes\n\nMore `-->` text.\n\n" + fence
    assert exported_type({**duckdb, "attester": url}, inline) == "computation"
    # Cautious rule: a line of only "=" or only "-" before the fence could be a Setext
    # underline that moved the fence out of Computation, so the page stays plain.
    ok = {**duckdb, "attester": url}
    head = "\n## Computation\n\nText.\n\n"
    assert exported_type(ok, head + "Notes\n-----\n\n" + fence) == "computation"
    assert exported_type(ok, head + "Notes\n=====\n\n" + fence) == "computation"
    assert exported_type(ok, head + "-----\n\n" + fence) == "computation"  # a rule: accepted price
    in_fence = "\n## Computation\n\n```\nNotes\n-----\n```\n\n" + fence
    assert exported_type(ok, in_fence) == "Attested Computation"
    own_fence = "\n## Computation\n\n```sql\nSELECT 1\n-----\n```\n"
    assert exported_type(ok, own_fence) == "Attested Computation"
    after = "\n## Computation\n\n" + fence + "\nNotes\n-----\n"
    assert exported_type(ok, after) == "computation"
    rule_after = "\n## Computation\n\n" + fence + "\n---\n\nMore prose.\n"
    assert exported_type(ok, rule_after) == "computation"
    assert exported_type(ok, "\nComputation\n===========\n\n" + fence) == "computation"
    assert exported_type(ok, "\n## Computation\n\n- - -\n\n" + fence) == "Attested Computation"
    # Only a valid ASCII http(s) URI is a checker; no input may abort the export.
    valid = ("https://example.org:8443/c", "https://[::1]/c", "https://u:p@example.org/c%20x",
             "https://xn--bcher-kva.example/c", "https://example.org./c", "https://example.org",
             "http://localhost")  # fmt: skip
    for good in valid:
        assert exported_type({**duckdb, "attester": good}, "\n## Computation\n\n" + fence) == (
            "Attested Computation"
        ), good
    invalid = ("https://example.org:port/check", "https://example.org/check%xy",
               "https://[::1/check", "https://bücher.example/check")  # fmt: skip
    for bad in invalid:
        assert exported_type({**duckdb, "attester": bad}, "\n## Computation\n\n" + fence) == (
            "computation"
        ), bad
    # A checker URL must be a valid http(s) URI; an in-bundle path to an included file still works.
    spaced = {**duckdb, "attester": "https://data team/check"}
    assert exported_type(spaced, "\n## Computation\n\n" + fence) == "computation"
    # Pending never attests, even with a checker and a sanctioned fence.
    pending_full = {**duckdb, "attester": url, "attestation": "pending"}
    assert exported_type(pending_full, "\n## Computation\n\n" + fence) == "computation"


def test_profile3_export_file_relative_encoded_paths():
    from lumio_wiki.okf import export_okf_profile3
    from lumio_wiki.records import AriadneProfile, Claim, CompiledPage, Source

    page = CompiledPage(
        path="concepts/a.md",
        title="A",
        claims=[
            Claim(id="claim:a-b", predicate="related_to", object="entity:b", status="accepted")
        ],
        sources=[Source(id="s", title="S", url="/refs/source file.md")],
        body="\n# A\n",
        ariadne_profile=AriadneProfile(
            version=1, kind="reference", native={"resource": "/refs/source file.md"}
        ),
    )
    target = CompiledPage(path="refs/source file.md", title="B", id="entity:b", body="\n# B\n")
    files = export_okf_profile3([page, target]).files
    front, body = _frontmatter(files["concepts/a.md"])
    assert front["resource"] == "../refs/source%20file.md"
    assert front["sources"][0]["resource"] == "../refs/source%20file.md"
    assert body.count("](../refs/source%20file.md)") == 1

    odd = CompiledPage(path="café #?.md", title="Odd", body="\n# Odd\n")
    deep = CompiledPage(
        path="x/y/deep.md",
        title="Deep",
        sources=[
            Source(id="s", title="S", url="../../café #?.md"),
            Source(id="t", title="T", url="../../caf%C3%A9.md"),
            Source(id="u", title="U", url="https://example.org/a b"),
            Source(id="scope:finance warehouse", title="F"),
        ],
        body="\n# Deep\n",
    )
    files = export_okf_profile3([odd, deep], bundle={"license": "café #?.md"}).files
    resources = [s["resource"] for s in _frontmatter(files["x/y/deep.md"])[0]["sources"]]
    assert resources == [
        "../../caf%C3%A9%20%23%3F.md",
        "../../caf%C3%A9.md",
        "https://example.org/a b",
        "scope:finance warehouse",
    ]
    assert _frontmatter(files["index.md"])[0]["license"] == "caf%C3%A9%20%23%3F.md"
    lic = CompiledPage(path="LICENSE", title="License", body="\n# License\n")
    for license_value, pages, expected in (
        ("MIT OR Apache-2.0", [odd], "MIT OR Apache-2.0"),
        (
            "(MIT AND GPL-2.0+) OR Apache-2.0 WITH LLVM-exception",
            [odd],
            "(MIT AND GPL-2.0+) OR Apache-2.0 WITH LLVM-exception",
        ),
        ("LicenseRef-project.md", [odd], "LicenseRef-project.md"),
        ("DocumentRef-spdx.x:LicenseRef-a.b", [odd], "DocumentRef-spdx.x:LicenseRef-a.b"),
        ("Unlicense", [odd], "Unlicense"),
        ("https://example.org/license", [odd], "https://example.org/license"),
        ("LICENSE", [odd, lic], "LICENSE"),
        ("LICENSE", [odd], None),
        ("../LICENSE.md", [odd], None),
        ("LICENSE.md", [odd], None),
        ("copying.txt", [odd], None),
        ("MIT OR", [odd], None),
        ("TERMS.md", [odd], None),
        ("TERMS.md", [odd, CompiledPage(path="TERMS.md", title="T", body="\n# T\n")], "TERMS.md"),
        ("MIT OR notes.txt", [odd], None),
        (
            "GPL-2.0-only WITH Classpath-exception-2.0",
            [odd],
            "GPL-2.0-only WITH Classpath-exception-2.0",
        ),
        ("OLDAP-2.0.1", [odd], "OLDAP-2.0.1"),
        ("LPPL-1.3c", [odd], "LPPL-1.3c"),
        ("BSD-4.3RENO", [odd], "BSD-4.3RENO"),
        (42, [odd], None),
        ("//host/terms", [odd], None),
        ("MIT OR notes.txt+", [odd], None),
        ("GPL-2.0+", [odd], "GPL-2.0+"),
        ("MIT OR DocumentRef-terms.md", [odd], None),
        ("DocumentRef-x:LicenseRef-y.md", [odd], "DocumentRef-x:LicenseRef-y.md"),
        ("DocumentRef-x:LicenseRef-y.md OR notes.txt", [odd], None),
    ):
        exported = export_okf_profile3(pages, bundle={"license": license_value})
        root, _ = _frontmatter(exported.files["index.md"])
        assert root.get("license") == expected, license_value
        notes = [d.path for d in exported.diagnostics if d.kind == "license"]
        assert notes == ([] if expected else ["index.md"]), license_value
    # An explicit null is absent (ADR-0034): no license and no diagnostic.
    absent = export_okf_profile3([odd], bundle={"license": None})
    assert "license" not in _frontmatter(absent.files["index.md"])[0]
    assert not [d for d in absent.diagnostics if d.kind == "license"]


def test_profile3_exchange_frontmatter_survives_page_loading(tmp_path):
    kb_dir = tmp_path / "kb"
    shutil.copytree(FIXTURES / "valid", kb_dir)
    path = kb_dir / "overview.md"
    content = path.read_text(encoding="utf-8")
    path.write_text(
        content.replace(
            'title: "Lumio Overview"',
            'title: "Lumio Overview"\nokf_exchange:\n  frontmatter:\n    superseded_by: /new/a.md',
            1,
        ),
        encoding="utf-8",
    )
    kb, report = load_knowledge_base(kb_dir)
    assert report.is_valid
    page = next(page for page in kb.pages if page.path == "overview.md")
    assert page.okf_exchange == {"frontmatter": {"superseded_by": "/new/a.md"}}

    # #263: one warning per stale entry (a reused id on ANY source with a non-empty URL, in
    # any source order), one for a non-list value incl. explicit null, none for an absent key.
    url, bare = {"id": "x", "url": "https://a"}, {"id": "x"}
    failures = []
    for exchange, sources, count in (
        ("{generated_source_ids: [gone]}", None, 1),
        ("{generated_source_ids: [gone, 7]}", None, 2),
        ("{generated_source_ids: oops}", None, 1),
        ("{generated_source_ids: null}", None, 1),
        ("{frontmatter: {}}", None, 0),
        ("{generated_source_ids: [x]}", [url, bare], 1),
        ("{generated_source_ids: [x]}", [bare, url], 1),
        ("{generated_source_ids: [x]}", [{"id": "x", "url": ""}], 0),
    ):
        text = content.replace(
            'title: "Lumio Overview"', f'title: "Lumio Overview"\nokf_exchange: {exchange}', 1
        )
        if sources is not None:
            text = re.sub(r"sources:\n(?:  .*\n)+", f"sources: {json.dumps(sources)}\n", text)
        path.write_text(text, encoding="utf-8")
        report = load_knowledge_base(kb_dir)[1]
        warned = [i for i in report.issues if i.file == "overview.md" and i.field == "okf_exchange"]
        ok = report.is_valid and {i.severity for i in warned} <= {"warning"}
        if not ok or len(warned) != count:
            failures.append((exchange, sources, count, len(warned)))
    assert not failures, failures

    for value in ("okf_exchange: oops", "okf_exchange:\n  frontmatter: oops"):
        path.write_text(
            content.replace('title: "Lumio Overview"', f'title: "Lumio Overview"\n{value}', 1),
            encoding="utf-8",
        )
        kb, report = load_knowledge_base(kb_dir)
        assert report.is_valid
        assert [
            issue.severity
            for issue in report.issues
            if issue.file == "overview.md" and issue.field == "okf_exchange"
        ] == ["warning"]


def test_profile3_import_relative_source_paths(tmp_path):
    from lumio_wiki import export_okf_profile3, import_okf_profile3

    bundle = tmp_path / "bundle"
    (bundle / "metrics").mkdir(parents=True)
    (bundle / "refs").mkdir()
    index = bundle / "index.md"
    index.write_text('---\nokf_version: "0.2"\n---\n', encoding="utf-8")
    (bundle / "metrics/a.md").write_text(
        "---\ntype: metric\ntitle: A\ntags: [ops]\n"
        "sources: {id: s, resource: refs/r.md}\n---\n# A\n",
        encoding="utf-8",
    )
    (bundle / "refs/r.md").write_text(
        "---\ntype: reference\ntitle: R\ntags: [ops]\n---\n# R\n", encoding="utf-8"
    )

    def imported():
        result = import_okf_profile3(bundle)
        page = next(p for p in result.proposed_pages if p.relative_path == "metrics/a.md")
        return result, _frontmatter(page.markdown)[0]

    result, front = imported()
    assert next(s for s in front["sources"] if s["id"] == "s")["url"] == "/refs/r.md"
    kb_dir = tmp_path / "kb"
    for page in result.proposed_pages:
        target = kb_dir / page.relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page.markdown, encoding="utf-8")
    kb, _ = load_knowledge_base(kb_dir)
    exported = export_okf_profile3(kb.pages)
    source = next(
        s for s in _frontmatter(exported.files["metrics/a.md"])[0]["sources"] if s["id"] == "s"
    )
    assert source["resource"] == "../refs/r.md"

    (bundle / "metrics/refs").mkdir()
    local = bundle / "metrics/refs/r.md"
    local.write_text("---\ntype: reference\n---\n# Local\n", encoding="utf-8")
    _, front = imported()
    assert next(s for s in front["sources"] if s["id"] == "s")["url"] == "/metrics/refs/r.md"
    local.unlink()
    index.write_text('---\nokf_version: "0.3"\n---\n', encoding="utf-8")
    result, front = imported()
    assert next(s for s in front["sources"] if s["id"] == "s").get("url") != "/refs/r.md"
    assert any(d.severity == "warning" and d.path == "metrics/a.md" for d in result.diagnostics)


def test_profile3_import_foreign_metadata_survives_reload_and_reorder(tmp_path):
    import msgspec
    from lumio_wiki import export_okf_profile3, import_okf_profile3
    from lumio_wiki.knowledge_base import load_control_file

    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "index.md").write_text(
        '---\nokf_version: "0.3"\nx-vendor-catalog: ops\n---\n', encoding="utf-8"
    )
    (bundle / "a.md").write_text(
        "---\ntype: reference\ntitle: A\ntags: [ops]\nsources:\n"
        '  - {id: s, title: S, resource: "https://example.org/s", x-vendor-rank: 7}\n'
        '  - {id: t, title: T, resource: "https://example.org/t"}\n---\n# A\n',
        encoding="utf-8",
    )
    result = import_okf_profile3(bundle)
    assert result.bundle["x-vendor-catalog"] == "ops"
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    (kb_dir / "a.md").write_text(result.proposed_pages[0].markdown, encoding="utf-8")
    kb, _ = load_knowledge_base(kb_dir)
    page = kb.pages[0]
    page = msgspec.structs.replace(page, sources=list(reversed(page.sources)))

    control_dir = tmp_path / "control"
    shutil.copytree(FIXTURES / "categorized_kb", control_dir)
    control_path = control_dir / "lumio.yaml"
    control_path.write_text(
        control_path.read_text(encoding="utf-8")
        + "\nokf_exchange:\n  bundle:\n    x-vendor-catalog: ops\n",
        encoding="utf-8",
    )
    control = load_control_file(control_dir)
    assert control is not None
    assert control.okf_exchange is not None
    assert control.okf_exchange["bundle"]["x-vendor-catalog"] == "ops"
    files = export_okf_profile3([page], bundle=control.okf_exchange["bundle"]).files
    assert _frontmatter(files["index.md"])[0]["x-vendor-catalog"] == "ops"
    sources = _frontmatter(files["a.md"])[0]["sources"]
    assert next(s for s in sources if s["id"] == "s")["x-vendor-rank"] == 7
    assert type(next(s for s in sources if s["id"] == "s")["x-vendor-rank"]) is int
    assert all("x-vendor-rank" not in s for s in sources if s["id"] != "s")


def test_profile3_root_map_reaches_review_through_mapping_and_write(tmp_path):
    import subprocess

    import msgspec
    from lumio_wiki import export_okf_profile3, import_okf_profile3
    from lumio_wiki.git_authoring import write_pages_into_worktree
    from lumio_wiki.ingest import map_external_import_categories
    from lumio_wiki.knowledge_base import load_control_file, write_control_file

    bundle = tmp_path / "bundle"
    (bundle / "concepts").mkdir(parents=True)
    (bundle / "index.md").write_text(
        '---\nokf_version: "0.3"\ntitle: Theirs\nx-vendor-catalog: ops\n---\n', encoding="utf-8"
    )
    (bundle / "concepts/a.md").write_text(
        "---\ntype: reference\ntitle: A\ntags: [ops]\n---\n# A\n", encoding="utf-8"
    )
    result = import_okf_profile3(bundle)

    flat = tmp_path / "flat"
    flat.mkdir()
    flat_kb, _ = load_knowledge_base(flat)
    assert map_external_import_categories(result, flat_kb).extension_control_file is None
    assert not (flat / "lumio.yaml").exists()

    repo = tmp_path / "repo"
    shutil.copytree(FIXTURES / "categorized_kb", repo)
    control_path = repo / "lumio.yaml"
    control_path.write_text(
        control_path.read_text(encoding="utf-8") + "okf_exchange:\n  bundle:\n    title: Mine\n",
        encoding="utf-8",
    )
    for args in (
        ["init", "-q"],
        ["config", "user.email", "t@example.com"],
        ["config", "user.name", "T"],
        ["add", "-A"],
        ["commit", "-qm", "base"],
    ):
        subprocess.run(["git", *args], cwd=repo, check=True)
    kb, _ = load_knowledge_base(repo)
    assert kb.control is not None
    mapping = map_external_import_categories(result, kb)
    proposed = mapping.extension_control_file
    assert proposed is not None and proposed.okf_exchange is not None
    assert proposed.okf_exchange == {"bundle": {"title": "Mine", "x-vendor-catalog": "ops"}}
    assert (proposed.categories, proposed.hot_index, proposed.ontology) == (
        kb.control.categories,
        kb.control.hot_index,
        kb.control.ontology,
    )
    assert [d.path for d in mapping.diagnostics if d.kind == "bundle"] == ["index.md"]
    # The reviewer supplies the destination's required identity before the write.
    pages = [
        msgspec.structs.replace(
            page,
            markdown=page.markdown.replace(
                'title: "A"', 'id: "entity:a"\ntitle: "A"\nentity_types:\n  - concept', 1
            ),
        )
        for page in mapping.proposed_pages
    ]
    write_pages_into_worktree(repo, pages, control_file=proposed)
    kb, report = load_knowledge_base(repo)
    assert report.is_valid
    assert kb.control is not None and kb.control.okf_exchange is not None
    assert kb.control.okf_exchange["bundle"]["x-vendor-catalog"] == "ops"
    files = export_okf_profile3(kb.pages, bundle=kb.control.okf_exchange["bundle"]).files
    assert _frontmatter(files["index.md"])[0]["x-vendor-catalog"] == "ops"

    # Control File details: an explicit empty map survives a rewrite; null warns.
    write_control_file(repo, msgspec.structs.replace(kb.control, okf_exchange={}))
    reloaded = load_control_file(repo)
    assert reloaded is not None and reloaded.okf_exchange == {}
    text = control_path.read_text(encoding="utf-8").replace(
        "okf_exchange: {}", "okf_exchange: null"
    )
    control_path.write_text(text, encoding="utf-8")
    _, report = load_knowledge_base(repo)
    assert [i.severity for i in report.issues if i.field == "okf_exchange"] == ["warning"]

    # Typed conflicts keep the reviewed value (bool is not int; nested lists too),
    # and the merged root map stays within the 10,000-node budget without
    # deleting existing reviewed data: 2,600 reviewed pairs + 2,600 imported pairs.
    old = "".join(f"    x-old-{i}: {i}\n" for i in range(2600))
    control_path.write_text(
        text.replace(
            "okf_exchange: null",
            "okf_exchange:\n  bundle:\n    x-approved: true\n    x-nested: {a: [1, true]}\n" + old,
        ),
        encoding="utf-8",
    )
    new = "".join(f"x-new-{i}: {i}\n" for i in range(2600))
    (bundle / "index.md").write_text(
        f'---\nokf_version: "0.3"\nx-approved: 1\nx-nested: {{a: [1, 1]}}\n{new}---\n',
        encoding="utf-8",
    )
    result = import_okf_profile3(bundle)
    assert result.bundle["x-approved"] == 1 and len(result.bundle) == 2602
    kb, _ = load_knowledge_base(repo)
    assert kb.control is not None and kb.control.okf_exchange is not None
    mapping = map_external_import_categories(result, kb)
    proposed = mapping.extension_control_file
    assert proposed is not None and proposed.okf_exchange is not None
    merged = proposed.okf_exchange["bundle"]
    assert merged["x-approved"] is True
    assert merged["x-nested"] == {"a": [1, True]} and merged["x-nested"]["a"][1] is True
    assert all(merged[f"x-old-{i}"] == i for i in range(2600))
    conflicts = [d.message for d in mapping.diagnostics if d.kind == "bundle"]
    assert len(conflicts) == 2
    assert any("'x-approved'" in m for m in conflicts)
    assert any("'x-nested'" in m for m in conflicts)
    added = sum(key.startswith("x-new-") for key in merged)
    refused = [
        d
        for d in mapping.diagnostics
        if d.kind == "exchange" and d.path == "index.md" and "'x-new-" in d.message
    ]
    # Nodes: 2 per scalar pair, 2 for x-approved, 6 for x-nested.
    assert 2 * added + 2 * 2600 + 2 + 6 <= 10_000
    assert added >= 2390 and added + len(refused) == 2600
    write_control_file(repo, proposed)
    reloaded = load_control_file(repo)
    assert reloaded is not None and reloaded.okf_exchange is not None
    assert reloaded.okf_exchange == proposed.okf_exchange
    exported = export_okf_profile3(kb.pages, bundle=reloaded.okf_exchange["bundle"])
    assert not [d for d in exported.diagnostics if d.kind == "exchange"]
    assert len(_frontmatter(exported.files["index.md"])[0]) - 3 == len(merged)

    # Reviewed data at the depth bound (32 lists) never makes a small addition
    # fail; typed mapping keys conflict (true is not 1) and the reviewed key stays.
    deep = "[" * 32 + "x" + "]" * 32
    control_path.write_text(
        text.replace(
            "okf_exchange: null",
            f"okf_exchange:\n  bundle:\n    x-deep: {deep}\n    x-codes: {{true: approved}}\n",
        ),
        encoding="utf-8",
    )
    (bundle / "index.md").write_text(
        '---\nokf_version: "0.3"\nx-color: blue\nx-codes: {1: approved}\n---\n',
        encoding="utf-8",
    )
    kb, _ = load_knowledge_base(repo)
    assert kb.control is not None and kb.control.okf_exchange is not None
    mapping = map_external_import_categories(import_okf_profile3(bundle), kb)
    assert not [d for d in mapping.diagnostics if d.kind == "exchange"]
    proposed = mapping.extension_control_file
    assert proposed is not None and proposed.okf_exchange is not None
    merged = proposed.okf_exchange["bundle"]
    assert merged["x-color"] == "blue"
    assert merged["x-deep"] == kb.control.okf_exchange["bundle"]["x-deep"]
    assert list(merged["x-codes"]) == [True] and list(merged["x-codes"])[0] is True
    conflicts = [d.message for d in mapping.diagnostics if d.kind == "bundle"]
    assert len(conflicts) == 1 and "'x-codes'" in conflicts[0]


def test_profile3_import_bounds_exchange_data(tmp_path):
    import time

    from lumio_wiki import export_okf_profile3, import_okf_profile3
    from lumio_wiki.records import CompiledPage

    levels = ["x-l0: &l0 [" + ", ".join(['"x"'] * 9) + "]"] + [
        f"x-l{i}: &l{i} [" + ", ".join([f"*l{i - 1}"] * 9) + "]" for i in range(1, 9)
    ]
    for extra, key in (("x-loop: &a [*a]", "x-loop"), ("\n".join(levels), "x-l8")):
        bundle = tmp_path / key
        bundle.mkdir()
        (bundle / "index.md").write_text(
            f'---\nokf_version: "0.3"\n{extra}\n---\n', encoding="utf-8"
        )
        (bundle / "a.md").write_text(
            f"---\ntype: reference\ntitle: A\ntags: [ops]\n{extra}\n---\n# A\n",
            encoding="utf-8",
        )
        started = time.monotonic()
        result = import_okf_profile3(bundle)
        assert time.monotonic() - started < 5
        assert [p.relative_path for p in result.proposed_pages] == ["a.md"]
        assert key not in result.proposed_pages[0].markdown and key not in result.bundle
        for path in ("a.md", "index.md"):
            named = [
                d
                for d in result.diagnostics
                if d.path == path and d.severity == "warning" and repr(key) in d.message
            ]
            assert len(named) == 1, (path, key)

    loop: list = []
    loop.append(loop)
    page = CompiledPage(
        path="a.md", title="A", body="\n# A\n", okf_exchange={"frontmatter": {"x-loop": loop}}
    )
    started = time.monotonic()
    exported = export_okf_profile3([page], bundle={"x-loop": loop})
    assert time.monotonic() - started < 5
    assert all("x-loop" not in text for text in exported.files.values())
    assert sorted(d.path for d in exported.diagnostics if "'x-loop'" in d.message) == [
        "a.md",
        "index.md",
    ]

    # Every node counts once (the key, the list and each item): 5,000 scalars
    # fit the 10,000-node budget; a list of 10,001 scalars does not.
    from lumio_wiki.okf import P3_EXCHANGE_MAX_NODES

    assert P3_EXCHANGE_MAX_NODES == 10_000
    for size, kept in ((5_000, True), (10_001, False)):
        bundle = tmp_path / f"size-{size}"
        bundle.mkdir()
        (bundle / "index.md").write_text('---\nokf_version: "0.3"\n---\n', encoding="utf-8")
        (bundle / "a.md").write_text(
            "---\ntype: reference\ntitle: A\ntags: [ops]\n"
            f"x-obs: [{', '.join(['1'] * size)}]\n---\n# A\n",
            encoding="utf-8",
        )
        result = import_okf_profile3(bundle)
        retained = _frontmatter(result.proposed_pages[0].markdown)[0]["okf_exchange"]
        retained = retained.get("frontmatter", {})
        assert (retained.get("x-obs") == [1] * size) is kept, size
        named = [d for d in result.diagnostics if "'x-obs'" in d.message]
        assert len(named) == (0 if kept else 1), size

    # A root okf_version container is an invalid declaration and is never rendered.
    from lumio_wiki import import_okf

    bundle = tmp_path / "version-container"
    bundle.mkdir()
    (bundle / "index.md").write_text(
        "---\n" + "\n".join(levels[:4]) + "\nokf_version: *l3\n---\n", encoding="utf-8"
    )
    (bundle / "a.md").write_text("---\ntype: reference\ntitle: A\n---\n# A\n", encoding="utf-8")
    blocking = [d for d in import_okf(bundle).diagnostics if d.severity == "blocking"]
    assert [d.kind for d in blocking] == ["profile"]
    assert "'x'" not in blocking[0].message and len(blocking[0].message) < 500


def test_profile3_retention_stays_on_its_entry_and_level(tmp_path):
    import msgspec
    from lumio_wiki import export_okf_profile3, import_okf_profile3
    from lumio_wiki.records import AriadneProfile, CompiledPage, Source

    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "index.md").write_text(
        '---\nokf_version: "0.3"\nx-lumio-profile: {profile_version: 3, x-root-note: 7}\n---\n',
        encoding="utf-8",
    )
    (bundle / "run.md").write_text("# Run\n", encoding="utf-8")
    (bundle / "a.md").write_text(
        "---\ntype: computation\ntitle: A\ntags: [ops]\nx-vendor-mode: on\n"
        "x-part-number: 2026-02-30\n"
        'verified: [{by: "human:ann", at: "2026-06-02", x-ticket: 7}]\n'
        "attester: {resource: run.md, x-attester-lang: py}\n"
        "executor: {resource: run.md, x-runner: dbt}\n"
        "sources:\n"
        '  - {id: 7, title: Int, resource: "https://example.org/i", x-vendor-label: int}\n'
        '  - {id: "7", title: Str, resource: "https://example.org/s", x-vendor-label: str}\n'
        '  - {id: u, title: U, resource: "https://example.org/u", author: "Ann Smith"}\n'
        "---\n# A\n",
        encoding="utf-8",
    )
    (bundle / "b.md").write_text("---\ntype: reference\ntitle: [B\n---\n# B\n", encoding="utf-8")
    result = import_okf_profile3(bundle)
    assert result.bundle["x-lumio-profile"] == {"x-root-note": 7}
    # Only timestamp fields are timestamps; an undecodable page is named, not silent.
    assert [p.relative_path for p in result.proposed_pages] == ["a.md"]
    broken = [d for d in result.diagnostics if d.path == "b.md"]
    assert [(d.kind, d.severity) for d in broken] == [("frontmatter", "warning")]
    assert "YAML" in broken[0].message
    markdown = next(p for p in result.proposed_pages if p.relative_path == "a.md").markdown
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    (kb_dir / "a.md").write_text(markdown, encoding="utf-8")
    kb, _ = load_knowledge_base(kb_dir)
    page = kb.pages[0]
    assert page.okf_exchange is not None
    assert page.okf_exchange["frontmatter"]["x-vendor-mode"] == "on"
    assert page.okf_exchange["frontmatter"]["x-part-number"] == "2026-02-30"
    assert any(d.kind == "sources" and d.severity == "warning" for d in result.diagnostics)

    exported = export_okf_profile3([page], bundle=result.bundle)
    front = _frontmatter(exported.files["a.md"])[0]
    assert front["x-vendor-mode"] == "on"
    assert front["x-part-number"] == "2026-02-30"
    assert front["verified"] == [{"by": "human:ann", "at": "2026-06-02", "x-ticket": 7}]
    assert all("x-vendor-label" not in s for s in front["sources"])
    assert next(s for s in front["sources"] if s["id"] == "u")["author"] == "Ann Smith"
    assert [d.kind for d in exported.diagnostics].count("actor") == 1
    # Not qualified: exchange attester/executor are never promoted.
    assert not {"attester", "executor", "runtime"} & front.keys()
    root = _frontmatter(exported.files["index.md"])[0]
    assert root["x-lumio-profile"]["x-root-note"] == 7
    assert root["x-lumio-profile"]["profile_version"] == 3

    attested = msgspec.structs.replace(
        page,
        body=page.body + "\n## Computation\n\n```sql\nSELECT 1\n```\n",
        ariadne_profile=AriadneProfile(
            version=1,
            kind="computation",
            native={"runtime": "duckdb", "attester": "https://example.org/checker"},
        ),
    )
    run = CompiledPage(path="run.md", title="Run", body="\n# Run\n")
    front = _frontmatter(export_okf_profile3([attested, run]).files["a.md"])[0]
    assert front["attester"] == {
        "resource": "https://example.org/checker",
        "x-attester-lang": "py",
    }
    assert front["executor"] == {"resource": "run.md", "x-runner": "dbt"}

    shared = CompiledPage(
        path="s.md",
        title="S",
        body="\n# S\n",
        sources=[
            Source(id="s", title="A", url="https://a"),
            Source(id="s", title="B", url="https://b"),
        ],
        okf_exchange={"frontmatter": {"sources": [{"id": "s", "x-vendor-label": "one"}]}},
    )
    exported = export_okf_profile3([shared])
    assert "x-vendor-label" not in exported.files["s.md"]
    assert any(d.kind == "sources" for d in exported.diagnostics)

    # A withheld check (unusable generation instant) keeps its foreign children.
    body = "\n# W\n"
    withheld = CompiledPage(
        path="w.md",
        title="W",
        body=body,
        okf_exchange={
            "content_sha256": sha256(body.encode("utf-8")).hexdigest(),
            "frontmatter": {
                "generated": {"by": "writer/1", "at": "yesterday"},
                "verified": [{"by": "human:ann", "at": "2026-06-02", "x-ticket": 7}],
            },
        },
    )
    front = _frontmatter(export_okf_profile3([withheld]).files["w.md"])[0]
    assert "verified" not in front
    assert front["x-lumio-profile"]["verified"] == [
        {"by": "human:ann", "at": "2026-06-02", "x-ticket": 7}
    ]


def test_profile3_paths_keep_their_meaning(tmp_path):
    from lumio_wiki import export_okf_profile3, import_okf_profile3

    bundle = tmp_path / "bundle"
    (bundle / "sub").mkdir(parents=True)
    (bundle / "index.md").write_text('---\nokf_version: "0.2"\n---\n', encoding="utf-8")
    (bundle / "run.md").write_text("# Run\n", encoding="utf-8")
    (bundle / "guide.txt").write_text("g\n", encoding="utf-8")
    (bundle / "literal%20name.md").write_text(
        "---\ntype: reference\ntitle: L\ntags: [ops]\n---\n# L\n", encoding="utf-8"
    )
    (bundle / "a.md").write_text(
        "---\ntype: reference\ntitle: A\ntags: [ops]\nsources:\n"
        "  - {id: p, title: P, resource: literal%2520name.md}\n"
        "  - {id: q, title: Q, resource: all queries in BigQuery project X}\n"
        "  - {resource: all tables in project Y}\n"
        '  - {id: w, title: W, resource: "sales_*"}\n'
        "executor: {resource: run.md}\nattester: {resource: missing/check.py}\n"
        "---\n# A\n\n[L](literal%2520name.md)\n",
        encoding="utf-8",
    )
    (bundle / "sub/b.md").write_text(
        "---\ntype: reference\ntitle: B\ntags: [ops]\nexecutor: {resource: run.md}\n"
        "---\n# B\n\n[r](run.md)\n",
        encoding="utf-8",
    )
    # An id-less descriptor never takes an id another source of the page has.
    (bundle / "c.md").write_text(
        "---\ntype: reference\ntitle: C\ntags: [ops]\nsources:\n"
        "  - {id: catalog, title: Catalog, resource: 'https://example.org/c',"
        " author: 'human:ann'}\n"
        "  - {resource: catalog}\n"
        "  - {resource: refs/absent.md}\n"
        "  - {resource: application.properties}\n"
        "  - {resource: 'two words.md'}\n"
        "  - {title: Web, resource: 'https://example.org/x'}\n"
        "  - {resource: guide.txt}\n"
        "  - {resource: archive.7z}\n"
        "  - {resource: release-1.2}\n"
        "  - {resource: ' application.properties '}\n"
        "---\n# C\n\nSee the catalog.[^catalog]\n\n[^catalog]: Catalog\n",
        encoding="utf-8",
    )
    # Two id-less sources with the same descriptor: one ambiguity case.
    (bundle / "d.md").write_text(
        "---\ntype: reference\ntitle: D\ntags: [ops]\nsources:\n"
        "  - {resource: dup, x-note: one}\n  - {resource: dup, x-note: two}\n"
        "---\n# D\n",
        encoding="utf-8",
    )
    # The same mapping twice through a YAML alias is two occurrences, not one source.
    (bundle / "e.md").write_text(
        "---\ntype: reference\ntitle: E\ntags: [ops]\nsources: [&s {resource: dup}, *s]\n"
        "---\n# E\n",
        encoding="utf-8",
    )
    result = import_okf_profile3(bundle)
    by_path = {p.relative_path: _frontmatter(p.markdown)[0] for p in result.proposed_pages}
    exchange = {path: front["okf_exchange"]["frontmatter"] for path, front in by_path.items()}
    assert exchange["a.md"]["executor"]["resource"] == "/run.md"
    assert exchange["a.md"]["attester"]["resource"] == "/missing/check.py"
    assert exchange["sub/b.md"]["executor"]["resource"] == "/run.md"
    notes = {(d.path, d.kind, d.severity) for d in result.diagnostics}
    assert ("a.md", "attester.resource", "warning") in notes
    assert ("sub/b.md", "executor.resource", "mapped") in notes
    assert ("sub/b.md", "broken-link", "warning") in notes
    assert ("a.md", "broken-link", "warning") not in notes
    assert not [d for d in result.diagnostics if d.path == "a.md" and d.kind == "sources"]
    # Owner decision 2026-11-29: a missing path-like resource of a <=0.2 bundle warns.
    absent = [d for d in result.diagnostics if d.path == "c.md" and d.kind == "sources"]
    # #254: no length cap on the extension; a value with whitespace is never a path.
    # #254 (owner): the last dot followed by letters/digits with a letter is an extension
    # (archive.7z yes, release-1.2 no); whitespace, also leading/trailing, is never path-like.
    assert len(absent) == 3 and {d.severity for d in absent} == {"warning"}
    assert sorted(d.message.split("'")[1] for d in absent) == [
        "application.properties",
        "archive.7z",
        "refs/absent.md",
    ]
    assert len([d for d in result.diagnostics if d.path == "d.md" and d.kind == "sources"]) == 1
    assert len([d for d in result.diagnostics if d.path == "e.md" and d.kind == "sources"]) == 1

    kb_dir = tmp_path / "kb"
    for page in result.proposed_pages:
        target = kb_dir / page.relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page.markdown, encoding="utf-8")
    kb, _ = load_knowledge_base(kb_dir)
    sources = _frontmatter(export_okf_profile3(kb.pages).files["a.md"])[0]["sources"]
    resources = {s["id"]: s["resource"] for s in sources if "id" in s}
    assert resources["p"] == "literal%2520name.md"
    assert resources["q"] == "all queries in BigQuery project X"
    # A value that is not a bundle file is text: kept verbatim, also without id/title.
    assert resources["w"] == "sales_*"
    assert "all tables in project Y" in [s["resource"] for s in sources]
    # #254: an originally id-less source never shows the id Lumio generated.
    assert [s for s in sources if s["resource"] == "all tables in project Y"] == [
        {"title": "", "resource": "all tables in project Y"}
    ]
    page_c = next(p for p in kb.pages if p.path == "c.md")
    # Ten bundle sources plus the import provenance source; ids that exist are distinct.
    assert len(page_c.sources) == 11
    assert len({s.id for s in page_c.sources if s.id}) == 9
    # The body citation [^catalog] matches only the explicit source.
    assert [s.url for s in page_c.sources if s.id == "catalog"] == ["https://example.org/c"]
    exported = export_okf_profile3(kb.pages)
    assert not [d for d in exported.diagnostics if d.path == "c.md" and d.kind == "sources"]
    sources = _frontmatter(exported.files["c.md"])[0]["sources"]
    assert [s for s in sources if s.get("id") == "catalog"] == [
        {
            "id": "catalog",
            "title": "Catalog",
            "resource": "https://example.org/c",
            "author": "human:ann",
        }
    ]
    bundle_sources = [s for s in sources if not s.get("id", "").startswith("okf-profile3:")]
    assert sorted(s["resource"] for s in bundle_sources) == [
        " application.properties ",
        "application.properties",
        "archive.7z",
        "catalog",
        "guide.txt",
        "https://example.org/c",
        "https://example.org/x",
        "refs/absent.md",
        "release-1.2",
        "two words.md",
    ]
    # #254: no originally id-less source (descriptor, URL or file) exports an id, not even "".
    assert [s["id"] for s in bundle_sources if "id" in s] == ["catalog"]
    sources = _frontmatter(exported.files["d.md"])[0]["sources"]
    sources = [s for s in sources if not s.get("id", "").startswith("okf-profile3:")]
    assert [s["resource"] for s in sources] == ["dup", "dup"]
    assert all("id" not in s for s in sources)
    assert all("x-note" not in s for s in sources)
    assert "generated_id" not in exported.files["d.md"]
    page_e = next(p for p in kb.pages if p.path == "e.md")
    assert sorted(s.id for s in page_e.sources if not s.id.startswith("okf-profile3:")) == [
        "dup",
        "dup#2",
    ]
    assert not [d for d in exported.diagnostics if d.path == "e.md" and d.kind == "sources"]
    sources = _frontmatter(exported.files["e.md"])[0]["sources"]
    sources = [s for s in sources if not s.get("id", "").startswith("okf-profile3:")]
    assert [s["resource"] for s in sources] == ["dup", "dup"]
    assert all("id" not in s for s in sources)
    # The id-less resources keep their bundle order in the export.
    id_less = [s["resource"] for s in bundle_sources if "id" not in s]
    assert id_less == [
        "catalog",
        "refs/absent.md",
        "application.properties",
        "two words.md",
        "https://example.org/x",
        "guide.txt",
        "archive.7z",
        "release-1.2",
        " application.properties ",
    ]
    assert "generated_source_ids" not in exported.files["c.md"]
    assert "generated_id" not in exported.files["c.md"]

    # #254: the allocation of generated ids does not depend on the bundle order, an
    # explicit id that reads catalog#2 is never taken, and a bundle cannot set the key.
    def allocation(name, descriptors):
        sub = tmp_path / name
        sub.mkdir()
        (sub / "index.md").write_text('---\nokf_version: "0.2"\n---\n', encoding="utf-8")
        entries = "".join(f"  - {{resource: '{text}'}}\n" for text in descriptors)
        (sub / "e.md").write_text(
            "---\ntype: reference\ntitle: E\ntags: [ops]\nsources:\n"
            "  - {id: catalog, title: T, resource: 'https://example.org/e',"
            " generated_id: true}\n" + entries + "---\n# E\n",
            encoding="utf-8",
        )
        page = import_okf_profile3(sub).proposed_pages[0]
        records = _frontmatter(page.markdown)[0]["okf_exchange"]["frontmatter"]["sources"]
        return {r["resource"]: r["id"] for r in records if "resource" in r}, page

    forward, page_e = allocation("order1", ["catalog", "catalog#2"])
    assert forward == allocation("order2", ["catalog#2", "catalog"])[0]
    assert len(set(forward.values())) == 2 and "catalog" not in forward.values()
    kb_e = tmp_path / "kb_e"
    kb_e.mkdir()
    (kb_e / "e.md").write_text(page_e.markdown, encoding="utf-8")
    kb, _ = load_knowledge_base(kb_e)
    sources = _frontmatter(export_okf_profile3(kb.pages).files["e.md"])[0]["sources"]
    assert [s for s in sources if s.get("id") == "catalog"] == [
        {"id": "catalog", "title": "T", "resource": "https://example.org/e", "generated_id": True}
    ]
    assert sorted(s["resource"] for s in sources if "id" not in s) == ["catalog", "catalog#2"]

    # #254: the list is bookkeeping; a bundle-supplied okf_exchange cannot set it.
    assert "generated_source_ids" not in page_e.markdown.split("okf_exchange")[0]
    forged = tmp_path / "forged"
    forged.mkdir()
    (forged / "index.md").write_text('---\nokf_version: "0.2"\n---\n', encoding="utf-8")
    (forged / "f.md").write_text(
        "---\ntype: reference\ntitle: F\ntags: [ops]\n"
        "okf_exchange: {generated_source_ids: [m]}\nsources:\n"
        "  - {id: m, title: M, resource: 'https://example.org/m'}\n---\n# F\n",
        encoding="utf-8",
    )
    forged_front = _frontmatter(import_okf_profile3(forged).proposed_pages[0].markdown)[0]
    assert "generated_source_ids" not in forged_front["okf_exchange"]

    # #254: a long id-less list does not cost the explicit source its retained extras.
    big = tmp_path / "big"
    big.mkdir()
    (big / "index.md").write_text('---\nokf_version: "0.2"\n---\n', encoding="utf-8")
    descriptors = "".join(f"  - {{resource: table_{n:04d}}}\n" for n in range(1500))
    (big / "g.md").write_text(
        "---\ntype: reference\ntitle: G\ntags: [ops]\nsources:\n"
        "  - {id: manual, title: Manual, resource: 'https://example.org/m',"
        " author: 'human:ann', x-rank: 7}\n" + descriptors + "---\n# G\n",
        encoding="utf-8",
    )
    kb_g = tmp_path / "kb_g"
    kb_g.mkdir()
    (kb_g / "g.md").write_text(import_okf_profile3(big).proposed_pages[0].markdown, "utf-8")
    kb, report_g = load_knowledge_base(kb_g)
    assert not [i for i in report_g.issues if i.field == "okf_exchange"]  # #263: fresh = silent
    out_g = export_okf_profile3(kb.pages)
    assert not [d for d in out_g.diagnostics if d.path == "g.md" and d.kind == "exchange"]
    sources = _frontmatter(out_g.files["g.md"])[0]["sources"]
    assert [s for s in sources if s.get("id") == "manual"] == [
        {
            "id": "manual",
            "title": "Manual",
            "resource": "https://example.org/m",
            "author": "human:ann",
            "x-rank": 7,
        }
    ]
    assert len([s for s in sources if s["resource"].startswith("table_")]) == 1500
    assert all("id" not in s for s in sources if s["resource"].startswith("table_"))

    # #254: same text, different titles keep their ids when the two entries swap.
    def tie(name, entries):
        sub = tmp_path / name
        sub.mkdir()
        (sub / "index.md").write_text('---\nokf_version: "0.2"\n---\n', encoding="utf-8")
        (sub / "t.md").write_text(
            "---\ntype: reference\ntitle: T\ntags: [ops]\nsources:\n" + entries + "---\n# T\n",
            encoding="utf-8",
        )
        page = import_okf_profile3(sub).proposed_pages[0]
        return {s.title: s.id for s in _loaded_sources(page, tmp_path / (name + "_kb"))}

    def _loaded_sources(page, kb_dir):
        kb_dir.mkdir()
        (kb_dir / "t.md").write_text(page.markdown, encoding="utf-8")
        return load_knowledge_base(kb_dir)[0].pages[0].sources

    entry_a, entry_b = "  - {resource: dup, title: A}\n", "  - {resource: dup, title: B}\n"
    ids_ab, ids_ba = tie("tie1", entry_a + entry_b), tie("tie2", entry_b + entry_a)
    assert ids_ab["A"] == ids_ba["A"] and ids_ab["B"] == ids_ba["B"]
    assert {ids_ab["A"], ids_ab["B"]} == {"dup", "dup#2"}

    # Lumio's own id-only Source exports its id as the scope and survives a round trip.
    from lumio_wiki.records import CompiledPage, Source

    own = CompiledPage(path="o.md", title="O", body="\n# O\n", sources=[Source(id="sales_*")])
    out = tmp_path / "out"
    for rel, text in export_okf_profile3([own]).files.items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_text(text, encoding="utf-8")
    again = tmp_path / "again"
    again.mkdir()
    (again / "o.md").write_text(import_okf_profile3(out).proposed_pages[0].markdown, "utf-8")
    kb, _ = load_knowledge_base(again)
    sources = _frontmatter(export_okf_profile3(kb.pages).files["o.md"])[0]["sources"]
    assert [s["resource"] for s in sources if s["id"] == "sales_*"] == ["sales_*"]


def test_import_okf_selects_profile_and_previews_unknown(tmp_path):
    from lumio_wiki import import_okf

    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "a.md").write_text(
        "---\ntype: reference\ntitle: A\ntags: [ops]\n"
        "x-lumio-profile: {profile_version: 3, visibility: public, lifecycle: approved}\n"
        "---\n# A\n",
        encoding="utf-8",
    )
    for version, expected in (("0.3", 3), ("0.2", 2), ("0.1", 1)):
        (bundle / "index.md").write_text(f'---\nokf_version: "{version}"\n---\n', encoding="utf-8")
        assert import_okf(bundle).profile_version == expected
    (bundle / "index.md").write_text('---\nokf_version: "9.9"\n---\n', encoding="utf-8")
    result = import_okf(bundle)
    assert result.proposed_pages and result.diagnostics
    front = _frontmatter(result.proposed_pages[0].markdown)[0]
    assert front["lifecycle"] == "draft" and front["visibility"] == "internal"
    # An invalid marker is not an absent one; two namespaces must agree.
    for root in (
        'x-lumio-profile: {profile_version: "3"}',
        'okf_version: "0.3"\nlumio: {profile_version: three}',
        "x-lumio-profile: {profile_version: 3}\nlumio: {profile_version: 2}",
        # An unreadable root, or one with an unrelated YAML 1.2 string, is not absent.
        'okf_version: "0.3"\nx-lumio-profile: {profile_version: 2}\nx-part-number: 2026-02-30',
        'okf_version: "0.3"\nx-broken: [unclosed',
        "okf_version: [0.3]",
    ):
        (bundle / "index.md").write_text(f"---\n{root}\n---\n", encoding="utf-8")
        result = import_okf(bundle)
        assert [d.kind for d in result.diagnostics if d.severity == "blocking"] == ["profile"]
        front = _frontmatter(result.proposed_pages[0].markdown)[0]
        assert front["lifecycle"] == "draft" and front["visibility"] == "internal"
    (bundle / "index.md").write_text("---\ntitle: T\n---\n", encoding="utf-8")
    result = import_okf(bundle)
    assert result.profile_version == 1
    assert not [d for d in result.diagnostics if d.kind == "profile"]


def test_profile3_import_never_reads_outside_or_grants_authority(tmp_path):
    from lumio_wiki import import_okf_profile3
    from lumio_wiki.okf import OkfImportError

    secret = tmp_path / "secret.md"
    secret.write_text("OUTSIDE_SECRET_CONTENT", encoding="utf-8")
    bundle = tmp_path / "bundle"
    (bundle / "nested").mkdir(parents=True)
    (bundle / "index.md").write_text('---\nokf_version: "0.3"\n---\n', encoding="utf-8")
    (bundle / "nested/a.md").write_text(
        "---\ntype: reference\ntitle: A\ntags: [ops]\n"
        'sources: [{id: s, resource: "..%2F..%2Fsecret.md"}]\n'
        "x-lumio-profile: {profile_version: 3, lifecycle: approved, visibility: public}\n"
        "---\n# A\n",
        encoding="utf-8",
    )
    result = import_okf_profile3(bundle)
    assert result.proposed_pages
    for page in result.proposed_pages:
        assert "OUTSIDE_SECRET_CONTENT" not in page.markdown
        front = _frontmatter(page.markdown)[0]
        assert front.get("lifecycle") != "approved" and front.get("visibility") != "public"
        assert not any(c.get("status") == "accepted" for c in front.get("claims", []))
        assert not {"rename_from", "move_from_path", "removal", "publication"} & front.keys()
    assert any(d.severity in {"warning", "blocking"} for d in result.diagnostics)
    (bundle / "outside.md").symlink_to(secret)
    try:
        result = import_okf_profile3(bundle)
    except OkfImportError:
        pass
    else:
        assert all("OUTSIDE_SECRET_CONTENT" not in page.markdown for page in result.proposed_pages)


def test_profile3_reviewed_standard_metadata_round_trips(tmp_path):
    from lumio_wiki import export_okf_profile3, import_okf_profile3

    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "index.md").write_text('---\nokf_version: "0.3"\n---\n', encoding="utf-8")
    (bundle / "a.md").write_text(
        '---\ntype: reference\ntitle: A\ntags: [ops]\nresource: "https://example.org/asset"\n'
        'generated: {by: writer/1, at: "2026-06-01"}\n'
        'verified: [{by: "human:ann", at: "2026-06-02"}]\n'
        'sources:\n  - id: s\n    title: S\n    resource: "https://example.org/s"\n'
        '    author: "human:ann"\n    usage_count: 4\n    last_modified: "2026-05-01"\n'
        '    usage_window: "30d"\n---\n# A\n',
        encoding="utf-8",
    )
    result = import_okf_profile3(bundle)
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    (kb_dir / "a.md").write_text(result.proposed_pages[0].markdown, encoding="utf-8")
    kb, _ = load_knowledge_base(kb_dir)
    page = kb.pages[0]
    # Exchange data is passive even if a reviewer stored reserved/trust keys there.
    assert page.okf_exchange is not None
    page.okf_exchange["frontmatter"].update(
        {"tier": "human-reviewed", "lifecycle": "approved", "visibility": "public"}
    )
    front = _frontmatter(export_okf_profile3([page]).files["a.md"])[0]
    assert front["resource"] == "https://example.org/asset"
    assert front["generated"] == {"by": "writer/1", "at": "2026-06-01"}
    assert front["verified"] == [{"by": "human:ann", "at": "2026-06-02"}]
    source = next(s for s in front["sources"] if s["id"] == "s")
    assert {k: source[k] for k in ("author", "usage_count", "last_modified", "usage_window")} == {
        "author": "human:ann",
        "usage_count": 4,
        "last_modified": "2026-05-01",
        "usage_window": "30d",
    }
    assert "tier" not in front and "lifecycle" not in front and "visibility" not in front
    assert front["status"] == "draft"
    assert front["x-lumio-profile"].get("lifecycle") != "approved"
    assert front["x-lumio-profile"].get("visibility") != "public"

    # Content binding (owner, 2026-11-29): the digest is of the body the loader returns.
    import msgspec

    assert page.okf_exchange["content_sha256"] == sha256(page.body.encode("utf-8")).hexdigest()
    assert "content_sha256" not in export_okf_profile3([page]).files["a.md"]
    events = {
        "generated": {"by": "writer/1", "at": "2026-06-01"},
        "verified": [{"by": "human:ann", "at": "2026-06-02"}],
    }
    edited = msgspec.structs.replace(page, body=page.body + "\nTypo fixed.\n")
    undigested = msgspec.structs.replace(
        page,
        okf_exchange={k: v for k, v in page.okf_exchange.items() if k != "content_sha256"},
    )
    for unbound in (edited, undigested):
        exported = export_okf_profile3([unbound])
        front = _frontmatter(exported.files["a.md"])[0]
        assert "generated" not in front and "verified" not in front
        assert {k: front["x-lumio-profile"][k] for k in events} == events
        assert [d.kind for d in exported.diagnostics].count("binding") == 1
        assert unbound.okf_exchange is not None
        assert unbound.okf_exchange["frontmatter"]["verified"] == events["verified"]
    # A bundle-supplied okf_exchange block cannot set the digest.
    (bundle / "a.md").write_text(
        (bundle / "a.md")
        .read_text(encoding="utf-8")
        .replace("tags: [ops]\n", f"tags: [ops]\nokf_exchange: {{content_sha256: {'0' * 64}}}\n"),
        encoding="utf-8",
    )
    supplied = import_okf_profile3(bundle).proposed_pages[0].markdown
    stored = _frontmatter(supplied)[0]["okf_exchange"]["content_sha256"]
    assert stored == sha256(supplied.split("\n---", 1)[1].encode("utf-8")).hexdigest()


def test_profile3_export_root_foreign_metadata_stays_typed():
    from lumio_wiki.okf import export_okf_profile3
    from lumio_wiki.records import CompiledPage

    page = CompiledPage(path="a.md", title="A", body="\n# A\n")
    bundle = {
        "x-vendor": {"ids": ["1e3", "0o15"], "flag": "yes", "since": "2026-01-01", "rank": 7},
        "x-live": True,
        "x-keys": {2026: 1, "2026": 2},
        "1e3": "0o15",
        "tier": "human-reviewed",
        "lifecycle": "approved",
    }
    text = export_okf_profile3([page], bundle=bundle).files["index.md"]
    root, _ = _frontmatter(text)
    assert root["x-vendor"] == {
        "ids": ["1e3", "0o15"],
        "flag": "yes",
        "since": "2026-01-01",
        "rank": 7,
    }
    assert root["x-live"] is True and root["1e3"] == "0o15"
    assert root["x-keys"] == {2026: 1, "2026": 2}
    assert "  2026: 1" in text and '  "2026": 2' in text
    assert "tier" not in root and "lifecycle" not in root
    # YAML 1.2 core would resolve these plain scalars to numbers/booleans: they
    # must be quoted, keys included, while real numbers/booleans stay plain.
    for token in ('"1e3"', '"0o15"', '"yes"', '"2026-01-01"', '"x-vendor"', '"ids"'):
        assert token in text
    assert '"1e3": "0o15"' in text
    assert "7" in text and '"7"' not in text and "true" in text
