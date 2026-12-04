# ADR-0033 — Bounded slice 4b Review and Decision Event emitters

- Purpose — Place the five remaining Block 5 Events in the bounded synthetic writers.
- Why this exists — G1 and G2 resolve the Review audit trace and Decision Task correlation.
- What it changes — Adds two emitter call sites and protected-field and insert evidence.
- Affected modules — EventService, ν Review, human Decision, test-side Step 7 trace.
- Affected Work Packages — WP18, Review validation, WP30 and WP31.
- Affected code — EventService and the two writers. No schema migration.

- Status: Accepted
- Date: 2026-12-03
- Deciders: Project Owner, Р-132…Р-137 (AW, Q-338 RECORDING VERIFIED)
- Governance level: L3 / class 2

## Context

Packet AV `BIZZI-OWNER-PACKET-AV-R128-R131-2026-12-03`, recording receipt
SHA-256 `deced6917cefd0bf310f116f28216ec863f31fb816210a2b9665eca4b202c969`,
is the approval authority for the exact G1/G2 rev2 bytes. The separately
published artifacts retain their historical draft status lines. The
ADW-07 decision index points to them and to AV. It grants no authority.
The previously accepted Block 5 text stays byte-unchanged.

## Decision

EventService admits all twelve existing Block 5 E1 names. This is a
narrow prospective extension of [ADR-0032](0032-bounded-slice4a-domain-event-emitters.md).
The original seven call shapes remain. Only EventService imports the
Event repository, and the emitter/import matrix adds these two entries:

| Owning call site | Event types | Exact position |
|---|---|---|
| `runtime_review_service._insert` | `result.review_passed` / `result.review_failed` | After the Review audit; persisted Review outcome selects the type |
| `decision_service._act` | `decision.approved` / `decision.rejected` / `decision.rework_requested` | After the Decision audit and before `_record_task_outcome`; persisted Decision outcome selects the type |

The Review Event identifies the Result. It also requires a fresh,
scoped Review whose Task and digest match the certified Result. The
Decision Event identifies the freshly inserted Decision and requires its
persisted basis IDs to resolve to the exact Result and passing Review in
the same Workspace and already locked Task. This validates only the
Event's Task correlation under G2, preserving Р-108. The read and insert
evidence are distinct. A load or refresh cannot certify a new insert.
Read evidence covers the protected fields, including the Result digest
for the new comparisons.

Both writes follow existing authorization checks, audits and transaction
boundaries. ν obtains the Task via the existing non-locking scoped read.
Decision uses its existing Task lock. The Decision Event precedes the
terminal Task Event within their shared transaction timestamp. Rework
writes its Decision Event without a terminal Task Event. A write failure
rolls back the owning transaction under its existing error routing.
Replay and outcome resolution append nothing.

## Consequences

The synthetic trace includes Review and Decision Events from fresh acts.
The test-side G1 trace reaches the exact typed Review audit with a
bounded unresolved outcome when evidence is unavailable or mismatched.
The Event keeps no persisted AuditRecord or Review link. Results remain
partial product acceptance evidence. The Rule E7 data surface, P4,
RuntimeEvent deferrals and D10 retention remain in force. Revert type
admission and new call sites together while retaining committed Events.

## Alternatives considered

- Infer a fresh fact from a current-transaction read. This admits
  historical rows and would undermine the prospective-only boundary.
- Add a Decision-to-Task reference or a stored Event-to-audit link.
  Approved G1 and G2 close the slice without introducing those relations.

## References

- [G1 exact approved bytes](../../00_ARCHITECTURE/07_AUDIT/ADW07_BLOCK5_G1_REVIEW_EVENT_TRACE_AMENDMENT_2026-12-03.md)
- [G2 exact approved bytes](../../00_ARCHITECTURE/07_AUDIT/ADW07_BLOCK5_G2_DECISION_EVENT_TASK_CORRELATION_AMENDMENT_2026-12-03.md)
- [ADR-0029](0029-result-review-audit-subject.md)
- [ADR-0030](0030-bounded-human-decision-and-task-outcome.md)
- [ADR-0031](0031-decision-audit-subject.md)
- [A-52/A-53](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md)
