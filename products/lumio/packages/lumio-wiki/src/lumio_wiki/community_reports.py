"""Prepare, activate and reopen retained generated-unverified Community Reports."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

from lumio_wiki.communities import community_algorithm, match_ids, partition
from lumio_wiki.evidence import retrieval_result_from_evidence
from lumio_wiki.graph_context import span_evidence, visible_set_identity
from lumio_wiki.knowledge_base import KnowledgeBaseError, _require_graph_scope
from lumio_wiki.location import (
    VERSIONS_DIR_NAME,
    KnowledgeBaseSnapshot,
    PublishedFilesystemLocation,
)
from lumio_wiki.mutation import atomic_write_bytes, mutation_lock
from lumio_wiki.records import RetrievalResult, RetrievalTrace, TraceStage


class ReportUnavailable(KnowledgeBaseError):
    """No exact authorized artifact is available for this request."""


def _json(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _digest(value: Any) -> str:
    return _sha(_json(value))


def _fields(value: Any, *names: str) -> None:
    if not isinstance(value, dict) or set(value) != set(names):
        raise ValueError(f"expected exactly these fields: {', '.join(names)}")


def _nonempty(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    return value


def _id(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _binding(
    snapshot: KnowledgeBaseSnapshot, check: Callable[[], None] | None = None
) -> dict[str, Any]:
    if not snapshot.published_version or not snapshot.validation_report.is_valid:
        raise ReportUnavailable(
            "artifact_unavailable: Community Reports need a valid Published Version"
        )
    if not snapshot.namespace.strip():
        raise ReportUnavailable(
            "artifact_unavailable: Community Reports need a verified Knowledge Base namespace; "
            "publish a named version first"
        )
    if not snapshot.audience_identity:
        raise ReportUnavailable("artifact_unavailable: no trusted Community Reports audience")
    pages = snapshot.pages
    digests = {}
    for page in pages:
        if check is not None:
            check()
        digests[page.path] = _sha(snapshot.knowledge_base.canonical_pages[page.path])
    if check is not None:
        check()
    binding = {
        "namespace": snapshot.namespace,
        "audience_identity": snapshot.audience_identity,
        "published_version": snapshot.published_version,
        "visible_set": visible_set_identity(pages),
        "input_digest": _digest(digests),
    }
    if check is not None:
        check()
    return binding


def _store_path(snapshot: KnowledgeBaseSnapshot, store: str | Path) -> Path:
    root = Path(store).resolve()
    if isinstance(snapshot.location, PublishedFilesystemLocation):
        versions = (snapshot.location.path / VERSIONS_DIR_NAME).resolve()
        if root.is_relative_to(versions):
            raise ValueError("retained report store must be outside Published Versions")
    return root


def _state(root: Path) -> dict[str, Any]:
    try:
        return json.loads((root / "selection.json").read_bytes())
    except FileNotFoundError:
        return {"preparations": {}, "history": {}, "active": {}, "sets": {}}


def _write(path: Path, value: Any, *, check: Callable[[], None] | None = None) -> None:
    data = _json(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    if check is not None:
        check()
    atomic_write_bytes(path, data)


def _selection(binding: Mapping[str, Any], scope: str) -> str:
    return _digest({**binding, "scope": scope})


def _policy(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    if raw is None or raw == {"enabled": False}:
        return None
    _fields(raw, "enabled", "max_pages", "max_edges", "max_report_bytes", "deadline_seconds")
    if raw["enabled"] is not True:
        raise ValueError("preparation budget enabled must be true or false")
    for key in ("max_pages", "max_edges", "max_report_bytes"):
        if type(raw[key]) is not int or raw[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    seconds = raw["deadline_seconds"]
    if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("deadline_seconds must be finite and positive")
    return raw


class _PreparationAttempt:
    def __init__(
        self,
        root: Path,
        state: dict,
        stage: str,
        key: str,
        policy: dict | None,
        deadline: float | None,
    ) -> None:
        self.root, self.state = root, state
        attempt_id = _digest([stage, key])
        self.facts = state.get("attempts", {}).get(attempt_id)
        if self.facts is not None:
            if self.facts["policy"] != policy:
                raise ValueError("community preparation budget retry conflict")
        elif policy is not None:
            self.facts = {
                "policy": policy,
                "descriptor": None,
                "deadline": deadline,
                "consumed": {},
            }
            state.setdefault("attempts", {})[attempt_id] = self.facts
            self._save()
        self.check()

    def bind(self, descriptor: object) -> None:
        if self.facts is None:
            return
        self.check()
        identity = _digest(descriptor)
        old = self.facts["descriptor"]
        if old is None:
            self.facts["descriptor"] = identity
            self._save()
        elif old != identity:
            raise ValueError("community preparation budget retry conflict")
        self.check()

    def _save(self) -> None:
        _write(self.root / "selection.json", self.state)

    def check(self) -> None:
        if self.facts is not None and time.time() >= self.facts["deadline"]:
            raise ValueError("community preparation budget deadline reached")

    def reserve(self, name: str, amount: int = 1) -> None:
        self.check()
        if self.facts is None:
            return
        counts = self.facts["consumed"]
        next_count = counts.get(name, 0) + amount
        if next_count > self.facts["policy"][f"max_{name}"]:
            raise ValueError(f"community preparation budget max_{name} exceeded")
        counts[name] = next_count
        self._save()

    def public_facts(self) -> dict[str, Any]:
        return (
            {"budget": {k: v for k, v in self.facts.items() if k != "descriptor"}}
            if self.facts is not None
            else {}
        )


def prepare_communities(
    snapshot: KnowledgeBaseSnapshot,
    *,
    store: str | Path,
    scope: str,
    request_key: str,
    seed: int,
    resolution: float,
    generator: dict[str, Any],
    preparation_budget: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Prepare the exact authorized input manifest, without generating reports."""
    policy = _policy(preparation_budget)
    deadline = time.time() + policy["deadline_seconds"] if policy is not None else None
    _require_graph_scope(scope)
    _nonempty(request_key, "request_key")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    if type(resolution) not in (int, float) or not math.isfinite(resolution) or resolution <= 0:
        raise ValueError("resolution must be positive and finite")
    _fields(generator, "host", "model", "parameters")
    _nonempty(generator["host"], "generator.host")
    _nonempty(generator["model"], "generator.model")
    if not isinstance(generator["parameters"], dict):
        raise ValueError("generator.parameters must be a JSON object")
    try:
        generator = json.loads(_json(generator))
    except (TypeError, ValueError) as exc:
        raise ValueError("generator metadata must be valid JSON") from exc
    root = _store_path(snapshot, store)
    with mutation_lock(root):
        state = _state(root)
        old = state["preparations"].get(request_key)
        attempt = (
            _PreparationAttempt(root, state, "prepare", request_key, policy, deadline)
            if old is None
            else None
        )
        binding = _binding(snapshot, attempt.check if attempt is not None else None)
        descriptor = {
            **binding,
            "scope": scope,
            "request_key": request_key,
            "algorithm": community_algorithm(seed, resolution),
            "generator": generator,
        }
        if old is not None:
            if old.get("budget", {}).get("policy") != policy or not all(
                old[k] == v for k, v in descriptor.items()
            ):
                raise ValueError("community preparation request key conflict")
            return old
        assert attempt is not None
        attempt.bind(descriptor)
        groups, isolates = partition(
            snapshot,
            scope,
            seed=seed,
            resolution=resolution,
            check=attempt.check,
            reserve_page=lambda: attempt.reserve("pages"),
            reserve_edge=lambda: attempt.reserve("edges"),
        )
        history = _digest([binding["namespace"], binding["audience_identity"], scope])
        previous_key = state["history"].get(history)
        previous = state["preparations"].get(previous_key)
        ids = match_ids(
            groups,
            previous["communities"] if previous else [],
            namespace=binding["namespace"],
            scope=scope,
            digest=_digest,
        )
        titles = {page.id: page.title for page in snapshot.pages if page.id}
        manifest = {
            **descriptor,
            **attempt.public_facts(),
            "communities": [
                {
                    "community_id": ids[level, members],
                    "level": level,
                    "members": [{"entity_id": m, "title": titles[m]} for m in members],
                    "isolate": len(members) == 1 and members[0] in isolates,
                }
                for level, members in groups
            ],
            "unclustered": [
                {"page_ref": f"page:{page.path}", "title": page.title}
                for page in sorted(snapshot.pages, key=lambda p: p.path)
                if not page.id
            ],
        }
        manifest["manifest_id"] = _digest(manifest)
        attempt.check()
        state["preparations"][request_key] = manifest
        state["history"][history] = request_key
        _write(root / "selection.json", state, check=attempt.check)
        return manifest


