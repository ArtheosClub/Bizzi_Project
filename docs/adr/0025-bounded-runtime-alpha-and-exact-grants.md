# ADR-0025 — Bounded runtime α and exact-operation grants

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- Purpose — Authorize the separately attributable runtime conclusion of one synthetic session.
- Why this exists — P1 records the human start. The runtime report has its own requester, effective Actor and commit authority.
- What it changes — Realizes ADW-02 α and admits the exact operations below before full WP17.
- Affected modules — ADW-02, ADW-03, AuthorizationService, synthetic runner and concluder.
- Affected Work Packages — WP17, WP21, WP27.
- Affected code — ServiceActorContext, policy and the internal execution service.

Status: Accepted
Date: 2026-12-02
Deciders: Project Owner, Р-70, Р-71, Р-82 and Р-83
Governance level: L3 / class 2

## Context

ADW-05 B3-4 and B3-7 admit a single MVP runtime service Actor with a bounded mutation ceiling. WP17 delivery is separate from exact-operation admission.

## Decision

`ServiceActorContext` is a distinct type built in the conclusion path from the persisted, guarded session. It carries `platform_runtime_alpha`, origin `trusted_runtime_runner`, basis `adw05_b3_7`, Workspace and runner invocation ID. The human start retains its attribution. The conclusion requester is the trusted runner invocation and the effective Actor is α.

AuthorizationService enforces the narrow runtime grants. `runtime_execution.run` requires the confirmed-start invocation and its process-local one-use capability, matched against the exact session, Workspace and persisted binding. `runtime_session.conclude` admits α on the bound running session and matching report. Read-only outcome replay belongs to the extended human S4d `runtime_session.replay_read` operation with current owner facts and a full start-key match. The original proposed standalone runner lookup is replaced by S4d under Р-82.

ADR-0006 continues to govern human owner authorization. These scoped grants confer no human membership, bootstrap fallback, reconciliation, or Result writer. Future full WP17 must re-check each grant. The WP graph remains unchanged.

## Consequences

Synthetic execution and audited conclusion can be verified without a new role. A lost execution can leave the Task slot occupied. Recovery and the target β model require separate decisions.

## Alternatives considered

- Use the initiating human as the conclusion Actor. This loses the distinction between the start and service-performed conclusion.
- Add a new principal for the binding write. Р-81 admits the binding as part of the existing human start.

## References

- [ADW-05 runtime](../../00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md)
- [ADR-0006](0006-authorization-model-mvp.md)
- [WP plan and approval records](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)
