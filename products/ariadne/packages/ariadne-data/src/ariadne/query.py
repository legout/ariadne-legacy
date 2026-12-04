"""Governed and Ad-hoc query workflow (QueryRuntime).

:class:`QueryRuntime` owns everything the served tree offers to consuming
agents — the MCP adapter (:mod:`ariadne.serve`) and the local CLI
(:mod:`ariadne.cli`) register these operations; they never duplicate
compilation, execution, context, or grain logic:

    list_metrics()                     -> served governed metrics with descriptions
    list_datasets()                    -> [{name, columns: [{name, type}]}] from the attach
    search_context(query)              -> ranked SDK matches in the pinned native release
    resolve_term(request)              -> shared terminology resolution (spec
                                          0010 §6): bounded concept/representation
                                          matches with exact bindings, scope,
                                          ambiguity and unconfirmed claims
    get_metric(name, dimensions, range)-> rows PLUS the compiled SQL (provenance),
                                          governed: true + native Context: the full
                                          Metric page and every required Policy
                                          from the same pinned release
    sql(query)                         -> guarded SELECT, advisory Policies and warnings
    query_metrics/query_detail         -> the admitted multi-fact graph

Mechanism: our own sqlglot compiler
(:mod:`ariadne.render`) renders the OSI envelope model to SQL and the
execution-owned DuckDB connection (:class:`ariadne.execution.DuckDBExecution`,
built from the operator-approved registry identity resolved by the Git project
factory) executes it. ``range`` is an optional
``{start, end}`` applied by the compiler to the model's primary date dimension
(the is_time field). ``list_metrics``/``list_datasets`` read the envelope
metadata and the attach directly — no datus anywhere in the query path.

Guarded ad-hoc SQL runs one supported SELECT over the exact served registry.
Governed operations only execute the compiler/planner output; they never fall
back to SQL when a metric is unknown.
"""

import re
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import sqlglot  # pyright: ignore[reportMissingImports] — analysis env may lack site-packages
from sqlglot import (  # pyright: ignore[reportMissingImports] — same
    expressions as exp,
)
from sqlglot.optimizer.scope import Scope, build_scope  # pyright: ignore[reportMissingImports]

from ariadne import (  # pyright: ignore[reportMissingImports] — new-module resolver drift
    admission,  # pinned-snapshot resolution for open_project
    context,  # issue #48 fix: the assessment clock/assembly seams stay internal
    proposals,  # the shared retired-format refusal in the project-open path
    query_results,  # pyright: ignore[reportAttributeAccessIssue] — drift: the analyzer binds `ariadne` to the venv's editable main checkout, which lacks this lane's new module; runtime/uvx resolve the worktree
)
from ariadne.context import (  # pyright: ignore[reportMissingImports] — drift
    data_signals_pinned,
)
from ariadne.discovery import MISSING_CATALOG, _DiscoverySession

# Shared Execution: the DuckDB session, catalog, bind
# operation, statement guard and result collection are execution-owned.
from ariadne.execution import (  # pyright: ignore[reportMissingImports] — drift
    DeadlineBudget,
    DeadlineExhausted,
    DuckDBExecution,
    NoDeadline,
    assert_single_statement,
    query_deadline,
)
from ariadne.grain import check_grain_preserving

# the multi-fact query path rides the validated private planner
#  and the normalized graph — both internal seams;
# the transport-neutral query_metrics/query_detail below are their only public
# surface, and no call reaches execution without admission, planning, binding,
# and the per-request live audits.
from ariadne.planner import (  # pyright: ignore[reportMissingImports] — drift
    MAX_LIMIT,
    PlannerError,
    QueryPlan,
    _closure,
    plan_detail,
    plan_query,
)

# (the pyright ignore below: the analyzer may bind `ariadne` to a copy predating
# this lane's render module —; runtime and uvx pyright resolve it)
from ariadne.query_results import QueryResultError  # pyright: ignore[reportMissingImports] — drift
from ariadne.render import render  # pyright: ignore[reportMissingImports]
from ariadne.semantic_graph import (  # pyright: ignore[reportMissingImports] — drift
    SemanticGraph,
    load_graph,
    resolve_metric,
)
from ariadne.sources import (  # pyright: ignore[reportMissingImports] — new-module resolver drift
    Registry,
    implicit_registry,
    load_registry,
)

# A fully qualified physical-table reference ("demo.main.orders",
# "events.events") — the identity form the catalog match below requires.
_IDENTIFIER_PATH_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


