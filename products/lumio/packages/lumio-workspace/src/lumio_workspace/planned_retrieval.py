"""Workspace planned retrieval: Core's QueryPlanner on the actor's authorized view.

Request facts live in the existing actor-bound operation store (action
``plan_knowledge``, retry key = request key), so another actor's key never
resolves and no task database is added. The Core planner owns the state machine,
budget ledger and deadline; Workspace supplies authorization and storage.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from lumio_wiki.location import KnowledgeBaseSnapshot, PublishedFilesystemLocation
from lumio_wiki.query_planning import QueryPlanner
from lumio_wiki.records import CompiledPage

from .state import Actor, WorkspaceState

ACTION = "plan_knowledge"


class OperationRequestStore:
    """Core ``RequestStore`` over one actor's ``plan_knowledge`` operation rows."""

    def __init__(self, state: WorkspaceState, workspace_id: str, actor: Actor) -> None:
        self._state, self._workspace_id, self._actor = state, workspace_id, actor

    @contextmanager
    def lock(self, key: str) -> Iterator[None]:
        with self._state.retry_key_lock(self._workspace_id, self._actor, ACTION, key):
            yield

    def load(self, key: str) -> dict[str, Any] | None:
        operation = self._state.get_retry_operation(self._workspace_id, self._actor, ACTION, key)
        return operation.response or None if operation is not None else None

    def save(self, key: str, state: dict[str, Any]) -> None:
        # The key alone binds the row; Core compares the stored input itself.
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        operation, _ = self._state.start_operation(
            self._workspace_id, self._actor, ACTION, key, digest
        )
        status = state.get("outcome") or ("pending" if state.get("pending") else "open")
        self._state.finish_operation(self._workspace_id, self._actor, operation, status, state)


def planner(
    state: WorkspaceState,
    workspace_id: str,
    actor: Actor,
    location: PublishedFilesystemLocation,
    view: Callable[[KnowledgeBaseSnapshot], Sequence[CompiledPage]],
    *,
    budget_enabled: bool,
    **hooks: Any,
) -> QueryPlanner:
    """``hooks``: Core's trusted view_identity, admit, retrieve and bound arguments."""
    return QueryPlanner(
        location,
        store=OperationRequestStore(state, workspace_id, actor),
        view=view,
        **hooks,
        config={"query_plan": {"work_budget_enabled": budget_enabled}},
    )
