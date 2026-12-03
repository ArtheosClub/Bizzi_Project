# ADR-0032 — Bounded slice 4a Domain Event emitters

- Purpose — Place six already approved Block 5 Events in the bounded synthetic writers.
- Why this exists — A-15 provides the Event table and Task-only writer. Р-118 splits the broader Event timeline into two stages.
- What it changes — Adds six type admissions and four owning call sites.
- Affected modules — EventService, synthetic start, conclusion, Result and Task outcome.
- Affected Work Packages — WP18, WP21, WP27, WP28 and WP31.
- Affected code — EventService and the exact writers below; no schema migration.

- Status: Accepted
- Date: 2026-12-03
- Deciders: Project Owner, Р-119…Р-124 (AT, Q-323 RECORDING VERIFIED)
- Governance level: L3 / class 2

## Context

The synthetic path through slice 3b commits its governing audit trail.
ADR-0021 admits the existing `task.created` call in TaskService. The Event
schema already contains Block 5 E1's twelve type/kind pairs. The six types
in 4a have existing auditable subjects and Task correlation.

## Decision

| Owning call site | Event type | Binding |
|---|---|---|
| `task_service.TaskService._create` (via `create`) | `task.created` | Existing ADR-0021 placement |
| `runtime_start_service._write_start` | `runtime_session.started` | Fresh audited human start, including no-call |
| `runtime_execution_service._conclude` | `runtime_session.completed` / `runtime_session.failed` | Fresh α conclusion; persisted disposition selects the type |
| `runtime_result_service._insert` | `result.produced` | Fresh α Result after its audit |
| `task_outcome_service._record_task_outcome` | `task.completed` / `task.cancelled` | Persisted Task outcome kind; joint Decision and Task transaction after both audits |

These five modules comprise the prospective importer and call-site matrix
that narrowly extends ADR-0021. Only EventService imports the Event
repository. P4, intake ownership and `task.created` remain governed by
ADR-0021. The existing start/package, α conclusion and Result, and human
Task outcome grants remain prerequisites. Rework emits no terminal Event.

EventService admits exactly the seven listed names before subject
validation. Task, RuntimeSession and Result qualify using evidence of
identity and Workspace in the owning transaction. RuntimeSession and
Result also need a persisted Task reference in that same Workspace; a
no-op flush or unrelated refresh cannot certify the protected fields.
Start uses its existing Task lock and 3b passes its already locked Task.
Conclusion and Result use the scoped non-locking Task read.

The Event, audit and their mutation share one transaction. Failure follows
the writer's existing outcome rules. Replay, lookup and resolution are
read-only for the Event log.

## Consequences

The partial synthetic timeline includes terminal Task Events and the
separate audit facts for the Decision and Task. Review and Decision Event
types are refused pending G1/G2 and 4b. Earlier facts get no repair, while
a fresh authorized fact can be recorded on an older subject. If enablement
is reverted, the type admissions and new call sites are reverted together
and committed Events are retained. The test-side timeline is partial WP04
evidence. The ADR-0005 post-commit RuntimeEvent dispositions stay deferred.

## Alternatives considered

- Enable all twelve types together. This awaits a separate review and
  approval of G1/G2; Р-118 selects two staged candidates.
- Write Events after commit. This would separate the Event from its owning
  fact and violate Block 5 E2-D.

## References

- [ADW-07 Block 5](../../00_ARCHITECTURE/07_AUDIT/ADW07_BLOCK5_MINIMAL_MVP_EVENT_RECORD_DECISION.md)
- [ADR-0021](0021-bounded-synthetic-task-created-emission.md)
- [ADR-0027](0027-result-audit-subject.md)
- [ADR-0030](0030-bounded-human-decision-and-task-outcome.md)
- [WP plan and A-50/A-51](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)
- [Bounded component view](../c4/C3_COMPONENT.md)