class _QueryRuntimeSession(_DiscoverySession):
    """Internal query session created by the project-bound ``QueryRuntime`` factory."""

    def close(self) -> None:
        self._execution.close()

    def __init__(
        self,
        semantic_dir: str | Path,
        context_dir: str | Path,
        db_path: str | Path | None,
        sources: str | Path | None = None,
        *,
        registry: Registry | None = None,
        admission_record: dict | None = None,
        project_root: str | Path | None = None,
        query_limits: dict | None = None,
        response_measure=None,
        deadline_budget: DeadlineBudget | NoDeadline | None = None,
        skipped_sources: dict[str, str] | None = None,
    ):
        """The public ``QueryRuntime.open_project`` factory supplies the
        already-resolved approved ``registry``, pinned Git-review
        ``admission_record``, and logical ``project_root``. ``db_path`` and
        ``sources`` remain private lower-level inputs for synthetic numerical
        tests only; no public route constructs a runtime from an artifact root.

        ``query_limits`` is the HOST-owned
        complete-output ceilings (validated tightening-only; built-ins when
        omitted — never a tool/request field), ``response_measure`` the
        selected transport's actual-representation preflight (a callable the
        ADAPTER supplies; the core only calls it — it never imports MCP), and
        ``deadline_budget`` the ONE remaining-seconds budget a REQUEST-LIFETIME
        construction (CLI invocation / lazy MCP factory) shares between source
        setup and its first operation — long-lived
        eager runtimes omit it and every operation starts a fresh budget."""
        # admitted sources whose binding is unresolvable or not current: never
        # opened; a read of one refuses with its message (#205, spec 0040 §3.4.2.7)
        self._skipped = skipped_sources or {}
        self._load_catalog(semantic_dir, context_dir, admission_record)
        models = Path(semantic_dir) / "models"
        try:
            for identity in self._metrics:
                try:
                    render(self._metric_slice(identity)[0])
                except ValueError as exc:
                    if "query_metrics" not in str(exc):  # cross-dataset: planner's job
                        raise
        except Exception as exc:
            raise RuntimeError(f"served OSI models under {models} do not compile: {exc}") from exc

        # one shared owner produces the runtime's long-lived DuckDB
        # session over the registry sources (addressable as <source>.<table>);
        # non-DuckDB attaches are connection-local, so this happens exactly
        # once. Compiled SQL references <catalog>.<schema>.<table>.
        if registry is not None:
            source_registry = registry
        elif sources is not None:
            source_registry = load_registry(sources)
        else:
            if db_path is None:
                raise ValueError("an internal query session requires an approved registry")
            source_registry = implicit_registry(db_path)
        # the host-owned ceilings are loaded and
        # validated BEFORE source construction, and the eager setup runs under
        # one bounded setup budget (the existing K3 mechanism) — construction
        # never opens an unbounded source before the guard starts. A
        # request-time construction passes its OWN budget: setup and the
        # request's first operation then share ONE remaining-seconds allowance.
        self._limits = query_results.effective_limits(query_limits)
        self._measure = response_measure
        self._request_budget = deadline_budget
        self._execution = DuckDBExecution(
            source_registry,
            budget=deadline_budget if deadline_budget is not None else query_deadline(self._limits),
        )
        # The connection/catalog aliases preserve the historical runtime surface
        # (consumers close via con; list_datasets reads the catalog).
        self.con, self.catalog = self._execution.con, self._execution.catalog
        self._qualified = sources is not None or registry is not None
        if not self._qualified:
            # Bare table names in agent-authored ad-hoc sources resolve against the attach.
            self.con.execute("USE demo.main")
        # the ad-hoc IO-authority boundary's approved
        # physical-relation set — the ALREADY-BUILT execution catalog plus
        # DuckDB's own current catalog/schema (the private single-database
        # test seam's USE demo.main is what makes bare table names resolve; a
        # registry route keeps its <source>.<table> form). Read once here, from trusted
        # internal reads only, so an ad-hoc refusal never needs a DuckDB call.
        # the exact-identity map of the ALREADY-BUILT
        # execution catalog — qualified table name → canonical resource — built
        # lazily once and reused by every data_signals attachment. No new catalog
        # or source query ever runs for quality evidence.
        self._catalog_resources: dict[str, str] | None = None
        self._source_free = False
        self._init_artifacts(semantic_dir, db_path, sources, admission_record, project_root)

    async def list_metrics(self) -> list[dict | str]:
        self._discard_request_budget()
        return await super().list_metrics()

    async def list_datasets(self) -> list[dict]:
        """Every queryable table across the approved registry with its columns
        (the agent's map). Qualified names keep entries from
        distinct sources distinguishable. K1 (issue
        #41): every entry additionally carries the EXPLICIT identity fields
        (source/catalog/schema/table plus the canonical credential-free
        ``resource``) — same-named tables in distinct schemas/collections stay
        distinct assets, and consumers use these fields rather than parsing
        display names. C1: entries whose exact asset
        tuple matches a bound contract of the PINNED admitted snapshot carry a
        bounded snapshot-based contract annotation (producer id/version,
        binding, as-of observation) — computed once from the admission
        descriptor, with NO extra source reads and no second inspection."""
        self._refuse_unsupported("list_datasets")
        if self._managed is not None:
            self._recheck_pinned()
        self._refuse_skipped(None)  # the whole approved catalog is the answer
        self._discard_request_budget()  # fix pass 2, finding 1b (list_datasets)
        annotations = self._contract_annotations()
        datasets: list[dict] = []
        for source in self.catalog:
            for table in source["tables"]:
                entry = {
                    "name": (
                        f"{source['name']}.{table['name']}" if self._qualified else table["name"]
                    ),
                    "columns": table["columns"],
                    "source": source["name"],
                    "catalog": table.get("catalog"),
                    "schema": table.get("schema"),
                    "table": table["name"],
                    "resource": table.get("resource"),
                }
                contract = annotations.get(
                    (source["name"], table.get("catalog"), table.get("schema"), table["name"])
                )
                if contract is not None:
                    entry["contract"] = contract
                datasets.append(entry)
        return datasets

    def _contract_annotations(self) -> dict[tuple, dict]:
        """The pinned snapshot's contract annotations keyed by exact asset
        tuple: built lazily ONCE from the admission descriptor
        only — the live catalog construction itself is untouched, and no
        additional source read ever runs for the annotation."""
        from ariadne import authoring_inputs, contract_inspection

        cache: dict[tuple, dict] = {}
        record = self._managed
        view = (record or {}).get("contracts") or {}
        observations = {
            observation.get("binding"): observation
            for observation in view.get("observations") or []
            if isinstance(observation, dict)
        }
        for binding in view.get("bindings") or []:
            if not isinstance(binding, dict):
                continue
            asset = binding.get("asset") or {}
            if not isinstance(asset, dict):
                continue
            observation = observations.get(binding.get("id"))
            eligibility = "unknown"
            if observation is not None and record is not None and self._project is not None:
                eligibility = contract_inspection.snapshot_observation_eligibility(
                    self.context_dir.parent,
                    record,
                    binding,
                    observation,
                    authoring_inputs.project_inspection_limits(self._project)[
                        "receipt_max_age_hours"
                    ],
                )
            cache[
                (asset.get("source"), asset.get("catalog"), asset.get("schema"), asset.get("table"))
            ] = {
                "id": binding.get("contract_id"),
                "version": binding.get("contract_version"),
                "binding": binding.get("id"),
                "object_id": binding.get("object_id"),
                "observation": None
                if observation is None
                else {
                    "observed_at": observation.get("observed_at"),
                    "outcome": observation.get("outcome"),
                    "scope": observation.get("scope"),
                    "eligibility": eligibility,
                },
            }
        return cache

    def _claim_operation_budget(self) -> DeadlineBudget | NoDeadline:
        """One remaining-seconds budget per operation (spec 0014 §6, fix pass
        1 finding 1): a runtime constructed INSIDE a request (CLI invocation /
        lazy MCP factory) draws its FIRST operation from the very budget that
        bounded construction — setup + bind + audits + collection + preflight
        share ONE allowance — while every later operation on the reused
        session starts a fresh budget."""
        if self._request_budget is not None:
            budget, self._request_budget = self._request_budget, None
            return budget
        return query_deadline(self._limits)

    def _discard_request_budget(self) -> None:
        """Request-budget hygiene. Invariant: a
        request-lifetime budget belongs to exactly ONE request — the one whose
        construction it bounded. Non-result operations discard any stored
        request budget at entry, so the request that lazily constructed this
        runtime through e.g. ``list_metrics`` can never strand its (possibly
        expired) allowance where a LATER result request would inherit it:
        every result operation either claims the current request's budget or
        starts a fresh one."""
        self._request_budget = None

    def _refuse_skipped(self, statements: tuple[str, ...] | None) -> None:
        """Refuse, before any execution, a read of a source skipped at open
        (#205): ``statements`` are the compiled SQL to run, ``None`` a
        catalog-wide operation, which refuses while any admitted source is skipped."""
        if not self._skipped:
            return
        names = (
            set(self._skipped)
            if statements is None
            else set().union(*(_sources_read(sql, set(self._skipped)) for sql in statements))
        )
        if names:
            self._discard_request_budget()  # 0014 §6: never strand it for the next request
            raise ValueError(self._skipped[min(names)])

    @contextmanager
    def _phase(self, budget: DeadlineBudget | NoDeadline):
        """One guarded operation phase: the shared budget arms
        the owned connection's interrupt for bind, live audits and bounded
        collection, and a budget spent at the phase boundary — including an
        interrupt the planner wrapped into its own error — becomes the
        structured ``execution_deadline`` refusal, never a complete answer
        after expiry."""
        try:
            with budget.guard(self.con):
                yield
        except QueryResultError:
            raise  # a refusal is a refusal; never relabeled by the clock
        except Exception as exc:
            if budget.expired():
                raise query_results.deadline_refusal(budget.seconds) from exc
            raise

    def _collect(self, sql: str, budget: DeadlineBudget | NoDeadline):
        """Bounded collection of one compiled statement under the operation's
        budget: all-or-nothing on the overflow facts — a row
        or cell overflow is the structured refusal, with observed lower
        bounds only (counting stopped at the indicator row)."""
        bounded = self._execution.fetch_bounded(sql, self._limits, budget)
        if bounded.row_overflow:
            raise query_results.row_limit_refusal(
                self._limits["max_rows"], self._limits["max_rows"] + 1
            )
        if bounded.cell_overflow:
            raise query_results.cell_limit_refusal(
                self._limits["cell_bytes"], bounded.cell_overflow
            )
        return bounded

    async def get_metric(
        self,
        name: str,
        dimensions: list[str] | None = None,
        range: dict | None = None,  # noqa: A002 — spec §4 names the parameter
    ) -> dict:
        budget = None
        if self._context_snapshot is not None:
            budget = self._claim_operation_budget()
            self._recheck_pinned()
        if self._context_only:  # the specific missing-catalog refusal
            if self._managed is not None:
                self._recheck_pinned()
            if self._context_snapshot is not None:
                raise ValueError("no admitted metric catalog; integrated MVP has no fallback")
            raise ValueError(MISSING_CATALOG)
        name = self._resolve(name)  # spec §7/rev 4: discovery before failure
        if self._managed is not None and self._context_snapshot is None:
            # a governed answer on the managed route re-checks the
            # session's pinned snapshot bytes and source identity first — a
            # hand-edited snapshot or a withdrawn approval is a staleness refusal.
            self._recheck_pinned()
        if self._context_snapshot is None:
            # the classic OKF context envelope is retired —
            # every governed answer resolves its required Context through the
            # pinned native release (the shared open gates refuse retired
            # formats before any session exists).
            raise ValueError(
                "no admitted native Context snapshot is available for this "
                "project; author and admit a reviewed candidate revision first"
            )
        assert self._managed is not None
        from ariadne import lumio_context  # pyright: ignore[reportAttributeAccessIssue]

        required_context = lumio_context.metric_context(
            self._context_snapshot,
            self._managed["bound_release"],
            self.context_dir,
            self._metrics[name]["model_name"],
            self._metrics[name]["key"],
        )
        if self._metrics[name]["ai_context"]:
            # authored model guidance: read-only context, never SQL/joins/Policy input
            required_context["ai_context"] = self._metrics[name]["ai_context"]
        query_results.account_rows(self._limits, {"context": required_context}, [])
        query_results.finalize_response(
            self._limits, {"context": required_context}, response_measure=self._measure
        )
        # Compiled by our sqlglot renderer from the served OSI models —
        # never tool input: the executor only ever receives SQL returned
        # by the compile step. The statement guard is defense in depth on this
        # governed path too.
        spec, output = self._metric_slice(name)
        sql = render(spec, dimensions or [], range or {}, metric=output)
        # Choke point shared with the EXPLAIN bind-check below: exactly
        # one statement at parse level before any duckdb call.
        assert_single_statement(sql)
        # one fresh remaining-seconds budget covers
        # bind, the live grain audit and bounded execution/collection; a reused
        # session never inherits a previous operation's allowance.
        if budget is None:
            budget = self._claim_operation_budget()
        if budget.expired():
            raise query_results.deadline_refusal(budget.seconds)
        self._refuse_skipped((sql,))
        with self._phase(budget):
            # Same gauntlet as the ad-hoc path: the renderer compiles
            # structurally, so a column missing from the source only surfaces at
            # bind time. EXPLAIN binds the plan without executing it — while still
            # only ever feeding compiler output to duckdb.
            self._execution.bind(sql)
            # Grain guard on the model's dataset source: a fan-out
            # baked into a served model would aggregate at joined-row grain
            # (Datus-ai/Datus-agent#1426) — identical rejection contract to
            # guarded SQL. Runs against LIVE data on every call: an ETL reload
            # can introduce fan-out under a long-lived session, so no per-process
            # memo — a few COUNT scans per query are cheap at this scale.
            check_grain_preserving(self.con, self._metric_datasets(name)[0].source)
            # sql is the render compile step's output and nothing else.
            bounded = self._collect(sql, budget)
        if budget.expired():  # no complete answer after expiry
            raise query_results.deadline_refusal(budget.seconds)
        result = {
            "metric": name,
            "dimensions": dimensions or [],
            "columns": bounded.columns,
            "rows": bounded.rows,
            "sql": sql,
            "governed": True,
            "context": required_context,
        }
        if self._managed is not None:
            # revision/route provenance alongside the existing
            # caveats (spec §5: governed answers identify the admitted revision
            # and route).
            result["admission"] = self._admission_view(self._managed)
        # the additive advisory source-quality
        # view. Identity comes from the executed query's direct dataset
        # dependencies matched EXACTLY against the built catalog; the shared
        # reader is pure and never fails or changes the governed result above.
        # The requested range is the runtime's own mechanical period fact
        # (issue #54 W1 fix3): an inclusive [start, end] render range becomes
        # the exclusive instant span — render predicates the inner aggregate,
        # so consumed == requested here — and period correspondence is only
        # assessed for a report whose period field IS the model's ``is_time``
        # field, the one field the range predicates.
        result["data_signals"] = data_signals_pinned(
            self._context_snapshot,
            {name: self._direct_table_dependencies(name)},
            requested_period=_requested_period(range, inclusive_end=True),
            period_fields=self._model_time_fields(name),
            budget_enabled=self._limits["quality_view_budget_enabled"],
        )
        # additive completeness metadata for the
        # fitting answer, then the full-envelope accounting and the selected
        # transport's actual-representation preflight before it is returned.
        result["result"] = query_results.completeness(len(bounded.rows))
        query_results.account_rows(self._limits, result, bounded.rows)
        query_results.finalize_response(self._limits, result, response_measure=self._measure)
        if budget.expired():  # the last check before return
            raise query_results.deadline_refusal(budget.seconds)
        return result

    def _model_time_fields(self, name: str) -> set[str]:
        """The ``is_time`` dimension names of the metric's model (issue #54 W1
        fix3): the exact fields a get_metric range predicates, so a report's
        declared evidence-period FIELD can be matched mechanically — a period
        on any other field never proves correspondence with the range."""
        fields: set[str] = set()
        for dataset in self._metric_datasets(name):
            fields.update(n for n, f in dataset.fields.items() if f.is_time)
        return fields

    def _catalog_resource_map(self) -> dict[str, str]:
        """The exact-identity map of the ALREADY-BUILT execution catalog —
        fully qualified table name (attach: ``<catalog>.<schema>.<table>``;
        file view: ``<schema>.<table>`` with the catalog-null convention) →
        canonical resource. Built lazily once and reused by every
        data_signals attachment; no new catalog or source query ever runs
        for quality evidence."""
        if self._catalog_resources is None:
            self._catalog_resources = {
                f"{table['ref']}.{table['name']}": table["resource"]
                for source in self.catalog
                for table in source["tables"]
            }
        return self._catalog_resources

    def _dataset_resources(self, source: object) -> list[str | None]:
        """The canonical resources of ONE dataset source's physical table
        references, matched against the built catalog by exact qualified
        identity. An unmatched reference stays ``None`` —
        unknown dependency identity, never a stripped-name guess."""
        catalog = self._catalog_resource_map()
        return [None if ref is None else catalog.get(ref) for ref in _qualified_source_refs(source)]

    def _direct_table_dependencies(self, name: str) -> list[str | None]:
        """The canonical table resources of the metric's DIRECT dataset
        dependencies: every dataset source — a
        qualified table name or a SELECT — is matched against the ALREADY-BUILT
        execution catalog by exact qualified identity, never an unqualified
        display-name match (same-named tables in distinct sources stay distinct
        assets). An unmatched or unresolvable dependency is ``None``:
        unknown coverage, never a guess."""
        dependencies: list[str | None] = []
        for dataset in self._metric_datasets(name):
            dependencies.extend(self._dataset_resources(dataset.source))
        return dependencies

    def _plan_table_dependencies(
        self, graph: SemanticGraph, plan: QueryPlan
    ) -> dict[str, list[str | None]]:
        """Per-metric direct table dependencies of an EXECUTED multi-fact plan
        (issue #54, spec 0013 §4, plan 0013 §2): each retained metric is
        associated with the physical tables of exactly the fact branches its
        metric closure aggregates in, plus the lookup datasets those branches
        traverse — the plan's own bounded lineage, never the whole query's
        asset union presented as a proven per-metric match. A metric whose
        correspondence no branch proves, and a dataset source that does not
        resolve to the exact catalog identity, stay ``None``: unknown
        coverage."""
        edge_targets = {edge.name: edge.to_dataset for edge in graph.relationships}
        dependencies: dict[str, list[str | None]] = {}
        for identity in plan.identities:
            members = set(_closure(graph, identity))
            datasets: list[str] = []
            for branch in plan.branches:
                if any(member in branch.metrics for member in members):
                    if branch.dataset not in datasets:
                        datasets.append(branch.dataset)
                    for join in branch.joins:
                        target = edge_targets.get(join)
                        if target is not None and target not in datasets:
                            datasets.append(target)
            if not datasets:
                dependencies[identity] = [None]  # no provable branch correspondence
                continue
            resolved: list[str | None] = []
            for dataset in datasets:
                for resource in self._dataset_resources(graph.datasets[dataset].source):
                    if resource not in resolved:
                        resolved.append(resource)
            dependencies[identity] = resolved
        return dependencies

    def _admitted(self, solo: bool = False) -> tuple[SemanticGraph, dict]:
        """The admitted graph + record, or the structured refusal (spec rev 1
        "Failure and compatibility behavior": a stable error code, before any
        SELECT executes). The MANAGED Git route pins the
        admission over its snapshot bytes and approved source identity; C6
        retired the db/registry artifact-session route — governed serving
        requires the Git admission, never a mutable served-tree digest."""
        if self._managed is None:
            raise PlannerError(
                "not_admitted",
                "a valid Git admission is required for governed serving — the "
                "managed Git route never serves mutable project files",
            )
        if self._graph is None and solo and self._solo_graph is not None:
            # solo only opts in; query_metrics then limits it to ONE dataset (#208)
            self._recheck_pinned()
            return self._solo_graph, self._managed
        if self._graph is None:
            raise PlannerError(
                # a context-only admitted snapshot names the
                # missing CATALOG (a specific refusal), never a broken
                # admission — the snapshot is validly admitted, it carries
                # no semantic models.
                "missing_catalog" if self._context_only else "not_admitted",
                self._admission_reason
                or "the pinned snapshot carries no admitted multi-fact graph",
            )
        self._recheck_pinned()
        return self._graph, self._managed

    def _require_one_dataset(self, graph: SemanticGraph, request: dict) -> None:
        """Graphless serving answers only a plan on ONE dataset with no join
        (compile-only, before any SELECT). Width comes from the metrics' dependency
        closure (never a compile), so nothing else in the request can change it;
        the full request then decides for related-dataset dimensions/filters."""
        reason = self._admission_reason or "the request needs more than one dataset"
        names = request.get("metrics")
        if isinstance(names, list) and all(isinstance(name, str) for name in names):
            owners: set[str] = set()
            for name in names:
                identity, _ = resolve_metric(graph, name)
                if identity is not None:  # unknown/ambiguous: the full plan owns it
                    for member in _closure(graph, identity):
                        node = graph.metrics[member]
                        if not node.derived and node.owner is not None:
                            owners.add(node.owner)
            if len(owners) > 1:
                raise PlannerError("not_admitted", reason)
        plan = plan_query(graph, request, limit_ceiling=self._metric_ceiling())
        if len(plan.branches) != 1 or plan.branches[0].joins:
            raise PlannerError("not_admitted", reason)

    def _sdk_metric_contexts(self, request: dict) -> dict[str, dict]:
        """on an integrated Bound Release, resolve every
        requested metric's exact SDK Context Binding and complete required
        Policy Closure from the one pinned published version, then prove the
        COMBINED mandatory context fits the complete-response budget — all
        before any planner/live-audit/bind/SELECT work. An unbound, hidden or
        incomplete binding refuses here; an answer that cannot carry its
        required context never executes. A session without the pinned native
        release refuses honestly, and an empty mapping is returned for a malformed request
        (the planner's structured request validation still owns that
        refusal, before its own live audits)."""
        if self._context_snapshot is None:
            # the standalone OKF context route is retired —
            # the shared open gates refuse retired formats before any session
            # exists, so a governed request without the pinned native release
            # refuses honestly instead of falling back.
            raise ValueError(
                "no admitted native Context snapshot is available for this "
                "project; author and admit a reviewed candidate revision first"
            )
        assert self._managed is not None
        from ariadne import lumio_context  # pyright: ignore[reportAttributeAccessIssue]

        names = request.get("metrics") if isinstance(request, dict) else None
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            return {}
        identities: list[str] = []
        for name in names:
            try:
                identities.append(self._resolve(name))
            except ValueError as exc:
                # the planner's exact unknown/ambiguous-metric refusal contract,
                # kept ahead of the live operations the SDK preflight must precede
                _, matches = self._metric_candidates(name)
                code = "ambiguous_metric" if matches else "unknown_metric"
                message = str(exc) if matches else f"unknown metric(s) {[name]}"
                raise PlannerError(
                    code, message, candidates=tuple(matches or sorted(self._metrics))
                ) from exc
        now = context._assessment_now()  # one clock value for every metric
        resolved: dict[str, dict] = {}
        for identity in dict.fromkeys(identities):
            meta = self._metrics[identity]
            resolved[identity] = lumio_context.metric_context(
                self._context_snapshot,
                self._managed["bound_release"],
                self.context_dir,
                meta["model_name"],
                meta["key"],
                _now=now,
            )
            if meta["ai_context"]:
                resolved[identity]["ai_context"] = meta["ai_context"]
        envelope = {"context": resolved}
        query_results.account_rows(self._limits, envelope, [])
        query_results.finalize_response(self._limits, envelope, response_measure=self._measure)
        return resolved

    def _input_context_preflight(
        self,
        operation: str,
        resources: list[str],
        *,
        check_targets: dict[str, set[str]] | None = None,
    ) -> dict:
        """Q1/#84 (§10.4–§10.5 stage 4): assemble the
        complete ``input_context`` of one revision-3 query operation from the
        pinned, verified Bound Release — every consumed physical resource's
        full published Table view bound by exact ``core_ref`` identity, the
        applicable Policy inventory with full page views, native signals and
        evidence caveats — then prove the COMPLETE mandatory Context alone
        fits the host budget through the existing public accounting seam,
        exactly as ``_sdk_metric_contexts`` does. A missing/hidden/ambiguous
        Table view, an unavailable applicable Policy page or a Context that
        cannot fit refuses here, BEFORE any planner, live audit, bind or
        SELECT work — never a fallback and never a partial answer.
        ``check_targets`` (review F2) names,.2 catalog check id, the
        exact consumed-resource identities that the check ACTUALLY attests
        on this operation's unchanged live path — an executable binding whose
        declared target lies outside its check's attested inventory refuses
        here instead of executing with an unattested obligation."""
        assert self._managed is not None
        from ariadne import lumio_context  # pyright: ignore[reportAttributeAccessIssue]

        value = lumio_context.input_context(
            self._managed["bound_release"],
            self._context_snapshot,
            operation,
            resources,
            check_targets=check_targets,
        )
        envelope = {"input_context": value}
        query_results.account_rows(self._limits, envelope, [])
        query_results.finalize_response(self._limits, envelope, response_measure=self._measure)
        return value

    def _detail_static_resources(self, graph: SemanticGraph, request: object) -> list[str] | None:
        """Q1/#84 (spec0032 §10.5 stage 3): the consumed physical tables of a
        detail request — the requested root dataset plus every dataset its
        requested lookup fields reach — resolved by STATIC traversal of the
        admitted graph's proven edges using the planner's own unique-forward
        lookup-path resolver. Nothing is granted and no live check runs;
        ``plan_detail``'s own proofs (stage 5) still refuse unproven paths.
        Returns ``None`` for any request that does not statically resolve
        (malformed, unknown/ambiguous field, unproved or child-side path):
        the planner's structured refusal then owns it unchanged."""
        from ariadne.planner import _lookup_path  # pyright: ignore[reportPrivateUsage] — drift

        if not isinstance(request, dict) or set(request) - {"dataset", "fields"}:
            return None
        dataset = request.get("dataset")
        fields = request.get("fields")
        # type checks precede any hashing or graph membership — the
        # native planner's structured request_invalid/unknown_dataset
        # refusals own every malformed shape (this seam only defers)
        if not isinstance(dataset, str) or dataset not in graph.datasets:
            return None
        if not isinstance(fields, list) or not fields:
            return None
        if not all(isinstance(field, str) for field in fields):
            return None
        datasets = [dataset]
        for field in dict.fromkeys(fields):
            if field in graph.datasets[dataset].fields:
                continue
            owners = sorted(name for name, node in graph.datasets.items() if field in node.fields)
            if len(owners) != 1:
                return None
            path = _lookup_path(graph, dataset, owners[0])
            if path is None:  # unproved/child-side: the planner's native refusal
                return None
            for edge in path:
                if edge.to_dataset not in datasets:
                    datasets.append(edge.to_dataset)
        resources: list[str] = []
        for name in datasets:
            for resource in self._dataset_resources(graph.datasets[name].source):
                if resource is None:
                    return None
                if resource not in resources:
                    resources.append(resource)
        return resources

    def _attest_bound_checks(self, plan, graph) -> None:
        """an executable policy binding of this admission
        is satisfied only by the ACTUAL executed check for the consumed
        subject — a plan audit reporting not-run establishes nothing, and
        authored generated/verified stamps on pages are never proof. F3: the
        consumed subjects are the COMPLETE transitive dependency closure of
        each requested definition — the existing planner ``_closure`` walker
        (branch metrics alone miss the post-aggregate/cross-fact intermediate
        definitions that carry owner=None), never requested-only — and a
        binding's declared physical dependencies are
        proven only by the PASSED relationship-audit records of this plan's
        edges incident to a dataset of the dependency that actually
        PARTICIPATES in the consumed lineage (D3: one physical Resource may
        back several semantic datasets — an unrelated catalog alias never
        replaces consumed lineage) — a passing
        audit on unrelated branches is not proof. The obligation must be
        established before any result SQL executes; get_metric bindings stay
        explanatory in this revision (their gates are invariants only)."""
        if self._context_snapshot is None or self._managed is None:
            return
        manifest = self._managed.get("bound_release") or {}
        bindings = (manifest.get("policy_bindings") or {}).get("bindings") or []
        if not bindings:
            return
        from ariadne.planner import _closure

        consumed = set()
        for requested in plan.identities:
            # F3 completeness: the actual transitive dependency closure of
            # each requested definition — the EXISTING planner walker, which
            # also reaches post-aggregate/cross-fact intermediates (owner=None
            # members) that never appear inside a branch's aggregated metrics
            for name in _closure(graph, requested):
                if name in self._metrics:
                    consumed.add(name)
        passed_edges = {
            audit.name.removeprefix("relationship:")
            for audit in plan.audits
            if audit.name.startswith("relationship:") and audit.outcome == "passed"
        }
        branch_datasets = {branch.dataset for branch in plan.branches}
        from ariadne import lumio_context

        # one physical Resource may back MANY semantic
        # datasets — proof resolves through the dependency's datasets that
        # actually PARTICIPATE in this plan's consumed lineage, never a
        # global last-wins (or arbitrary first) catalog alias
        datasets_of_resource: dict[str, set[str]] = {}
        for dataset in graph.datasets.values():
            try:
                datasets_of_resource.setdefault(
                    lumio_context._dataset_source_resource(dataset.source), set()
                ).add(dataset.name)
            except ValueError:
                continue  # an unresolvable source stays the graph gate's own failure
        for binding in bindings:
            if not isinstance(binding, dict):
                continue
            enforcement = binding.get("enforcement")
            if not isinstance(enforcement, dict):
                continue  # explanatory disclosure claims no executed check
            if enforcement.get("check") != "graph.relationship_audit":
                continue  # the one catalog check that executes for query_metrics
            if "query_metrics" not in (binding.get("operations") or []):
                continue
            subject = binding.get("subject") or {}
            identity = subject.get("identity")
            if subject.get("kind") not in ("metric", "computation") or identity not in consumed:
                continue
            if plan.relationship_audit != "passed":
                raise PlannerError(
                    "binding_not_attested",
                    "executable policy binding declares check 'graph.relationship_audit' "
                    f"for subject {identity!r}, but the executed plan reports relationship "
                    f"audit '{plan.relationship_audit}' — authored evidence stamps are "
                    "not proof; the operation refuses instead of labeling the narrative "
                    "enforced",
                )
            for dependency in enforcement.get("dependencies") or []:
                # an empty declared inventory has no physical dependency to
                # prove — the whole-plan passed audit above is already its proof
                participating = {
                    name
                    for name in datasets_of_resource.get(dependency, ())
                    if name in branch_datasets
                }
                if not participating:
                    raise PlannerError(
                        "binding_not_attested",
                        "executable policy binding declares check "
                        "'graph.relationship_audit' "
                        f"for subject {identity!r}, but no semantic dataset of its "
                        f"declared dependency {dependency!r} participates in this "
                        "executed plan's consumed lineage — the executed check "
                        "proves nothing for it; the operation refuses instead of "
                        "labeling the narrative enforced",
                    )
                if not any(
                    edge.name in passed_edges
                    and any(
                        dataset in (edge.from_dataset, edge.to_dataset) for dataset in participating
                    )
                    for edge in graph.relationships
                ):
                    raise PlannerError(
                        "binding_not_attested",
                        "executable policy binding declares check "
                        "'graph.relationship_audit' "
                        f"for subject {identity!r}, but no passed relationship audit "
                        f"of this plan is incident to its declared dependency "
                        f"{dependency!r} (participating datasets "
                        f"{sorted(participating)!r}) — a passing audit on unrelated "
                        "branches is not proof; the operation refuses instead of "
                        "labeling the narrative enforced",
                    )

    async def query_metrics(self, request: dict, *, solo: bool = False) -> dict:
        """Governed multi-fact query (issue #30, spec rev 1 "Query and result
        contract"): a nonempty list of PREDEFINED metric names over the ADMITTED
        served graph — never agent-authored SQL. The request carries declared
        dimensions, optional typed parameters, named segments, row/result
        filters, an optional conformed time range/grain, order and limit. Every
        call passes admission, planning (fact-local aggregation, safe
        many-to-one paths, aligned aggregate merge), the per-request live
        relationship audits, the single-statement guard, and an EXPLAIN bind
        before the one guarded SELECT executes. The response carries the rows,
        the compiled SQL, a bounded lineage plan, per-metric native Metric + Policy
        Context with the independent attestation state, and the local admission
        provenance — ``governed: true`` only because a human admitted the exact
        validated revision."""
        self._refuse_unsupported("query_metrics")
        # solo (CLI, one single-dataset metric): serves without graph.yml, nothing cross-fact
        graph, admission = self._admitted(solo)
        # on an integrated Bound Release, every requested
        # metric's exact SDK binding and complete Policy Closure resolve as ONE
        # unit, and the COMBINED mandatory context must fit the complete-response
        # budget — BEFORE planning, the live relationship audits, bind or SELECT.
        # An answer that cannot carry its required Context never executes.
        sdk_contexts = self._sdk_metric_contexts(request)
        if self._graph is None:  # graphless solo: the width decision follows the preflight
            self._require_one_dataset(graph, request)
        # compile-only (no live audit): a refusal stays the live planner's
        ceiling = self._metric_ceiling()
        self._refuse_skipped(
            _compiled(lambda: plan_query(graph, request, limit_ceiling=ceiling).sql)
        )
        # the shared budget covers the planner's
        # live relationship/grain audits, the EXPLAIN bind and the bounded
        # collection — one allowance for the whole operation.
        budget = self._claim_operation_budget()
        with self._phase(budget):
            plan = plan_query(graph, request, self.con, limit_ceiling=self._metric_ceiling())
            # real executed-check proof, before result SQL
            self._attest_bound_checks(plan, graph)
            assert_single_statement(plan.sql)
            self._execution.bind(plan.sql)
            bounded = self._collect(plan.sql, budget)
        if budget.expired():  # no complete answer after expiry
            raise query_results.deadline_refusal(budget.seconds)
        result = {
            "metrics": list(plan.metrics),
            "dimensions": list(plan.dimensions),
            "columns": bounded.columns,
            "rows": bounded.rows,
            "sql": plan.sql,
            "plan": {
                "branches": [
                    {
                        "dataset": branch.dataset,
                        "metrics": list(branch.metrics),
                        "joins": list(branch.joins),
                        "keys": [[key, column] for key, column in branch.keys],
                        "filters": list(branch.filters),
                    }
                    for branch in plan.branches
                ],
                "conformed_keys": list(plan.conformed_keys),
                "segments": list(plan.segments),
                "time_dimension": plan.time_dimension,
                "time_grain": plan.time_grain,
                "windows": list(plan.windows),
                "audits": [
                    {"name": audit.name, "outcome": audit.outcome, "detail": audit.detail}
                    for audit in plan.audits
                ],
                "relationship_audit": plan.relationship_audit,
            },
            "governed": True,
            "context": {
                shown: sdk_contexts[identity]
                for shown, identity in zip(plan.metrics, plan.identities, strict=True)
            },
            "admission": self._admission_view(admission),
        }
        # the additive advisory source-quality view
        # for MULTI-METRIC work — every retained metric associated with its own
        # identified fact/lookup dependencies through the executed plan and the
        # admitted graph (shared asset/report entries, one budget, one
        # assessment instant — plan 0013 §2). The shared reader is pure and
        # never fails or changes the governed result above. W1 fix3: the
        # period fact is the plan's mechanically CONSUMED fetch range (window
        # lookback precedes the display trim, so the display range would
        # mislabel material lookback evidence as inapplicable), and period
        # correspondence is only assessed for a report whose period field is
        # one of the conformed time dimension's native member fields.
        result["data_signals"] = data_signals_pinned(
            self._context_snapshot,
            self._plan_table_dependencies(graph, plan),
            requested_period=_plan_requested_period(plan.fetch_bounds),
            period_fields=self._conformed_time_fields(graph, plan.time_dimension),
            budget_enabled=self._limits["quality_view_budget_enabled"],
        )
        # completeness metadata + full-envelope
        # accounting + the selected transport's actual-representation preflight.
        result["result"] = query_results.completeness(len(bounded.rows))
        query_results.account_rows(self._limits, result, bounded.rows)
        query_results.finalize_response(self._limits, result, response_measure=self._measure)
        if budget.expired():  # the last check before return
            raise query_results.deadline_refusal(budget.seconds)
        return result

    @staticmethod
    def _conformed_time_fields(graph: SemanticGraph, time_dimension: str | None) -> set[str]:
        """The native member field names of the request's conformed primary
        business time: the fields the time range
        predicates on each fact — the cheap mechanical correspondence for a
        report's declared evidence-period field. No time request (or no such
        edge) yields an empty set: period correspondence stays unknown, never
        an unproven inapplicable."""
        if time_dimension is None:
            return set()
        return {
            field
            for edge in graph.conformed_dimensions
            if edge.name == time_dimension
            for _dataset, field in edge.members
        }

    async def query_detail(self, request: dict) -> dict:
        """Governed detail projection (issue #30 over issue #28): one declared
        root dataset's fields — its own directly, others only through proven
        many_to_one/one_to_one lookup paths — with no aggregates and no
        fan-out, over the ADMITTED served graph, behind the same admission,
        single-statement, and EXPLAIN bind gauntlet."""
        self._refuse_unsupported("query_detail")
        graph, admission = self._admitted()
        # stage 3 static dependency resolution over
        # the admitted graph's proven edges, then the stage-4 complete
        # Context/enforcement/budget preflight — an integrated Bound Release
        # consumes its exact physical lookup tables with full published
        # views before ANY planner, live audit, bind or SELECT work.
        detail_context = None
        if self._context_snapshot is not None:
            resources = self._detail_static_resources(graph, request)
            if resources is not None:
                # detail.path_proof's actual target is the request's own
                # statically resolved root + proven lookup path
                detail_context = self._input_context_preflight(
                    "query_detail", resources, check_targets={"detail.path_proof": set(resources)}
                )
        self._refuse_skipped(_compiled(lambda: plan_detail(graph, request).sql))
        budget = self._claim_operation_budget()
        with self._phase(budget):
            plan = plan_detail(graph, request, self.con)
            assert_single_statement(plan.sql)
            self._execution.bind(plan.sql)
            bounded = self._collect(plan.sql, budget)
        if budget.expired():  # no complete answer after expiry
            raise query_results.deadline_refusal(budget.seconds)
        result = {
            "dataset": plan.dataset,
            "fields": [field.name for field in plan.fields],
            "columns": bounded.columns,
            "rows": bounded.rows,
            "sql": plan.sql,
            "plan": {
                "fields": [
                    {"name": field.name, "dataset": field.dataset, "path": list(field.path)}
                    for field in plan.fields
                ],
                "joins": list(plan.joins),
                "audits": [
                    {"name": audit.name, "outcome": audit.outcome, "detail": audit.detail}
                    for audit in plan.audits
                ],
                "relationship_audit": plan.relationship_audit,
            },
            "governed": True,
            "admission": self._admission_view(admission),
        }
        if detail_context is not None:  # additive, integrated mode only
            result["input_context"] = detail_context
        # completeness metadata + full-envelope
        # accounting + the selected transport's actual-representation preflight.
        result["result"] = query_results.completeness(len(bounded.rows))
        query_results.account_rows(self._limits, result, bounded.rows)
        query_results.finalize_response(self._limits, result, response_measure=self._measure)
        if budget.expired():  # the last check before return
            raise query_results.deadline_refusal(budget.seconds)
        return result

    async def query_records(self, request: dict) -> dict:
        raise query_results.operation_removed("query_records")

    def _metric_ceiling(self) -> int | None:
        """The requested-top-N ceiling only when the operator enabled it."""
        return MAX_LIMIT if self._limits["top_n_budget_enabled"] else None

    async def save_example(self, submission: dict) -> dict:
        """Source-free delegation: Example authoring rides the
        discovery session — the source builder is never constructed for it."""
        return super().save_example(submission)

    async def search_examples(
        self,
        query: str,
        limit: int = 10,
        include_history: bool = False,
        include_sql: bool = False,
    ) -> list[dict]:
        self._discard_request_budget()
        return await super().search_examples(
            query, limit=limit, include_history=include_history, include_sql=include_sql
        )

    async def define_metric(self, definition: dict) -> dict:
        raise query_results.operation_removed("define_metric")

    async def search_context(self, query: str, limit: int = 10) -> list[dict]:
        self._discard_request_budget()
        return await super().search_context(query, limit=limit)

    async def resolve_term(self, request: str | dict, *, part: int = 1) -> dict:
        self._discard_request_budget()
        return await super().resolve_term(request, part=part)

    async def list_context_pages(self) -> list[dict]:
        self._discard_request_budget()
        return await super().list_context_pages()

    async def read_context_page(self, path: str) -> dict:
        self._discard_request_budget()
        return await super().read_context_page(path)


