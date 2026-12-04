---
status: proposed
supersedes: ADR-0005, ADR-0019
---

# ADR-0030: Guarded ad-hoc SQL over a supported subset

Proposed with [spec 0040 r4](../../../../project/specs/2026-11-22-0040-one-cli-simple-governance.md)
§4 and [plan 0040-B2](../../../../project/plans/2026-11-22-0040-b2-guarded-sql-context-run-log.md)
(#338). Text for owner review; it is not accepted until the owner says so. This is the
Ariadne ADR-0030, distinct from the shared
[ADR-0030](../../../../project/adr/0030-hosts-and-product-work-budgets.md).

## Decision

1. **Raw SQL is allowed, governance is not implied.** Agents answer questions that no
   metric matches with one caller-written read-only `SELECT` (`ariadne sql`, MCP `sql`,
   Workspace `query_data` operation `sql`). The answer is always `governed:false`.
   `define_metric` and `query_records` are removed in `support_revision` 5 and report
   `operation_removed`; they never reroute silently.
2. **Containment is the guard, not the lock.** Exactly one statement of type `SELECT`;
   a walk over DuckDB's serialized tree with a positive node allow-list; every relation
   an explicitly qualified served identity or a lexically visible CTE; every called name
   on the approved list **and** resolved to DuckDB's internal `system` function. Table
   functions, macros other than four system macros, and unknown names refuse. The
   locked served connection is defense in depth only.
3. **Disclose, do not enforce.** Each table read lists the Policies bound to the datasets
   that use it as advisory; differing candidates give `policy_applicability: unknown` with
   all candidates. Fan-out, undeclared joins and unknown grain return rows with warnings.
   Enabled caps refuse whole.
4. **Workspace `sql` needs an explicitly reviewed table.** The caller's exact
   complete-source-set grant plus one human-reviewed canonical table resource; anything
   else refuses `data_grant_missing`. The grant and the reviewed table's source are
   checked before any source is attached or opened. For an attached source, the
   exact-table check runs after a catalog lookup on that already-granted source,
   but before the statement binds or reads any user row.
5. **Revision 5 is an explicit upgrade.** It amends spec 0032's operation table; older
   releases keep their recorded operations but stop serving on a new build identity until
   the normal draft → validate → approve upgrade. A binding that names a removed operation
   refuses by name.
6. **Saved queries (candidate S).** Private saved queries are runtime state, a bounded
   exception to ADR-0024's "explicit persistence goes through authoring edits"; shared
   saved queries follow ADR-0024 through the draft and `approve`.
7. **Admission carries the SQL lineage.** Revision-5 admission records every dataset's
   reviewed table lineage and readable Table coverage, so `sql` can disclose Policies
   without opening a source; unavailable mandatory metadata refuses
   `metadata_unavailable` without hidden names. A dataset is identified by its OSI
   model and dataset name (`osi-dataset:…`), not by a collection Dataset Overview; its
   Policies are candidates for each table in its lineage, never direct table bindings
   or data-read authority. An incomplete lineage, a stale or duplicate anchor or an
   unclassified closure member blocks the whole admission.

## Considered options

- **Keep `define_metric` and `query_records`.** Rejected: they cover neither joins over
  raw tables nor arbitrary record shapes, and their compile gate never contained the
  SELECT source (the reported containment defect).
- **Rely on DuckDB `lock_down`.** Rejected: the probe showed G1/G3/G4/G5 open with the
  lock alone.
- **Refuse fan-out.** Rejected by the owner: warn instead.

## Consequences

- ADR-0005's compile-gate invariant and ADR-0019's separate record operation no longer
  describe the ad-hoc route; their history stays.
- The packaged skill teaches `context` then `sql`; the run log stores only normalized SQL.
