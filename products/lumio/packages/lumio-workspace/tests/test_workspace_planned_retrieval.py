"""Workspace planned retrieval MCP contract for G1-C.

The authenticated tool `plan_knowledge` accepts `action` (start, resume,
refine, assess), `key`, and, for start/resume/refine, `understanding` (the
Core structured query). Start may also take `published_version`. Assess takes
`supporting`, a list of Evidence IDs. The structured result is Core's
QueryPlanResult: plan, evidence, outcome and reason. Errors use MCP isError.
The key is bound to the authenticated actor and start input; resume keeps the
original version and visibility. Assessments name only delivered Evidence.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import lumio_wiki as lw
import lumio_wiki.query_planning as planning
import msgspec
import pytest
from lumio_wiki.location import MANIFEST_OBJECT, published_pointer_path, published_version_path
from lumio_wiki.s3_location import S3Pointer, build_published_manifest
from lumio_workspace import Actor, WorkspaceConfig, WorkspaceState, create_app
from lumio_workspace.__main__ import main as workspace_main
from starlette.testclient import TestClient

spec = importlib.util.spec_from_file_location(
    "workspace_retrieval_fixture", Path(__file__).with_name("test_workspace_retrieval.py")
)
assert spec is not None and spec.loader is not None
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


@pytest.fixture
def workspace(tmp_path, monkeypatch, request):
    param = getattr(request, "param", False)
    enabled, variant = param if isinstance(param, tuple) else (param, None)
    # One visible alias collides with a restricted alias, and the visible page
    # links to both a visible and a restricted target.
    monkeypatch.setattr(
        fixture,
        "ESCALATION_PAGE",
        fixture.ESCALATION_PAGE.replace(
            f'aliases: ["{fixture.RESTRICTED_ALIAS}"]',
            f'aliases: ["{fixture.RESTRICTED_ALIAS}", "Restart Runbook"]',
        ),
    )
    for name in ("RUNBOOK_V1", "RUNBOOK_V2", "RUNBOOK_V3"):
        runbook = getattr(fixture, name).replace("claims: []\n", RUNBOOK_CLAIMS)
        if variant == "large":
            runbook = runbook.replace("Quiesce the worker before stopping it.", LONG_ANCHOR)
        elif variant == "crlf":
            runbook = runbook.replace("[9, 9]", "[9, 10]").replace(
                "Quiesce the worker before stopping it.", CRLF_ANCHOR
            )
        monkeypatch.setattr(
            fixture,
            name,
            runbook + "\nSee [Network](network_topology.md) and [secret](escalation_runbook.md).\n",
        )
    monkeypatch.setattr(
        fixture,
        "RUNBOOK_V1",
        fixture.RUNBOOK_V1.replace("Quiesce the worker before", "Quiesce the worker fully before"),
    )
    # The runbook's accepted Claims need a declared Predicate (Graph Context, spec 0012 §6).
    document_first = fixture.document_first_control_file

    def with_predicate(control):
        control = document_first(control)
        predicate = lw.PredicateDefinition(description="Operated by.")
        ontology = msgspec.structs.replace(control.ontology, predicates={"operated-by": predicate})
        return msgspec.structs.replace(control, ontology=ontology)

    monkeypatch.setattr(fixture, "document_first_control_file", with_predicate)
    config, v1, v2, residue = fixture._published_fixture(tmp_path, monkeypatch)
    env = {
        "LUMIO_WORKSPACE_AUTH_MODE": "local-token",
        "LUMIO_WORKSPACE_ID": config.workspace_id,
        "LUMIO_WORKSPACE_EXTERNAL_URL": config.external_url,
        "LUMIO_WORKSPACE_PUBLISHED_PATH": str(config.published_path),
        "LUMIO_WORKSPACE_STATE_PATH": str(config.state_path),
        "LUMIO_WORKSPACE_PRIVATE_ROOT": str(config.private_root),
        "LUMIO_WORKSPACE_QUERY_PLAN_WORK_BUDGET_ENABLED": "true" if enabled else "false",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("LUMIO_WORKSPACE_PUBLISHED_VERSION", raising=False)
    config = WorkspaceConfig.from_env()
    token = fixture._reader_token(config)
    state = WorkspaceState(config.state_path)
    state.create_local_user("second")
    state.grant(config.workspace_id, Actor(tenant_id="local", object_id="second"))
    second = state.issue_local_credential("second", "api", expires_at=int(time.time()) + 3600)[1]
    return config, token, second, v1, v2, residue


# Two accepted Claims on the visible runbook, both anchored to body line 9. One targets
# the visible Network page, the other the restricted page, which the view must drop.
RUNBOOK_CLAIMS = (
    "claims:\n"
    "  - id: claim:runbook-network\n    predicate: operated-by\n"
    '    object: "entity:network-topology"\n    status: accepted\n'
    "    evidence:\n      - lines: [9, 9]\n"
    "  - id: claim:runbook-secret\n    predicate: operated-by\n"
    '    object: "entity:escalation-secrets"\n    status: accepted\n'
    "    evidence:\n      - lines: [9, 9]\n"
)
# Hand-counted: 12 added frontmatter lines move the closing fence (body line 1) to file
# line 30, so body line 9, "Quiesce the worker before stopping it.", is file line 38.
assert fixture.RUNBOOK_V1.replace("claims: []\n", RUNBOOK_CLAIMS).splitlines()[29] == "---"
assert fixture.RUNBOOK_V1.replace("claims: []\n", RUNBOOK_CLAIMS).splitlines()[37] == (
    "Quiesce the worker before stopping it."
)
RUNBOOK_ANCHOR = "restart_runbook.md#L38-38"
LONG_ANCHOR = "Quiesce " + "x" * 15_993  # 16,001 authored characters
CRLF_ANCHOR = "Quiesce\r\n" + "x" * 15_992  # 16,001 only if the CRLF is preserved


def call(client, token, action, key, **arguments):
    return fixture._call_tool(
        client, token, "plan_knowledge", {"action": action, "key": key, **arguments}, 1
    ).json()["result"]


def ok(client, token, action, key, **arguments):
    result = call(client, token, action, key, **arguments)
    assert result["isError"] is False, result
    return result["structuredContent"]


def hidden_absent(value):
    text = json.dumps(value).lower()
    for secret in (
        fixture.RESTRICTED_ALIAS,
        fixture.RESTRICTED_MARKER,
        "entity:escalation-secrets",
    ):
        assert secret.lower() not in text
    without_evidence_text = json.loads(json.dumps(value))
    for row in without_evidence_text.get("evidence", []):
        row["evidence"]["text"] = ""
        row["snippet"] = ""
    assert "escalation_runbook.md" not in json.dumps(without_evidence_text).lower()


def test_shared_and_full_preparation_histories_do_not_cross(tmp_path, monkeypatch, capsys):
    root = tmp_path / "published"
    private = tmp_path / "private"
    store = private / "retained-reports"
    for key, value in {
        "AUTH_MODE": "local-token",
        "ID": "audience-fixture",
        "EXTERNAL_URL": "https://workspace.test",
        "PUBLISHED_PATH": str(root),
        "STATE_PATH": str(tmp_path / "state.sqlite3"),
        "PRIVATE_ROOT": str(private),
    }.items():
        monkeypatch.setenv(f"LUMIO_WORKSPACE_{key}", value)
    monkeypatch.delenv("LUMIO_WORKSPACE_PUBLISHED_VERSION", raising=False)
    generator = {"host": "fixture", "model": "synthetic", "parameters": {}}
    generator_file = tmp_path / "generator.json"
    generator_file.write_text(json.dumps(generator))

    def publish(version, groups, hidden=""):
        target = published_version_path(root, version)
        content = {
            "lumio.yaml": b"version: 2\nmode: categorized\ncategories:\n  - name: concepts\n"
            b"ontology:\n  entity_types:\n    concept: {}\n  predicates:\n"
            b"    related-to:\n      subject_types: [concept]\n"
            b"      object_types: [concept]\n",
        }
        for group in groups:
            for name in group:
                visibility = "restricted" if name in hidden else "public"
                neighbors = [other for other in group if other > name]
                claims = (
                    "claims:\n"
                    + "".join(
                        f"  - id: claim:{name}-{other}\n    predicate: related-to\n"
                        f'    object: "entity:{other}"\n    status: accepted\n'
                        "    evidence:\n      - lines: [3, 3]\n"
                        for other in neighbors
                    )
                    if neighbors
                    else ""
                )
                content[f"concepts/{name}.md"] = (
                    f'---\nid: "entity:{name}"\ntitle: "{name.upper()}"\n'
                    'entity_types: [concept]\ntags: [test]\nsummary: "Fixture"\n'
                    "lifecycle: approved\n"
                    f"visibility: {visibility}\nsources:\n  - id: fixture\n    title: Fixture\n"
                    f"{claims}---\n# {name.upper()}\n\nApproved fixture.\n"
                ).encode()
        for path, raw in content.items():
            target.joinpath(path).parent.mkdir(parents=True, exist_ok=True)
            target.joinpath(path).write_bytes(raw)
        manifest = build_published_manifest(
            version, lw.fingerprint_sources(target).digest, content, namespace="audience-fixture"
        )
        target.joinpath(MANIFEST_OBJECT).write_bytes(msgspec.json.encode(manifest))
        published_pointer_path(root).write_bytes(msgspec.json.encode(S3Pointer(version=version)))
        resolved = lw.PublishedFilesystemLocation(root).resolve()
        assert resolved.validation_report.is_valid, str(resolved.validation_report)
        return resolved

    def membership(manifest):
        return {
            "".join(m["entity_id"].removeprefix("entity:") for m in c["members"]): c["community_id"]
            for c in manifest["communities"]
            if c["level"] == 0
        }

    def shared(key):
        assert (
            workspace_main(
                [
                    "communities",
                    "prepare",
                    "--scope",
                    "canonical",
                    "--key",
                    key,
                    "--seed",
                    "17",
                    "--resolution",
                    "1.0",
                    "--generator-json",
                    str(generator_file),
                ]
            )
            == 0
        )
        return json.loads(capsys.readouterr().out)

    def full(snapshot, key):
        return lw.prepare_communities(
            snapshot,
            store=store,
            scope="canonical",
            request_key=key,
            seed=17,
            resolution=1.0,
            generator=generator,
        )

    v1 = publish("v1", ("ab",))
    shared1, full1 = shared("shared-1"), full(v1, "full-1")
    assert shared1["visible_set"] == full1["visible_set"]
    assert shared1["audience_identity"] == "shared-audience:internal,public"
    assert full1["audience_identity"] != shared1["audience_identity"]
    ab = membership(shared1)["ab"]
    v2 = publish("v2", ("abcde",), hidden="cde")
    assert membership(shared("shared-2")) == {"ab": ab}
    assert membership(full(v2, "full-2"))["abcde"] == membership(full1)["ab"]
    publish("v3", ("ab", "cde"))
    shared3 = membership(shared("shared-3"))
    # The broader history would give AB's old ID to CDE (3 vs. 2). The
    # shared policy never saw that merge and retains AB's original ID.
    assert shared3["ab"] == ab and shared3["cde"] != ab
    publish("v4", ("abf", "cde"))
    assert membership(shared("shared-4"))["abf"] == ab


@pytest.mark.parametrize("workspace", [True], indirect=True)
def test_global_plan_keeps_authorized_pin_and_budgets_exact_reads(
    workspace, tmp_path, capsys, monkeypatch
):
    config, token, second, _v1, v2, next_version = workspace
    config = replace(config, retrieval_budget_enabled=True)
    store = config.operational_root / "retained-reports"
    snapshot = lw.PublishedFilesystemLocation(config.published_path).resolve()
    generator = tmp_path / "generator.json"
    generator.write_text('{"host":"fixture","model":"synthetic","parameters":{}}')
    reports_file = tmp_path / "reports.json"

    def cli(*args):
        assert workspace_main(["communities", *args]) == 0
        return json.loads(capsys.readouterr().out)

    def submission(manifest, text):
        by_id = {page.id: page for page in snapshot.pages}
        return {
            "reports": [
                {
                    "report_id": community["members"][0]["entity_id"],
                    "community_id": community["community_id"],
                    "sections": [
                        {
                            "section_id": "summary",
                            "text": text,
                            "member_evidence": [
                                {
                                    "evidence_id": f"{page.path}#L{line}-{line}",
                                    "sha256": hashlib.sha256(
                                        snapshot.knowledge_base.canonical_pages[page.path]
                                    ).hexdigest(),
                                }
                            ],
                        }
                    ],
                }
                for community in manifest["communities"]
                for page in [by_id[community["members"][0]["entity_id"]]]
                for line in [
                    page.body_start_line
                    + next(i for i, text in enumerate(page.body.splitlines()) if text.strip())
                ]
            ]
        }

    def managed_set(key, text, previous="none", extra_section=False):
        manifest = cli(
            "prepare",
            "--scope",
            "canonical",
            "--key",
            key,
            "--seed",
            "17",
            "--resolution",
            "1.0",
            "--generator-json",
            str(generator),
        )
        hidden_absent(manifest)
        reports = submission(manifest, text)
        for report in reports["reports"]:
            if report["report_id"] == "entity:network-topology":
                report["sections"].append(
                    {
                        **report["sections"][0],
                        "section_id": "large",
                        "text": "x" * 16001,
                    }
                )
            if extra_section:
                report["sections"].append(
                    {**report["sections"][0], "section_id": "detail", "text": "Exact detail."}
                )
        reports_file.write_text(json.dumps(reports))
        return cli(
            "activate",
            "--key",
            key,
            "--manifest-id",
            manifest["manifest_id"],
            "--reports-json",
            str(reports_file),
            "--expected-active",
            previous,
        )["report_set_id"]

    text = "Quiesce exactly, then restart.\r\n"
    a = managed_set("prepare-a", text)
    full = lw.prepare_communities(
        snapshot,
        store=store,
        scope="canonical",
        request_key="standalone",
        seed=17,
        resolution=1.0,
        generator={"host": "fixture", "model": "synthetic", "parameters": {}},
    )
    broad = lw.activate_community_reports(
        snapshot,
        store=store,
        request_key="standalone",
        manifest_id=full["manifest_id"],
        reports=submission(full, fixture.RESTRICTED_MARKER),
        expected_active=None,
    )["report_set_id"]
    query = {"question": "quiesce", "mode": "global", "scope": "canonical", "limit": 1}
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        first = ok(client, token, "start", "global-a", understanding=query)
        hidden_absent(first)
        override = call(
            client,
            token,
            "start",
            "reader-override",
            understanding={**query, "audience_identity": full["audience_identity"]},
        )
        assert override["isError"]
        probe = ok(client, token, "start", "global-refine", understanding=query)
        follow = ok(client, token, "refine", "global-refine", understanding=query)
        assert (
            follow["plan"]["global_context"]["sections"][0]["report_id"]
            != probe["plan"]["global_context"]["sections"][0]["report_id"]
        )
        text_chars = sum(len(row["evidence"]["text"]) for row in follow["evidence"])
        assert text_chars > 0
        assert (
            follow["plan"]["budget"]["consumed"]["evidence_characters"]
            - probe["plan"]["budget"]["consumed"]["evidence_characters"]
        ) == text_chars
        context = first["plan"]["global_context"]
        assert context["report_set_id"] == a
        first_section = context["sections"][0]
        assert first_section["text"] == text
        assert first_section["status"] == "generated-unverified"
        assert first["evidence"][0]["evidence"]["text"] == "# Network Topology"
        ref = {k: first_section[k] for k in ("report_set_id", "report_id", "section_id")}

        def read(actor=token, **overrides):
            return fixture._call_tool(client, actor, "read_report", {**ref, **overrides}, 1).json()[
                "result"
            ]

        assert read()["isError"]  # enabled request policy cannot be bypassed
        assert read(request_key="global-a")["isError"]
        assert read(second, request_key="global-a", read_key="r")["isError"]
        assert read(report_set_id=broad, request_key="new-broad", read_key="r", new_request=True)[
            "isError"
        ]
        ok(client, token, "start", "historical-a", understanding=query)
        ok(client, token, "start", "unverifiable-a", understanding=query)
        b = managed_set("prepare-b", "A replacement summary.\n", a, extra_section=True)
        assert (
            ok(client, token, "start", "global-b", understanding=query)["plan"]["global_context"][
                "report_set_id"
            ]
            == b
        )
        resumed = ok(client, token, "resume", "global-a", understanding=query)
        assert resumed["plan"]["global_context"]["report_set_id"] == a
        assert text.strip() not in json.dumps(resumed)
        reopened = read(request_key="global-a", read_key="r")["structuredContent"]
        assert reopened["text"] == text
        replay = read(request_key="global-a", read_key="r")["structuredContent"]
        assert replay["delivery"] == "replayed" and "text" not in replay
        assert replay["budget"] == reopened["budget"]
        assert reopened["budget"]["consumed"]["knowledge_operations"] == (
            first["plan"]["budget"]["consumed"]["knowledge_operations"] + 1
        )
        assert read(request_key="global-a", read_key="r", bounds={"max_characters": 2})["isError"]
        omitted = read(
            request_key="global-a",
            read_key="large",
            report_id="entity:network-topology",
            section_id="large",
        )["structuredContent"]
        assert "text" not in omitted and omitted["delivery"] == "omitted"
        historical = read(
            published_version=v2, request_key="explicit", read_key="open", new_request=True
        )["structuredContent"]
        assert historical["text"] == text
        assert historical["budget"]["remaining"]["community_reports"] == 5
        assert read(
            published_version=v2, request_key="explicit", read_key="open", new_request=True
        )["isError"]
        member = first_section["member_evidence"][0]["evidence_id"]
        assessment = ok(
            client, token, "assess", "global-a", supporting=[member], report_citations=[ref]
        )
        assert assessment["outcome"] == "sufficient"

        detail = {**ref, "report_set_id": b, "section_id": "detail"}
        large = {**detail, "section_id": "large"}
        missing = {**detail, "section_id": "missing"}
        exact = read(request_key="global-b", read_key="detail", **detail)["structuredContent"]
        assert exact["text"] == "Exact detail."
        assert exact["member_evidence"][0]["evidence_id"] == member
        denied = read(request_key="global-b", read_key="missing", **missing)
        assert denied["isError"] and "artifact_unavailable" in _text(denied)
        missing_replay = read(request_key="global-b", read_key="missing", **missing)
        too_large = read(request_key="global-b", read_key="large", **large)["structuredContent"]
        assert too_large["delivery"] == "omitted"
        assert (
            too_large["budget"]["consumed"]["knowledge_operations"]
            == exact["budget"]["consumed"]["knowledge_operations"] + 2
        )  # one fresh miss and one fresh omission, no retry debit
        ok(client, token, "start", "other-b", understanding=query)
        for key, evidence_id, citation in (
            ("other-b", member, detail),
            ("global-b", follow["evidence"][0]["evidence"]["id"], detail),
            ("global-b", member, large),
            ("global-b", member, missing),
        ):
            assert call(
                client, token, "assess", key, supporting=[evidence_id], report_citations=[citation]
            )["isError"], citation
        keyed_assessment = call(
            client, token, "assess", "global-b", supporting=[member], report_citations=[detail]
        )
        assert (missing_replay["isError"], keyed_assessment["isError"]) == (True, False)
        assert "artifact_unavailable" in _text(missing_replay)
        assert "Exact detail." not in json.dumps(missing_replay)
        assert keyed_assessment["structuredContent"]["outcome"] == "sufficient"

        ok(client, token, "start", "coverage-b", understanding=query)
        # One initial step plus one member span, then 13 exact reads: leave
        # only one of the service's 16 operations for the refinement itself.
        for n in range(13):
            assert not read(request_key="coverage-b", read_key=f"spend-{n}", **detail)["isError"]
        sample = ok(client, token, "refine", "coverage-b", understanding={**query, "limit": 5})
        hidden_absent(sample)
        coverage = sample["plan"]["global_context"]
        assert coverage["sections"][0]["section_id"] == "detail"
        assert coverage["sections"][0]["text"] == "Exact detail."
        assert sample["evidence"] == [] and sample["outcome"] is None
        stopped = {
            (item.get("report_id"), item.get("section_id"))
            for item in coverage["omitted"]
            if item["reason"] == "budget_exhausted"
        }
        assert (
            coverage["sections"][0]["coverage"]["selected_pages"],
            coverage["coverage"]["selected_pages"],
            stopped,
        ) == (
            ["entity:network-topology"],
            ["entity:network-topology"],
            {("entity:operations-appendix", "summary"), ("entity:operations-appendix", "detail")},
        )
        with monkeypatch.context() as patch:
            patch.setattr(planning.time, "time", lambda: reopened["budget"]["deadline"])
            exhausted = read(request_key="global-a", read_key="expired")["structuredContent"]
        assert exhausted["delivery"] == "budget_exhausted" and "text" not in exhausted

        # The original start has no Entity opt-in; its replay returns the refined step.
        basic = {"question": "quiesce", "mode": "basic"}
        ok(client, token, "start", "entity-refined", understanding=basic)
        refined_entity = ok(
            client,
            token,
            "refine",
            "entity-refined",
            understanding={
                **basic,
                "mode": "local",
                "seeds": ["Restart Runbook"],
                "entity_resolution": {"mode": "semantic"},
            },
        )
        (candidate,) = refined_entity["plan"]["entity_resolution"][0]["candidates"]
        assert candidate["entity"]["id"] == "entity:restart-runbook"
        assert candidate["entity"]["aliases"] and candidate["score"] is None
        state = WorkspaceState(config.state_path)
        actor = Actor(tenant_id="local", object_id="reader")
        saved = state.get_retry_operation(
            config.workspace_id, actor, "plan_knowledge", "entity-refined"
        )
        assert saved is not None

        authoring = tmp_path / "authoring-repo" / "kb"
        review = fixture.preview_publication(authoring, next_version, config.published_path, v2)
        assert fixture.publish_revision(
            authoring, next_version, config.published_path, v2, review.review_digest
        ).activated
        assert lw.PublishedFilesystemLocation(config.published_path).read_pointer() == next_version
        replayed = ok(client, token, "start", "historical-a", understanding=query)
        assert replayed["plan"]["global_context"]["report_set_id"] == a
        refined = ok(client, token, "refine", "historical-a", understanding=query)
        assert refined["plan"]["global_context"]["report_set_id"] == a

        def spent_refinement(key, request, reason):
            reads = []
            read_bytes = Path.read_bytes

            def observe_read(path):
                if path.is_relative_to(config.published_path) or path.is_relative_to(store):
                    reads.append(path)
                return read_bytes(path)

            with monkeypatch.context() as patch:
                patch.setattr(Path, "read_bytes", observe_read)
                for action, understanding in (
                    ("refine", request),
                    ("refine", request),
                    ("resume", query),
                    ("start", query),
                ):
                    response = call(client, token, action, key, understanding=understanding)
                    assert not reads, f"{action} read publication or report files: {reads}"
                    assert not response["isError"], response
                    result = response["structuredContent"]
                    assert result == {
                        "plan": {
                            "key": key,
                            "question": query["question"],
                            "mode": "global",
                            "outcome": "budget_exhausted",
                            "reason": reason,
                        },
                        "evidence": [],
                        "outcome": "budget_exhausted",
                        "reason": reason,
                    }
                assert call(client, second, "refine", key, understanding=request)["isError"]

        # coverage-b has used 16 operations; historical-a still has admitted A pinned.
        spent_refinement(
            "coverage-b", {**query, "limit": 5}, "knowledge operation limit 16 reached"
        )
        ok(client, token, "refine", "global-refine", understanding=query)  # second refinement
        spent_refinement("global-refine", query, "refinement limit 2 reached")
        deadline_reason = "deadline of 90 seconds reached"
        with monkeypatch.context() as patch:
            patch.setattr(planning, "time", SimpleNamespace(time=lambda: float("inf")))
            spent_refinement("historical-a", query, deadline_reason)

        # Recovery left exact version and report bytes in place, but not proof of admission.
        receipt = config.published_path / ".lumio-publication" / "receipts" / f"{v2}.json"
        receipt_bytes = receipt.read_bytes()
        receipt.unlink()

        def unexpected_resolution(*args, **kwargs):
            pytest.fail("a completed replay must not resolve or encode again")

        with monkeypatch.context() as patch:
            patch.setattr(planning, "_entity_candidates", unexpected_resolution)
            refusal = call(client, token, "start", "entity-refined", understanding=basic)
        assert refusal["isError"]
        assert "requested published version is not available" in _text(refusal)
        assert "structuredContent" not in refusal
        assert candidate["entity"]["id"] not in json.dumps(refusal)
        assert candidate["entity"]["aliases"][0] not in json.dumps(refusal)
        assert state.get_retry_operation(
            config.workspace_id, actor, "plan_knowledge", "entity-refined"
        ) == saved
        assert read(request_key="unverifiable-a", read_key="historical")["isError"]
        refused = {
            action: call(client, token, action, "unverifiable-a", understanding=query)["isError"]
            for action in ("start", "resume", "refine")
        }
        assert refused == {"start": True, "resume": True, "refine": True}
        with monkeypatch.context() as patch:
            patch.setattr(planning, "time", SimpleNamespace(time=lambda: float("inf")))
            spent = read(request_key="unverifiable-a", read_key="spent")
            assert not spent["isError"], spent
            refusal = spent["structuredContent"]
            assert refusal == {"delivery": "budget_exhausted", "reason": deadline_reason}
            retry = read(request_key="unverifiable-a", read_key="spent")
            assert not retry["isError"] and retry["structuredContent"] == refusal
            spent_refinement("unverifiable-a", query, deadline_reason)

        receipt.write_bytes(receipt_bytes)
        preview = lw.preview_delete_report_set(store=store, report_set_id=a)
        lw.delete_report_set(
            store=store, report_set_id=a, expected_preview=preview["preview_digest"]
        )
        assert read(request_key="global-a", read_key="r")["isError"]
        spent_refinement("historical-a", query, deadline_reason)


@pytest.mark.parametrize("workspace", [False, True], indirect=True)
def test_budgeted_plan_preserves_scope_and_resume(workspace):
    config, token, second, v1, v2, residue = workspace
    query = {
        "question": "quiesce",
        "mode": "local",
        "seeds": ["Restart Runbook"],
        "scope": "discovery",
        "direction": "outgoing",
        "depth": 1,
        "limit": 20,
    }
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        first = ok(client, token, "start", "scope", understanding=query)
        assert first["plan"]["published_version"] == v2
        assert first["plan"]["resolved_entity_ids"] == ["entity:restart-runbook"]
        assert "Network Topology" in first["plan"]["graph_context"]
        assert "Escalation Secrets" not in first["plan"]["graph_context"]
        assert first["outcome"] is None
        assert first["evidence"]
        assert all(
            row["evidence"]["page_path"] == "restart_runbook.md" for row in first["evidence"]
        )
        hidden_absent(first)
        replay = ok(client, token, "resume", "scope", understanding=query)
        assert replay["plan"]["published_version"] == v2
        assert replay["plan"]["visible_set"] == first["plan"]["visible_set"]
        hidden_absent(replay)
        assert call(
            client, token, "resume", "scope", understanding={**query, "question": "changed"}
        )["isError"]
        for key in ("unknown", "scope"):
            result = call(client, second, "resume", key, understanding=query)
            assert result["isError"]
            hidden_absent(result)
        forged = {**query, "seeds": [fixture.RESTRICTED_ALIAS]}
        for seed in (fixture.RESTRICTED_ALIAS, "entity:escalation-secrets"):
            result = ok(
                client, token, "start", "seed-" + seed, understanding={**query, "seeds": [seed]}
            )
            assert result["outcome"] == "needs_clarification"
            assert not result["evidence"]
            # The caller's own seed can be echoed; the hidden Entity ID cannot.
            assert "entity:escalation-secrets" not in json.dumps(result).replace(seed, "")
        for version in (residue, "not-a-version"):
            result = call(
                client,
                token,
                "start",
                "forged-" + version,
                understanding=forged,
                published_version=version,
            )
            assert result["isError"]
            hidden_absent(result)
        old = ok(client, token, "start", "old", understanding=query, published_version=v1)
        assert old["plan"]["published_version"] == v1
        assert (
            ok(client, token, "resume", "old", understanding=query)["plan"]["published_version"]
            == v1
        )

        # Typed Graph Context on the same authorized view (spec 0012 §6, §9).
        typed = {
            "question": "quiesce",
            "mode": "path",
            "seeds": ["Restart Runbook", "Network Topology"],
            "scope": "discovery",
            "limit": 1,
            "projection": "graph_context",
        }
        path = ok(client, token, "start", "typed", understanding=typed)
        assert path["plan"]["path"] == ["Restart Runbook", "Network Topology"]
        assert path["plan"]["published_version"] == v2
        assert path["plan"]["typed_graph_context"]
        assert [row["evidence"]["id"] for row in path["evidence"]] == [RUNBOOK_ANCHOR]
        assert path["evidence"][0]["evidence"]["text"] == "Quiesce the worker before stopping it."
        hidden_absent(path)
        assert "claim:runbook-secret" not in json.dumps(path)
        read = {"evidence_id": RUNBOOK_ANCHOR, "read_key": "r1"}
        for extra in ({"understanding": typed}, {"supporting": [RUNBOOK_ANCHOR]}):
            forbidden = call(client, token, "read_passage", "typed", **read, **extra)
            assert forbidden["isError"]
        fresh = ok(client, token, "read_passage", "typed", **read)
        assert fresh["status"] == "delivered"
        assert [row["evidence"]["text"] for row in fresh["evidence"]] == [
            "Quiesce the worker before stopping it."
        ]
        assert ("budget" in fresh) is (config.query_plan_work_budget_enabled is True)
        retry = ok(client, token, "read_passage", "typed", **read)
        assert (retry["status"], retry["evidence"]) == ("replayed", [])
        foreign = call(client, second, "read_passage", "typed", **read)
        assert foreign["isError"]
        hidden_absent(foreign)
        # A hidden endpoint looks exactly like a missing one, apart from the caller's echo.
        seen = []
        for target in ("entity:escalation-secrets", "entity:never-authored"):
            seeds = ["Restart Runbook", target]
            result = ok(client, token, "start", target, understanding={**typed, "seeds": seeds})
            assert result["outcome"] == "needs_clarification" and not result["evidence"]
            result["plan"].pop("budget", None)
            seen.append(json.dumps(result, sort_keys=True).replace(target, "<seed>"))
        assert seen[0] == seen[1]

        # Open at A while it is current; advance the real fixture pointer to B before rereading.
        pointer = published_pointer_path(config.published_path)
        pointer.write_bytes(msgspec.json.encode(S3Pointer(version=v1)))
        a = ok(client, token, "start", "typed-before-advance", understanding=typed)
        assert a["plan"]["published_version"] == v1
        pointer.write_bytes(msgspec.json.encode(S3Pointer(version=v2)))
        b = ok(client, token, "start", "typed-after-advance", understanding=typed)
        assert b["plan"]["published_version"] == v2
        same = ok(client, token, "read_passage", "typed-before-advance", **read)
        assert same["published_version"] == v1
        assert same["visible_set"] == a["plan"]["visible_set"]
        assert [row["evidence"]["text"] for row in same["evidence"]] == [
            "Quiesce the worker fully before stopping it."
        ]
        assert same["evidence"][0]["citation"]["line_start"] == 38
    pinned = replace(config, published_version=v2)
    with TestClient(create_app(pinned), base_url="https://workspace.test") as client:
        refused = call(client, token, "read_passage", "typed-before-advance", **read)
        assert refused["isError"] and "conflict" in _text(refused)


@pytest.mark.parametrize("workspace", [False, True], indirect=True)
def test_plan_entity_resolution_opt_in_respects_visibility_and_global(
    workspace, tmp_path, monkeypatch, capsys
):
    config, token, _, _, _, _ = workspace
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        plain = {"question": "quiesce", "mode": "local", "seeds": ["Restart Runbook"]}
        old = ok(client, token, "start", "old-entity", understanding=plain)
        assert "entity_resolution" not in old["plan"]
        query = {**plain, "entity_resolution": {"mode": "lexical"}}
        result = ok(client, token, "start", "new-entity", understanding=query)
        (trace,) = result["plan"]["entity_resolution"]
        assert trace["outcome"] == "seeded_exact"
        assert trace["reason"] == "canonical-title"
        hidden_absent(result)
        forbidden = {
            "question": "quiesce",
            "mode": "global",
            "entity_resolution": {"mode": "lexical"},
        }
        assert call(client, token, "start", "global-entity", understanding=forbidden)["isError"]

    vectors = {"Restart Runbook": [1.0, 0.0], "Network Topology": [0.0, 1.0]}

    model_dir = tmp_path / "workspace-fixture"
    model_dir.mkdir()

    class FixtureEncoder:
        def __init__(self, path, *, local_files_only, trust_remote_code, token):
            assert path == str(model_dir) and local_files_only and not trust_remote_code
            assert token is False

        def get_embedding_dimension(self):
            return 2

        def encode(self, texts, *, prompt, normalize_embeddings, show_progress_bar):
            assert prompt == "" and normalize_embeddings and not show_progress_bar
            assert all(fixture.RESTRICTED_ALIAS not in text for text in texts)
            return SimpleNamespace(
                tolist=lambda: [vectors.get(text.splitlines()[0], [-1.0, 0.0]) for text in texts]
            )

    model_name = "workspace-fixture@v1"
    encoding = lw.EntityEncoding(
        lw.EmbeddingModelInfo(model_name, 2),
        "document:encode",
        "query:encode",
        "entity-title-alias-summary-v1",
    )
    with pytest.raises(ValueError, match="invalid Entity encoding descriptor"):
        msgspec.structs.replace(encoding, model=lw.EmbeddingModelInfo(str(model_dir), 2))
    policy_file = tmp_path / "entity-policy.json"
    policy_file.write_bytes(msgspec.json.encode(lw.EntityPolicy(encoding, 0.6, 0.1)))
    monkeypatch.setitem(
        sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=FixtureEncoder)
    )
    monkeypatch.setenv("LUMIO_WORKSPACE_ENTITY_POLICY_PATH", str(policy_file))
    monkeypatch.setenv("LUMIO_ENTITY_MODEL_PATH", str(model_dir))
    with monkeypatch.context() as patch:
        patch.setenv("LUMIO_ENTITY_MODEL_NAME", "workspace-fixture@v2")
        with pytest.raises(SystemExit) as mismatch:
            workspace_main(["prepare-entity-vectors"])
        assert mismatch.value.code == 2
        assert "does not match the configured model" in capsys.readouterr().err
    monkeypatch.setenv("LUMIO_ENTITY_MODEL_NAME", model_name)
    assert workspace_main(["prepare-entity-vectors"]) == 0
    manifest = json.loads(capsys.readouterr().out)
    assert manifest["entity_count"] == 3
    assert manifest["encoding"]["model"] == {"name": model_name, "dimension": 2}
    assert str(model_dir) not in json.dumps(manifest)
    configured = WorkspaceConfig.from_env()
    with TestClient(create_app(configured), base_url="https://workspace.test") as client:
        exact = ok(
            client,
            token,
            "start",
            "semantic-exact",
            understanding={**plain, "entity_resolution": {"mode": "semantic"}},
        )
        (trace,) = exact["plan"]["entity_resolution"]
        assert trace["outcome"] == "seeded_exact"
        assert trace["encoding"] == msgspec.to_builtins(encoding)
        assert str(model_dir) not in json.dumps(exact)
        supplied = {"encoding": trace["encoding"], "values": [4.0, 3.0]}
        seen = []
        # Both mention the visible token “escalation”; only the first is a restricted alias.
        for seed in (fixture.RESTRICTED_ALIAS, "zebra-escalation-absent"):
            request = {
                **plain,
                "seeds": [seed],
                "entity_resolution": {"mode": "semantic", "query_vectors": [supplied]},
            }
            result = ok(client, token, "start", seed, understanding=request)
            trace = result["plan"]["entity_resolution"][0]
            assert (trace["outcome"], trace["seeded_entity_id"], trace["query_source"]) == (
                "seeded_semantic",
                "entity:restart-runbook",
                "supplied",
            )
            assert trace["top_score"] == pytest.approx(0.8)
            assert trace["runner_up_score"] == pytest.approx(0.6)
            if "budget" in result["plan"]:
                result["plan"]["budget"].pop("deadline")  # Each request starts its own clock.
            scrubbed = json.dumps(result, sort_keys=True).replace(seed, "<seed>")
            hidden_absent(json.loads(scrubbed))
            seen.append(scrubbed)
        assert seen[0] == seen[1]


@pytest.mark.parametrize("workspace", [False, True], indirect=True)
def test_visible_ranking_counts_snippets_and_citations(workspace):
    config, token, _, _, _, _ = workspace
    query = {"question": "gateway", "mode": "basic", "limit": 20}
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        result = ok(client, token, "start", "ranking", understanding=query)
        assert {r["evidence"]["page_path"] for r in result["evidence"]} == {"network_topology.md"}
        assert result["evidence"][0]["trace"]["candidates_seen"] == 2
        assert all(
            r["citation"]["relative_path"] == "network_topology.md" for r in result["evidence"]
        )
        assert all(
            "gateway" in (r["snippet"] + r["evidence"]["text"]).lower() for r in result["evidence"]
        )
        hidden_absent(result)


def test_assessment_requires_evidence_delivered_to_this_actor_and_request(workspace):
    config, token, second, _, _, _ = workspace
    query = {"question": "quiesce", "mode": "basic"}
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        first = ok(client, token, "start", "one", understanding=query)
        evidence_id = first["evidence"][0]["evidence"]["id"]
        assert first["outcome"] is None
        assert call(client, second, "assess", "one", supporting=[evidence_id])["isError"]
        other = ok(
            client, token, "start", "two", understanding={"question": "gateway", "mode": "basic"}
        )
        other_id = other["evidence"][0]["evidence"]["id"]
        assert call(client, token, "assess", "one", supporting=[other_id])["isError"]
        done = ok(client, token, "assess", "one", supporting=[evidence_id])
        assert done["outcome"] == "sufficient"
        assert ok(client, token, "resume", "one", understanding=query)["outcome"] == "sufficient"


def test_integrated_mode_refuses_planned_retrieval(workspace):
    config, token, _, _, _, _ = workspace
    config = replace(config, analytics_project_id="integrated")
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        result = call(
            client,
            token,
            "start",
            "integrated",
            understanding={"question": "quiesce", "mode": "basic"},
        )
        assert result["isError"]
        assert "integrated" in json.dumps(result).lower()
        report = fixture._call_tool(
            client,
            token,
            "read_report",
            {
                "report_set_id": "not-a-set",
                "report_id": "a",
                "section_id": "summary",
            },
            1,
        ).json()["result"]
        assert report["isError"] and "integrated" in json.dumps(report).lower()


def test_request_state_uses_existing_workspace_store(workspace, tmp_path):
    config, token, _, _, _, _ = workspace
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        ok(client, token, "start", "stored", understanding={"question": "quiesce", "mode": "basic"})
    state = WorkspaceState(config.state_path)
    actor = Actor(tenant_id="local", object_id="reader")
    assert (
        state.get_retry_operation(config.workspace_id, actor, "plan_knowledge", "stored")
        is not None
    )
    assert set(tmp_path.rglob("*.sqlite3")) == {config.state_path}


@pytest.mark.parametrize("workspace", [True], indirect=True)
def test_enabled_budget_debits_failed_retries_before_work_and_never_refreshes(
    workspace, monkeypatch
):
    config, token, _, _, _, _ = workspace
    query = {"question": "quiesce", "mode": "basic"}
    attempts = []

    def fail(*args, **kwargs):
        state = WorkspaceState(config.state_path)
        actor = Actor(tenant_id="local", object_id="reader")
        operation = state.get_retry_operation(config.workspace_id, actor, "plan_knowledge", "spent")
        assert operation is not None
        assert '"knowledge_operations": ' + str(len(attempts) + 1) in json.dumps(operation.response)
        attempts.append(1)
        raise RuntimeError("synthetic retrieval failure")

    monkeypatch.setattr(lw.KnowledgeBase, "retrieve", fail)
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        assert call(client, token, "start", "spent", understanding=query)["isError"]
        for _ in range(15):
            assert call(client, token, "resume", "spent", understanding=query)["isError"]
        stopped = ok(client, token, "resume", "spent", understanding=query)
        assert stopped["outcome"] == "budget_exhausted"
        assert len(attempts) == 16
        assert (
            ok(client, token, "resume", "spent", understanding=query)["outcome"]
            == "budget_exhausted"
        )
        assert len(attempts) == 16


@pytest.mark.parametrize("workspace", [False, True], indirect=True)
def test_deadline_is_pinned_and_off_has_no_clock_or_operation_limit(
    workspace, monkeypatch, request
):
    config, token, _, _, _, _ = workspace
    enabled = request.node.callspec.params["workspace"]
    now = [1000.0]
    monkeypatch.setattr(planning, "time", SimpleNamespace(time=lambda: now[0]))
    original = lw.KnowledgeBase.retrieve
    attempts = []

    def fail(*args, **kwargs):
        attempts.append(1)
        raise RuntimeError("synthetic retrieval failure")

    monkeypatch.setattr(lw.KnowledgeBase, "retrieve", fail)
    query = {"question": "quiesce", "mode": "basic"}
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        assert call(client, token, "start", "clock", understanding=query)["isError"]
        now[0] += 91
        if enabled:
            stopped = ok(client, token, "resume", "clock", understanding=query)
            assert stopped["outcome"] == "budget_exhausted"
            assert len(attempts) == 1
        else:
            for _ in range(16):
                assert call(client, token, "resume", "clock", understanding=query)["isError"]
            assert len(attempts) == 17
            monkeypatch.setattr(lw.KnowledgeBase, "retrieve", original)
            result = ok(client, token, "resume", "clock", understanding=query)
            assert result["evidence"] and result["outcome"] is None
            state = WorkspaceState(config.state_path)
            actor = Actor(tenant_id="local", object_id="reader")
            operation = state.get_retry_operation(
                config.workspace_id, actor, "plan_knowledge", "clock"
            )
            assert operation is not None
            saved = json.dumps(operation.response).lower()
            assert all(name not in saved for name in ('"ledger"', '"deadline"', '"budget_policy"'))


def _tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _text(result):
    return json.dumps(result.get("content", [])).lower()


@pytest.mark.parametrize("mode", ["local", "path"])
def test_graph_plan_never_writes_into_the_publication(workspace, mode):
    config, token, _, _, v2, _ = workspace
    seeds = ["Restart Runbook"] + (["Network Topology"] if mode == "path" else [])
    query = {"question": "quiesce", "mode": mode, "seeds": seeds, "scope": "discovery"}
    before = _tree(config.published_path)
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        ok(client, token, "start", "graph-" + mode, understanding={**query, "depth": 1})
        assert _tree(config.published_path) == before
        arguments = {"title": "Restart Runbook", "published_version": v2}
        reread = fixture._tool_result(client, token, "read_knowledge", arguments, 2)
        assert reread["found"] is True


def test_reuse_rechecks_version_pin_and_view_binding(workspace, monkeypatch):
    import lumio_workspace.app as app_module

    config, token, _, v1, v2, _ = workspace
    query = {"question": "quiesce", "mode": "basic"}
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        ok(client, token, "start", "pinned", understanding=query, published_version=v1)
        other = call(client, token, "start", "pinned", understanding=query, published_version=v2)
        assert other["isError"] and "conflict" in _text(other)
        current = ok(client, token, "start", "current", understanding=query)
        evidence_id = current["evidence"][0]["evidence"]["id"]
    steps = (
        ("resume", {"understanding": query}),
        ("refine", {"understanding": query}),
        ("assess", {"supporting": [evidence_id]}),
    )
    pinned = replace(config, published_version=v1)
    with TestClient(create_app(pinned), base_url="https://workspace.test") as client:
        for action, arguments in steps:
            result = call(client, token, action, "current", **arguments)
            assert result["isError"] and "conflict" in _text(result), action
        resumed = ok(client, token, "resume", "pinned", understanding=query)
        assert resumed["plan"]["published_version"] == v1
    monkeypatch.setattr(app_module, "_SHARED_AUDIENCE", frozenset({"public"}))
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        for action, arguments in steps[::2]:
            result = call(client, token, action, "current", **arguments)
            assert result["isError"] and "conflict" in _text(result), action


@pytest.mark.parametrize("workspace", [True], indirect=True)
def test_explicit_version_is_verified_after_reservation_and_not_for_a_spent_key(
    workspace, monkeypatch
):
    import lumio_workspace.app as app_module

    config, token, _, v1, _, _ = workspace
    now = [1000.0]
    monkeypatch.setattr(planning, "time", SimpleNamespace(time=lambda: now[0]))
    actor = Actor(tenant_id="local", object_id="reader")
    reserved_at_verification = []
    real = app_module.read_local_published_bindings

    def counted(*args, **kwargs):
        operation = WorkspaceState(config.state_path).get_retry_operation(
            config.workspace_id, actor, "plan_knowledge", "historical"
        )
        reserved_at_verification.append(
            operation.response["ledger"]["knowledge_operations"] if operation else 0
        )
        return real(*args, **kwargs)

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic retrieval failure")

    monkeypatch.setattr(app_module, "read_local_published_bindings", counted)
    monkeypatch.setattr(lw.KnowledgeBase, "retrieve", fail)
    query = {"question": "quiesce", "mode": "basic"}
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        start = {"understanding": query, "published_version": v1}
        assert call(client, token, "start", "historical", **start)["isError"]
        assert reserved_at_verification == [1]
        now[0] += 91
        assert ok(client, token, "resume", "historical", understanding=query)["outcome"] == (
            "budget_exhausted"
        )
        assert ok(client, token, "start", "historical", **start)["outcome"] == "budget_exhausted"
        assert reserved_at_verification == [1]


@pytest.mark.parametrize(
    ("workspace", "anchor_id", "anchor_text"),
    [
        ((False, "large"), RUNBOOK_ANCHOR, LONG_ANCHOR),
        ((True, "large"), RUNBOOK_ANCHOR, LONG_ANCHOR),
        ((True, "crlf"), "restart_runbook.md#L38-39", CRLF_ANCHOR),
    ],
    indirect=["workspace"],
    ids=["workspace0", "workspace1", "crlf"],
)
def test_per_call_retrieval_budget_bounds_plan_deliveries(workspace, anchor_id, anchor_text):
    config, token, _, _, _, _ = workspace
    query = {"question": "appendix", "mode": "basic", "limit": 20}
    typed = {
        "question": "quiesce",
        "mode": "path",
        "seeds": ["Restart Runbook", "Network Topology"],
        "projection": "graph_context",
        "limit": 1,
    }
    anchor = {"evidence_id": anchor_id}
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        unbounded = ok(client, token, "start", "unbounded", understanding=query)
        (full_id,) = [
            row["evidence"]["id"]
            for row in unbounded["evidence"]
            if row["evidence"]["text"] == fixture.APPENDIX_FULL_TEXT
        ]
        full = ok(client, token, "start", "anchor-full", understanding=typed)
        assert [row["evidence"]["text"] for row in full["evidence"]] == [anchor_text]
    bounded = replace(config, retrieval_budget_enabled=True)
    with TestClient(create_app(bounded), base_url="https://workspace.test") as client:
        too_many = {**query, "limit": 21}
        assert call(client, token, "start", "too-many", understanding=too_many)["isError"]
        result = ok(client, token, "start", "bounded", understanding=query)
        assert [row["evidence"]["text"] for row in result["evidence"]] == [
            fixture.APPENDIX_SHORT_TEXT
        ]
        (omitted,) = result["plan"]["omitted"]
        assert omitted["page_path"] == "operations_appendix.md"
        assert omitted["section_title"] == "Full appendix dump"
        assert (omitted["line_start"], omitted["line_end"]) == fixture.APPENDIX_FULL_SPAN
        assert fixture.APPENDIX_FILLER.strip() not in json.dumps(result)
        assert call(client, token, "assess", "bounded", supporting=[full_id])["isError"]
        capped = ok(client, token, "start", "anchor-capped", understanding=typed)
        assert capped["evidence"] == [] and capped["outcome"] != "budget_exhausted"
        assert {
            "reason": "per_call_text_limit",
            **anchor,
        } in capped["plan"]["typed_graph_context"]["omitted"]
        omitted = ok(client, token, "read_passage", "anchor-full", **anchor, read_key="omit")
        assert (omitted["status"], omitted["evidence"]) == ("omitted", [])
        if config.query_plan_work_budget_enabled:
            ledger = omitted["budget"]["consumed"]
            assert (ledger["knowledge_operations"], ledger["evidence_characters"]) == (4, 16_001)
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        reread = ok(client, token, "read_passage", "anchor-full", **anchor, read_key="fresh")
        assert [row["evidence"]["text"] for row in reread["evidence"]] == [anchor_text]
        final = ok(client, token, "read_passage", "anchor-full", **anchor, read_key="last")
        if config.query_plan_work_budget_enabled:
            assert final["status"] == "budget_exhausted" and final["evidence"] == []
            assert "48000" in final["reason"]
            ledger = final["budget"]["consumed"]
            assert (ledger["knowledge_operations"], ledger["evidence_characters"]) == (6, 32_002)
            assert ledger["evidence_ids"] == [anchor_id]
        else:
            assert "budget" not in final and final["status"] == "delivered"
        assert ok(client, token, "resume", "anchor-full", understanding=typed)["outcome"] is None


def test_basic_plan_uses_the_configured_retrieval_backend(workspace, monkeypatch):
    pytest.importorskip("lancedb", reason="optional BM25 dependency unavailable")
    config, token, _, v1, v2, _ = workspace
    fixture._prepare_bm25_cache(config, monkeypatch, v2)
    bm25 = replace(config, retrieval_backend="bm25")
    query = {"question": "quiesce", "mode": "basic"}
    with TestClient(create_app(bm25), base_url="https://workspace.test") as client:
        current = ok(client, token, "start", "bm25", understanding=query)
        assert current["plan"]["fallbacks"] == []
        assert "BM25" in current["evidence"][0]["trace"]["stages"][0]["detail"]
        old = ok(client, token, "start", "bm25-v1", understanding=query, published_version=v1)
        assert old["plan"]["fallbacks"]  # no cache is prepared for v1
        assert "BM25" not in old["evidence"][0]["trace"]["stages"][0]["detail"]
        hidden_absent(current)


def test_snapshot_failure_returns_a_generic_diagnostic(workspace):
    from lumio_wiki.location import published_version_path

    config, token, _, _, v2, _ = workspace
    (published_version_path(config.published_path, v2) / "escalation_runbook.md").unlink()
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        query = {"question": "quiesce", "mode": "basic"}
        result = call(client, token, "start", "broken", understanding=query)
        assert result["isError"]
        assert "publication unavailable" in _text(result)
        assert "escalation_runbook" not in _text(result)
        assert call(client, token, "resume", "broken", understanding={**query, "question": "x"})[
            "isError"
        ]


def test_per_call_limit_applies_to_the_step_that_executes(workspace, monkeypatch):
    config, token, _, _, _, _ = workspace
    real = lw.KnowledgeBase.retrieve
    calls = []

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic retrieval failure")

    query = {"question": "quiesce", "mode": "basic", "limit": 1}
    wide = {**query, "limit": 21}
    with TestClient(create_app(config), base_url="https://workspace.test") as client:
        ok(client, token, "start", "interrupted", understanding=query)
        done = ok(client, token, "start", "done", understanding=wide)
        assert done["evidence"]
        monkeypatch.setattr(lw.KnowledgeBase, "retrieve", fail)
        assert call(client, token, "refine", "interrupted", understanding=wide)["isError"]

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(lw.KnowledgeBase, "retrieve", counted)
    bounded = replace(config, retrieval_budget_enabled=True)
    with TestClient(create_app(bounded), base_url="https://workspace.test") as client:
        refused = call(client, token, "resume", "interrupted", understanding=query)
        assert refused["isError"] and "between 1 and 20" in _text(refused)
        assert calls == []
        replay = ok(client, token, "resume", "done", understanding=wide)
        assert [row["evidence"]["id"] for row in replay["evidence"]] == [
            row["evidence"]["id"] for row in done["evidence"]
        ]
        assert all(row["evidence"]["text"] == "" for row in replay["evidence"])
        assert calls == []


def test_repeated_evidence_does_not_consume_the_per_call_text_cap(workspace, monkeypatch):
    import msgspec

    replace_struct = msgspec.structs.replace
    config, token, _, _, _, _ = workspace
    real = lw.KnowledgeBase.retrieve
    sizes = (10_000, 8_000)

    def sized(*args, **kwargs):
        rows = real(*args, **kwargs)
        return [
            replace_struct(row, evidence=replace_struct(row.evidence, text="x" * size))
            for row, size in zip(rows, sizes, strict=False)
        ]

    monkeypatch.setattr(lw.KnowledgeBase, "retrieve", sized)
    bounded = replace(config, retrieval_budget_enabled=True)
    query = {"question": "quiesce", "mode": "basic", "limit": 1}
    with TestClient(create_app(bounded), base_url="https://workspace.test") as client:
        first = ok(client, token, "start", "repeat", understanding=query)
        assert [len(row["evidence"]["text"]) for row in first["evidence"]] == [10_000]
        refined = ok(client, token, "refine", "repeat", understanding={**query, "limit": 2})
        assert refined["reason"] != "no-progress"
        assert [len(row["evidence"]["text"]) for row in refined["evidence"]] == [8_000]
        assert refined["plan"]["omitted"] == []