class QueryRuntime:
    """Public query factory; governed runtimes can only come from Git admission."""

    def __new__(cls, *args, **kwargs):
        raise TypeError("QueryRuntime is a project factory; use QueryRuntime.open_project(project)")

    @classmethod
    def sql(
        cls,
        project: str | Path,
        query: str,
        *,
        admission_record: dict | None = None,
        authorize_table=None,
        authorize_path=None,
        response_measure=None,
    ) -> dict:
        """Guard a caller SELECT before binding it on a request-owned locked session.
        ``authorize_path(path, source)`` sees each folded qualified path and its served
        source before any source opens; ``authorize_table`` sees exact table references."""
        from ariadne import run_log

        with run_log.capture(project, "sql") as run:
            return run.finish(
                cls._sql(
                    project,
                    query,
                    admission_record,
                    authorize_table,
                    authorize_path,
                    response_measure,
                    run,
                )
            )

    @staticmethod
    def _sql(
        project, query, admission_record, authorize_table, authorize_path, response_measure, run
    ):
        from ariadne import adhoc_sql, lumio_context, sources

        root = Path(project).resolve()
        limits = query_results.load_host_query_limits(root)
        budget = query_deadline(limits)
        try:
            text, tree = adhoc_sql.parse(query, budget)
            proposals.refuse_unsupported_project(root)
            try:
                if admission_record is None:
                    record, snapshot = admission.resolve_admission(root)
                else:
                    if Path(admission_record["project"]).resolve() != root:
                        raise ValueError("admission record does not pin this project")
                    record, snapshot = admission.validate_admission_record(root, admission_record)
                run.served_revision = record["commit"]
                manifest = record.get("bound_release") or {}
                if manifest.get("support_revision") != 5:
                    raise ValueError("sql requires a served support revision 5 release")
                metadata = lumio_context.verify_release(record, snapshot)
            except lumio_context.ServedMetadataUnavailable:
                raise QueryResultError(
                    "metadata_unavailable", "required served metadata is unavailable"
                ) from None
            registry = (
                admission.approved_registry(record) if record.get("sources") else Registry([])
            )
            declared = {}
            for src in registry.sources:
                if src.type in sources.ATTACH_TYPES:
                    declared[(adhoc_sql.ident(src.name), 3)] = src
                else:
                    table = sources.file_view_table(src)
                    path = tuple(map(adhoc_sql.ident, adhoc_sql.table_path(table)))
                    declared[path] = src
            paths = adhoc_sql.physical_paths(tree)
            names = set()
            for path in sorted(paths):
                key = (path[0], 3) if len(path) == 3 else path
                if (src := declared.get(key)) is None:
                    raise QueryResultError("relation_not_served", "SQL relation is not served")
                names.add(src.name)
                if authorize_path is not None:
                    authorize_path(path, src.name)
                if len(path) == 2 and authorize_table is not None:
                    authorize_table(adhoc_sql.table_ref(sources.file_view_table(src)))
            skipped = admission.binding_states(record, names)
            if skipped:
                raise ValueError(next(iter(skipped.values()))[1])
            registry = replace(
                registry, sources=[src for src in registry.sources if src.name in names]
            )
            reachable = adhoc_sql.reachable_paths(tree)
            tables: list[dict] = []
            policies: list[dict] = []

            def authorize(con, catalog):
                resolved = adhoc_sql.resolve_paths(paths, catalog)
                refs = [adhoc_sql.table_ref(table) for table in resolved.values()]
                if authorize_table is not None:
                    for ref in sorted(refs, key=lambda ref: ref["resource"]):
                        authorize_table(ref)
                tables[:] = sorted(
                    (adhoc_sql.table_ref(resolved[path]) for path in reachable),
                    key=lambda ref: ref["resource"],
                )
                run.relations = [table["name"] for table in tables]
                policies[:] = lumio_context.sql_policy_view(record, metadata, tables)
                adhoc_sql.check_functions(con, tree)

            try:
                execution = DuckDBExecution(registry, budget=budget, sql_authorize=authorize)
            except duckdb.Error:
                if budget.expired():
                    raise DeadlineExhausted() from None
                raise QueryResultError(
                    "relation_not_served", "SQL relation is not served"
                ) from None
            try:
                with budget.guard(execution.con):
                    authorize(execution.con, execution.catalog)
                    resolved = adhoc_sql.resolve_paths(paths, execution.catalog)
                    adhoc_sql.check_date_scope(tree, resolved, con=execution.con)
                    if any(node.get("type") == "JOIN" for node in adhoc_sql.walk(tree)):
                        # Bare aggregate operands need their side's columns for fanout.
                        joined = adhoc_sql.with_columns(
                            {path: resolved[path] for path in reachable}, execution.con
                        )
                        resolved = {**resolved, **joined}
                collected = execution.fetch_bounded(text, limits, budget, checked_select=True)
            finally:
                execution.close()
            if collected.row_overflow:
                max_rows = limits["max_rows"]
                raise query_results.row_limit_refusal(max_rows, max_rows + 1)
            if collected.cell_overflow:
                raise query_results.cell_limit_refusal(
                    limits["cell_bytes"], collected.cell_overflow
                )
            warnings = [
                {"code": "policy_unknown", "tables": [table["name"]], "relationship": None}
                for table, policy in zip(tables, policies, strict=True)
                if policy["policy_applicability"] == "unknown"
            ]
            semantic = snapshot / "semantic_layer"
            graph = load_graph(semantic) if (semantic / "models").is_dir() else None
            warnings.extend(
                adhoc_sql.join_warnings(
                    tree,
                    graph,
                    record["validation"]["report"]["sql_dataset_lineage"],
                    {path: resolved[path] for path in reachable},
                )
            )
            result = {
                "governed": False,
                "served_revision": record["commit"],
                "columns": collected.columns,
                "rows": collected.rows,
                "tables": tables,
                "policies": policies,
                "warnings": warnings,
                "result": query_results.completeness(len(collected.rows)),
            }
            query_results.account_rows(limits, result, collected.rows)
            query_results.finalize_response(limits, result, response_measure=response_measure)
            run.tree, run.resolved = tree, resolved
            return result
        except DeadlineExhausted:
            raise query_results.deadline_refusal(budget.seconds) from None
        except duckdb.Error:
            raise QueryResultError("sql_unsupported", "SQL could not be bound or run") from None

    @classmethod
    def open_project(
        cls,
        project: str | Path,
        *,
        deadline_budget: DeadlineBudget | NoDeadline | None = None,
        discovery: _DiscoverySession | None = None,
        admission_record: dict | None = None,
    ) -> _QueryRuntimeSession:
        root = Path(project).resolve()
        # a retired standalone-format project refuses in the
        # shared project-open path with fresh-setup guidance — never converted,
        # reset, or served from its retired pages.
        proposals.refuse_unsupported_project(root)
        if admission_record is not None:
            if discovery is not None:
                raise ValueError(
                    "discovery and an explicit admission record are mutually exclusive"
                )
            if Path(admission_record["project"]).resolve() != root:
                raise ValueError("admission record does not pin this project")
            record, snapshot = admission.validate_admission_record(root, admission_record)
        elif discovery is None:
            record, snapshot = admission.resolve_admission(root)
        else:
            if discovery._project != root or discovery._managed is None:
                raise ValueError("discovery does not pin an admission for this project")
            discovery._recheck_pinned()
            record, snapshot = discovery._managed, discovery.context_dir.parent
        # #205: a source whose binding is unresolvable or differs from the admitted
        # one is left out of the registry; every other source opens eagerly
        skipped = {name: msg for name, (_state, msg) in admission.binding_states(record).items()}
        registry = admission.approved_registry(record)
        registry = replace(registry, sources=[s for s in registry.sources if s.name not in skipped])
        return _QueryRuntimeSession(
            snapshot / "semantic_layer",
            snapshot / "context_layer",
            None,
            registry=registry,
            admission_record=record,
            skipped_sources=skipped,
            project_root=root,
            query_limits=query_results.load_host_query_limits(root),
            deadline_budget=deadline_budget,
        )


