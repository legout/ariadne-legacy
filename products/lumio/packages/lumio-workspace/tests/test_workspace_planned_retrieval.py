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

import importlib.util
import json
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import lumio_wiki as lw
import lumio_wiki.query_planning as planning
import pytest
from lumio_workspace import Actor, WorkspaceConfig, WorkspaceState, create_app
from starlette.testclient import TestClient

spec = importlib.util.spec_from_file_location(
    "workspace_retrieval_fixture", Path(__file__).with_name("test_workspace_retrieval.py")
)
assert spec is not None and spec.loader is not None
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


@pytest.fixture
def workspace(tmp_path, monkeypatch, request):
    enabled = getattr(request, "param", False)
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
        monkeypatch.setattr(
            fixture,
            name,
            getattr(fixture, name)
            + "\nSee [Network](network_topology.md) and [secret](escalation_runbook.md).\n",
        )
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
