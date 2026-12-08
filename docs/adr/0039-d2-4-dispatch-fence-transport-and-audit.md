# ADR-0039 — D2-4 durable dispatch fence, stdlib transport and dispatch audit placement

**Status** Accepted

**Date** 2026-12-08

**Deciders** Project Owner, Р-230–Р-232 and Р-235

**Governance level** L3, Class 2

## Context

D2-1 admits one aggregate UTC-month spend ledger, and D2-3 admits an offline provider adapter without a sender. A provider call can be charged even when the caller never sees the reply. A reservation alone cannot show whether bytes may have reached the provider. The existing `mark_pending` ledger change does not refuse a second unresolved marker, so two attempts could each believe they were the only possible send. The offline adapter has no transport whose end-to-end deadline has been proved.

## Decision

Record the eligibility-spending transition of each attempt in a Workspace-scoped `provider_dispatch_fences` row keyed by RuntimeSession. Bind the row to its Workspace through a composite key on `runtime_sessions(id, workspace_id)`. A fence stores immutable identity, request digests, size and the pinned selector. It stores only allowlisted bounded outcome facts. It never stores request or response content, headers or a key. A fence is evidence and never a resumable send credential. Its phase moves only forward, from `armed` to `replied`, `failed_before_write` or `uncertain`, under an expected-version predicate.

`provider_dispatch_service` is the sole transaction owner (ADR-0003). It uses fresh READ COMMITTED transactions and one lock order: `mvp_p1` advisory lock, month, reservation, Workspace-scoped RuntimeSession NOWAIT, the bound immutable start, then the fence. S1 reserves in its own transaction. S2 newly marks the exact unmarked reservation, revalidates the start and pins, inserts the fence and writes audit in one commit. S2 refuses any frozen month, any existing pending marker and any prior fence. S3 egress runs outside every database transaction. Only the uninterrupted originator of a fresh committed start, a fresh committed reservation and the acknowledged fresh S2 commit can consume the private continuation once. The later exact scope must serialize phase, version and binding changes against the same RuntimeSession lock and prevent conflicts while the continuation could still send. It must linearize local grant invalidation at the first-write gate without holding a database transaction during transport. Invalidation that wins the gate forbids the write. Invalidation after the gate preserves possible-send exposure and closes future admission. Recovery requires proof that the sender can no longer write. The live path remains disabled until this contract is proved and separately authorized. S4 records the outcome in a new transaction. An attributable charge settles against the original reservation together with the fence outcome. Without attributable charge, the full marked reservation remains. Silence, an ambiguous commit, a replay or a restart never permits a send or implies no charge. Marker release without attributable charge, R1/R2 recovery and WP27 disposition each require their own Class 2 decision.

A proved profile breach durably freezes the original UTC month, including when a proved charge is below the 100,000 µUSD reservation. For an attributable charge, commit settlement, the fence outcome, audit and any new freeze together. When attribution is unknown, record the proved breach and retain the full marked reservation. A newly latched breach uses `frozen_reason = 'profile_breach'`. A simultaneous proved overrun takes precedence as `proven_overrun`, with breach evidence retained in audit. Preserve any earlier freeze reason and time (Р-200, Р-232).

Transport is T-B: the Python standard library, for one fixed HTTPS endpoint. It verifies trust only from explicit CA bytes and uses no inherited proxy or environment overrides. It does not redirect, retry or reuse connections. Framing and size are bounded, and one monotonic 120-second deadline covers DNS through cleanup. The possible-send boundary is crossed before the first operation that can write HTTP request bytes. After that boundary, any failure is `uncertain`. Transport stays unreachable pending end-to-end deadline proof and a proved custody contract for the exact runner, plus separate exact grants for production trust, live resolution and first use.

Select A-1 for audit placement (Р-235). Reuse the RuntimeSession audit subject. Add the service-only actions `runtime_session.dispatch_armed`, `runtime_session.dispatch_outcome_recorded` and `runtime_session.dispatch_profile_breach`. Admit them only for the fixture principal `platform_dispatch_fixture`, origin `trusted_dispatch_fixture` and basis `d2_4b_fixture`, through an explicit service-attribution CHECK amendment and one named operation check. The ordinary RuntimeSession action set is unchanged. `AuditService` remains the sole audit repository caller and writes each dispatch audit in its mutation transaction (ADR-0005). The fixture principal cannot confer send authority. It has no deployed caller.

## Consequences

At most one unresolved marked attempt can exist across `mvp_p1`, and every possible send leaves durable exposure and audit. After a crash following S2, preserve any committed settlement and freeze. An unresolved marked reservation retains its full exposure in the original month until attributable charge is settled or a separately approved reconciliation establishes the permitted disposition. The fence migration refuses a downgrade that would lose fence, dispatch audit or profile-breach evidence. Each of the following needs its own exact grant:

- implementation;
- the S2-to-write invalidation gate and the live continuation (D2-4c);
- a production principal;
- key custody, the allowlist and live resolution;
- the first provider call.

## Alternatives considered

Keeping only the reservation marker cannot distinguish possible send from no send. Holding a database transaction across egress would tie locks to provider latency. T-A (`httpx`) would add a product dependency with the same deadline obligations. A-2, a separate dispatch audit subject or table, would need its own reviewed scope.

## References

- [Service-owned transactions](0003-controller-service-repository-layering.md)
- [Workspace scoping](0004-workspace-scoped-multi-tenancy.md)
- [Audit inside transactions](0005-audit-first-mutations.md)
- [D2-1 Provider and Model catalog exception](0036-d2-p1-provider-model-catalog-exception.md)
- Owner packets CB and CC, D2-4 architecture rev2 §2, D2-4a rev2 §2 and D2-4b rev3 §2
