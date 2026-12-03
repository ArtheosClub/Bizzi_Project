# ADR-0030 — Bounded human Decision and Task outcome

- Status: Accepted
- Date: 2026-12-03
- Deciders: Project Owner, Р-107–Р-111 and Р-114 (AQ, Q-307 RECORDING VERIFIED)
- Governance level: L3 / class 2

## Context

The WP02 synthetic path has a persisted Result and separate Review. Р-97(a)
permits the current owner to decide, including on a run they requested. D06,
D07 and D08 assign the determination and Task effect to separate authorities.

## Decision

The trusted test-only request explicitly asks for both `decision.record` and
`task.record_outcome` with its exact effect. Each checks current human owner
authority through AuthorizationService. Admission precedes SQL. The writer
locks the advisory key, Workspace, User/Membership and Task in the start-path
order. It compares the owner with the persisted run requester. A reissued
membership cannot use an earlier Decision key.

The exact passing Review and Result form historical evidence. R8 concerns
the scoped request Enterprise Object. R10 records `approved_by` or
`issued_by`. The Task resolves through scoped Result lineage, and the
Task-owned record cites the Decision as evidence of its authority.

A-49 allocates the per-Task sequence under the shared lock. Only the latest
committed attempt can supply fresh authority, and it must be after the
latest outcome. Legacy starts with a NULL sequence fail closed for Decision.
A sequence collision rolls back in the start contract.

The Decision, its audit, Task effect and its audit commit together. Approval
completes, rejection cancels, and rework leaves phase active with a new
outcome record. Every history append validates a single connected chain.
Replay precedes fresh eligibility and returns the recorded phase. Ambiguity
uses an authorized, read-only REPEATABLE READ lookup without row locks.

## Consequences

The slice records the governed human act and Task outcome on synthetic input.
It preserves prior Results and Reviews. D-27 reopens on a second eligible
role or before non-test use. Later Events and real execution have separate
admission.

## Alternatives considered

- Require a different approver now. Р-97(a) instead admits the bounded
  single-owner policy.
- Separate transactions for the two effects. That would require a separately
  admitted pending-state and recovery contract.
- Complete on rejection. Р-111(a) selects cancellation.

## References

- [ADR-0006](0006-authorization-model-mvp.md)
- [ADR-0011](0011-task-phase-transition-graph.md)
- [D07](../../00_ARCHITECTURE/01_DOMAIN/D07_STATE_SEMANTICS.md)
- [WP plan and owner approval](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)
