"""Model-free Query Planner over one exact local Published Version (spec 0012 §5).

Core executes explicit ``basic``/``local``/``path`` plan steps from validated
structured host understanding; it never runs a tool script, selects a mode from
natural language, or answers. ``global`` needs prepared Community Reports and
reports ``capability_unavailable`` instead of answering from local pages.

Request work budget (ADR-0030): off unless trusted construction config sets
``query_plan.work_budget_enabled``. Off persists only request facts (pin,
visible set, input/key, progress, outcome): no ledger, clock or quantity/time
refusal. On starts the clock at admission, reserves each knowledge operation in
a persisted ledger before the work starts (loading included), debits failures,
and keeps the original policy, counters and deadline across resume.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any, Protocol

import msgspec

from lumio_wiki.community_reports import (
    ReportUnavailable,
    active_report_set,
    load_report_set,
    member_row,
    ranked_reports,
    report_coverage,
    report_read_limit,
)
from lumio_wiki.community_reports import (
    read_report as read_exact_report,
)
from lumio_wiki.embeddings import Embedder
from lumio_wiki.entity_resolution import _entity_candidates, _entity_guidance
from lumio_wiki.graph_context import (
    GRAPH_CONTEXT_PROJECTION,
    GraphBuilder,
    PassageReadback,
    anchor_row,
    span_evidence,
    strip_for_replay,
    visible_set_identity,
)
from lumio_wiki.knowledge_base import (
    DEFAULT_GRAPH_MAX_DEPTH,
    GRAPH_DIRECTION_OUTGOING,
    GRAPH_DIRECTIONS,
    GRAPH_SCOPE_CANONICAL,
    GRAPH_SCOPE_DISCOVERY,
    GRAPH_SCOPE_VALUES,
    KnowledgeBaseError,
)
from lumio_wiki.location import KnowledgeBaseSnapshot, PublishedFilesystemLocation
from lumio_wiki.records import (
    CompiledPage,
    EntityPolicy,
    EntityQueryVector,
    QueryPlanResult,
    RetrievalResult,
)

__all__ = ["QUERY_MODES", "QueryPlanner", "RequestStore"]

QUERY_MODES = ("basic", "local", "path", "global")

# Spec 0012 §5.3 service limits; they apply only when the request budget is on.
MAX_KNOWLEDGE_OPERATIONS = 16
MAX_REFINEMENTS = 2
MAX_EVIDENCE_UNITS = 32
MAX_EVIDENCE_CHARACTERS = 48_000
MAX_COMMUNITY_REPORTS = 6
MAX_QUERY_EMBEDDING_REQUESTS = 6
MAX_QUERY_EMBEDDING_TOKENS = 2_000
DEADLINE_SECONDS = 90

_DEFAULT_LIMIT = 5  # KnowledgeBase.retrieve's documented default
_DEFAULT_LOCAL_DEPTH = 2  # KnowledgeBase.retrieve's graph_max_depth default
_GRAPH_FIELDS = ("seeds", "scope", "direction", "depth")
_FIELDS = frozenset(
    {"question", "mode", "limit", "projection", "entity_resolution", *_GRAPH_FIELDS}
)
_UNAVAILABLE = "passage unavailable for this request"


def _positive_int(value: Any, minimum: int) -> bool:
    return type(value) is int and value >= minimum


def _validate(understanding: Any) -> dict[str, Any]:
    """Return the validated structured input or raise ``ValueError``."""
    if not isinstance(understanding, Mapping):
        raise ValueError("query understanding must be a mapping")
    unknown = sorted(set(understanding) - _FIELDS)
    if unknown:
        raise ValueError(f"unsupported query understanding fields: {', '.join(unknown)}")
    question = understanding.get("question")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string")
    mode = understanding.get("mode")
    if mode not in QUERY_MODES:
        raise ValueError(f"mode must be one of {', '.join(QUERY_MODES)}")
    if "limit" in understanding and not _positive_int(understanding["limit"], 1):
        raise ValueError("limit must be a positive integer")
    if mode in ("basic", "global"):
        present = [
            name
            for name in (*_GRAPH_FIELDS, "projection")
            if name in understanding and not (mode == "global" and name == "scope")
        ]
        if present:
            raise ValueError(f"{mode} mode does not accept: {', '.join(present)}")
        scope = understanding.get("scope", GRAPH_SCOPE_CANONICAL)
        if not isinstance(scope, str) or scope not in GRAPH_SCOPE_VALUES:
            raise ValueError("scope must be canonical or discovery")
        return _validate_entity_input(understanding, [question])
    seeds = understanding.get("seeds")
    if (
        not isinstance(seeds, list)
        or not all(isinstance(seed, str) and seed for seed in seeds)
        or not seeds
    ):
        raise ValueError(f"{mode} mode needs seeds as a non-empty list of names")
    if mode == "path" and len(seeds) != 2:
        raise ValueError("path mode needs exactly two seeds (source, target)")
    for name, allowed in (("scope", GRAPH_SCOPE_VALUES), ("direction", GRAPH_DIRECTIONS)):
        if name in understanding and (
            not isinstance(understanding[name], str) or understanding[name] not in allowed
        ):
            raise ValueError(f"{name} must be one of {', '.join(sorted(allowed))}")
    if "depth" in understanding and not _positive_int(understanding["depth"], 0):
        raise ValueError("depth must be a non-negative integer")
    if "projection" in understanding and understanding["projection"] != GRAPH_CONTEXT_PROJECTION:
        raise ValueError(f"projection must be {GRAPH_CONTEXT_PROJECTION!r}")
    return _validate_entity_input(understanding, seeds)


def _validate_entity_input(understanding: Mapping[str, Any], mentions: list[str]) -> dict[str, Any]:
    request = dict(understanding)
    if "entity_resolution" not in request:
        return request
    if request["mode"] == "global":
        raise ValueError("global mode does not accept entity_resolution")
    resolution = request["entity_resolution"]
    if (
        not isinstance(resolution, dict)
        or set(resolution) - {"mode", "query_vectors"}
        or resolution.get("mode") not in ("lexical", "semantic")
    ):
        raise ValueError("entity_resolution requires lexical or semantic mode")
    if "query_vectors" in resolution:
        vectors = resolution["query_vectors"]
        if (
            resolution["mode"] != "semantic"
            or not isinstance(vectors, list)
            or len(vectors) != len(mentions)
        ):
            raise ValueError("query_vectors require semantic mode and one entry per mention")
        vectors = msgspec.convert(vectors, type=list[EntityQueryVector | None])
        # JSON cannot reliably persist nonfinite numbers across RequestStores. Keep an
        # invalid value recognizable across retry without sending it to the scorer.
        for vector in vectors:
            if vector is not None and not all(map(math.isfinite, vector.values)):
                vector.values[:] = [0.0] * len(vector.values)
        request["entity_resolution"] = {**resolution, "query_vectors": msgspec.to_builtins(vectors)}
    else:
        vectors = [None] * len(mentions)
    if any(
        not mention.strip() and vector is None
        for mention, vector in zip(mentions, vectors, strict=True)
    ):
        raise ValueError("each Entity mention needs nonblank text or a query vector")
    return request


def _visible_set(snapshot: KnowledgeBaseSnapshot) -> str:
    # The snapshot already carries only the authorized view (all pages locally).
    return visible_set_identity(snapshot.pages)


class _BudgetExhausted(Exception):
    pass


class _DeadlineExceeded(_BudgetExhausted):
    pass


_LIMITS = {
    "knowledge_operations": MAX_KNOWLEDGE_OPERATIONS,
    "refinements": MAX_REFINEMENTS,
    "evidence_units": MAX_EVIDENCE_UNITS,
    "evidence_characters": MAX_EVIDENCE_CHARACTERS,
    "deadline_seconds": DEADLINE_SECONDS,
}


class RequestStore(Protocol):
    """Persistence for request facts: one JSON-able record per request key."""

    def lock(self, key: str) -> AbstractContextManager[None]: ...

    def load(self, key: str) -> dict[str, Any] | None: ...

    def save(self, key: str, state: dict[str, Any]) -> None: ...


class QueryPlanner:
    """Run explicit plan steps against one pinned local Published Version.

    Each request key is serialized by an OS-level lock in ``state_dir``, or by
    the trusted host's ``store``. The budget policy in force when a request is
    admitted is persisted with it and pinned for every later resume or
    refinement, whatever this planner's config.

    ``view`` is a trusted host's authorization: it maps each resolved snapshot
    to the reader's visible pages, and every lookup, Entity resolution, graph
    step, ranking, count and visible-set identity runs only over that view.
    ``view_identity`` names that authorization; every reuse of a key must match it.
    A pinned ``location`` version must match the request's version on every reuse.

    Optional trusted host hooks: ``admit(version)`` verifies a requested version
    after the step's reservation and before any load (again on global follow-ups
    and before replaying protected graph or report metadata);
    ``admit_entity(version)`` checks Entity steps and replays even if the original
    input did not require admission; it defaults to ``admit``.
    ``retrieve(snapshot, question, limit)`` returns ``(rows, backend, fallback)``
    for basic mode; ``bound(rows)`` returns ``(delivered, omitted)`` per call;
    ``check(input)`` refuses a step's input before that step does any work (a
    replay of completed steps executes nothing and is not checked).
    """

    def __init__(
        self,
        location: PublishedFilesystemLocation,
        state_dir: str | Path | None = None,
        *,
        config: Mapping[str, Any] | None = None,
        report_store: str | Path | None = None,
        entity_store: str | Path | None = None,
        entity_policy: EntityPolicy | None = None,
        entity_embedder: Embedder | None = None,
        entity_token_count: Callable[[str], int] | None = None,
        view: Callable[[KnowledgeBaseSnapshot], Sequence[CompiledPage]] | None = None,
        store: RequestStore | None = None,
        view_identity: str | None = None,
        admit: Callable[[str], None] | None = None,
        admit_entity: Callable[[str], None] | None = None,
        retrieve: Callable[
            [KnowledgeBaseSnapshot, str, int], tuple[list[RetrievalResult], str, str | None]
        ]
        | None = None,
        bound: Callable[[list[RetrievalResult]], tuple[list[RetrievalResult], list[dict[str, Any]]]]
        | None = None,
        report_text_limit: int | None = None,
        check: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        if not isinstance(location, PublishedFilesystemLocation):
            raise TypeError("QueryPlanner needs a PublishedFilesystemLocation")
        if (state_dir is None) == (store is None):
            raise TypeError("QueryPlanner needs exactly one of state_dir or store")
        self._location = location
        self._store: RequestStore
        if store is not None:
            self._store = store
        elif state_dir is not None:
            self._store = _FileRequestStore(Path(state_dir))
        self._view = view
        self._view_identity = view_identity
        self._report_store = Path(report_store) if report_store is not None else None
        self._entity_store, self._entity_policy = entity_store, entity_policy
        self._entity_embedder, self._entity_token_count = entity_embedder, entity_token_count
        self._admit, self._retrieve, self._bound = admit, retrieve, bound
        self._admit_entity = admit_entity if admit_entity is not None else admit
        self._check = check
        self._report_text_limit = report_text_limit
        section = (config or {}).get("query_plan") or {}
        self._budget_enabled = section.get("work_budget_enabled") is True

    # ------------------------------------------------------------------
    # Public operations.
    # ------------------------------------------------------------------

    def start(self, key: str, understanding: Mapping[str, Any]) -> QueryPlanResult:
        """Start request ``key``; repeating the same input resumes it."""
        request = _validate(understanding)
        with self._lock(key):
            state = self._load(key)
            if state is not None:
                return self._resume(state, request)
            if self._check is not None:
                self._check(request)
            version = self._location.version or self._location.read_pointer()
            if version is None:
                raise KnowledgeBaseError(
                    f"no published version pointer at {self._location.path}: nothing has "
                    "been admitted at this destination yet"
                )
            state = {
                "key": key,
                "input": request,
                "kb_identity": self._kb_identity(),
                "view_identity": self._view_identity,
                "admission": "pending" if self._admit is not None else None,
                "published_version": version,
                "visible_set": None,
                "snapshot_fingerprint": None,
                "progress": [],
                # The unfinished step keeps its own input until it completes (§9).
                "pending": {"step": "initial", "input": request},
                "outcome": None,
                "reason": None,
            }
            self._initialize_budget(state, reports=request["mode"] == "global")
            self._save(state)
            return self._step(state)

    def _initialize_budget(self, state: dict, *, reports: bool) -> None:
        if not self._budget_enabled:
            return
        state["budget_policy"] = dict(_LIMITS)
        state["ledger"] = {
            "knowledge_operations": 0,
            "refinements": 0,
            "evidence_ids": [],
            "evidence_characters": 0,
        }
        state["deadline"] = time.time() + DEADLINE_SECONDS
        if reports:
            state["budget_policy"]["community_reports"] = MAX_COMMUNITY_REPORTS
            state["ledger"]["report_ids"] = []

    def resume(self, key: str, understanding: Mapping[str, Any]) -> QueryPlanResult:
        """Replay a completed request or retry its unfinished step; changed input conflicts."""
        request = _validate(understanding)
        with self._lock(key):
            return self._resume(self._require(key), request)

    def refine(self, key: str, understanding: Mapping[str, Any]) -> QueryPlanResult:
        """Run a follow-up step that keeps the original question and version."""
        request = _validate(understanding)
        with self._lock(key):
            state = self._require(key)
            self._check_identity(state)
            if state["outcome"] == "sufficient":
                raise ValueError(
                    f"request key conflict: {key!r} already completed with a host assessment"
                )
            if request["question"] != state["input"].get("question"):
                raise ValueError(
                    "request key conflict: a refinement must keep the original question"
                )
            original = state["input"]
            if "global" in (request["mode"], original["mode"]) and (
                request["mode"] != original["mode"]
                or request.get("scope", GRAPH_SCOPE_CANONICAL)
                != original.get("scope", GRAPH_SCOPE_CANONICAL)
            ):
                raise ValueError("a global request cannot change its mode or scope")
            pending = state.get("pending")
            if pending is not None and pending["input"] != request:
                raise ValueError(
                    f"request key conflict: {key!r} has an unfinished {pending['step']} step "
                    "with different input; resume it first"
                )
            if pending is None:
                if self._check is not None:
                    self._check(request)  # refused before it becomes the pending step
                if self._unbound_budget_refusal(state):
                    last = state["progress"][-1]
                    if last["step"] == "refinement" and last["input"] == request:
                        return msgspec.convert(state["result"], QueryPlanResult)
                state["pending"] = {"step": "refinement", "input": request}
                self._save(state)
            return self._step(state)

    def assess(
        self,
        key: str,
        *,
        supporting: list[str],
        report_citations: list[dict[str, str]] | None = None,
    ) -> QueryPlanResult:
        """Record the host's ``sufficient`` assessment for request ``key``.

        ``supporting`` names Evidence unit IDs this request delivered; any other ID is
        refused before state changes. Core never records ``sufficient`` on its own.
        The result carries no new Evidence: the host already holds the named units.
        """
        if (
            not isinstance(supporting, list)
            or not supporting
            or not all(isinstance(item, str) and item for item in supporting)
        ):
            raise ValueError("supporting must be a non-empty list of Evidence IDs")
        with self._lock(key):
            state = self._require(key)
            self._check_identity(state)
            self._check_projection_binding(state)
            if state["input"]["mode"] == "global":
                self._validate_report_citations(state, supporting, report_citations)
            elif report_citations is not None:
                raise ValueError("report_citations are only accepted for global requests")
            if state["outcome"] is not None:
                if (
                    state["outcome"] == "sufficient"
                    and state.get("supporting") == supporting
                    and state.get("report_citations") == report_citations
                ):
                    return msgspec.convert(state["result"], QueryPlanResult)
                raise ValueError(
                    f"request key conflict: {key!r} already finished as {state['outcome']}"
                )
            delivered = {item for step in state["progress"] for item in step["evidence_ids"]}
            missing = [item for item in supporting if item not in delivered]
            if missing:
                raise ValueError("Evidence not delivered by this request: " + ", ".join(missing))
            state["progress"].append(
                {
                    "step": "assessment",
                    "input": {"supporting": supporting},
                    "evidence_ids": [],
                    "context": [],
                    "status": "sufficient",
                    "outcome": "sufficient",
                }
            )
            reason = "host assessment named supporting Evidence"
            state.update(outcome="sufficient", reason=reason, supporting=supporting, pending=None)
            plan = {
                **state["result"]["plan"],
                "outcome": "sufficient",
                "reason": reason,
                "progress": len(state["progress"]),
                "supporting_evidence_ids": supporting,
            }
            if report_citations is not None:
                state["report_citations"] = report_citations
                plan["report_citations"] = report_citations
            result = QueryPlanResult(plan=plan, evidence=[], outcome="sufficient", reason=reason)
            state["result"] = msgspec.to_builtins(result)
            self._save(state)
            return result

    @staticmethod
    def _validate_report_citations(
        state: dict, supporting: list[str], citations: list[dict[str, str]] | None
    ) -> None:
        names = ("report_set_id", "report_id", "section_id")
        if (
            not isinstance(citations, list)
            or not citations
            or any(
                not isinstance(c, dict)
                or set(c) != set(names)
                or not all(isinstance(c[name], str) and c[name] for name in names)
                for c in citations
            )
        ):
            raise ValueError("global assessment needs exact report_citations and member Evidence")
        sections = {
            tuple(section[name] for name in names): set(section["member_ids"])
            for step in state["progress"]
            for section in step.get("report_sections", [])
        }
        for read in state.get("report_reads", {}).values():
            if read["status"] == "delivered":
                section = read["result"]
                sections[tuple(section[name] for name in names)] = {
                    ref["evidence_id"] for ref in section["member_evidence"]
                }
        supplied = set(supporting)
        linked = set()
        for citation in citations:
            matches = supplied & sections.get(tuple(citation[name] for name in names), set())
            if not matches:
                raise ValueError("report citation and member Evidence not delivered together")
            linked.update(matches)
        if linked != supplied:
            raise ValueError("supporting Evidence does not match the cited report sections")

    def read(self, key: str) -> dict[str, Any]:
        """Return the persisted request facts for ``key``."""
        return self._require(key)

    def read_report(
        self,
        *,
        report_set_id: str,
        report_id: str,
        section_id: str,
        bounds: dict[str, Any] | None = None,
        request_key: str | None = None,
        read_key: str | None = None,
        new_request: bool = False,
    ) -> dict:
        """Explicit report reread on the authenticated caller's request pin."""
        if self._report_store is None:
            raise ReportUnavailable("artifact_unavailable: no report store is configured")
        caller_limit = report_read_limit(bounds)
        effective = [n for n in (caller_limit, self._report_text_limit) if n is not None]
        options: dict[str, Any] = dict(
            store=self._report_store,
            report_set_id=report_set_id,
            report_id=report_id,
            section_id=section_id,
            bounds={"max_characters": min(effective)} if effective else None,
        )
        if request_key is None or read_key is None:
            if self._budget_enabled or new_request or (request_key, read_key) != (None, None):
                raise ValueError("report reads require both request_key and read_key")
            snapshot = self._location.resolve()
            if self._view is not None:
                snapshot = snapshot._authorized_view(self._view(snapshot), self._view_identity)
            return read_exact_report(snapshot, **options)
        _check_key(read_key)
        requested = [report_set_id, report_id, section_id, bounds, self._location.version]
        with self._lock(request_key):
            state = self._load(request_key)
            if new_request:
                if state is not None:
                    raise ValueError("request key conflict: new report request needs a fresh key")
                version = self._location.version or self._location.read_pointer()
                if version is None:
                    raise ReportUnavailable("artifact_unavailable: no Published Version")
                state = {
                    "key": request_key,
                    "input": {"mode": "report-read"},
                    "progress": [],
                    "outcome": None,
                    "reason": None,
                    "pending": None,
                    "report_set_id": report_set_id,
                    "published_version": version,
                    "kb_identity": self._kb_identity(),
                    "view_identity": self._view_identity,
                    "visible_set": None,
                    "snapshot_fingerprint": None,
                    "admission": None,
                }
                self._initialize_budget(state, reports=True)
                self._save(state)
            if state is None:
                raise ValueError("artifact_unavailable: report request unavailable")
            self._check_identity(state)
            if state.get("report_set_id") != report_set_id:
                raise ValueError("artifact_unavailable: report set does not match the request pin")
            reads = state.setdefault("report_reads", {})
            prior = reads.get(read_key)
            if prior is not None:
                if prior["input"] != requested:
                    raise ValueError("read key conflict: different report read inputs")
                if prior["status"] == "refused":
                    raise ReportUnavailable("artifact_unavailable: exact report unavailable")
                if prior["status"] == "budget_exhausted" and "budget" not in prior["result"]:
                    return prior["result"]  # Refused before verifying the pin; no locators.
                self._check_projection_binding(state)
                if prior["status"] == "pending":
                    return {"delivery": "indeterminate", "reason": "use a new read key"}
                return {**prior["result"], "delivery": "replayed"}
            if state["outcome"] not in (None, "sufficient"):
                raise ValueError("artifact_unavailable: request is not open for report reads")
            return self._fresh_report_read(state, reads, read_key, requested, options)

    def _fresh_report_read(
        self, state: dict, reads: dict, key: str, requested: list, options: dict
    ) -> dict:
        result: dict[str, Any]
        binding_verified = False
        reads[key] = {"input": requested, "status": "pending"}
        self._save(state)
        try:
            self._reserve(state)
            snapshot = self._pinned_graph_snapshot(state)
            self._reserve_report(state, options["report_id"])
            result = read_exact_report(snapshot, **options)
            binding_verified = True
            self._check_deadline(state)
            result["delivery"] = "delivered" if "text" in result else "omitted"
        except _BudgetExhausted as exc:
            result = {"delivery": "budget_exhausted", "reason": str(exc)}
        except (ValueError, KnowledgeBaseError, OSError):
            reads[key].update(status="refused", result={"delivery": "artifact_unavailable"})
            self._save(state)
            raise
        if binding_verified and (budget := self._budget_facts(state)) is not None:
            result["budget"] = budget
        reads[key].update(
            status=result["delivery"],
            result={k: v for k, v in result.items() if k != "text"},
        )
        self._save(state)
        return result

    def read_passage(self, key: str, *, evidence_id: str, read_key: str) -> PassageReadback:
        """Reread one Claim-anchor Evidence unit this request delivered (spec 0012 §9).

        Only an anchor previously delivered to ``key`` qualifies, on its recorded page,
        range, Published Version and view; any other ID is the same "unavailable".
        ``read_key`` binds to one ID: a completed retry returns metadata only, a new key
        is fresh work (one operation and the text again when the budget is on).
        """
        for name, value in (("evidence_id", evidence_id), ("read_key", read_key)):
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty string")
        with self._lock(key):
            state = self._require(key)
            self._check_identity(state)
            reads = state.setdefault("reads", {})
            prior = reads.get(read_key)
            if prior is not None:
                if prior["evidence_id"] != evidence_id:
                    raise ValueError(
                        f"request key conflict: read key {read_key!r} already names another passage"
                    )
                if prior.get("reservation_refused"):
                    return self._readback(
                        state, read_key, "replayed", prior["status"], [], binding_verified=False
                    )
                self._pinned_graph_snapshot(state)
                locator = {"evidence_id": evidence_id, **state["anchors"][evidence_id]}
                if prior["status"] == "pending":
                    reason = "delivery on this read key is unconfirmed; use a new read key"
                    return self._readback(state, read_key, "indeterminate", reason, [], locator)
                return self._readback(state, read_key, "replayed", prior["status"], [], locator)
            if state["outcome"] not in (None, "sufficient"):
                raise ValueError(f"{_UNAVAILABLE}: the request finished as {state['outcome']}")
            # If we cannot verify the pin, refusal must not consult the old anchors.
            try:
                operation_ledger = self._available_operation_ledger(state)
            except _BudgetExhausted as exc:
                reads[read_key] = {
                    "evidence_id": evidence_id,
                    "status": "budget_exhausted",
                    "reservation_refused": True,
                }
                self._save(state)
                return self._readback(
                    state, read_key, "budget_exhausted", str(exc), [], binding_verified=False
                )
            anchor = state.get("anchors", {}).get(evidence_id)
            if anchor is None:
                raise ValueError(_UNAVAILABLE)
            reads[read_key] = {"evidence_id": evidence_id, "status": "pending"}
            if operation_ledger is not None:
                operation_ledger["knowledge_operations"] += 1  # the pinned load and the one span
            self._save(state)
            rows: list[RetrievalResult] = []
            binding_verified = False
            try:
                snapshot = self._pinned_graph_snapshot(state)
                binding_verified = True
                page = next((p for p in snapshot.pages if p.path == anchor["page_path"]), None)
                evidence = (
                    span_evidence(page, anchor["line_start"], anchor["line_end"], anchor["section"])
                    if page is not None
                    else None
                )
                if page is None or evidence is None or evidence.id != evidence_id:
                    raise KnowledgeBaseError(_UNAVAILABLE)
                rows = [anchor_row(page, evidence)]
                if self._bound is not None:
                    rows, _omitted = self._bound(rows)
                policy = state.get("budget_policy")
                if rows and policy is not None:
                    ledger = state["ledger"]
                    size = len(rows[0].evidence.text)
                    if ledger["evidence_characters"] + size > policy["evidence_characters"]:
                        raise _BudgetExhausted(
                            f"evidence character limit {policy['evidence_characters']} reached"
                        )
                self._check_deadline(state)
                if rows and policy is not None:
                    state["ledger"]["evidence_characters"] += len(rows[0].evidence.text)
                status, reason = (
                    ("delivered", "exact passage reread")
                    if rows
                    else ("omitted", "passage exceeds the per-call character budget")
                )
            except _BudgetExhausted as exc:
                rows, status, reason = [], "budget_exhausted", str(exc)
            reads[read_key] = {"evidence_id": evidence_id, "status": status}
            self._save(state)  # delivery and debit are recorded before text returns
            return self._readback(
                state, read_key, status, reason, rows, binding_verified=binding_verified
            )

    def _readback(
        self,
        state: dict[str, Any],
        read_key: str,
        status: str,
        reason: str,
        rows: list[RetrievalResult],
        locator: dict[str, Any] | None = None,
        *,
        binding_verified: bool = True,
    ) -> PassageReadback:
        return PassageReadback(
            key=state["key"],
            read_key=read_key,
            published_version=state["published_version"] if binding_verified else None,
            visible_set=state["visible_set"] if binding_verified else None,
            status=status,
            reason=reason,
            evidence=rows,
            budget=self._budget_facts(state) if binding_verified else None,
            locator=locator,
        )

    def _budget_facts(self, state: dict[str, Any]) -> dict[str, Any] | None:
        policy = state.get("budget_policy")
        if policy is None:
            return None
        ledger = state["ledger"]
        reports = (
            {"community_reports": policy["community_reports"] - len(ledger["report_ids"])}
            if "community_reports" in policy
            else {}
        )
        embedding = (
            {
                "query_embedding_requests": policy["query_embedding_requests"]
                - ledger.get("query_embedding_requests", 0)
            }
            if "query_embedding_requests" in policy
            else {}
        )
        return {
            "consumed": dict(ledger),
            "remaining": {
                **reports,
                **embedding,
                "knowledge_operations": policy["knowledge_operations"]
                - ledger["knowledge_operations"],
                "refinements": policy["refinements"] - ledger["refinements"],
                "evidence_units": policy["evidence_units"] - len(ledger["evidence_ids"]),
                "evidence_characters": policy["evidence_characters"]
                - ledger["evidence_characters"],
            },
            "deadline": state["deadline"],
        }

    def _resume(self, state: dict[str, Any], request: dict[str, Any]) -> QueryPlanResult:
        self._check_identity(state)
        if request != state["input"]:
            raise ValueError(
                f"request key conflict: {state['key']!r} was started with different input"
            )
        if state["outcome"] != "sufficient" and state.get("pending") is not None:
            # Retry the unfinished step with its own input under the remaining allowance.
            return self._step(state)
        # Recheck binding before returning protected metadata, even on a replay (§9).
        if not self._unbound_budget_refusal(state):
            self._check_projection_binding(state)
        return msgspec.convert(state["result"], QueryPlanResult)

    @staticmethod
    def _unbound_budget_refusal(state: dict[str, Any]) -> bool:
        return (
            state["outcome"] == "budget_exhausted"
            and state["input"]["mode"] == "global"
            and "published_version" not in state["result"]["plan"]
        )

    # ------------------------------------------------------------------
    # Plan execution.
    # ------------------------------------------------------------------

    def _step(self, state: dict[str, Any]) -> QueryPlanResult:
        pending = state["pending"]
        if self._check is not None:
            self._check(pending["input"])  # the input this step executes, before any work
        request, refinement = pending["input"], pending["step"] == "refinement"
        mode = request["mode"]
        plan: dict[str, Any] = {
            "key": state["key"],
            "question": state["input"]["question"],
            "mode": mode,
            "published_version": state["published_version"],
            "visible_set": state["visible_set"],
            "resolved_entity_ids": [],
            "entity_matches": [],
            "ambiguous_seeds": [],
            "capabilities": [],
            "fallbacks": [],
            "omitted": [],
        }
        entity_resolution = "entity_resolution" in request
        if entity_resolution:
            plan["entity_resolution"] = []
        evidence: list[RetrievalResult] = []
        context: list[str] = []
        policy = state.get("budget_policy")
        snapshot = None
        unbound_refusal = False
        try:
            if policy is not None:
                ledger = state["ledger"]
                if entity_resolution:
                    policy.setdefault("query_embedding_requests", MAX_QUERY_EMBEDDING_REQUESTS)
                if refinement and not pending.get("admitted"):
                    if ledger["refinements"] >= policy["refinements"]:
                        raise _BudgetExhausted(f"refinement limit {policy['refinements']} reached")
                    ledger["refinements"] += 1
                    pending["admitted"] = True  # a retried refinement is counted once
                if mode != "global" and len(ledger["evidence_ids"]) >= policy["evidence_units"]:
                    raise _BudgetExhausted(
                        f"evidence unit limit {policy['evidence_units']} reached"
                    )
            # One reservation covers loading, seed lookup and the retrieval; each
            # graph call reserves its own.
            self._reserve(state)
            pending_admission = state.get("admission") == "pending"
            if pending_admission and self._admit is None:
                raise ValueError(
                    f"request key conflict: {state['key']!r} awaits verification of its "
                    "requested Published Version; resume it"
                )
            admit = self._admit if pending_admission or mode == "global" else None
            if admit is not None:
                admit(state["published_version"])  # after reservation, before loading
            admit_entity = self._admit_entity if entity_resolution else None
            if admit_entity is not None and admit_entity is not admit:
                admit_entity(state["published_version"])
            if pending_admission:
                state["admission"] = "verified"
                self._save(state)
            snapshot = self._snapshot(state)
            if entity_resolution:
                if "entity_namespace" not in state:
                    state["entity_namespace"] = snapshot.namespace
                    self._save(state)
                self._check_entity_namespace(state, snapshot)
            if request.get("projection") == GRAPH_CONTEXT_PROJECTION:
                self._require_valid_publication(snapshot)
            plan["visible_set"] = state["visible_set"]
            outcome, reason = self._run(state, snapshot, request, plan, evidence, context)
        except _BudgetExhausted as exc:
            unbound_refusal = mode == "global" and snapshot is None
            outcome, reason = "budget_exhausted", str(exc)
        seen = {
            item for step in state["progress"] for item in step["evidence_ids"] + step["context"]
        }
        stalled = outcome in ("evidence_returned", "unsupported")
        if refinement and stalled:
            evidence = [row for row in evidence if row.evidence.id not in seen]
            if evidence:
                outcome, reason = "evidence_returned", "evidence returned for host review"
            elif set(context) - seen:
                # New graph context is progress: earlier Evidence stays assessable.
                outcome, reason = "context_returned", "new graph context, no new Evidence"
            else:
                outcome, reason = "unsupported", "no-progress"
        ids = [row.evidence.id for row in evidence]
        status = outcome
        if status in ("evidence_returned", "context_returned"):
            outcome = None  # the request stays open until the host assesses it
        state["progress"].append(
            {
                "step": "refinement" if refinement else "initial",
                "input": request,
                "evidence_ids": ids,
                "context": context,
                "status": status,
                "outcome": outcome,
            }
        )
        state["outcome"], state["reason"], state["pending"] = outcome, reason, None
        if unbound_refusal:
            # No reservation means no binding check; return only caller input and the stop.
            plan = {key: plan[key] for key in ("key", "question", "mode")}
        else:
            if policy is not None:
                plan["budget"] = self._budget_facts(state)
            plan["progress"] = len(state["progress"])
        plan.update(outcome=outcome, reason=reason)
        result = QueryPlanResult(plan=plan, evidence=evidence, outcome=outcome, reason=reason)
        record = msgspec.structs.replace(
            result,
            evidence=[
                msgspec.structs.replace(
                    row, evidence=msgspec.structs.replace(row.evidence, text=""), snippet=""
                )
                for row in evidence
            ],
        )
        state["result"] = msgspec.to_builtins(record)
        global_context = state["result"]["plan"].get("global_context")
        if global_context is not None:
            step = state["progress"][-1]
            step["report_sections"] = [
                {
                    **{k: section[k] for k in ("report_set_id", "report_id", "section_id")},
                    "member_ids": [ref["evidence_id"] for ref in section["member_evidence"]],
                }
                for section in global_context["sections"]
            ]
            for section in global_context["sections"]:
                section.pop("text", None)
        typed = state["result"]["plan"].get("typed_graph_context")
        if typed is not None:
            # Replay keeps locators, never literal payloads (spec 0012 §9).
            state["result"]["plan"]["typed_graph_context"] = strip_for_replay(typed)
        self._save(state)
        return result

    def _resolve_entity_mentions(
        self,
        state: dict[str, Any],
        snapshot: KnowledgeBaseSnapshot,
        request: dict[str, Any],
        plan: dict[str, Any],
        mentions: list[str],
    ) -> tuple[list[str], str | None]:
        opt_in = request.get("entity_resolution")
        critical = request["mode"] != "basic"
        vectors = (
            opt_in.get("query_vectors", [None] * len(mentions))
            if opt_in
            else [None] * len(mentions)
        )
        unavailable = None
        titles = []
        used = set()
        for mention, vector in zip(mentions, vectors, strict=True):
            if opt_in is None:
                exact = snapshot.knowledge_base.resolve_entity(mention)
                entity, match = exact.entity, exact.matched_by
                candidates = [e.id for e in exact.candidates]
                clarify = entity is None
            else:
                self._check_deadline(state)
                result = _entity_candidates(
                    snapshot,
                    mention,
                    store=self._entity_store,
                    mode=opt_in["mode"],
                    policy=self._entity_policy,
                    embedder=self._entity_embedder,
                    query_vector=msgspec.convert(vector, EntityQueryVector)
                    if vector is not None
                    else None,
                    critical=critical,
                    before_encode=lambda text: self._reserve_entity_embedding(state, text),
                )
                plan["entity_resolution"].append(msgspec.to_builtins(result))
                if result.outcome == "capability_unavailable":
                    unavailable = unavailable or result.reason
                    guidance = _entity_guidance(result.reason)
                    used.add(f"Entity resolution unavailable: {result.reason}. {guidance}")
                if result.outcome == "unresolved_incidental":
                    plan["fallbacks"].append("unresolved_incidental")
                used.update(
                    f"Entity {hit.match_kind} candidates"
                    for hit in result.candidates
                    if hit.score is not None
                )
                match = result.reason if result.outcome == "seeded_exact" else "semantic"
                entity = next(
                    (
                        hit.entity
                        for hit in result.candidates
                        if hit.entity.id == result.seeded_entity_id
                    ),
                    None,
                )
                clarify = result.outcome == "needs_clarification"
                candidates = [hit.entity.id for hit in result.candidates] if clarify else []
            if entity is not None:
                plan["entity_matches"].append({"seed": mention, "id": entity.id, "match": match})
                plan["resolved_entity_ids"].append(entity.id)
                titles.append(entity.title)
            elif critical and clarify:
                plan["ambiguous_seeds"].append(
                    {"seed": mention, "candidates": sorted(set(candidates))}
                )
            # Keep completed mentions disclosed even if the next one exhausts the budget.
            plan["capabilities"].extend(sorted(used - set(plan["capabilities"])))
        return titles, unavailable

    def _run(
        self,
        state: dict[str, Any],
        snapshot: KnowledgeBaseSnapshot,
        request: dict[str, Any],
        plan: dict[str, Any],
        evidence: list[RetrievalResult],
        context: list[str],
    ) -> tuple[str, str]:
        mode = request["mode"]
        if mode == "global":
            return self._run_global(state, snapshot, request, plan, evidence, context)
        limit = request.get("limit", _DEFAULT_LIMIT)
        plan["limit"] = limit
        if mode != "basic" or self._retrieve is None:
            plan["capabilities"].append("zero-index lexical retrieval")
        retrieve: dict[str, Any] = {}
        builder: GraphBuilder | None = None
        if mode == "basic" and "entity_resolution" in request:
            _, unavailable = self._resolve_entity_mentions(
                state, snapshot, request, plan, [request["question"]]
            )
            if unavailable is not None:
                return "capability_unavailable", unavailable
        if mode != "basic":
            scope = request.get("scope", GRAPH_SCOPE_DISCOVERY)
            direction = request.get("direction", GRAPH_DIRECTION_OUTGOING)
            depth = request.get(
                "depth", DEFAULT_GRAPH_MAX_DEPTH if mode == "path" else _DEFAULT_LOCAL_DEPTH
            )
            plan.update(seeds=request["seeds"], scope=scope, direction=direction, depth=depth)
            titles, unavailable = self._resolve_entity_mentions(
                state, snapshot, request, plan, request["seeds"]
            )
            if unavailable is not None:
                return "capability_unavailable", unavailable
            if plan["ambiguous_seeds"]:
                return "needs_clarification", "seed does not resolve to exactly one Entity: " + (
                    ", ".join(item["seed"] for item in plan["ambiguous_seeds"])
                )
            if request.get("projection") == GRAPH_CONTEXT_PROJECTION:
                builder = GraphBuilder(
                    snapshot.knowledge_base,
                    mode=mode,
                    scope=scope,
                    direction=direction,
                    max_depth=depth,
                    max_edges=None,
                )
            if mode == "path":
                self._reserve(state)  # the graph step
                if builder is not None:
                    ids = plan["resolved_entity_ids"]
                    path = builder.walk_path(ids[0], ids[1])
                else:
                    path = snapshot.shortest_path(
                        titles[0], titles[1], direction=direction, scope=scope, max_depth=depth
                    )
                if path is None:
                    if builder is not None:
                        builder.units()
                        plan["typed_graph_context"] = msgspec.to_builtins(
                            builder.record(
                                published_version=state["published_version"],
                                visible_set=state["visible_set"],
                            )
                        )
                    if builder is not None and builder.omitted:
                        return "unsupported", "path search cut off by the edge limit"
                    return "unsupported", "no-path within the requested scope and depth"
                plan["path"] = path
                context.extend(path)
                retrieve = {"graph_seed_titles": path, "graph_max_depth": 0}
            else:
                for title, entity_id in zip(titles, plan["resolved_entity_ids"], strict=True):
                    self._reserve(state)  # each graph call is one knowledge operation
                    reached = (
                        builder.walk_local(entity_id)
                        if builder is not None
                        else snapshot.related_pages(
                            title, direction=direction, scope=scope, max_depth=depth
                        )
                    )
                    context.extend(t for t in reached if t not in context)
                plan["graph_context"] = list(context)
                retrieve = {"graph_seed_titles": titles, "graph_max_depth": depth}
            retrieve.update(graph_scope=scope, graph_direction=direction)
        self._check_deadline(state)  # loading or graph work may have crossed it
        question = state["input"]["question"]
        policy = state.get("budget_policy")
        # Already supplied: no new charge, no repeated text, no share of the per-call cap.
        delivered = {item for step in state["progress"] for item in step["evidence_ids"]}
        if policy is not None:
            delivered.update(state["ledger"]["evidence_ids"])
        typed = None
        if builder is not None:
            typed = self._select_anchors(
                state,
                builder,
                lambda count: snapshot.retrieve(question, limit=count, **retrieve),
                delivered,
                limit,
                context,
            )
            rows = typed["rows"]
        else:
            if mode == "basic" and self._retrieve is not None:
                rows, backend, fallback = self._retrieve(snapshot, question, limit)
                plan["capabilities"].append(f"{backend} retrieval")
                if fallback is not None:
                    plan["fallbacks"].append(fallback)
            else:
                rows = snapshot.retrieve(question, limit=limit, **retrieve)
            rows = [row for row in rows if row.evidence.id not in delivered]
        if self._bound is not None:
            # Per-call limits apply before delivery is recorded; omitted units stay unassessable.
            rows, omitted = self._bound(rows)
            plan["omitted"].extend(omitted)
        try:
            if typed is not None:
                self._check_deadline(state)
            if policy is None:
                evidence.extend(rows)
            else:
                ledger = state["ledger"]
                for row in rows:
                    if len(ledger["evidence_ids"]) >= policy["evidence_units"]:
                        raise _BudgetExhausted(
                            f"evidence unit limit {policy['evidence_units']} reached; "
                            f"{len(evidence)} units supplied, more may match"
                        )
                    size = len(row.evidence.text)
                    if ledger["evidence_characters"] + size > policy["evidence_characters"]:
                        raise _BudgetExhausted(
                            f"evidence character limit {policy['evidence_characters']} reached"
                        )
                    ledger["evidence_characters"] += size
                    ledger["evidence_ids"].append(row.evidence.id)
                    evidence.append(row)
        finally:
            if typed is not None and builder is not None:
                plan["typed_graph_context"] = self._finish_typed(
                    state, builder, typed, rows, evidence
                )
        if not evidence:
            return "unsupported", "no Evidence within the searched scope"
        # Core supplies Evidence; only a host assessment records ``sufficient``.
        return "evidence_returned", "evidence returned for host review"

    # ------------------------------------------------------------------
    # Graph Context projection (spec 0012 §6).
    # ------------------------------------------------------------------

    def _run_global(
        self,
        state: dict,
        snapshot: KnowledgeBaseSnapshot,
        request: dict,
        plan: dict,
        evidence: list[RetrievalResult],
        context: list[str],
    ) -> tuple[str, str]:
        scope = request.get("scope", GRAPH_SCOPE_CANONICAL)
        limit = request.get("limit", _DEFAULT_LIMIT)
        plan.update(scope=scope, limit=limit)
        try:
            if state.get("report_set_unavailable"):
                raise ReportUnavailable(state["report_set_unavailable"])
            if self._report_store is None:
                raise ReportUnavailable("no report store is configured")
            if "report_set_id" not in state:
                state["report_set_id"] = active_report_set(snapshot, self._report_store, scope)
                self._save(state)
            artifact = load_report_set(snapshot, self._report_store, state["report_set_id"])
        except ReportUnavailable as exc:
            self._check_deadline(state)
            if "report_set_id" not in state:
                state["report_set_unavailable"] = str(exc)
            return "capability_unavailable", (
                f"Global Search unavailable: {exc}. Run operator-side preparation first; "
                "no local answer is substituted."
            )
        omissions: list[dict] = []
        sections: list[dict] = []
        prior_sections = {
            (section["report_id"], section["section_id"])
            for step in state["progress"]
            for section in step.get("report_sections", [])
        }
        prior_reports = {report for report, _ in prior_sections}
        prior_evidence = {eid for step in state["progress"] for eid in step["evidence_ids"]}
        ranked = list(ranked_reports(artifact, request["question"]))
        occupied = {
            member
            for members, report, _ in ranked
            if report["report_id"] in prior_reports
            for member in members
        }
        delivered: dict[str, RetrievalResult] = {}
        pages = {page.path: page for page in snapshot.pages if page.id}
        span_cache: dict[str, RetrievalResult] = {}
        budget_refusal = None
        for members, report, candidates in ranked:
            report_id = report["report_id"]
            overlap = occupied & members and report_id not in prior_reports
            if budget_refusal is None and (len(sections) >= limit or overlap):
                omissions.append(
                    {
                        "report_id": report_id,
                        "reason": "overlapping-community" if overlap else "limit",
                    }
                )
                continue
            for section in candidates:
                section_id = section["section_id"]
                if (report_id, section_id) in prior_sections:
                    continue
                locator = {"report_id": report_id, "section_id": section_id}
                if budget_refusal is None:
                    if len(sections) >= limit:
                        omissions.append({**locator, "reason": "limit"})
                        continue
                    try:
                        self._reserve_report(state, report_id)
                        rows = {}
                        for ref in section["member_evidence"]:
                            evidence_id = ref["evidence_id"]
                            if evidence_id in prior_evidence:
                                continue
                            if evidence_id not in span_cache:
                                self._reserve(state)
                                span_cache[evidence_id] = member_row(snapshot, evidence_id, pages)
                            rows[evidence_id] = span_cache[evidence_id]
                        proposed = delivered | rows
                        report_chars = sum(len(s["text"]) for s in sections) + len(section["text"])
                        member_chars = sum(len(row.evidence.text) for row in proposed.values())
                        if (
                            self._bound is not None and self._bound(list(proposed.values()))[1]
                        ) or (
                            self._report_text_limit is not None
                            and report_chars + member_chars > self._report_text_limit
                        ):
                            omissions.append({**locator, "reason": "per-call-bound"})
                            continue
                        self._check_global_delivery(state, proposed)
                    except _BudgetExhausted as exc:
                        budget_refusal = exc
                    else:
                        occupied.update(members)
                        delivered.update(rows)
                        sections.append(section)
                        continue
                omissions.append(
                    {**locator, "reason": "budget_exhausted", "detail": str(budget_refusal)}
                )
        selected = set()
        for section in sections:
            members = {
                pages[ref["evidence_id"].rsplit("#L", 1)[0]].id
                for ref in section["member_evidence"]
            }
            section["coverage"] = report_coverage(artifact, members)
            selected.update(members)
        plan["capabilities"].append("lexical Community Report selection")
        coverage = report_coverage(artifact, selected)
        try:
            if isinstance(budget_refusal, _DeadlineExceeded):
                raise budget_refusal
            self._check_deadline(state)
        except _DeadlineExceeded as exc:
            budget_refusal = exc
            omissions.extend(
                {
                    "report_id": section["report_id"],
                    "section_id": section["section_id"],
                    "reason": "budget_exhausted",
                    "detail": str(exc),
                }
                for section in sections
            )
            sections.clear()
            delivered.clear()
            coverage = report_coverage(artifact, set())
        self._record_global_delivery(state, delivered)
        evidence.extend(delivered.values())
        context.extend(json.dumps([s["report_id"], s["section_id"]]) for s in sections)
        plan["global_context"] = {
            "report_set_id": state["report_set_id"],
            "scope": scope,
            "sections": sections,
            "coverage": coverage,
            "omitted": omissions,
            "bounds": {"limit": limit, "per_call_characters": self._report_text_limit},
        }
        if budget_refusal and not sections:
            return "budget_exhausted", str(budget_refusal)
        if sections:
            return "evidence_returned", "exploratory thematic sample; not exhaustive or verified"
        return "unsupported", "no complete report section and member Evidence fit the request"

    def _reserve_report(self, state: dict, report_id: str) -> None:
        policy = state.get("budget_policy")
        if policy is None:
            return
        self._check_deadline(state)
        reports = state["ledger"]["report_ids"]
        if report_id not in reports:
            if len(reports) >= policy["community_reports"]:
                raise _BudgetExhausted("Community Report allowance reached")
            reports.append(report_id)
            self._save(state)

    def _check_global_delivery(self, state: dict, rows: dict[str, RetrievalResult]) -> None:
        policy = state.get("budget_policy")
        if policy is None:
            return
        self._check_deadline(state)
        ledger = state["ledger"]
        if len(set(ledger["evidence_ids"]) | rows.keys()) > policy["evidence_units"]:
            raise _BudgetExhausted("member Evidence unit allowance reached")
        chars = sum(len(row.evidence.text) for row in rows.values())
        if ledger["evidence_characters"] + chars > policy["evidence_characters"]:
            raise _BudgetExhausted("member Evidence character allowance reached")

    @staticmethod
    def _record_global_delivery(state: dict, rows: dict[str, RetrievalResult]) -> None:
        ledger = state.get("ledger")
        if ledger is not None:
            ledger["evidence_ids"] = sorted(set(ledger["evidence_ids"]) | rows.keys())
            ledger["evidence_characters"] += sum(len(row.evidence.text) for row in rows.values())

    def _select_anchors(
        self,
        state: dict[str, Any],
        builder: GraphBuilder,
        rank: Callable[[int], list[RetrievalResult]],
        delivered: set[str],
        limit: int,
        context: list[str],
    ) -> dict[str, Any]:
        """Exact anchor Evidence first, then ordinary rows, under one requested limit."""
        units = builder.units()
        anchor_ids = {unit.id for unit in units}
        seen = delivered | anchor_ids
        # Zero-index ranking returns unique IDs; make room for each excluded ID.
        ranked = rank(limit + len(seen))
        selected = {}
        rows = []
        for unit in units:
            if unit.id in delivered:
                unit.set_delivery("previously_delivered")
            elif len(rows) >= limit:
                builder.omitted.append({"reason": "evidence_limit", "evidence_id": unit.id})
            else:
                self._reserve(state)  # before materializing a distinct anchor span (§5.3)
                span = unit.materialize()
                if span is None:
                    unit.omit_unavailable(builder.omitted)
                else:
                    selected[unit.id] = unit
                    rows.append(anchor_row(unit.page, span))
        for row in ranked:
            if len(rows) >= limit:
                break
            if row.evidence.id not in seen:
                seen.add(row.evidence.id)
                rows.append(row)
        # New authorized structural facts count as refinement progress.
        for node in builder._nodes:
            context.append("node:" + node["key"])
        for edge in builder.edges:
            context.append(
                f"edge:{edge['from']}->{edge['to']}:{edge.get('claim_id') or edge['origin']}"
            )
        context.extend("anchor:" + item for item in sorted(anchor_ids))
        return {"units": selected, "rows": rows}

    def _finish_typed(
        self,
        state: dict[str, Any],
        builder: GraphBuilder,
        typed: dict[str, Any],
        offered: list[RetrievalResult],
        evidence: list[RetrievalResult],
    ) -> dict[str, Any]:
        supplied = {row.evidence.id for row in evidence}
        offered_ids = {row.evidence.id for row in offered}
        anchors = state.setdefault("anchors", {})
        for evidence_id, unit in typed["units"].items():
            if evidence_id in supplied:
                delivery = "delivered"
                anchors[evidence_id] = {
                    "page_path": unit.page.path,
                    "line_start": unit.line_start,
                    "line_end": unit.line_end,
                    "section": unit.section,
                }
            else:
                delivery = "omitted"
                reason = (
                    "per_call_text_limit" if evidence_id not in offered_ids else "request_budget"
                )
                builder.omitted.append({"reason": reason, "evidence_id": evidence_id})
            unit.set_delivery(delivery)
        return msgspec.to_builtins(
            builder.record(
                published_version=state["published_version"], visible_set=state["visible_set"]
            )
        )

    # ------------------------------------------------------------------
    # Ledger (request budget on only).
    # ------------------------------------------------------------------

    def _reserve(self, state: dict[str, Any]) -> None:
        """Reserve one knowledge operation before its work starts (budget on)."""
        if (ledger := self._available_operation_ledger(state)) is not None:
            ledger["knowledge_operations"] += 1
            self._save(state)

    def _reserve_entity_embedding(self, state: dict[str, Any], text: str) -> str | None:
        policy = state.get("budget_policy")
        if policy is None:
            return None
        self._check_deadline(state)
        ledger = state["ledger"]
        issued = ledger.get("query_embedding_requests", 0)
        ceiling = policy["query_embedding_requests"]
        if issued >= ceiling:
            raise _BudgetExhausted(f"query embedding request limit {ceiling} reached")
        try:
            count = self._entity_token_count(text) if self._entity_token_count is not None else None
        except Exception:
            return "tokenizer_unavailable"
        if type(count) is not int or count < 0:
            return "tokenizer_unavailable"
        if count > MAX_QUERY_EMBEDDING_TOKENS:
            raise _BudgetExhausted(
                f"query embedding input exceeds {MAX_QUERY_EMBEDDING_TOKENS} tokens"
            )
        self._check_deadline(state)
        ledger["query_embedding_requests"] = issued + 1
        self._save(state)
        return None

    def _available_operation_ledger(self, state: dict[str, Any]) -> dict[str, Any] | None:
        """Check whether an operation fits without debiting it; None means budget off."""
        policy = state.get("budget_policy")
        if policy is None:
            return None
        ledger = state["ledger"]
        self._check_deadline(state)
        if ledger["knowledge_operations"] >= policy["knowledge_operations"]:
            raise _BudgetExhausted(
                f"knowledge operation limit {policy['knowledge_operations']} reached"
            )
        return ledger

    def _check_deadline(self, state: dict[str, Any]) -> None:
        policy = state.get("budget_policy")
        if policy is not None and time.time() >= state["deadline"]:
            raise _DeadlineExceeded(f"deadline of {policy['deadline_seconds']} seconds reached")

    # ------------------------------------------------------------------
    # Request identity and persistence.
    # ------------------------------------------------------------------

    def _kb_identity(self) -> str:
        return str(self._location.path.resolve())

    def _check_identity(self, state: dict[str, Any]) -> None:
        if state["kb_identity"] != self._kb_identity():
            raise ValueError(
                f"request key conflict: {state['key']!r} was started against another "
                "Knowledge Base root"
            )
        pinned = self._location.version
        if pinned is not None and pinned != state["published_version"]:
            raise ValueError(
                f"request key conflict: {state['key']!r} is bound to another Published Version"
            )
        if state.get("view_identity") != self._view_identity:
            raise ValueError(
                f"request key conflict: {state['key']!r} was started under another authorized view"
            )

    @staticmethod
    def _require_valid_publication(snapshot: KnowledgeBaseSnapshot) -> None:
        if not snapshot.validation_report.is_valid:
            raise KnowledgeBaseError("Graph Context needs a valid Published Version")

    def _pinned_graph_snapshot(self, state: dict[str, Any]) -> KnowledgeBaseSnapshot:
        if self._admit is not None:
            self._admit(state["published_version"])
        snapshot = self._snapshot(state)
        self._require_valid_publication(snapshot)
        return snapshot

    @staticmethod
    def _check_entity_namespace(state: dict[str, Any], snapshot: KnowledgeBaseSnapshot) -> None:
        if state["entity_namespace"] != snapshot.namespace:
            raise ValueError("request key conflict: the Entity resolution namespace changed")

    def _check_projection_binding(self, state: dict[str, Any]) -> None:
        if "entity_namespace" in state:
            if self._admit_entity is not None:
                self._admit_entity(state["published_version"])
            self._check_entity_namespace(state, self._snapshot(state))
        if state.get("report_set_id") is not None:
            if self._report_store is None:
                raise ReportUnavailable("artifact_unavailable: no report store is configured")
            load_report_set(
                self._pinned_graph_snapshot(state), self._report_store, state["report_set_id"]
            )
        elif state["snapshot_fingerprint"] is not None and (
            state["input"]["mode"] == "global"
            or any(
                step["input"].get("projection") == GRAPH_CONTEXT_PROJECTION
                for step in state["progress"]
            )
        ):
            # Recheck the binding, but do not traverse, rank, read a span or debit a retry.
            self._pinned_graph_snapshot(state)
        elif state["input"]["mode"] == "global" and self._admit is not None:
            self._admit(state["published_version"])

    def _snapshot(self, state: dict[str, Any]) -> KnowledgeBaseSnapshot:
        snapshot = PublishedFilesystemLocation(
            self._location.path, version=state["published_version"]
        ).resolve()
        # Readers never build indexes: retrieval stays in memory, never in the version tree.
        snapshot = msgspec.structs.replace(
            snapshot,
            knowledge_base=msgspec.structs.replace(snapshot.knowledge_base, index_dir=None),
        )
        if self._view is not None:
            snapshot = snapshot._authorized_view(self._view(snapshot), self._view_identity)
        fingerprint, visible = snapshot.fingerprint.digest, _visible_set(snapshot)
        if state["snapshot_fingerprint"] is None:
            state["snapshot_fingerprint"], state["visible_set"] = fingerprint, visible
            self._save(state)
        elif (fingerprint, visible) != (state["snapshot_fingerprint"], state["visible_set"]):
            raise ValueError(
                "request key conflict: the pinned Published Version content no longer "
                "matches the request's snapshot"
            )
        return snapshot

    def _lock(self, key: str) -> AbstractContextManager[None]:
        _check_key(key)
        return self._store.lock(key)

    def _load(self, key: str) -> dict[str, Any] | None:
        _check_key(key)
        return self._store.load(key)

    def _require(self, key: str) -> dict[str, Any]:
        state = self._load(key)
        if state is None:
            raise ValueError(f"unknown request key: {key!r}")
        return state

    def _save(self, state: dict[str, Any]) -> None:
        self._store.save(state["key"], state)


def _check_key(key: str) -> None:
    if not isinstance(key, str) or not key:
        raise ValueError("request key must be a non-empty string")


class _FileRequestStore:
    """The local default: one JSON file and one OS-level lock per key in ``state_dir``."""

    def __init__(self, state_dir: Path) -> None:
        self._state_dir = state_dir

    def _path(self, key: str) -> Path:
        return self._state_dir / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()}.json"

    @contextmanager
    def lock(self, key: str) -> Iterator[None]:
        """Serialize every read-modify-write of one key across processes."""
        import fcntl  # POSIX only; imported here so the package still imports elsewhere

        path = self._path(key).with_suffix(".lock")
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)  # closing releases the flock

    def load(self, key: str) -> dict[str, Any] | None:
        try:
            return json.loads(self._path(key).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    def save(self, key: str, state: dict[str, Any]) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.stem, suffix=".tmp")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(state, sort_keys=True))
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