class DeferredQueryRuntime:
    """Adapter session: discovery is artifact-only; other tools open execution on demand."""

    def __init__(
        self,
        factory: Callable[[], _QueryRuntimeSession],
        discovery: _DiscoverySession | Callable[[], _DiscoverySession],
    ):
        self._factory = factory
        self._discovery = discovery
        self._runtime: _QueryRuntimeSession | None = None

    def runtime(self) -> _QueryRuntimeSession:
        if self._runtime is None:
            self._runtime = self._factory()
        return self._runtime

    @property
    def discovery(self) -> _DiscoverySession:
        if callable(self._discovery):
            discovery = self._discovery()
            if discovery._managed is not None:
                self._discovery = discovery
            return discovery
        return self._discovery

    @property
    def _qualified(self) -> bool:
        return self.discovery._qualified

    async def discover(self, query: str, limit: int = 5) -> dict:
        return await self.discovery.discover(query, limit=limit)

    async def list_metrics(self):
        if self.discovery._context_snapshot is not None:
            return await self.discovery.list_metrics()
        return await self.runtime().list_metrics()

    def __getattr__(self, name):
        if self.discovery._context_snapshot is not None and name in {
            "search_context",
            "resolve_term",
            "list_context_pages",
            "read_context_page",
            "search_examples",
        }:
            return getattr(self.discovery, name)
        self.discovery._refuse_unsupported(name)
        return getattr(self.runtime(), name)

    def close(self) -> None:
        if self._runtime is not None:
            self._runtime.close()