def _member_span(evidence_id: Any, pages: dict, snapshot: KnowledgeBaseSnapshot):
    match = (
        re.fullmatch(r"(.+)#L([1-9][0-9]*)-([1-9][0-9]*)", evidence_id)
        if isinstance(evidence_id, str)
        else None
    )
    if match is None or match[1] not in pages:
        raise ValueError("member Evidence is not available in the Community")
    page = pages[match[1]]
    span = span_evidence(page, int(match[2]), int(match[3]), None)
    if span is None:
        raise ValueError("member Evidence is not an exact Compiled Page passage")
    return page, span, _sha(snapshot.knowledge_base.canonical_pages[page.path])


def _validate_reports(reports: dict, manifest: dict, snapshot: KnowledgeBaseSnapshot) -> None:
    _fields(reports, "reports")
    if not isinstance(reports["reports"], list):
        raise ValueError("reports must be an array")
    communities = {
        c["community_id"]: {m["entity_id"] for m in c["members"]} for c in manifest["communities"]
    }
    seen_reports = set()
    for report in reports["reports"]:
        _fields(report, "report_id", "community_id", "sections")
        report_id = _nonempty(report["report_id"], "report_id")
        community_id = _nonempty(report["community_id"], "community_id")
        if report_id in seen_reports or community_id not in communities:
            raise ValueError("duplicate or unmatched Community Report")
        seen_reports.add(report_id)
        members = communities.pop(community_id)
        pages = {p.path: p for p in snapshot.pages if p.id in members}
        sections = report["sections"]
        if not isinstance(sections, list) or not sections:
            raise ValueError("reports need at least one section")
        seen_sections = set()
        for section in sections:
            _fields(section, "section_id", "text", "member_evidence")
            section_id = _nonempty(section["section_id"], "section_id")
            if section_id in seen_sections or not isinstance(section["text"], str):
                raise ValueError("duplicate section or invalid report text")
            seen_sections.add(section_id)
            if not isinstance(section["member_evidence"], list) or not section["member_evidence"]:
                raise ValueError("report section needs member Evidence")
            for ref in section["member_evidence"]:
                _fields(ref, "evidence_id", "sha256")
                _, _, page_digest = _member_span(ref["evidence_id"], pages, snapshot)
                if ref["sha256"] != page_digest:
                    raise ValueError("member Evidence page digest mismatch")
    if communities:
        raise ValueError("partial Community Report set")


