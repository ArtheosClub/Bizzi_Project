# ADR-0035: Bounded Task journey API and Task read

- Status: Accepted
- Date: 2026-12-04
- Deciders: Project Owner, Р-156–Р-159 and Р-160–Р-161, packets BD and BE
- Governance level: L3 / class 2 architecture

## Context

Gate D option B needs an operator-observable synthetic WP02 path from intake through a human Decision. WP29 and WP32 supply the acceptance scenario. The existing synthetic start, Result and Review chain and Decision writer already own their effects.

## Decision

- B-A1. Mount the journey router only in bounded `create_application(policy)` under `local_test` and `ci_test`. Handlers validate and delegate to service-owned transactions. Intake keeps its own ADR-0017 P4 exception. The default verifier denies; the default application serves health.
- B-A2. `POST /tasks/{task_id}/runs` delegates to existing `start_and_execute` with the required `Idempotency-Key`. It exposes the closed reply and replay subset.
- B-A3. `POST /tasks/{task_id}/decisions` delegates to `decide_for_token`. The entry resolves owner and token in a separately closed read-only transaction and derives the effect. The existing writer revalidates the bound owner and exact `decision.record` and `task.record_outcome` operations under its locks. The writer does not verify claims again or repeat membership cardinality.
- B-A4. Grant `task.read` to the persisted single-membership owner of the actual Task Workspace. Resolve authority and read lineage in one read-only REPEATABLE READ transaction. Revocation committed after the snapshot is visible on the next read. The response has closed lineage fields, a cap of 50 attempts and 200 Events, and no audit or writes.
- B-A5. Use the ADR-0012 envelope, token validation before mutation input validation, and uniform 404 for fresh denied access. Start key state may return 409 without confirming target existence. A successful replay requires the exact bound Task and a scoped durable read. Unknown or absent Decision disposition and an oversized Task view return typed 503 without a retry claim.

## Consequences

The synthetic evidence can show scope, replay, Review and human lineage through one client. Reads require a coherent multi-query snapshot, and a response beyond either completeness cap is refused in full. Identity, provider activation, UI and a second approver role require separate admission. J4.8 enumerates ten existing guarded reader pairs while enforcing the direct Session guard at each new B reader.

## Alternatives considered

A router-owned write transaction would extend the intake-only exception. A workspace-filter-only read would omit the explicit owner operation. Unconditionally translating scoped 409 to 404 would require an extra Task lookup and change the approved key contract.

## References

- [ADR-0003](0003-controller-service-repository-layering.md)
- [ADR-0012](0012-wp22-api-contract-request-id-envelope-pagination-invariants.md)
- [ADR-0017](0017-wp23-synthetic-endpoint-transaction-exception.md)
- [ADR-0030](0030-bounded-human-decision-and-task-outcome.md)
- [MVP Work Package Plan, A-55](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)
