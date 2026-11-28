from __future__ import annotations

import importlib
import importlib.util
import shutil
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
    from lumio_wiki.okf import export_okf_profile2

    pages = _profile3_pages()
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

    pages = _profile3_pages()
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


def test_profile3_export_row3_retains_verification_history():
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