def _set_digest(artifact: dict[str, Any]) -> str:
    return _digest(
        {
            "manifest": artifact["manifest"],
            "reports": [
                {
                    **report,
                    "sections": [
                        {
                            "section_id": section["section_id"],
                            "sha256": _sha(section["text"].encode("utf-8")),
                            "member_evidence": section["member_evidence"],
                        }
                        for section in report["sections"]
                    ],
                }
                for report in artifact["reports"]
            ],
        }
    )


def activate_community_reports(
    snapshot: KnowledgeBaseSnapshot,
    *,
    store: str | Path,
    request_key: str,
    manifest_id: str,
    reports: dict[str, Any],
    expected_active: str | None,
    preparation_budget: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify the complete submission before changing any active selection."""
    policy = _policy(preparation_budget)
    deadline = time.time() + policy["deadline_seconds"] if policy is not None else None
    root = _store_path(snapshot, store)
    _nonempty(request_key, "request_key")
    with mutation_lock(root):
        state = _state(root)
        manifest = state["preparations"].get(request_key)
        if manifest is None or manifest["manifest_id"] != manifest_id:
            raise ValueError("preparation does not match the authorized Published Snapshot")
        previous = state["sets"].get(manifest_id)
        attempt = None
        if previous is None:
            attempt = _PreparationAttempt(root, state, "activate", request_key, policy, deadline)
            attempt.bind([manifest_id, expected_active])
        binding = _binding(snapshot, attempt.check if attempt is not None else None)
        if not all(manifest[k] == v for k, v in binding.items()):
            raise ValueError("preparation does not match the authorized Published Snapshot")
        if _digest({k: v for k, v in manifest.items() if k != "manifest_id"}) != manifest_id:
            raise ValueError("preparation manifest digest mismatch")
        selection = _selection(binding, manifest["scope"])
        if previous is not None:
            if (
                _digest(reports) != previous["submission"]
                or expected_active != previous["expected"]
            ):
                raise ValueError("community activation request key conflict")
            if previous.get("deleted"):
                raise ReportUnavailable("artifact_unavailable: report set was deleted")
            return previous["receipt"]
        assert attempt is not None
        attempt.check()
        submission = _json(reports)
        attempt.reserve("report_bytes", len(submission))
        if state["active"].get(selection) != expected_active:
            raise ValueError("active Community Report set changed")
        _validate_reports(reports, manifest, snapshot)
        attempt.check()
        candidate = {"manifest": manifest, "reports": reports["reports"]}
        report_set_id = _set_digest(candidate)
        receipt = {
            k: manifest[k]
            for k in (
                "manifest_id",
                "request_key",
                "published_version",
                "audience_identity",
                "visible_set",
                "scope",
            )
        }
        receipt.update(report_set_id=report_set_id, **attempt.public_facts())
        state["sets"][manifest_id] = {
            "receipt": receipt,
            "submission": _sha(submission),
            "expected": expected_active,
        }
        state["active"][selection] = report_set_id
        attempt.check()
        path = root / "sets" / f"{report_set_id}.json"
        _write(path, candidate, check=attempt.check)
        try:
            attempt.check()
            _write(root / "selection.json", state, check=attempt.check)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return receipt


def active_report_set(snapshot: KnowledgeBaseSnapshot, store: Path, scope: str) -> str:
    report_set_id = _state(store)["active"].get(_selection(_binding(snapshot), scope))
    if report_set_id is None:
        raise ReportUnavailable(
            "no prepared Community Report set matches this Published Version, view and scope"
        )
    return report_set_id


def load_report_set(snapshot: KnowledgeBaseSnapshot, root: Path, report_set_id: str) -> dict:
    binding = _binding(snapshot)
    try:
        if not _id(report_set_id):
            raise ValueError("bad report-set ID")
        candidate = json.loads((root / "sets" / f"{report_set_id}.json").read_bytes())
        manifest = candidate["manifest"]
        if not all(manifest[k] == v for k, v in binding.items()):
            raise ValueError("publication mismatch")
        record = _state(root)["sets"][manifest["manifest_id"]]
        if record.get("deleted") or record["receipt"]["report_set_id"] != report_set_id:
            raise ValueError("not an activated artifact")
        if _set_digest(candidate) != report_set_id:
            raise ValueError("report-set digest mismatch")
        return {**candidate, "report_set_id": report_set_id}
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ReportUnavailable(
            "artifact_unavailable: exact authorized report set unavailable"
        ) from exc


def _readback(artifact: dict, report: dict, section: dict, *, max_characters: int | None) -> dict:
    manifest = artifact["manifest"]
    record = {
        "report_set_id": artifact["report_set_id"],
        "report_id": report["report_id"],
        "community_id": report["community_id"],
        "section_id": section["section_id"],
        "published_version": manifest["published_version"],
        "audience_identity": manifest["audience_identity"],
        "visible_set": manifest["visible_set"],
        "scope": manifest["scope"],
        "generator": manifest["generator"],
        "status": "generated-unverified",
        "sha256": _sha(section["text"].encode("utf-8")),
        "member_evidence": section["member_evidence"],
        "omitted": [],
    }
    if max_characters is not None and len(section["text"]) > max_characters:
        record["omitted"].append({"reason": "max_characters", "max_characters": max_characters})
    else:
        record["text"] = section["text"]
    return record


def _delete_preview(root: Path, state: dict, report_set_id: str) -> tuple[str, dict]:
    if not _id(report_set_id):
        raise ValueError("invalid report-set ID")
    path = root / "sets" / f"{report_set_id}.json"
    try:
        artifact = json.loads(path.read_bytes())
        manifest_id = artifact["manifest"]["manifest_id"]
        activation = state["sets"][manifest_id]
        if (
            activation.get("deleted")
            or activation["receipt"]["report_set_id"] != report_set_id
            or _set_digest(artifact) != report_set_id
        ):
            raise ValueError("report-set digest or activation mismatch")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ReportUnavailable("artifact_unavailable: exact report set unavailable") from exc
    result = {
        "report_set_id": report_set_id,
        "active": report_set_id in state["active"].values(),
        "citations": [
            {
                "report_set_id": report_set_id,
                "report_id": report["report_id"],
                "section_id": section["section_id"],
            }
            for report in artifact["reports"]
            for section in report["sections"]
        ],
    }
    result["preview_digest"] = _digest(result)
    return manifest_id, result


def preview_delete_report_set(*, store: str | Path, report_set_id: str) -> dict:
    """List exactly the report citations a confirmed operator deletion affects."""
    root = Path(store)
    with mutation_lock(root):
        return _delete_preview(root, _state(root), report_set_id)[1]


def delete_report_set(*, store: str | Path, report_set_id: str, expected_preview: str) -> dict:
    """Delete these bytes explicitly; retain the consumed activation key."""
    root = Path(store)
    with mutation_lock(root):
        state = _state(root)
        manifest_id, preview = _delete_preview(root, state, report_set_id)
        if preview["preview_digest"] != expected_preview:
            raise ValueError("report deletion preview changed; preview again")
        selection_path = root / "selection.json"
        before = _json(state)
        state["sets"][manifest_id]["deleted"] = True
        state["active"] = {
            key: value for key, value in state["active"].items() if value != report_set_id
        }
        _write(selection_path, state)
        try:
            (root / "sets" / f"{report_set_id}.json").unlink()
        except OSError:
            atomic_write_bytes(selection_path, before)
            raise
        return {**preview, "deleted": True}


def report_read_limit(bounds: dict | None) -> int | None:
    if bounds is None:
        return None
    _fields(bounds, "max_characters")
    value = bounds["max_characters"]
    if type(value) is not int or value < 1:
        raise ValueError("max_characters must be a positive integer")
    return value


def read_report(
    snapshot: KnowledgeBaseSnapshot,
    *,
    store: str | Path,
    report_set_id: str,
    report_id: str,
    section_id: str,
    bounds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Reopen an exact section on its authorized immutable report set."""
    max_characters = report_read_limit(bounds)
    artifact = load_report_set(snapshot, Path(store), report_set_id)
    for report in artifact["reports"]:
        if report["report_id"] == report_id:
            for section in report["sections"]:
                if section["section_id"] == section_id:
                    record = _readback(artifact, report, section, max_characters=max_characters)
                    paths = {
                        ref["evidence_id"].rsplit("#L", 1)[0] for ref in record["member_evidence"]
                    }
                    selected = {p.id for p in snapshot.pages if p.id and p.path in paths}
                    record["coverage"] = report_coverage(artifact, selected)
                    return record
    raise ReportUnavailable("artifact_unavailable: exact authorized report section unavailable")


def _members(community: dict) -> set[str]:
    return {m["entity_id"] for m in community["members"]}


def report_coverage(artifact: dict, selected: set[str]) -> dict:
    manifest = artifact["manifest"]
    communities = manifest["communities"]
    unclustered = {page["page_ref"] for page in manifest["unclustered"]}
    eligible = unclustered.union(*(_members(c) for c in communities))
    return {
        "eligible_pages": sorted(eligible),
        "selected_pages": sorted(selected),
        "omitted_pages": sorted(eligible - selected),
        "isolates": sorted(set().union(*(_members(c) for c in communities if c["isolate"]))),
        "unclustered": sorted(unclustered),
        "overlap": False,
    }


def ranked_reports(artifact: dict, question: str) -> Iterator[tuple[set[str], dict, list[dict]]]:
    words = set(re.findall(r"\w+", question.casefold()))
    communities = {c["community_id"]: _members(c) for c in artifact["manifest"]["communities"]}

    def rank(report: dict) -> tuple[int, str]:
        terms = set(re.findall(r"\w+", " ".join(s["text"] for s in report["sections"]).casefold()))
        return -len(words & terms), report["report_id"]

    for report in sorted(artifact["reports"], key=rank):
        yield (
            communities[report["community_id"]],
            report,
            [
                _readback(artifact, report, section, max_characters=None)
                for section in report["sections"]
            ],
        )


def member_row(snapshot: KnowledgeBaseSnapshot, evidence_id: str, pages: dict) -> RetrievalResult:
    _, span, _ = _member_span(evidence_id, pages, snapshot)
    return retrieval_result_from_evidence(
        span,
        source=None,
        score=1.0,
        reason="exact Community Report bundle member",
        trace=RetrievalTrace(
            stages=[TraceStage(name="global", detail="exact authorized member Evidence")],
            candidates_seen=1,
            results_returned=1,
        ),
    )
