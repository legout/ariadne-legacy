---
status: accepted
---

# ADR-0030: Hosts are not governed; product work budgets and the disclosure guard are off by default

Accepted (owner, 2026-11-30)

## Context

A host is the agent program the user runs; it is not the Ariadne project whose operator controls source access, nor the machine running Workspace. In #258 the Pi spike found no pre-send input-token count; neither a byte approximation nor a host budget was approved, and #265 closed unmerged. The #276 audit found a different mechanism in the shipped Pi extension: it can block disclosure of workspace material, including retained history, to a model outside an allowlist. The #276 inventory also found ceilings on legitimate work inside the products themselves, from SQL execution to the amount of Evidence returned. These differ from limits that safely decode an upload, determine who may see a page or define a record that both products can read.

## Decision

Terms (from the #276 inventory):
- **Host:** the user's agent program, including Pi, Claude Code, Codex, Hermes or another MCP client.
- **Work budget (i):** a limit on the amount of legitimate product work or output, including elapsed service time.
- **Safety bound (ii):** an untrusted-input or failure-containment guard.
- **Authorisation/scope rule (iii):** a permission or scope rule, including the validity of the authority for an action.
- **Format limit (iv):** a format, operation or client contract, including cross-product representation limits and the scope a caller actually requested; not every such contract is imposed by an external standard.

1. Neither product restricts or assumes responsibility for a host: no host-side budget, host qualification as a condition of use, or host-specific rule.
2. The optional Pi extension's disclosure guard is off by default and checks the model allowlist only when an administrator explicitly enables enforcement.
3. All class (i) budgets for the products’ own work, including shipped limits and G1, are off unless an administrator explicitly enables them: off means no budget counters, deadline or quantity/time-based `budget_exhausted`; G1 stores only request facts (version, visibility, outcome and the identity/pins needed to resume that request). An omitted count keeps its documented default; an explicit larger count is honoured when the budget is off.
4. Classes (ii), (iii) and (iv) remain in force regardless of budget or disclosure mode.
5. There is no existing-deployment migration (owner: not in production anywhere).

## Consequences

Neither product promises a ceiling on the total cost or time of an agent's answer, even when its own executor has limits. To limit product work an administrator must enable the relevant group in trusted product configuration; to limit onward model disclosure in Pi they must separately enable the guard and configure the exact permitted models. Without the guard a legitimate read, or retained or derived history alone, may reach an unchecked model; read permission is not recipient approval. Without a work budget a legitimate request may run longer, return more private-but-authorized data or exhaust resources; transport, provider and OS limits may still intervene. Explicit selection, reviewed writes, credential separation, safe parsing, supported types, truthful coverage and complete-or-refuse semantics do not change. A named client journey demonstrates that journey, not universal support or an eligibility test. No CI-pin change, private/live grant, rollout or migration follows.

The S3 location cache and the distiller's two transient retries are not work budgets and have no switch: the cache stays bounded and evicting, with its default retention raised from 256 MiB to 2,560 MiB (owner, 2026-11-30); the distiller keeps its two automatic retries for transient provider failures.

## Scoped amendments

- Shared ADR-0028, Decision: reference-client and disclosure-policy scope only, not membership, private HTTPS or human review.
- Lumio ADR-0033, Decision (host orchestration, planning, Evidence Bundles and Entity encoding) and Consequences: replace joint host/service enforcement and qualification with optional service-only budgets and evidence for the reference journey.
- Lumio ADR-0011 (traversal), 0021 (graph traversal), 0028 (Consequences: shared traversal owner), 0031 (first external-agent journey) and 0032 (Decision and alternatives/consequences): scope examples to their clients, numerical work ceilings to enabled product policy. Preserve graph semantics, source handoff, review and retention.
- Ariadne ADR-0019, Result boundary and Scoped consequences, and the Query/inspection cross-references in ADR-0016 and ADR-0025: numerical ceilings and the SQL clock are optional; compiler, source and type authority, evidence validity, complete results and the later Git-only retirement of automatic staging are unchanged.
