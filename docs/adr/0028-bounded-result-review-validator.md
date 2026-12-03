# ADR-0028 — Bounded synthetic Result validator and exact grant

- Status: Accepted
- Date: 2026-12-03
- Deciders: Project Owner, Р-99, Р-100 and Р-103 (AO, Q-295 RECORDING VERIFIED)
- Governance level: L3 / class 2

## Context

B3-9 requires validation before human approval. The AO scope approves a synthetic structural validator in slice 3a. The WP28 recorder's `recorded` response can represent several paths with different commit evidence.

## Decision

ADW-05 and ADW-02/G01 realize ν as `platform_review_validator` with origin `trusted_review_validator` and authority basis `adw05_b3_9`. Its requester is a fresh review invocation distinct from dispatch and recording. The trusted Workspace is derived from the exact persisted Result. ν is a separate principal outside α and has no human membership, agent identity, registry, or β role.

Issue one private, process-local witness only after an acknowledged fresh Result insert commits and the transaction exits. It binds Result, Workspace and persisted recording invocation. The Review writer consumes it once. The existing synthetic business-session policy and database destination are checked before any SQL, also in the resolver. The synthetic selector is checked independently. The fifth deny-by-default operation `result.review` is enforced by AuthorizationService under this bounded ADR-0006 disposition. Full WP17 must re-check it.

The separate Review transaction and exact state table follow AO rev3. A named unique insert conflict or ambiguous Review commit permits only scoped read-only resolution. Recovery of a missing Review is deferred under D-28.

## Consequences

Replay and a matching Result found after an ambiguous Result commit preserve their returned Result ID and issue no Review witness. Already persisted Results and the S4d read remain unchanged. The new synthetic outcome checks structure and the approval flag. Human approval remains a separate governed act.

## Alternatives considered

- Give α review authority. B3-9 requires the validator to be outside α.
- Trigger from the Result ID or public `recorded` state. Neither distinguishes confirmed fresh commit from replay or resolution.

## References

- [ADW-05](../../00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md)
- [ADR-0006](0006-authorization-model-mvp.md)
- [ADR-0025 Result addendum](0025-addendum-wp28-result-grant.md)
- [WP plan and owner approval](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)
