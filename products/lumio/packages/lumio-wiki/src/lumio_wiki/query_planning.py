"""Model-free Query Planner over one exact local Published Version (spec 0012 §5).

Core executes explicit ``basic``/``local``/``path`` plan steps from validated
structured host understanding; it never runs a tool script, selects a mode from
natural language, or answers. ``global`` needs prepared Community Reports and
reports ``capability_unavailable`` instead of answering from local pages.

Request work budget (ADR-0030): off unless trusted construction config sets
``query_plan.work_budget_enabled``. Off persists only request facts (pin,
visible set, input/key, progress, outcome): no ledger, clock or quantity/time
refusal. On reserves each knowledge operation in a persisted ledger before the
work starts, debits failures, and keeps the original deadline across resume.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from lumio_wiki.knowledge_base import (
    DEFAULT_GRAPH_MAX_DEPTH,
    GRAPH_DIRECTION_OUTGOING,
    GRAPH_DIRECTIONS,
    GRAPH_SCOPE_DISCOVERY,
    GRAPH_SCOPE_VALUES,
)
from lumio_wiki.location import KnowledgeBaseSnapshot, PublishedFilesystemLocation
from lumio_wiki.records import QueryPlanResult, RetrievalResult

__all__ = ["QUERY_MODES", "QueryPlanner"]

QUERY_MODES = ("basic", "local", "path", "global")

# Spec 0012 §5.3 service limits; they apply only when the request budget is on.
MAX_KNOWLEDGE_OPERATIONS = 16
MAX_REFINEMENTS = 2
MAX_EVIDENCE_UNITS = 32
MAX_EVIDENCE_CHARACTERS = 48_000
DEADLINE_SECONDS = 90

_DEFAULT_LIMIT = 5  # KnowledgeBase.retrieve's documented default
_DEFAULT_LOCAL_DEPTH = 2  # KnowledgeBase.retrieve's graph_max_depth default
_GRAPH_FIELDS = ("seeds", "scope", "direction", "depth")
_FIELDS = frozenset({"question", "mode", "limit", *_GRAPH_FIELDS})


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
    limit = understanding.get("limit")
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError("limit must be a positive integer")
    if mode in ("basic", "global"):
        present = [name for name in _GRAPH_FIELDS if name in understanding]
        if present:
            raise ValueError(f"{mode} mode does not accept: {', '.join(present)}")
        return dict(understanding)
    seeds = understanding.get("seeds")
    if (
        not isinstance(seeds, list)
        or not all(isinstance(seed, str) and seed for seed in seeds)
        or not seeds
    ):
        raise ValueError(f"{mode} mode needs seeds as a non-empty list of names")
    if mode == "path" and len(seeds) != 2:
        raise ValueError("path mode needs exactly two seeds (source, target)")
    if understanding.get("scope", GRAPH_SCOPE_DISCOVERY) not in GRAPH_SCOPE_VALUES:
        raise ValueError(f"scope must be one of {', '.join(sorted(GRAPH_SCOPE_VALUES))}")
    if understanding.get("direction", GRAPH_DIRECTION_OUTGOING) not in GRAPH_DIRECTIONS:
        raise ValueError(f"direction must be one of {', '.join(sorted(GRAPH_DIRECTIONS))}")
    depth = understanding.get("depth")
    if depth is not None and (type(depth) is not int or depth < 0):
        raise ValueError("depth must be a non-negative integer")
    return dict(understanding)


def _visible_set(snapshot: KnowledgeBaseSnapshot) -> str:
    # A local publication has no reader filter: every loaded page is visible.
    paths = "\n".join(sorted(page.path for page in snapshot.pages))
    return "sha256:" + hashlib.sha256(paths.encode("utf-8")).hexdigest()


class _BudgetExhausted(Exception):
    pass


class QueryPlanner:
    """Run explicit plan steps against one pinned local Published Version."""

    def __init__(
        self,
        location: PublishedFilesystemLocation,
        state_dir: str | Path,
        *,
        config: Mapping[str, Any] | None = None,
    ) -> None:
        if not isinstance(location, PublishedFilesystemLocation):
            raise TypeError("QueryPlanner needs a PublishedFilesystemLocation")
        self._location = location
        self._state_dir = Path(state_dir)
        section = (config or {}).get("query_plan") or {}
        self._budget_enabled = section.get("work_budget_enabled") is True

    # ------------------------------------------------------------------
    # Public operations.
    # ------------------------------------------------------------------

    def start(self, key: str, understanding: Mapping[str, Any]) -> QueryPlanResult:
        """Start request ``key``; repeating the same input resumes it."""
        request = _validate(understanding)
        state = self._load(key)
        if state is not None:
            return self.resume(key, request)
        snapshot = self._location.resolve()
        state = {
            "key": key,
            "input": request,
            "published_version": snapshot.published_version,
            "visible_set": _visible_set(snapshot),
            "progress": [],
            "outcome": None,
            "reason": None,
        }
        if self._budget_enabled:
            self._ensure_ledger(state)
        self._save(state)
        return self._step(state, snapshot, request, refinement=False)

    def resume(self, key: str, understanding: Mapping[str, Any]) -> QueryPlanResult:
        """Re-run request ``key`` on its pinned version; changed input conflicts."""
        request = _validate(understanding)
        state = self._require(key)
        if request != state["input"]:
            raise ValueError(f"request key conflict: {key!r} was started with different input")
        return self._step(state, self._pinned(state), request, refinement=False)

    def refine(self, key: str, understanding: Mapping[str, Any]) -> QueryPlanResult:
        """Run a follow-up step that keeps the original question and version."""
        request = _validate(understanding)
        state = self._require(key)
        if request["question"] != state["input"]["question"]:
            raise ValueError("request key conflict: a refinement must keep the original question")
        return self._step(state, self._pinned(state), request, refinement=True)

    def read(self, key: str) -> dict[str, Any]:
        """Return the persisted request facts for ``key``."""
        return self._require(key)

    # ------------------------------------------------------------------
    # Plan execution.
    # ------------------------------------------------------------------

    def _step(
        self,
        state: dict[str, Any],
        snapshot: KnowledgeBaseSnapshot,
        request: dict[str, Any],
        *,
        refinement: bool,
    ) -> QueryPlanResult:
        if _visible_set(snapshot) != state["visible_set"]:
            raise ValueError("pinned Published Version no longer matches the request's visible set")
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
        }
        evidence: list[RetrievalResult] = []
        context: list[str] = []
        try:
            if refinement and self._budget_enabled:
                if state["ledger"]["refinements"] >= MAX_REFINEMENTS:
                    raise _BudgetExhausted(f"refinement limit {MAX_REFINEMENTS} reached")
                state["ledger"]["refinements"] += 1
                self._save(state)
            outcome, reason = self._run(state, snapshot, request, plan, evidence, context)
        except _BudgetExhausted as exc:
            outcome, reason = "budget_exhausted", str(exc)
        seen = {
            item for step in state["progress"] for item in step["evidence_ids"] + step["context"]
        }
        ids = [row.evidence.id for row in evidence]
        stalled = outcome in ("sufficient", "unsupported")
        if refinement and stalled and not (set(ids + context) - seen):
            outcome, reason = "unsupported", "no-progress"
        state["progress"].append(
            {
                "step": "refinement" if refinement else "initial",
                "input": request,
                "evidence_ids": ids,
                "context": context,
                "outcome": outcome,
            }
        )
        state["outcome"], state["reason"] = outcome, reason
        if self._budget_enabled:
            ledger = state["ledger"]
            plan["budget"] = {
                "consumed": dict(ledger),
                "remaining": {
                    "knowledge_operations": MAX_KNOWLEDGE_OPERATIONS
                    - ledger["knowledge_operations"],
                    "refinements": MAX_REFINEMENTS - ledger["refinements"],
                    "evidence_units": MAX_EVIDENCE_UNITS - len(ledger["evidence_ids"]),
                    "evidence_characters": MAX_EVIDENCE_CHARACTERS - ledger["evidence_characters"],
                },
                "deadline": state["deadline"],
            }
        self._save(state)
        plan.update(outcome=outcome, reason=reason, progress=len(state["progress"]))
        return QueryPlanResult(plan=plan, evidence=evidence, outcome=outcome, reason=reason)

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
            return "capability_unavailable", (
                "Global Search needs prepared Community Reports for this exact Published "
                "Version and visible set; none are prepared. Run the operator-side "
                "community preparation first. No local answer is substituted."
            )
        limit = request.get("limit", _DEFAULT_LIMIT)
        plan["limit"] = limit
        plan["capabilities"].append("zero-index lexical retrieval")
        fetch = limit
        if self._budget_enabled:
            # Never fetch beyond the remaining Evidence allowance.
            fetch = min(limit, MAX_EVIDENCE_UNITS - len(state["ledger"]["evidence_ids"]))
            if fetch < 1:
                raise _BudgetExhausted(f"evidence unit limit {MAX_EVIDENCE_UNITS} reached")
        retrieve: dict[str, Any] = {}
        if mode != "basic":
            scope = request.get("scope", GRAPH_SCOPE_DISCOVERY)
            direction = request.get("direction", GRAPH_DIRECTION_OUTGOING)
            depth = request.get(
                "depth", DEFAULT_GRAPH_MAX_DEPTH if mode == "path" else _DEFAULT_LOCAL_DEPTH
            )
            plan.update(seeds=request["seeds"], scope=scope, direction=direction, depth=depth)
            titles = []
            for seed in request["seeds"]:
                pages, kind = snapshot.lookup_by_title(seed), "title"
                if not pages:
                    pages, kind = snapshot.lookup_by_alias(seed), "alias"
                if len(pages) != 1:
                    plan["ambiguous_seeds"].append(
                        {"seed": seed, "candidates": sorted(page.id for page in pages)}
                    )
                    continue
                plan["entity_matches"].append({"seed": seed, "id": pages[0].id, "match": kind})
                plan["resolved_entity_ids"].append(pages[0].id)
                titles.append(pages[0].title)
            if plan["ambiguous_seeds"]:
                return "needs_clarification", "seed does not resolve to exactly one Entity: " + (
                    ", ".join(item["seed"] for item in plan["ambiguous_seeds"])
                )
            if mode == "path":
                self._reserve(state)
                path = snapshot.shortest_path(
                    titles[0], titles[1], direction=direction, scope=scope, max_depth=depth
                )
                if path is None:
                    return "unsupported", "no-path within the requested scope and depth"
                plan["path"] = path
                context.extend(path)
                retrieve = {"graph_seed_titles": path, "graph_max_depth": 0}
            else:
                retrieve = {"graph_seed_titles": titles, "graph_max_depth": depth}
            retrieve.update(graph_scope=scope, graph_direction=direction)
        self._reserve(state)
        rows = snapshot.retrieve(state["input"]["question"], limit=fetch, **retrieve)
        if self._budget_enabled:
            ledger = state["ledger"]
            for row in rows:
                if row.evidence.id in ledger["evidence_ids"]:
                    evidence.append(row)
                    continue
                size = len(row.evidence.text)
                if ledger["evidence_characters"] + size > MAX_EVIDENCE_CHARACTERS:
                    self._save(state)
                    raise _BudgetExhausted(
                        f"evidence character limit {MAX_EVIDENCE_CHARACTERS} reached"
                    )
                ledger["evidence_characters"] += size
                ledger["evidence_ids"].append(row.evidence.id)
                evidence.append(row)
            if fetch < limit and len(rows) == fetch:
                raise _BudgetExhausted(
                    f"evidence unit limit {MAX_EVIDENCE_UNITS} reached; "
                    f"{len(evidence)} units supplied, more may match"
                )
        else:
            evidence.extend(rows)
        if not evidence:
            return "unsupported", "no Evidence within the searched scope"
        # Core supplies Evidence; whether it supports an answer is the host's call.
        return "sufficient", "evidence returned for host review"

    # ------------------------------------------------------------------
    # Ledger (request budget on only).
    # ------------------------------------------------------------------

    def _ensure_ledger(self, state: dict[str, Any]) -> None:
        if "ledger" not in state:
            state["ledger"] = {
                "knowledge_operations": 0,
                "refinements": 0,
                "evidence_ids": [],
                "evidence_characters": 0,
            }
            state["deadline"] = time.time() + DEADLINE_SECONDS

    def _reserve(self, state: dict[str, Any]) -> None:
        """Reserve one knowledge operation before its work starts (budget on)."""
        if not self._budget_enabled:
            return
        ledger = state["ledger"]
        if time.time() >= state["deadline"]:
            raise _BudgetExhausted(f"deadline of {DEADLINE_SECONDS} seconds reached")
        if ledger["knowledge_operations"] >= MAX_KNOWLEDGE_OPERATIONS:
            raise _BudgetExhausted(f"knowledge operation limit {MAX_KNOWLEDGE_OPERATIONS} reached")
        ledger["knowledge_operations"] += 1
        self._save(state)

    # ------------------------------------------------------------------
    # Request-state persistence.
    # ------------------------------------------------------------------

    def _pinned(self, state: dict[str, Any]) -> KnowledgeBaseSnapshot:
        if self._budget_enabled:
            self._ensure_ledger(state)
        return PublishedFilesystemLocation(
            self._location.path, version=state["published_version"]
        ).resolve()

    def _path(self, key: str) -> Path:
        if not isinstance(key, str) or not key:
            raise ValueError("request key must be a non-empty string")
        return self._state_dir / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()}.json"

    def _load(self, key: str) -> dict[str, Any] | None:
        try:
            return json.loads(self._path(key).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    def _require(self, key: str) -> dict[str, Any]:
        state = self._load(key)
        if state is None:
            raise ValueError(f"unknown request key: {key!r}")
        return state

    def _save(self, state: dict[str, Any]) -> None:
        path = self._path(state["key"])
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