def _compiled(compile_: Callable[[], str]) -> tuple[str, ...]:
    """The compile-only statement, or none when compiling refuses (the live
    planner then raises that refusal unchanged)."""
    try:
        return (compile_(),)
    except Exception:
        return ()


def _sources_read(sql: str, names: set[str]) -> set[str]:
    """The ``names`` one compiled statement reads, by PHYSICAL identity: each
    relation's catalog, or its schema when it has none (file views live in schema
    ``<source>``) — the authoring gate's rule; a schema merely sharing another
    source's name never counts for that source."""
    return {
        owner
        for table in sqlglot.parse_one(sql, dialect="duckdb").find_all(exp.Table)
        if (owner := (table.catalog or table.db).lower()) in names
    }


def _scope_physical_read_refs(fragment: str) -> list[str | None]:
    """The COMPLETE physical table reads of one normalized SQL fragment
    (Q1/#84 review F1, spec0032 §3/§10.5 stage 3) through the installed
    SQLGlot Scope's own physical origins — no second parser, no shallow name
    collection: ``scope.sources`` resolves every referenced name to its
    physical ``exp.Table`` or its nested CTE/derived ``Scope`` (a nested
    scope's own reads are recursed, never conflated with a table name);
    ``scope.references`` includes the SEMI/ANTI right-hand tables that
    ``selected_sources`` deliberately drops; and scalar/predicate subqueries
    are reached through their own scopes. Returns qualified dotted names —
    identity resolution against the built catalog stays with the caller.
    ``[None]`` for an unparseable fragment (the caller owns that refusal)."""
    try:
        root = build_scope(sqlglot.parse_one(fragment.strip()))
    except Exception:
        return [None]
    refs: list[str | None] = []

    def visit(scope: Scope) -> None:
        for name, _node in scope.references:
            source = scope.sources.get(name)
            if isinstance(source, exp.Table):
                refs.append(".".join(part.name for part in source.parts))
            elif isinstance(source, Scope):  # a CTE/derived body: recurse
                visit(source)
        for subquery in scope.subqueries:  # scalar/predicate subquery reads
            nested = build_scope(subquery)
            if nested is not None:
                visit(nested)

    if root is not None:
        visit(root)
    return refs or [None]


