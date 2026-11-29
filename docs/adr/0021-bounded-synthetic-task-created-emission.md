# ADR-0021: Place `task.created` emission in TaskService for bounded synthetic intake (P4-A17)

- Status: Accepted
- Date: 2026-11-29
- Deciders: Project Owner (Р-22; class 2, L3 cross-module; DECISION_0003 §11).
- Owner record: `BIZZI-OWNER-PACKET-K-R21-R22-2026-11-29`. Receipt SHA-256 `9a0f9206a9f4c191213218d77ef89ffc6757e2b62f84723a361012e7935108d9`. Recording verified in Q-067.
- Linked: A-17 rev3 and §3A, SHA-256 `2374953436334d9778a4945047aaf71ff2910b7cbe650e92b274f584d256bddf`. Reviewed ADR draft rev2 SHA-256 `3485440db2e228028e41b20f9c323c832eba71d320f4788cff33a87842355973`.

**Purpose** — Record the cross-module admission of one persisted Domain Event (`task.created`) into the adopted synthetic WP15/WP23 create surface, where it is placed, and how P4 is disposed of.
**Why this exists** — Placement is a real choice between alternatives across WP15/WP18/WP23. The change adds a durable required effect to an Owner-adopted scope and triggers P4's "event contract change" reopening.
**What it changes** — TaskService gains one authorized dependency on EventService. The P4 transaction additionally contains one required Event.
**Affected modules** — TaskService. EventService, the intake service and the endpoint have unchanged code.
**Affected Work Packages** — WP15 and WP23 (A-14; P4). WP18 consumer.
**Affected code** — `backend/app/services/task_service.py`; boundary tests.

## Context

ADW-07 Block 5 approved the following:
- `task.created` (E1);
- a same-transaction Domain Event written by the owning mutation (E2-D);
- workspace taken from trusted context (Inv. 4);
- the timeline starting at `task.created` (Р-5).

A-15 delivered `EventService.record(session, *, event_type, subject, task, workspace_id)`. Its W1 condition: subject and task must be the exact persistent Task in the caller's same session and active transaction, with a matching workspace.

Block 5 §7 requires an explicit A-14 extension before any existing service emits.

P4 baseline: the Owner Decision of 2026-10-07 (Block B) and ACR rev2, with ADR-0017 as the repository reference. It admits only `POST /business-requests` to own one transaction: begin, a single commit after both creates and both audits, rollback on any exception. P4 is reopened on any trigger the request lists, including "event contract change". Making `task.created` a required persisted result, and making Event failure abort the pair, is such a change.

## Decision

1. **Placement (option A).** `TaskService.create` calls `EventService.record(session, event_type="task.created", subject=obj, task=obj, workspace_id=workspace_id)` exactly once, immediately after its `AuditService.record`, inside the caller-owned transaction. `task_service` imports `event_service` at module load, so EventService's session listeners are registered before `task_repository.add` flushes the Task.
2. **Import boundary.** TaskService is the sole application module, other than EventService itself, that imports EventService, and it is the sole emitter. Only EventService may import `event_repository`.
3. **Admission.**
   - The current synthetic intake is the sole admitted application call path, under its admitted profiles.
   - Any future caller of `TaskService.create` would also write the Event. That is an implementation consequence, not an authorization: each new caller, route or profile needs its own scoped review and explicit admission before use.
4. **P4 (bounded disposition P4-A17, A-17 rev3 §3A).**
   - **Added:** within the existing exception, the one endpoint-owned transaction also contains exactly one required `task.created` Event. Any Event refusal or failure rolls back the whole transaction.
   - **Unchanged:** transaction owner and lifecycle; route; handler role (no emission or ORM work in the handler); DTO and error contract; fixture savepoint semantics; expiry; all other reopening triggers; ADR-0003 outside the exception.
   - **Preserved:** ADR-0017, P4 Block B, ACR rev2 and A-14 are kept unedited as baselines. This decision is prospective and linked to them.

## Alternatives considered

- **A. TaskService (selected).**
  - The owning service of the Task fact writes the Event (E2-D).
  - It holds the persistent Task instance that W1 requires.
- **B. BusinessRequestIntakeService.**
  - It receives only the Task UUID.
  - It would need a lookup, a wider TaskService return contract, or a change to the intake boundary, which admits only the two create calls.

## Consequences

- Each successful synthetic intake persists one `task.created`, atomically with the EnterpriseObject, the Task and both AuditRecords.
- Any Event refusal or write failure rolls back the whole intake and returns a sanitized 500. The 401, 404 and 422 denials and their precedence are unchanged and write nothing.
- Not introduced: RuntimeEvent, publication, EnterpriseObject Events, `task.completed`/`task.cancelled`, a read API, or real use. The A-14 bounded deferrals and the expiry are unchanged.
- No schema change. The Compose pin `wp18_01` is unchanged.

## References

- `00_ARCHITECTURE/07_AUDIT/ADW07_BLOCK5_MINIMAL_MVP_EVENT_RECORD_DECISION.md` (`712eca74…`).
- A-14 and A-15 in `50_IMPLEMENTATION/IMPLEMENTATION_BACKLOG.md` (`942236db…`) and `MVP_WORK_PACKAGE_PLAN.md` (`26c87912…`).
- [ADR-0017](0017-wp23-synthetic-endpoint-transaction-exception.md) (`3f1fabf1…`), unchanged.
- External adopted source `workflow_BIZZI/2026-10_adw02/RC_DRAFT_OWNER_ARCHITECTURE_DECISIONS_F1_AND_P4_2026-10-07.md`, SHA-256 `9e20ac1b3e418dfb09a8e4685acfba6f4ea2748f9d8e013c2062349c0ad61011`.
- External adopted source `workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_ACR_P4_WP23_ENDPOINT_TRANSACTION_EXCEPTION_2026-10-07_rev2.md`, SHA-256 `c67ff74b13ec99650e97537bc93f6630cf0fbc3b1d89314d41f70ebb02a93164`.
- Queue: Q-055, Q-058, Q-060, Q-062, Q-063.