def _qualified_source_refs(source: object) -> list[str | None]:
    """The QUALIFIED PHYSICAL table references of one dataset source (spec
    0013 §4, issues #53/#54): a bare dotted identifier path is itself; a
    SELECT is resolved with the installed SQLGlot's scope-aware parsing — a
    CTE or derived-table alias is resolved THROUGH its own subquery scope to
    the physical tables it reads, never reported as a table itself, and a
    same-named CTE never shadows or borrows a physical table's identity.
    Predicate/scalar subqueries (EXISTS/IN/comparisons) are physical reads
    too — their scopes are reached and collected recursively (W1 fix1: the
    Q1 base caught these; dropping them silently lost a real dependency's
    evidence). A reference with no resolvable physical table at all (an
    unqualified name, a tableless expression) and an absent or unparseable
    source yield ``None`` — unknown dependency identity, never a
    stripped-name guess; the compile gate owns the real error for anything
    the renderer rejects."""
    if not isinstance(source, str) or not source.strip():
        return [None]
    text = source.strip()
    if _IDENTIFIER_PATH_RE.fullmatch(text):
        return [text]

    def collect(node: Scope) -> list[str | None]:
        refs: list[str | None] = []
        for _alias, entry in node.selected_sources.items():
            table, origin = entry
            if isinstance(origin, Scope):  # a CTE/derived alias: resolve through
                refs.extend(collect(origin))
            else:
                assert isinstance(table, exp.Table)
                refs.append(".".join(part.name for part in table.parts))
        for subquery in node.subqueries:  # predicate/scalar subquery reads
            subquery_scope = build_scope(subquery)
            if subquery_scope is not None:
                refs.extend(collect(subquery_scope))
        return refs

    try:
        root = build_scope(sqlglot.parse_one(text))
        refs = collect(root) if root is not None else []
    except Exception:  # unparseable/unscopable: unknown identity, never a guess
        return [None]
    return refs or [None]


def _requested_period(
    raw: object, *, inclusive_end: bool
) -> tuple[datetime | None, datetime | None] | None:
    """The requested query period as aware instants — the runtime's own
    mechanical fact for the period-correspondence assessment of issue #54
    (spec 0013 §3/§4). Date bounds anchor at UTC midnight (the request's own
    dates carry no timezone); an inclusive end (get_metric's render contract:
    ``>= start AND <= end``) becomes the following day's exclusive bound,
    while query_metrics' half-open ``[start, end)`` time range maps directly.
    A missing or unparseable bound stays ``None`` (unbounded — no
    contradiction can be established on that side), and a request with no
    bounds at all yields ``None`` so the assessment cannot invent one."""
    if not isinstance(raw, dict):
        return None

    def bound(key: str, *, day_after: bool = False) -> datetime | None:
        value = raw.get(key)
        if isinstance(value, datetime):
            if value.tzinfo is None:
                return None  # naive: no unambiguous mechanical instant
            return value + timedelta(days=1) if day_after else value
        if isinstance(value, date):
            day = value + timedelta(days=1) if day_after else value
            return datetime(day.year, day.month, day.day, tzinfo=UTC)
        if isinstance(value, str):
            try:
                day = date.fromisoformat(value)
            except ValueError:
                return None
            day = day + timedelta(days=1) if day_after else day
            return datetime(day.year, day.month, day.day, tzinfo=UTC)
        return None

    start = bound("start")
    end = bound("end", day_after=inclusive_end)
    return None if start is None and end is None else (start, end)


def _plan_requested_period(
    fetch_bounds: tuple[date | None, date | None] | None,
) -> tuple[datetime | None, datetime | None] | None:
    """The CONSUMED query period of an executed multi-fact plan as aware
    instants: the planner's fetch bounds — the half-open
    NATIVE fetch range that already includes any window lookback extension
    and precedes the display trim — mapped at UTC midnight like every other
    runtime period fact. ``None`` (no time request) or fully unbounded
    bounds yield ``None``; one-sided bounds keep their ``None`` side."""
    if fetch_bounds is None:
        return None
    start_day, end_day = fetch_bounds

    def instant(day: date | None) -> datetime | None:
        if day is None:
            return None
        return datetime(day.year, day.month, day.day, tzinfo=UTC)

    start, end = instant(start_day), instant(end_day)
    return None if start is None and end is None else (start, end)
