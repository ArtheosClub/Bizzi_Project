# Implementation Backlog — Gate C / Gate D

Version: 1.0
Status: Planned
Scope: WP12a (new), WP13–WP32, per `50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md`
and the Epoch III Implementation Readiness Review.
Out of scope: Gate B (WP05–WP12, complete, merged to `main`) and Gate E
(WP33–WP39, post-demo polish).

This document does not modify `50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md`.
It adds one new work package (WP12a, the Planning Gap identified by the
Implementation Readiness Review) and expands WP13–WP32's existing entries
with the fields an engineering team needs to execute against, without
changing any existing WP's goal, dependency, or acceptance criteria.

**Blocked status key**: 🔴 Blocked (Critical Path — see
`IMPLEMENTATION_SEQUENCE.md`), 🟡 Blocked transitively (depends on a 🔴
item), 🟢 Unblocked.

---

## WP12a — Workspace Model 🟢

- **Goal**: implement the Workspace persistent entity — the primary
  tenancy boundary (D01, `APPROVED — CLOSED`) that every other Gate C
  entity's `workspace_id` foreign key references.
- **Dependencies**: WP07 (PostgreSQL), WP08 (ORM/migrations).
- **Deliverables**: `workspaces` table; `Workspace` ORM model;
  `WorkspaceRepository`; `WorkspaceService`; one Alembic migration.
- **Definition of Done**: migration applies and rolls back cleanly on a
  clean database; table has `id`, `name`, `owner_id`, timestamps; CRUD
  exercised only through the service layer (ADR-0003 CSR).
- **Acceptance Criteria**: a Workspace can be created and retrieved; its
  `id` is a valid, indexed FK target for every WP13–WP22 table.
- **Estimated Complexity**: S.
- **Risk**: Low — no open approval or design question (D01 is closed).
- **Owner**: Engineering.

---

## WP13 — EnterpriseObject Model 🟢

A-20 (Р-47, [ADR-0022](../docs/adr/0022-bounded-synthetic-wp23-content-and-r9.md)) adds six typed request fields on the existing business_request row for the approved WP23 synthetic create only. The values survive archive/unarchive. Legacy and other creations retain NULLs. The EO creation audit records presence only.

- **Goal**: canonical object model — ID, type, `phase`, owner, timestamps.
  *(Amendment A-01, `MVP_WORK_PACKAGE_PLAN.md` § Gate C — Amendments;
  approved 2026-08-03 by Project Owner, PR #13. Original wording: "ID,
  type, status, owner, timestamps." `status` → `phase` per D07 §6 /
  LAW-D07-15, governed by ADR-0009.)*
- **Dependencies**: WP06, WP08, **WP12a**.
- **Deliverables**: WP13's complete Deliverables, as amended. The first item
  was delivered under A-01/A-02; the remainder is the audited-service half
  restored by Amendment A-12:
  - The existing `EnterpriseObject` model and its Alembic migration, unchanged
    by A-12.
  - A workspace-scoped `EnterpriseObject` repository: insert, get-by-id within
    a workspace, and list-by-workspace. The two read methods take
    `workspace_id` explicitly (ADR-0004). Insert accepts an already-formed
    instance whose `workspace_id` the service has established, and takes no
    second `workspace_id` parameter of its own — a competing source of the
    same truth is a defect, not a safeguard. No delete path. No update method
    — an update mutates a loaded instance and is flushed, matching the audit
    repository's shape.
  - A bounded `EnterpriseObjectService` with exactly three operations:
    `create`, `archive`, `unarchive`.
  - `create` persists `workspace_id`, `type` and `owner_id`, and forces
    `phase` to `active` — ADR-0009 §3 admits only `creation -> active`. The
    instance is flushed before the audit write, because
    `AuditService.record(...)` requires a persistent subject with a persisted
    identity. Audited as `AuditActions.ENTERPRISE_OBJECT_CREATED` with a
    field-level diff whose `before` values are null.
  - `archive` and `unarchive` perform `active -> archived` and `archived -> active`
    only, audited as `AuditActions.ENTERPRISE_OBJECT_UPDATED` with the diff
    `{"phase": [before, after]}`.
  - `archive` and `unarchive` take `workspace_id` and the `EnterpriseObject`
    identity, load the subject through the repository's workspace-scoped get,
    and return not-found when the identity belongs to another workspace. They
    do not accept a freely supplied ORM subject.
  - All audit writes occur in the caller's session and transaction. Neither
    the service nor the repository commits or rolls back; the caller owns the
    transaction, matching the audit layer's contract.
  - No method on a mutation path returns a mutable ORM instance. `create`
    returns the new identity; callers that need the row read it back through
    the repository's workspace-scoped read.
  - No new action constants. The two existing `EnterpriseObject` constants and
    their A-11 admissibility entry are sufficient and unchanged.
  - **Transitions into `superseded` are out of scope, and not because ADR-0009
    forbids them.** ADR-0009 §3 permits `active -> superseded` and
    `archived -> superseded`. They are excluded because D10 §12 Binding
    consequence 4 requires supersession to record a D09-typed relationship,
    the general relationship mechanism is not designed, and the model
    deliberately carries no `superseded_by_id`. Unimplementable today, not
    prohibited.
  - **Not in scope**: any API, controller or route — that is WP23, itself
    blocked through WP16 on ADW-02; mutation of `type` or `owner_id`, neither
    of which has approved change semantics; any delete path, since D10 §5.1
    forbids unqualified deletion, D10 §12 Binding consequence 3 makes a
    generic `is_deleted` a defect, and physical deletion is separately
    constrained by D10 §8 Invariant 5; WP15's `Task` service; actor
    attribution, still blocked on ADW-02.
  - **RuntimeEvent, deferred and recorded**: WP13's service does not emit a
    `RuntimeEvent`. ADR-0005's post-commit emission obligation is neither
    discharged nor reinterpreted by A-12; it is inherited by whichever work
    package delivers `RuntimeEventService`, which cannot be WP18 until ADW-07
    defines event semantics. The absence is stated in the service module so a
    future reader finds it without reading this amendment.
  *(Amendment A-02, `MVP_WORK_PACKAGE_PLAN.md` § Gate C — Amendments; approved
  2026-08-03 by Project Owner, PR #13. Original wording: "EnterpriseObject
  model/repository/service, migration." Repository and service deferred to
  WP19 — ADR-0005 requires audit-inside-transaction, and `AuditService` did
  not exist when A-02 was approved.)*
  *(Amendment A-12, `MVP_WORK_PACKAGE_PLAN.md` § Gate C — Amendments; approved
  2026-09-24 by Project Owner. WP19 delivered `AuditService`, merged as
  `2e8512d7`. The text below mirrors `#### A-12 approved WP13 field text`
  normatively.)*
- **Definition of Done**:
  - Every mutation and its audit write use the caller's same session and
    transaction. Neither module commits or rolls back. When the caller rolls
    back after any mutation or audit failure, neither change becomes durable;
    the modules do not and cannot enforce that the caller handles the failure
    correctly.
  - Every repository read takes `workspace_id`; a request for another
    workspace's object returns not-found because the query never matches, with
    no special code path.
  - `create` yields `phase = active`, with the migration's `server_default`
    proven by a direct-insert test rather than by the Python default alone.
  - `archive` and `unarchive` reject every transition other than the two they
    implement, including any attempt to reach `superseded`.
  - No mutation-path method returns a mutable ORM instance.
  - Neither module contains an executable commit or rollback call, asserted
    statically in the shape WP19 already uses.
  - The deferred `RuntimeEvent` emission is discoverable in the source, and a
    static test asserts that neither `enterprise_object_service.py` nor its
    repository imports or calls a `RuntimeEvent` or `RuntimeEventService`
    symbol. The prohibition is bounded to the slice WP13 delivers, so it
    cannot later forbid the implementation of `RuntimeEventService` itself.
    Testing the absence of a component that does not exist is otherwise almost
    contentless; what is testable is that this slice's modules do not pretend
    otherwise.
- **Acceptance Criteria**:
  - A `create` produces one persisted object and exactly one audit record
    whose populated subject column is the `EnterpriseObject` one.
  - `archive` followed by `unarchive` produces two audit records carrying the
    expected phase diffs in order.
  - A get or list scoped to another workspace returns nothing.
  - An `archive` or `unarchive` request using another workspace's identity
    returns not-found and changes neither the object nor the audit trail.
  - An attempt to reach `superseded` through the service is rejected.
  - In caller-controlled transaction tests, an audit-side failure followed by
    rollback leaves neither the business mutation nor an audit record durable;
    a business-side failure after the audit flush followed by rollback leaves
    neither durable.
  - Neither `enterprise_object_service.py` nor its repository imports or calls
    a `RuntimeEvent` or `RuntimeEventService` symbol, asserted statically, and
    the omission is recorded in the service module's own text.
- **Blocked on**: nothing for the scope above. The `RuntimeEvent` obligation
  remains recorded and unaddressed, carried by whichever work package delivers
  `RuntimeEventService`.
- **Estimated Complexity**: M.
- **Risk**: Low.
- **Owner**: Engineering.

**WP13 historical A-13 proposal note (not the current import matrix).** Unapproved proposed integration boundary: A-13 proposes applying the common WP13/WP15 implementation limitations to EnterpriseObjectService and its repository. The mandatory `backend/tests/test_bounded_service_import_boundary.py` would prohibit production consumers outside the proposed pair; reopening follows decision item 9 of A-13. A-12 is unchanged.

## WP14 — AgentDefinition Model 🟡

**Slice 2a (AI/AJ):** A-26 extends the A-21 synthetic catalog to the executable fixture under the same Workspace-gated resolver and null-credential boundary.

**A-21 (Р-57).** WP14 synthetic no-call configuration remainder only, under ADR-0023. Global Provider and Model reachability is confined to the Workspace-gated resolver. The bounded A-19 mutex remains test-only (A-23). Real-provider D-15 is open.

Split by Amendment A-10 (`MVP_WORK_PACKAGE_PLAN.md` § Gate C —
Amendments; approved 2026-08-24 by Project Owner) into a schema
foundation — now ready — and a deferred runtime/configuration
remainder, the same split shape WP16 carries after A-03.

- **Goal**: schema foundation for `AgentDefinition` as a D02
  EnterpriseObject (ADR-0013), persisted standalone for the MVP
  (ADR-0015). Capabilities, permissions, and runtime semantics remain
  out of scope for this schema-foundation deliverable — see Deferred
  Concerns.
- **Dependencies**: WP13.
- **Governing decisions**: ADR-0013, ADR-0015, ADR-0009 (phase),
  ADR-0004 (workspace scoping). **GC-001 and ADW-05 are no longer
  dependencies of the schema foundation** — see Deferred Concerns below.
- **Deliverables**: `AgentDefinition` model, migration, tests only —
  same scope discipline as WP13/WP15/WP16's schema foundations. Field
  list fixed to exactly `id`, `workspace_id`, `phase`, `owner_id`,
  `created_at`, `updated_at`:
  - `id` — UUID primary key, established WP13/Task/WorkspaceMembership
    convention.
  - `workspace_id` — required independently by ADR-0004 ("every MVP
    table beyond `users` and `sessions` carries `workspace_id`"), cited
    directly, not derived through the D02 classification.
  - `phase` — governed by ADR-0009 §5 plus ADR-0013's applicability
    consequence, not by D10 §6 alone: `active` / `archived` /
    `superseded`, creation default `active`, `String`/`VARCHAR` with a
    database `CHECK` constraint, not a PostgreSQL `ENUM`.
  - `owner_id` — represents EnterpriseObject ownership, consistent with
    the existing `EnterpriseObject` contract (WP13/WP16). Ownership,
    not actor attribution — creation attribution belongs to the audit
    record (ADW-07, deferred), not to this column.
  - `created_at`, `updated_at` — established WP13/Task/
    WorkspaceMembership convention.

  No `enterprise_objects` row is created for `AgentDefinition` — ADR-0015
  establishes standalone persistence as the MVP default. No repository,
  service, or API is authorized in this schema-foundation scope.
  ADR-0005/WP19 prevents unaudited state-changing service work,
  consistent with the schema-first treatment already used in Gate C.
- **Definition of Done**:
  - `AgentDefinition` is persisted as a standalone table with exactly
    the six fields above.
  - The database `CHECK` rejects `phase` values outside `active`,
    `archived`, `superseded`; creation defaults to `active`.
  - `workspace_id` and `owner_id` are enforced as real foreign keys.
  - No `enterprise_objects` row, repository, service, or API is created
    by this WP.
- **Acceptance Criteria (schema-level)**: valid phase values are
  accepted; unknown phase values are rejected; omitted phase resolves
  to `active`; `workspace_id` and `owner_id` constraints are enforced;
  the exact six-field column set is preserved, no more, no fewer.
- **Estimated Complexity**: M (schema only, same class as WP13/WP15/
  WP16 — narrowed from the prior `L (uncertain pending resolution)` now
  that the persistence-representation question is resolved).
- **Risk**: Low for the schema foundation — the field set is sourced
  (ADR-0013, ADR-0015, ADR-0009, ADR-0004) and the persistence pattern
  is decided. Medium/deferred for the eventual runtime/configuration
  layer — GC-001 and ADW-05 remain genuinely open (see Deferred
  Concerns), and this WP's schema-foundation completion does not reduce
  that uncertainty; it only removes it as a blocker for the six fields
  above.
- **Owner**: Engineering, for the schema foundation. Project Owner
  (GC-001 approval) and ADW-05's eventual resolution remain owned as
  before for the deferred remainder.
- **Deferred Concerns** — remain **OPEN, NOT resolved**, and are not
  schema-foundation blockers: GC-001 (Provider/Model catalog scope),
  Provider identity, Model identity, the Provider↔Model relationship,
  `WorkspaceProviderConfiguration`, capabilities, permissions, the
  capabilities-versus-permissions boundary (ADW-05), the RuntimeSession
  ↔ AgentDefinition relationship, runtime Provider/Model resolution,
  credential ownership/storage/rotation, tool policy, context policy,
  escalation policy, and runtime configuration generally. Each concern
  remains deferred to the later Work Package or architecture decision
  that actually consumes it; A-10 does not re-route or resolve those
  concerns.
- **AuditRecord subject-kind trigger.** Before any service or runtime
  work in this WP's deferred remainder introduces an auditable mutation
  for a persisted identity form not already covered by accepted
  AuditRecord subject authority, consult
  `00_ARCHITECTURE/07_AUDIT/ADW07_Q2_ST_SUBJECT_TYPE_RANGING_RULE_DECISION.md`.
  Pointer only; the canonical rule is in that record.
- **Marker note**: `🟡`, not `🟢` — the same distinction WP16's marker
  note draws. Schema foundation is unblocked; the deferred runtime/
  configuration remainder is not. `🟡` here means "nothing
  architecturally undecided is blocking this WP's schema-foundation
  scope," not "fully complete end-to-end."

ADW-05 Stage 1: AgentDefinition creation is a human-performed `owner` action through one admitted service; only `active` definitions are selectable and usable; capabilities are deferred and permissions are not an AgentDefinition attribute (wording correction by its own amendment). This note admits nothing: see the cumulative admission gates in `00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md` §5 (table) and §6 (B3-6). ADW-05 Stage 1 decisions Р-36 to Р-40 (2026-11-29/30); provenance in `00_ARCHITECTURE/05_RUNTIME/ADW_05_DECISION_REGISTER.md`.

**A-19 — WP14 creation-only writer (Р-43).** One internal operation creates an
`active` standalone AgentDefinition for the authenticated Workspace owner.
It uses the existing authorization path and records one
`agent_definition.created` audit in the caller's transaction under P-A18
obligations 1–6. The Q07 entry is in the A-19 row and Amendment Approval
Record of the [WP plan](MVP_WORK_PACKAGE_PLAN.md#amendment-approval-record-a-19).
Only synthetic tests may call it until a separate product boundary is approved.
No Event, schema, runtime configuration, capabilities or AgentDefinition
permissions are added. WP24 cannot depend on product-created definitions
from this scope. WP14 stays 🟡 with its existing deferred remainder and
dependencies. Owner record `BIZZI-OWNER-PACKET-X-R43-R44-2026-12-01`; adopted A-19 rev2 SHA-256
`127e0a0fe5a57422e31d27cf30f714353e162087926e0d20325b05e8659d1915`; receipt SHA-256 `26519f99f5f845f75ddd98d5e3ac9da823356c0eb3ca33846e9241a5cabfd324`.

## WP15 — Task Model and Lifecycle 🟢

A-20 (Р-47, [ADR-0022](../docs/adr/0022-bounded-synthetic-wp23-content-and-r9.md)) admits exact R9 creation by TaskService to the fresh, verified WP23 business_request in the same transaction. The canonical relationship and the existing nullable FK are unchanged. Other creates remain unlinked.

### A-17 — bounded synthetic Task creation event

Owner decision Р-22 adds one same-transaction `task.created` Domain Event after the Task audit in `TaskService.create` for the admitted WP23 synthetic intake. [ADR-0021](../docs/adr/0021-bounded-synthetic-task-created-emission.md) records the placement and the P4-A17 scope. The A-14 publication record below remains the historical baseline.

### A-14 — publication disposition of bounded synthetic MVP

Publication authority is the separately recorded Owner adoption of these exact
A-14 bytes. This amendment records independently adopted architecture
and scoped local implementation; it does NOT approve A-13, expand A-12,
ratify past use or authorize production, execution, push/PR/merge.

| WP | Current bounded implementation | Remaining boundary |
|---|---|---|
| WP13 | Existing create/archive/unarchive primitive; create participates in synthetic WP23 | A-12 unchanged historically; no broad D07 or production certification |
| WP16 | TokenVerifier interface, claims-only synthetic test double and server-resolved ActorContext | No real signature verification/provider project; G01 remains bounded/open |
| WP19 | ActorContext ordinary audit; distinct bootstrap audit path and single-bootstrap rejection | Audit history/runtime event obligations retained; no generic deletion |
| WP15 | Task create only, active phase forced, UUID return, same-transaction Task audit | Non-null source_object_id rejected; archive/unarchive/read APIs excluded |
| WP23 | Synthetic pair creation returns Task ID; endpoint owns transaction under P4 | Default route disabled; enabled missing/invalid token 401, other authenticated denials uniform 404; no read endpoint |

WP15 current Deliverables: create-only service/repository; Task-subject audit;
full service/persistence tests; bounded import gate with intake service allowed
to call both primitives, each repository callable only from its own service.
No arbitrary ORM/reflection absence claim. Current acceptance: no non-null source
reference or phase override accepted; persisted actor/membership/Workspace facts
checked; both writes/audits roll back on failure; exact scoped whole-file evidence,
not selected-test completion. Existing linked schema rows are not deleted.

Task RuntimeEvent, bootstrap RuntimeEvent, G02, G03, G06 and G04 are bounded
deferrals, not waivers, expiring before first real user or authoritative use,
whichever first. WP13's historical event deferral remains A-12. No claims of
complete attribution/authority history, ABA/version protection or idempotency.
Historical environment/authoritative-use absence remains UNKNOWN; persistence
and labels alone do not establish non-authority. Owner-supplied facts remain
attestation, separate from technical evidence.

Verification current record: 670 tests in 35 CI-inventory files and synthetic
admission negatives; earlier one local-only lock run was WORKTREE_VALIDATION
on previous bytes. Current positive MERGE_GATE NOT EXECUTED. Every candidate
requires exact-head gate and successful applicable CI, no old-head substitution.
CI/compose/runtime/publication/pre-merge/push/PR/merge requirements remain open.

Authority is the independent Owner records, not historical A-13:
- External adopted source `workflow_BIZZI/2026-10_adw02/mvp_decision_package_2026-10-04_revision_2/ADW02_MINIMUM_DECISIONS.md`, SHA-256 `d269d192e0793b5b44c94d71ac61ddb9e6e4b9388a47ff2399de0e11d59dd204`.
- External adopted source `workflow_BIZZI/2026-10_adw02/mvp_decision_package_2026-10-04_revision_2/MVP_BOUNDARY_DECISION_WP13_WP15.md`, SHA-256 `99f3bbb4b51207eecc50f076df080ad494c5a8e49910f317322dcb11a57e5fd7`.
- External adopted source `workflow_BIZZI/2026-10_adw02/RC_DRAFT_RECORD_4B_BOOTSTRAP_AUDIT_ACTIONS_2026-10-04_rev3.md`, SHA-256 `b268398011f4e7752b683406bf7996fc0d70a0d1c15a97dbafc2d335cfe84378`.
- External adopted source `workflow_BIZZI/2026-10_adw02/RC_DRAFT_RECORD_4C_SINGLE_BOOTSTRAP_2026-10-04.md`, SHA-256 `3e1396b1e95ff1c83416bb257c0c0eca5c9d425cd5ff4e81cf048446d6697948`.
- External adopted source `workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_RECORD_5_AMENDMENT_4_C1_C2_B5_2026-10-06_rev2.md`, SHA-256 `1b015fa8f805d4c6c914c004f54f2ac601a07fb71a12b45888e1ea4a1b9d7b71`.
- External adopted source `workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_WP23_CONTRACT_SELECTION_2026-10-05_rev2.md`, SHA-256 `30d5f61087d9f6aa54546fbf3dd78d870d7d82940273bf6c59999f1073441f83`.
- External adopted source `workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_WP23_DISABLED_ROUTE_AMENDMENT_2026-10-06_rev2.md`, SHA-256 `14af366e5059b8c4ecc60852bf5930dc325c50924d763cc02ecde21c4520fce0`.
- External adopted source `workflow_BIZZI/2026-10_adw02/RC_DRAFT_OWNER_ARCHITECTURE_DECISIONS_F1_AND_P4_2026-10-07.md`, SHA-256 `9e20ac1b3e418dfb09a8e4685acfba6f4ea2748f9d8e013c2062349c0ad61011`.
- External adopted source `workflow_BIZZI/2026-10_adw02/RC_DRAFT_OWNER_DECISION_BACKEND_CI_APPROVAL_AND_DECISION_2026-10-07.md`, SHA-256 `99d9efcdbd6644035cec2c13d16cb782648a4a114077f851b448cafbc2cb44a2`.
- External adopted source `workflow_BIZZI/2026-10_adw02/RC_DRAFT_OWNER_DECISION_G_B4_ALTERNATIVE_D_2026-10-07.md`, SHA-256 `30b02899692ad495bbab2f56df0c18bc1eaa51d984dbb28a05b2c7f6d5ded782`.
- External adopted source `workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_OWNER_RECORD_L_OPTION_L_ARCHITECTURE_DECISION_2026-10-07_rev2.md`, SHA-256 `0123ced0601f832838cc0d0ccc4ab0c9a13c1bccdea30091d8b1e18b76d149b3`.


Current import-matrix authority: external adopted record-5 amendment 3 source
`workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_RECORD_5_AMENDMENT_3_WP23_IMPORT_MATRIX_2026-10-05_rev2.md`,
SHA-256 `0e04a7ac047aca46f88084520b947daffb47c2b26ea7838827d962524ac6ec29`. This source, not A-13, admits the intake consumer.

#### Historical A-13 — not approved

A-13 was never approved. The erroneous Approved attribution was withdrawn,
with pre-correction bytes retained externally. No retrospective authority or
A-12 expansion is created. The former candidate's operation list/import matrix
is historical and is not the current scope in A-14.

- Correction archive: `workflow_BIZZI/2026-10_wp15/a13_attribution_correction_2026-10-04/`, manifest.sha256 SHA-256 `ad2f7b9d49aabf693897ec3460b3d1d04ccab2b939b6118a2752eaeccd850183`.
- Unapproved package: `workflow_BIZZI/2026-10_wp15/WP15_PROPOSED_APPROVAL_PACKAGE_2026-10-04.md`, SHA-256 `507bcf40140942fcc8aa134db796937039ea48b2ea6376b3964c2f0a68483be1`.

Both sources remain unchanged. Current import control is retained under record 5
and amendment 3, not A-13; intake is its specifically admitted service consumer.

### Retained A-04 schema foundation — historical baseline

The following schema criteria remain in force. References below to deferred service work describe the A-04 baseline; A-13 above is proposed and provides no service authority; the working service remains deferred.

Narrowed by Amendment A-04 (`MVP_WORK_PACKAGE_PLAN.md` § Gate C —
Amendments; approved 2026-08-04 by Project Owner) after
`docs/adr/DOMAIN_REVIEW_TASK_LIFECYCLE.md` and `docs/adr/0011-task-phase-transition-graph.md`.

- **Goal**: `Task` as a Work Item specialization (D03/D08), workspace-scoped,
  with a five-value governed `phase` and an optional reference to the
  `EnterpriseObject` it's work on.
- **Dependencies**: WP13.
- **Deliverables**: `Task` model, migration, tests only. Fields: `id`,
  `workspace_id`, `phase` (`active`/`archived`/`superseded`/`cancelled`/
  `completed`, value-domain `CHECK`-constrained), `source_object_id`
  (nullable FK to `enterprise_objects.id`, N≤1 simplification of D09
  R9's approved 0..N — service code must not assume a Task can by
  nature relate to only one EnterpriseObject), `created_at`,
  `updated_at`. No `progress`, `priority`, `title`, `description`,
  `assignee_id`, or `owner_id` — none has an approved source and a
  demonstrated need together (Domain Review §4–§6).
- **Definition of Done**:
  - `Task.phase` is persisted as a constrained five-value field.
  - The database `CHECK` rejects values outside `active`, `archived`,
    `superseded`, `cancelled`, `completed`.
  - Creation defaults to `active` (Python-level `default` and migration
    `server_default` both set — only a direct-insert test proves the
    latter).
  - ADR-0011 is the normative source for the *transition graph*; WP15's
    migration implements only the *value domain*, and those are not the
    same thing — a `CHECK` sees a row's current value, not its prior
    one, so it cannot and does not reject `completed → archived` or any
    other disallowed transition. WP15 does not enforce transitions
    between existing values.
  - Transition validation, authority, concurrency, atomic audit
    recording, and rejection of invalid transitions are all deferred to
    the audited service layer, blocked on `AuditService` (WP19) — same
    as WP13's, and for the same ADR-0005 reason. WP15 intentionally does
    not introduce database-level transition enforcement — transition
    authority belongs to the audited service layer, a scope boundary for
    this WP, not a permanent prohibition on the database ever enforcing
    it.
- **Acceptance Criteria (schema-level)**: valid phase values are
  accepted; unknown phase values are rejected; omitted phase resolves to
  `active`; `workspace_id` and `source_object_id` constraints are
  enforced; the exact approved column set is preserved. **Not included**:
  transition execution, previous-state validation, transition authority,
  atomic audit recording, concurrency control.
- **Estimated Complexity**: M (schema only; state-machine *enforcement*
  moves to whichever WP builds the service).
- **Risk**: Low for the schema — the value domain is sourced (D10 §6/§8)
  and the transition graph is normatively fixed (ADR-0011), even though
  this WP doesn't enforce it. Medium, deferred, for the eventual
  service — D07 is precise but detailed.
- **Owner**: Engineering.
- **Marker note**: stays 🟢, not 🟡 like WP16. The distinction is real,
  not cosmetic: WP16's deferred half is blocked on ADW-02, an unwritten
  domain workshop with no scheduled resolution. WP15's deferred half
  (transition enforcement) is blocked on `AuditService`, a known,
  already-scoped Work Package (WP19) — a sequencing fact, not an open
  architectural question. 🟢 here means "nothing architecturally
  undecided is blocking this WP's own scope," not "fully complete
  end-to-end."




## WP16 — Minimal Identity and Authentication 🟡

Current bounded synthetic disposition: see A-14 in WP15 and the plan. Older
schema/workshop readiness text below is retained historical baseline, not a
claim that the current synthetic implementation grants production scope.

Split by Amendment A-03 (`MVP_WORK_PACKAGE_PLAN.md` § Gate C —
Amendments; approved 2026-08-03 by Project Owner) into a schema
foundation and a deferred remainder — not fully unblocked, despite the
shape question being resolved.

- **Goal**: one authenticated human user, plus service/agent identities.
- **Dependencies**: WP09 (schema foundation); **ADW-02 (Identity and
  Workspace Boundary — not yet written)** for the deferred remainder,
  same phrasing as WP14's ADW-05 dependency.
- **Deliverables — schema foundation (unblocked, this PR)**: `User`
  model (`id`, `created_at`, `updated_at` only — no credential fields;
  ADW-02 owns those and doesn't exist yet), `WorkspaceMembership` join
  entity (shape already resolved per `docs/c4/C3_COMPONENT.md`;
  `role` column ships `CHECK`-constrained to `owner` only, no
  `WorkspaceInvitation`, per ADR-0010), plus the `owner_id` FK backfills
  on `Workspace`/`EnterpriseObject` that both prior migrations
  explicitly promised ("WP16's own migration adds it").
- **Deliverables — deferred (blocked)**: auth middleware, `ActorContext`
  resolution, login. Blocked on ADW-02 for `User`'s credential model, and
  on ADR-0005/WP19 (`AuditService` doesn't exist yet) for anything
  service-shaped — same class of gap A-02 already recorded for WP13.
- **Definition of Done**: schema foundation — the two new tables exist,
  migrated, tested, and the two FK backfills apply cleanly. Deferred
  remainder's Definition of Done ("login works; `ActorContext` resolves a
  role via `(user_id, workspace_id)` lookup") does not close in this PR.
- **Acceptance Criteria**: schema foundation only — CRUD-level model
  correctness, asserted by tests. The full WP's acceptance criteria ("an
  authenticated request resolves the correct workspace-scoped role")
  waits on the deferred remainder.
- **Estimated Complexity**: M (schema foundation); not determinable for
  the deferred remainder until ADW-02 exists.
- **Risk**: Low for the schema foundation — the shape question is already
  resolved. Medium for the deferred remainder — genuinely blocked, not
  merely unscheduled.
- **Owner**: Engineering (schema foundation); Project Owner (ADW-02),
  then Engineering (deferred remainder).

## WP17 — Role and Permission Checks 🟡

**Slice 2b (AL):** A-32 sequences exact `result.record` and amended S4d before full WP17.

**Slice 2a (AI/AJ):** A-30 sequences the three exact T3/S4d grants defined in the WP plan for the synthetic slice. Full WP17 must re-check them.

- **Goal**: basic RBAC for user, agent, reviewer, approver.
- **Dependencies**: WP14 (🟡 — specifically WP14's deferred runtime/
  configuration remainder, not its schema foundation), WP16 (🟡 —
  specifically WP16's deferred `ActorContext` remainder, not just its
  schema foundation; permission checks need a resolved actor/role at
  request time, which the schema alone doesn't provide).
- **Deliverables**: role/permission check middleware. GC-003 (invitation
  model) is resolved by ADR-0010 as deferred/not-applicable to the MVP —
  no longer a blocker. GC-004 (role model) is *not* approved by ADR-0010;
  ADR-0010 ships the `role` column CHECK-constrained to `owner` only and
  explicitly defers the scalar-vs-join question until a second role
  exists — WP17 introducing a second role (reviewer, approver) is exactly
  the trigger that reopens GC-004, and must resolve it, not assume
  scalar. GC-008 (permission templates — low-risk, only one
  architecturally valid alternative per the proposal's own §02.3
  analysis) remains open.
- **Definition of Done**: membership and role checks enforced on every
  protected endpoint.
- **Acceptance Criteria**: an unauthorized actor is rejected; an
  authorized one proceeds.
- **Estimated Complexity**: M.
- **Risk**: Medium — the agent-role half remains blocked on WP14's
  deferred runtime/configuration concerns; the human-role half requires
  resolving GC-004 for real (a second role forces the scalar-vs-join
  question ADR-0010 deferred), plus GC-008.
- **Owner**: Engineering (Project Owner sign-off on GC-004, GC-008).

### WP17 · recorded N-only deferral (2026-11-23)

Authority reference: recorded Owner Block `GATE-D-S0-N-SEMANTICS-ACCEPTANCE`, accepted source SHA-256 `238a44be9fdb95c3cc53b444ec50f11766f46707d06bd505196f22e9c0c44c73`. Recording receipt: `workflow_BIZZI/2026-10_adw02/mvp_revision_2_owner_records_audit_2026-10-04/gate_d_s0_n_semantics_2026-11-23_RECORDING.json`, SHA-256 `ce441fbc3904173977acb271de337eb02ab9aa89904d733f0ad31eea0d69bc15`. Recording verified by `workflow_BIZZI/2026-10_adw02/c01_gate_d_s0_n_semantics_recording_claude_verification_2026-11-23/VERIFICATION_RECORDING_GATE_D_S0_N_SEMANTICS_CLAUDE_2026-11-23.md`, SHA-256 `e195e9ec9879bae072ebad8d2c346ec49c72d6a79d512f3851a1cc3ffed90286`. These are external governance records, not repository implementation evidence.

The agent-side WP17 deferral applies only to N because N uses no agent actor, protected domain call or domain mutation. WP14/WP16 runtime and actor prerequisites and GC-004/GC-008 remain open; existing checks are not disabled. The deferral expires before the first agent protected call, new role/actor, tools/delegation or real user, and no later than the first authoritative use, whichever occurs first. If the current exercise itself needs agent-side permissions, the deferral is inapplicable and that path remains BLOCKED. There is no automatic extension or RBAC bypass.

This is not WP17 delivery or permission to implement agent authorization. Human-side WP17 requirements are unchanged. N has no domain reads/writes and no run authority.

<a id="wp18-a15"></a>

## WP18 — Event Model and Persistence 🟡

Scope and readiness are governed by approved A-15, recorded in
[MVP_WORK_PACKAGE_PLAN.md](MVP_WORK_PACKAGE_PLAN.md) under Gate C.
The prior A-05 backlog entry, including the six source-attribution
findings, is retained in the [pre-A-15 revision](https://github.com/ArtheosClub/Bizzi_Project/blob/9a658b4e94eb5dcd0dd616dd9b91104e1a844efd/50_IMPLEMENTATION/IMPLEMENTATION_BACKLOG.md#L469).

- **Goal**: Domain Events stored with workspace, type from the approved closed list, Task correlation, subject reference, recorded time and order (ADW-07 Block 5 §4).
- **Dependencies**: WP08, WP13, WP15 (Task table, the only kind enabled now), WP19 (AuditService pattern and transaction model); [ADW-07 Block 5](../00_ARCHITECTURE/07_AUDIT/ADW07_BLOCK5_MINIMAL_MVP_EVENT_RECORD_DECISION.md) (APPROVED). ADW-07 is OPEN with Blocks 1–5 approved.
- **Deliverables**: minimal MVP Event core, specified below.
- **Definition of Done for unblock**: (1) ADW-07 Block 5 approved — met; (2) Event semantics and field shape have an approved source — met by Block 5 §4–§5; (3) A-15 schema-scope amendment — approved 2026-11-28; (4) model/migration/tests may begin after A-15 approval and the normal Definition of Ready checks.
- **Estimated Complexity**: M (historical estimate, pending re-estimate for the bounded scope).
- **Risk**: High — Critical Path. The workspace, linkage, atomicity and persistence gates apply.
- **Owner**: Engineering, within the scope approved by the Project Owner.

### Deliverables — minimal MVP Event core

1. **Model `Event`** with exactly the Block 5 §4 fields:

| field | physical choice (engineering, approved here) |
|---|---|
| `id` | UUID primary key |
| `sequence` | BIGINT, database-generated identity, unique, not null |
| `workspace_id` | UUID, not null, FK `workspaces.id`, no `ON DELETE` (A-11-CLAR-01 convention), indexed |
| `event_type` | VARCHAR, not null, CHECK in the 12 approved types |
| `task_id` | UUID, not null, FK `tasks.id`, no `ON DELETE` (`NO ACTION`; blocks no permitted deletion, Block 5 §4 / D10 §12) |
| `subject_kind` | VARCHAR, not null, CHECK in {Task, RuntimeSession, Result, Decision}; CHECK that `subject_kind` matches the kind fixed for `event_type` |
| `subject_id` | UUID, not null, **no FK** (Block 5 E5a) |
| `recorded_at` | TIMESTAMPTZ, not null, server default = transaction start time (`now()` in PostgreSQL), Block 5 E6 |

No `updated_at`, no payload, no actor, no trace/correlation/causation id. Index `(workspace_id, task_id, recorded_at, sequence)`.

2. **Migration** for the table, clean upgrade and downgrade against an empty database.
3. **Append-only repository**: `insert` and a workspace-scoped `list_for_task(workspace_id, task_id)` ordered by `(recorded_at, sequence)`. No update or delete method.
4. **Minimal `EventService.record(session, *, event_type, subject, task, workspace_id)`**, following the `AuditService.record` validation pattern:
   - `workspace_id` is **required** and comes from the trusted owning-mutation context of the admitted entry point; missing context or any mismatch is refused; it is a confirmation, never an override of object state (W1);
   - `subject` and `task` must be of the exact enabled ORM kind, carry persisted IDs, and be persistent instances loaded or flushed in the **same** caller session and transaction; detached, cross-session, deleted or scheduled-for-deletion instances are refused (W1);
   - derives `subject_kind`, `subject_id`, `task_id` from those instances, never from caller values; requires `subject.workspace_id == task.workspace_id == workspace_id` (Inv. 4);
   - refuses: unknown type; type whose kind is not enabled; kind ≠ kind fixed for the type; subject not belonging to `task` (for kind Task: same identity and workspace) (Inv. 10, E5a cond. 3);
   - runs in the caller's open transaction and **never commits or rolls back**. The controlling owning-service transaction lets every refusal or other failure escape its transaction boundary, or explicitly rolls back the whole transaction; a refusal must never be swallowed in a way that lets the transaction commit (W2).
   - internal reads (`list_for_task`) require a workspace scope (W1).
5. **Enabled kinds now: Task only.** Binding enablement rule: a kind is enabled only when (i) its table exists, **and** (ii) accepted D5 / Q2-ST authority makes it an AuditRecord kind, **and** (iii) a WP amendment schedules enabling it (Block 5 E5a cond. 2 and change path). Enabled types now: `task.created`, `task.completed`, `task.cancelled`. The database CHECK fixes the twelve-type taxonomy and the exact type→kind pairs; the service enforces current enablement. A CHECK alone proves neither existence, scoping nor enabled-kind authority.
6. **Tests** (W3; separate assertions):
   - DB: every out-of-catalog `event_type`/`subject_kind` and every wrong type→kind pair rejected (adversarial combinations); not-null; no `updated_at` column;
   - service: the nine structurally valid but disabled types refused; missing/mismatched workspace, cross-workspace subject or task, cross-task subject, unpersisted, detached, cross-session and deleted references refused;
   - atomicity, through the real owning transaction boundary: zero persisted changes to Task, AuditRecord and Event on (a) guard refusal, (b) Event flush failure, (c) failure after the Event write;
   - real PostgreSQL: all Events of one transaction share one `recorded_at` = transaction start; `sequence` follows insertion (fact) order; reads return `(recorded_at, sequence)` order within one Workspace and Task; gaplessness is **not** asserted;
   - repository exposes no update/delete; reads require workspace scope; `sequence` appears in no public return contract;
   - migration upgrade/downgrade run only against the disposable clean test database; no production or history-destructive downgrade is admitted.
   - The acceptance transaction is a controlled test caller using the existing `AuditService` and `Task`; no production call site is added.

**Not in scope**: API or read endpoint; Command Center/timeline UI (WP33/WP34); `RuntimeEventService` and any publication/outbox (Block 5 E2-D; ADR-0005 and A-12/A-14 deferrals unchanged); emission from existing services (separate decision below); RuntimeSession/Result/Decision kinds; actor attribution (ADW-02); trace IDs (WP67).

**Audit note**: writing an Event is part of the recording of a business mutation, not a business state change of its own; it needs no separate AuditRecord. The business mutation keeps its ADR-0005 audit in the same transaction.

### A-15 STOP triggers

Halt and escalate if any of these appears: wrong or absent workspace scope; wrong Task/subject linkage; a valid-but-disabled Event produced; caller-controlled ordering fields or cross-tenant exposure of `sequence`; business mutation, AuditRecord and Event not committed or failed together; any production caller/emitter or schema growth outside the deliverables allowlist above; clean-migration failure; any attempt to weaken or skip required tests. Existing CLAUDE.md stop conditions still apply.

### Acceptance Criteria

Given a Task mutation inside one transaction with its AuditRecord, `EventService.record` stores one Event whose fields satisfy Block 5 §4 and Invariants 1–10; any validation failure or failure of the business mutation leaves no Event, no AuditRecord and no mutation; Events for a Task are read only within its workspace and in `(recorded_at, sequence)` order.

### Emission from existing services — separate decision

Calling `EventService.record` from WP15/WP23 (e.g. `task.created` at business-request intake) touches the A-14 bounded synthetic scope (Block 5 §7). It is **not** part of A-15. Options for the Owner, later:
- (a) a small A-14 scope extension adding `task.created` emission to the intake path, with its own review; or
- (b) leave emission to the WPs that introduce real Task transitions (WP29/WP31).
Recommendation: (a) once WP18 core is merged, because WP04 Step 7 needs Events from the start of the flow.

### Disposition of WP18's "ADW-07 must define, at minimum"

| Item | Disposition |
|---|---|
| Event identity and semantics | Block 1 + Block 5 |
| Event vs AuditRecord vs delivery state | Block 1 (non-identity) + Block 5 E2-D, E10 |
| correlation and causation | correlation: Block 5 E4; causation: deferred, non-blocking for MVP |
| source/provenance | Block 5 E5a (subject); producer deferred to ADW-02 |
| relationships to Task, EnterpriseObject, Business Operation, RuntimeSession, Actor | Task: E4; RuntimeSession: E5a kind (not enabled); Business Operation: via Task proxy; EnterpriseObject: none in MVP (Owner confirmed 2026-11-28, Р-5); Actor: deferred to ADW-02 |
| occurred/recorded/published/delivered time | recorded: E6; occurred = same transaction (E2-D); published/delivered: not applicable |
| immutability, retention, sensitive data | D10; retention outside architecture (D10 §9); E7 |

### Historical A-05 source-attribution findings

Numbering from the pre-A-15 entry is retained for cross-reference. See the pinned revision above for the original analysis.

1. `C3_COMPONENT.md` → `MVP_WORK_PACKAGE_PLAN.md` (this entry's Event
   field list, circular).
2. GC-002 → `D09_RELATIONSHIP_MODEL.md`, for `Event`→`Task`/source
   (corrected 2026-08-05).
3. WP20's field list → `PRE-CODING-BRIEF.md` §5.2, which doesn't
   actually contain it.
4. GC-002 → `D09_RELATIONSHIP_MODEL.md`, for `AuditRecord`→aggregate
   (corrected 2026-08-06).
5. GC-002 → `D09_RELATIONSHIP_MODEL.md`, for `ContextPackage`→`Task`
   (corrected 2026-08-06).
6. `DECISION_0002` → D09 §5.8, for a "Relationship Context"/
   `ContextPackage` naming-coincidence finding: the cited §5.8 does
   not exist in the current D09 or its available iteration drafts;
   the historical finding may still be valid, but its cited basis is
   unverifiable from the current repository corpus (found 2026-08-08
   while drafting A-06).

## WP19 — AuditRecord Model 🟡

**Slice 2b (AL):** A-34 admits the Result audit path for the first WP28 writer, with ADR-0027 and the total attribution CHECK addendum.

**A-18, option A (Owner Р-31 / Р-32).** Migration `wp19_02` adds nullable
UUID paths for AgentDefinition and RuntimeSession without subject FKs or
indexes. One CHECK covers all seven paths and existing audit rows keep
their stored values. Both new kinds remain closed to application writes.

**P-A18** moves validation, trusted Workspace rejection and atomic
rollback evidence from Block 6 §7 step 2 to step 3. The obligations in
A-18 rev2 §3 apply to each first admitted writer amendment in the WP14
and WP21 remainders. The scope and sequencing are bound to A-18 rev2
SHA-256 `cff27be1a40afd567b80922c1d5b6af74520b3f7eacde0d767b4037368fcdb72`,
record `BIZZI-OWNER-PACKET-P-R31-R32-2026-11-29`, receipt SHA-256
`23aeffe24cbfca74c8dfdfaed8ae07a8fb867412da2b39978e5077c90f6f0206`.

Current bounded synthetic disposition: see A-14 in WP15 and the plan. Older
schema/workshop readiness text below is retained historical baseline, not a
claim that the current synthetic implementation grants production scope.

Amended by A-11 (`MVP_WORK_PACKAGE_PLAN.md` § Gate C — Amendments;
approved 2026-09-06 by Project Owner). The authorized scope is the minimal
operational audit core below; actor attribution remains deferred.

- **Goal**: high-impact actions create immutable audit records.
- **Dependencies**: WP13, WP16 (schema foundation). Actor attribution on
  the audit record additionally needs WP16's deferred half
  (`ActorContext`, still blocked on ADW-02). **Who** acted (`ActorContext`)
  remains independent of **what** was acted on (ADR-0014 Q1/Q2).
- **Deliverables**:
  - `AuditRecord` model, migration, tests.
  - An **append-only** repository: insert and read only; no update or delete
    path is implemented. Read methods are workspace-scoped (ADR-0004).
  - A minimal `AuditService.record(...)`, called by state-changing service
    methods per ADR-0005.
  - The business mutation and its audit record are written through **one
    SQLAlchemy session and one transaction** — if the mutation does not
    commit, neither does its audit record, and vice versa.
  - `workspace_id` is **required and indexed** (ADR-0004). An ordinary caller
    does not pass it as a free value: `AuditService` derives it from the
    already-loaded workspace-scoped subject or from a trusted mutation
    envelope.
  - Five nullable subject-reference columns, one per accepted D1 subject kind:
    `Workspace`, `EnterpriseObject`, `User`, `WorkspaceMembership`, `Task`.
    Each holds that kind's canonical audited-subject identity per the accepted
    Q2 decision §3.
  - **Exactly one** subject-reference column is populated per committed record,
    enforced at the database persistence boundary (accepted Q2-EX-O1).
  - **No persisted `subject_type` or kind token.** Subject kind is determined
    structurally by which column is populated.
  - **Write-time validation contract**: a caller does not pass an arbitrary
    subject UUID; `AuditService` accepts a trusted loaded subject or mutation
    envelope; the service determines the permitted subject path, canonical
    primary key and workspace; the repository accepts an already-validated
    representation; a workspace mismatch or unsupported subject kind rejects
    the whole transaction. This is the explicit recorded mechanism Q2-RI
    requires where database FK enforcement is absent. Without this, the
    exactly-one constraint guarantees only that one UUID is present, not that
    it ever denoted a real subject.
  - The five subject-reference columns are **not foreign-key constraints**.
    No delete behavior is selected or pre-approved.
  - Action is recorded as a **named constant** (`AuditActions.*` per ADR-0005),
    never an ad-hoc string.
  - Content is recorded as a **field-level diff**, not a full snapshot — WP19's
    own conservative interim choice, narrower than GC-007's recommended
    Alternative C.
  - **Every state-changing mutation within the authorized operational slice**
    requires atomic audit — WP19's own conservative interim choice, more
    conservative than GC-006's recommended Alternative A. The initial callable
    slice covers `EnterpriseObject` and `Task` mutations needed by WP13 and
    WP15. Other subject kinds remain schema-supported — all five columns exist
    — but require their own applicable workspace/context source and service
    authorization before use.
    `User` in particular has no `workspace_id` of its own, so the source of the
    required `AuditRecord.workspace_id` remains unestablished for it pending
    `ActorContext`/ADW-02.
  - **Not in scope**: actor attribution (`ActorContext`, WP16's deferred
    remainder, blocked on ADW-02) and D09 R10 attribution modeling; foreign-key
    constraints and any delete behavior; audit query or API surface; GC-006's
    curated allowlist; GC-007's field-sensitivity marking; any relationship to
    `Event`/WP18; audited `AgentDefinition` mutations.
  - **Naming reconciliation, bounded**: for the bounded A-11 implementation,
    `AuditService.record(...)` persists an `AuditRecord`. This is the
    implementation target for ADR-0005's authoritative audit-trail write. It
    does not identify `AuditRecord` with Domain Event, resolve the
    Event/AuditRecord relationship, or amend ADR-0005's accepted text.
- **Definition of Done**:
  - A state-changing service method and its audit record commit or fail
    together, through one session and one transaction.
  - `workspace_id` is present, non-null and indexed on every committed record,
    and is derived by the service rather than supplied freely by the caller.
  - Repository read methods are workspace-scoped.
  - Every committed `AuditRecord` has exactly one populated subject-reference
    column, and the database rejects zero or more than one.
  - Subject kind is derivable from the populated column alone; no
    `subject_type` column exists.
  - The repository exposes no update or delete path.
  - The write-time validation contract rejects an unsupported subject kind or
    a workspace mismatch by failing the whole transaction.
  - Actions are recorded from named constants only; audit content is a
    field-level diff.
  - No foreign-key constraint is created on any subject-reference column, and
    no delete behavior is selected.
- **Acceptance Criteria**:
  - A mutation without its audit record cannot commit — atomicity test in both
    directions.
  - A committed `AuditRecord` retains its populated subject-reference value and
    its structural subject-kind determination independently of later subject
    lifecycle state or loss of live dereferenceability. This criterion neither
    requires nor authorizes physical subject deletion.
  - Inserting a record with zero populated subject-reference columns is rejected
    by the database; so is inserting one with two or more.
  - A record whose subject reference was never validated against a loaded
    subject cannot be produced through the service path.
  - An `AuditRecord` that cannot be resolved to what it audited is not a
    complete audit record (ADR-0014).
- **Estimated Complexity**: M–L (transactional correctness is the risk driver).
- **Risk**: Medium — must be revisited once GC-001-dependent entities (e.g.,
  `WorkspaceProviderConfiguration`, which will hold credential references)
  exist, per the Implementation Readiness Review's finding that the diff-only
  default is only safe until then.
- **Blocked on**: nothing for the authorized scope above. The deferred
  actor-attribution remainder remains blocked on ADW-02. WP19 does not depend on
  WP18 (PR #31).
- **AuditRecord subject-kind trigger.** Before implementation introduces an
  auditable mutation for a persisted identity form not already covered by
  accepted AuditRecord subject authority, consult
  `00_ARCHITECTURE/07_AUDIT/ADW07_Q2_ST_SUBJECT_TYPE_RANGING_RULE_DECISION.md`.
  Pointer only; the canonical rule is in that record.
- **Owner**: Engineering.

## WP20 — ContextPackage Model 🔴

**A-22 (Р-58/Р-59).** A-06 is replaced for the admitted P1 synthetic path only. The standalone immutable package copies the C2-1 allowlist with scoped provenance and its own audit under ADR-0024. No RuntimeEvent.

Blocked by Amendment A-06 (`MVP_WORK_PACKAGE_PLAN.md` § Gate C —
Amendments; approved 2026-08-08 by Project Owner). Not a field-list
narrowing like A-02/A-04 — there is no approved field set to narrow to.

- **Goal**: context package stores sources, constraints, confidence,
  expiry — **none of these four fields has an approved source.**
  `docs/planning/PRE-CODING-BRIEF.md` §5.2 — this entry's own cited
  source — describes a context snapshot surviving `RuntimeSession`
  termination but never states this field list; `ContextPackage`
  otherwise appears in that document only once, as a bare entity name in
  the Architecture Traceability list. This is one of the six confirmed
  source-attribution discrepancies identified as of 2026-08-08 (see
  WP18's entry, #3: WP20's field list → `PRE-CODING-BRIEF.md` §5.2,
  which doesn't actually contain it).
- **Dependencies**: WP13, WP15; **blocked pending clarification of the
  governing domain source (candidate governing workshop: ADW-06 —
  Knowledge and Memory)**. `00_ARCHITECTURE/06_KNOWLEDGE/` does not
  exist as a directory — the candidate workshop is wholly undrafted, not
  partially.
- **Deliverables**: **BLOCKED pending clarification of the governing
  domain source.** No `ContextPackage` model, migration, repository,
  service, API, or field list is authorized until the governing
  workshop defines context/knowledge semantics, retention, and
  relationships. (The prior wording's "model/repository/service"
  deliverable was also premature scope of the kind A-02/A-04 already
  corrected elsewhere — noted in passing; it is not the point of this
  amendment.)
- **Relationship to Task**: not resolved by any approved source. GC-002
  (`50_IMPLEMENTATION/GATE_C_ARCHITECTURE_DECISION_PROPOSALS.md`)
  remains an unapproved proposal; its governance note (corrected
  2026-08-06) removed the false attribution of `ContextPackage`→`Task`
  to D09, which scopes to six other concepts (Enterprise Object, Actor,
  Work Item, Decision, Business Operation, Runtime Session) and does not
  mention ContextPackage. Fixing the citation did not resolve the
  underlying gap: `ContextPackage`'s relationship to `Task` still has no
  approved source anywhere.
- **Important distinction from A-05**: Unlike WP18, no approved document
  explicitly assigns `ContextPackage` to ADW-06. ADW-06 is identified
  only as the best-supported candidate governing workshop, inferred from
  its published scope overlapping "context" (and loosely "retention").
  This amendment therefore records an inference rather than an
  established authority attribution.
- **Definition of Done for unblock**:
  - The governing domain source is identified, completed, and approved
    (candidate governing workshop currently: ADW-06).
  - `ContextPackage` field shape and relationship semantics have an
    approved source.
  - WP20 receives a subsequent schema-scope amendment.
  - Only then may model/migration/tests begin.
- **Acceptance Criteria**: not determinable until the above unblock
  sequence completes.
- **Estimated Complexity**: M (pending re-estimate once the governing
  workshop defines actual scope).
- **Risk**: High — blocked pending an approved governing domain source;
  the best-supported candidate governing workshop (ADW-06) is currently
  unwritten.
- **Owner**: Project Owner, then Engineering.
- **Blocking prerequisite**: approved governing domain source (candidate
  governing workshop currently: ADW-06).

The candidate governing workshop (currently ADW-06) will need to define
at least:
- `ContextPackage` identity and its relationship to `Task` and
  `RuntimeSession`
- the field set — including whether sources, constraints, confidence,
  and expiry are the right fields at all
- retention and expiry semantics
- how a context snapshot survives `RuntimeSession` termination (the
  behavior `PRE-CODING-BRIEF.md` §5.2 already describes, without fixing
  a schema for it)
- immutability rules for a persisted context snapshot

Unlike WP18, the blocking conclusion does not depend on ADW-06
ultimately proving to be the governing workshop. Even if another
workshop is later identified, the underlying problem is unchanged: the
field set, relationship semantics, and persistence shape currently have
no approved source. This amendment blocks implementation because the
authoritative source is missing — not because ADW-06 has been
established as that source.

ADW-06 Stage 1 is published and is the governing semantic source this entry waited for: ContextPackage is a standalone, immutable, create-only, Workspace-scoped aggregate (C1-1 O2, final per C3-6), with the closed allowlist of Р-50 and creation together with the session start (Р-53, P1). This clears a semantic prerequisite only: **A-06 stays in force** and WP20 stays 🔴 until a separately approved WP20 amendment. Decisions Р-44, Р-49, Р-50, Р-53 (2026-12-01); provenance in `00_ARCHITECTURE/06_KNOWLEDGE/ADW_06_DECISION_REGISTER.md`.

## WP21 — RuntimeSession Model 🟡

**Slice 2a (AI/AJ):** A-26 adds the start-v2 binding with both human audits. A-27 admits the synthetic conclusion transition, evidence, hand-off and α audit. Reconciliation and Result remain separate.

**A-24 (Р-62).** One human-performed start in the synthetic tests. Commit package and audit, session and immutable transition, its audit and durable idempotency fact atomically. E1 is self-describing. Conclusion, reconciliation, execution and Event enablement remain deferred.

**A-16 foundation only.** Approved by the Project Owner under Р-21, record
`BIZZI-OWNER-PACKET-K-R21-R22-2026-11-29`. A-16 rev2 SHA-256
`0b86c0dd3dc2186742af4c354278dae895539ec4dbaa62a1c283bac251a3e9c6`.

- **Goal**: workspace-scoped RuntimeSession identity with optional typed links
  to Task (D09 R5) and AgentDefinition (R12).
- **Dependencies**: WP08 ORM/migrations, WP12a Workspace, WP14 A-10
  AgentDefinition foundation, WP15 A-04 Task foundation, D09 R5/R12 and
  ADR-0004. WP18 A-15 is delivered (Q-053 and Q-054). WP14's deferred
  runtime/configuration remainder (R12 §7, ADR-0013, GC-001/ADW-05) is
  removed as a blocker for the schema foundation only. The foundation
  needs no Provider/Model resolution or EventService call.
- **Deliverables**: one registered model and migration `wp21_01` after
  `wp18_01`, with the five fields and simple typed foreign keys fixed
  by A-16 rev2. Includes schema tests and synchronized verification pins.
- **Definition of Done**: exact Owner-approved schema, clean migrations
  and tests, R-15 evidence, exact-head hosted CI and independently
  authorized Record L. Completion applies to the foundation.
- **Acceptance Criteria**: exactly the A-16 rev2 schema, zero application
  writers and no public surface. Rollback-only synthetic fixtures use
  same-Workspace targets or null references. WP21 stays 🟡 while its
  remainder is open.
- **Estimated Complexity**: L.
- **Risk**: High — Workspace agreement, historical fixity and creation
  authority remain to be addressed by a future admitted creator. R12 is
  approved and A-15 delivered; WP14's runtime/configuration remainder
  remains a blocker for WP21 runtime, lifecycle and creation.
- **Owner**: Project Owner (A-16 scope and decisions for the deferred
  remainder), then Engineering.

**Deferred remainder.** Session lifecycle, creation authority, context
and other runtime links, attribution, Provider/Model resolution and
session Event enablement remain outside A-16. WP27, WP31 and Gate D
retain their current readiness.

**Original backlog wording replaced by A-16** (formatting omitted):

```text
- Dependencies: WP14 (🟡 — specifically WP14's deferred runtime/
  configuration remainder, not its schema foundation), WP15, WP18 (🔴).
- Deliverables: blocked on three independent prerequisite classes:
  WP18's Event-model block; the unresolved RuntimeSession ↔
  AgentDefinition relationship, which ADR-0013 explicitly leaves outside
  D09 and requires a separate Class A architecture decision; and WP14's
  deferred runtime/configuration remainder (including runtime
  Provider/Model resolution under GC-001/ADW-05). The `AgentDefinition`
  schema foundation is now authorized, but none of those three blockers
  is resolved by A-10.
- Definition of Done: not determinable until WP18 is unblocked, the
  RuntimeSession ↔ AgentDefinition relationship has an explicit approved
  architecture decision, and the WP14 deferred runtime/configuration
  concerns required by WP21 are resolved.
- Acceptance Criteria: not determinable until all three prerequisite
  classes above are resolved.
```

ADW-05 Stage 1 decides the session lifecycle (`running` → `concluded`; disposition `completed`/`failed`), significant transition records, version guard, replay and reconciliation rules, retries as new sessions, exactly one Task on the MVP path, and the pinned effective configuration (chapter §§4, 7). This note admits nothing: see the cumulative admission gates in `00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md` §5 (table) and §6 (B3-6). ADW-05 Stage 1 decisions Р-36 to Р-40 (2026-11-29/30); provenance in `00_ARCHITECTURE/05_RUNTIME/ADW_05_DECISION_REGISTER.md`.

ADW-06 Stage 1 (Р-53): the start record carries the bound ContextPackage identifier with the E1 pin; package creation and start commit atomically in one human-performed request (P1), with same-key arbitration before fresh work and final validation at the commit boundary. The start writer needs its own WP21 amendment (P-A18 obligations, admitted RuntimeSession action, B1-6 transition record, RuntimeEvent disposition). Decisions Р-44, Р-49, Р-50, Р-53 (2026-12-01); provenance in `00_ARCHITECTURE/06_KNOWLEDGE/ADW_06_DECISION_REGISTER.md`.

## WP22 — API Error and Response Standard 🟢

- **Goal**: consistent errors, validation responses, request IDs,
  pagination rules.
- **Dependencies**: WP06, WP10.
- **Deliverables**: shared error/response envelope, applied across every
  WP13–WP21 endpoint; per-HTTP-request identifier generation and
  propagation, transferred from WP10 by Amendment A-07 — this
  identifies one HTTP request lifecycle only and does not define,
  implement, alias, or constrain Domain Event correlation, causation,
  provenance, distributed tracing, or cross-request workflow identity
  (ADW-07/ADW-08 territory, undecided). GC-005 (uniform 404 vs.
  membership-level 403) is open but low-risk — ADR-0012 §6 selects
  uniform `not_found` for WP22's generic HTTP error mapping, an
  engineering-contract choice within the space R-07 permits, not a
  consequence R-07 forces; build against it. GC-005 itself remains
  `Proposed`, neither approved nor foreclosed.
- **Definition of Done**: every domain-facing API endpoint returns the
  standard error envelope on failure, per ADR-0012 — see Amendment A-08.
  Operational/infrastructure endpoints (e.g. `/health`) are outside that
  envelope's scope.
- **Acceptance Criteria**: a client can rely on one error shape across
  the domain-facing API; operational/infrastructure endpoints (e.g.
  `/health`) are outside that guarantee — see Amendment A-08.
- **Estimated Complexity**: S–M.
- **Risk**: Low.
- **Owner**: Engineering.

## WP23 — Business Request Intake API 🟢

A-20 (Р-47, [ADR-0022](../docs/adr/0022-bounded-synthetic-wp23-content-and-r9.md)) admits bounded synthetic request content after owner authorization and persists it with exact R9, both audits, and the existing Task Event in the endpoint transaction. The response is still the Task ID alone. Real data, new callers and product exposure require separate authority.

Under A-17 / P4-A17 ([ADR-0021](../docs/adr/0021-bounded-synthetic-task-created-emission.md)), the endpoint-owned synthetic transaction also contains the required `task.created` Event. Event refusal or failure rolls back the entire transaction. Transaction lifecycle, response, rejection precedence, and expiry remain as defined by the admitted synthetic contract.

Current bounded synthetic disposition: see A-14 in WP15 and the plan. Older
schema/workshop readiness text below is retained historical baseline, not a
claim that the current synthetic implementation grants production scope.

- **Goal**: authenticated user creates request, object, and task.
- **Dependencies**: WP13, WP15, WP16, WP22.
- **Deliverables**: the first real business-facing endpoint.
- **Definition of Done**: one API call produces a persisted
  `EnterpriseObject` + `Task` pair, correctly workspace-scoped.
- **Acceptance Criteria**: an authenticated user submits a request and
  receives a task ID.
- **Estimated Complexity**: M.
- **Risk**: Low, assuming WP13/15/16/22 are complete.
- **Owner**: Engineering.

## WP24 — Agent Selection and Assignment 🟡

**A-23 (Р-61).** Exactly one active AgentDefinition in the trusted Workspace before configuration resolution. Recheck under the shared Workspace predicate lock. No persisted assignment or product definition writer.

- **Goal**: task assigned to Process Analysis Agent by explicit rule.
- **Dependencies**: WP14 (🟡 — specifically WP14's deferred runtime/
  configuration remainder, not its schema foundation), WP15, WP23.
- **Deliverables**: blocked — assignment requires the deferred
  AgentDefinition runtime/configuration semantics needed to select and
  assign an agent; the six-field schema foundation alone is insufficient.
- **Estimated Complexity**: M.
- **Risk**: High — inherits WP14's deferred runtime/configuration block,
  not its now-unblocked schema foundation.
- **Owner**: Project Owner → Engineering.

ADW-05 Stage 1: exactly one `active` AgentDefinition, selected at the start of a human-requested run and revalidated at session start; no persisted assignment; realizes WP02's Chief Orchestrator step for MVP (Р-38 B2-9). Selection is not authorization (chapter §5). ADW-05 Stage 1 decisions Р-36 to Р-40 (2026-11-29/30); provenance in `00_ARCHITECTURE/05_RUNTIME/ADW_05_DECISION_REGISTER.md`.

## WP25 — Minimal Context Assembly 🟡

**Slice 2a (AI/AJ):** Slice 2a projects the immutable P1 package together with the pinned selector and definition. P1 still creates and audits the package inside the start transaction.

**A-25 (Р-63).** The independently admitted S4c exact Task/R9 reader and evidence precede WP25. Assemble by value under locks inside P1. Any refusal leaves neither mutation or its artifacts.

- **Goal**: task and related object produce a valid context package.
- **Dependencies**: WP20, WP23, WP24 (🟡).
- **Deliverables**: blocked transitively via WP24.
- **Estimated Complexity**: M.
- **Risk**: High — inherits the block.
- **Owner**: Engineering, after WP24 clears.

ADW-05 Stage 1: an attempt consumes context only as an immutable input from durable sources supplied before start (chapter §8, B4-7). WP25 stays blocked through WP20 (A-06); this note authorizes no context relationship. Owner decision Р-40 (`BIZZI-OWNER-PACKET-V-R40-2026-11-30`), 2026-11-30. External adopted source `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW05_BLOCK4_RESOLUTION_CONFIGURATION_TOOLS_CONTEXT_2026-11-30_rev2.md`, SHA-256 `08fe498c04fbe09e9769a8b36978492066cfe12200f6cc998bcc4324f983a762`. Recording receipt SHA-256 `4c3a24652d708c9cb22ea60af3adf316642fab507aeb61d271eada00e2a99330`.

ADW-06 Stage 1: assembly reads the exact Task and its one admitted R9 `business_request` under the approved contract, copies only the closed allowlist as original values with provenance, and runs inside the human-performed start request (P1); a refusal writes no context row, mutation audit or domain Event, while required refusal and security signals are preserved. WP25 stays blocked through WP20 (A-06) and needs its own scope, the exact-source read admission and the implemented reader (Block 2 §4 inv. 7). Decisions Р-44, Р-49, Р-50, Р-53 (2026-12-01); provenance in `00_ARCHITECTURE/06_KNOWLEDGE/ADW_06_DECISION_REGISTER.md`.

## WP26 — LLM Provider Adapter 🔴

**Slice 2a (AI/AJ):** A-28 admits the bounded canonical conversion contracts for slice 2a. Product-runtime WP26 and D-15 remain open.

- **Goal**: provider-independent interface returns a structured test
  response.
- **Dependencies**: WP09 and WP25 (🟡); ADW-05 and separate
  product-runtime admission remain open. Р-27 satisfies the GC-001
  target-shape prerequisite only.
- **Deliverables**: the `Provider`/`Model` catalog has a provisional
  target shape under GC-001. Option D defers realization. WP26 remains
  blocked on its remaining dependencies and applicable product-runtime
  admission.
- **Estimated Complexity**: L.
- **Risk**: High — Critical Path, direct dependency on GC-001/ADW-05.
- **Owner**: Project Owner (GC-001, ADW-05) → Engineering.

Owner decision Р-27 (`BIZZI-OWNER-PACKET-N-R27-R28-2026-11-29`), 2026-11-29. External adopted source `workflow_BIZZI/2026-11-26_audit/DRAFT_ACR_GC001_ADW05_2026-11-29_rev5.md`, SHA-256 `ee9149b1e7e7266a5b181883087228629263c1a5e142f1c89841591db1f9278d`. Recording receipt SHA-256 `afe0411af700bf19517b9003414d004e865e05e912d5ef857e3be81d495f7958`.

**2026-11-30:** ADW-05 ratified GC-001 A identity semantics and confirmed MS-012 as provider-adapter transport only (superseding "ADW-05 … remain open" above for those two points only). WP26 still depends on WP09 and WP25 and on its independent product-runtime admission (Р-27 D4). Under D-15 (Р-27 D2), the scoped design must be prepared when the first real provider is planned for product runtime and approved before its use; the ADR-0004 exception applies where tables are introduced. Owner decision Р-40 (`BIZZI-OWNER-PACKET-V-R40-2026-11-30`), 2026-11-30. External adopted source `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW05_BLOCK4_RESOLUTION_CONFIGURATION_TOOLS_CONTEXT_2026-11-30_rev2.md`, SHA-256 `08fe498c04fbe09e9769a8b36978492066cfe12200f6cc998bcc4324f983a762`. Recording receipt SHA-256 `4c3a24652d708c9cb22ea60af3adf316642fab507aeb61d271eada00e2a99330`.

## WP27 — Agent Runtime Execution 🔴

**Slice 2b (AL):** A-33 adds the private post-commit continuation; a Result failure does not alter the already committed conclusion.

**Slice 2a (AI/AJ):** A-29 implements the one-use synthetic continuation through the amended start and conclusion. No independent execution entry or same-session retry is admitted.

- **Goal**: one controlled session executes and stores output.
- **Dependencies**: WP17 (🟡), WP21 (🔴), WP25 (🟡), WP26 (🔴).
- **Deliverables**: blocked — this is the actual agent execution loop, the
  single most complex work package in Gate D, and it sits directly
  downstream of every Critical Path item.
- **Estimated Complexity**: XL.
- **Risk**: High.
- **Owner**: Engineering, after all upstream Critical Path items clear.

ADW-05 Stage 1 decides C7 semantically (configuration pinned at start, observed facts at conclusion) and the durable output hand-off (chapter §§7, 9). WP27 still depends on WP17, WP21, WP25 (through WP20) and WP26; its admission must define the mismatch/unobserved-model rule before provider use. This note admits nothing: see the cumulative admission gates in `00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md` §5 (table) and §6 (B3-6). ADW-05 Stage 1 decisions Р-36 to Р-40 (2026-11-29/30); provenance in `00_ARCHITECTURE/05_RUNTIME/ADW_05_DECISION_REGISTER.md`.

## WP28 — Structured Recommendation Result 🟡

**Slice 2b (AL):** A-31 delivers the bounded immutable synthetic Result and scoped read-only replay. A-35 defers W3 recovery under D-26.

- **Goal**: result includes summary, recommendation, confidence,
  assumptions.
- **Dependencies**: WP27 (🔴).
- **Deliverables**: blocked transitively.
- **Estimated Complexity**: M.
- **Risk**: Medium once WP27 clears — the result-shaping logic itself is
  not high-risk.
- **Owner**: Engineering.

ADW-05 Stage 1: one immutable Result per completed session, recorded separately and idempotently from the durable hand-off by the α service Actor once admitted; needs a fixed Result identity and its own D5/Q2-ST audit-subject authority and admitted action (chapter §§6, 9). This note admits nothing: see the cumulative admission gates in `00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md` §5 (table) and §6 (B3-6). ADW-05 Stage 1 decisions Р-36 to Р-40 (2026-11-29/30); provenance in `00_ARCHITECTURE/05_RUNTIME/ADW_05_DECISION_REGISTER.md`.

**Slice 3a (AO):** A-36–A-41 admit one deterministic Review after confirmed
fresh Result recording. The Review preserves the Result and Task. D-28 defers
W4 recovery. WP29 human Decision, Events, and full validation remain outside
this bounded synthetic slice.

## WP29 — Human Approval Flow 🟡

**Slice 3b (AQ):** A-43 and A-46 admit the exact synthetic human operations
and replay contract, with D-27 under A-47. This is a bounded prior-packet
admission; the full approval WP remains open.

- **Goal**: approver can approve, reject, or request rework.
- **Dependencies**: WP16, WP17 (🟡), WP28 (🟡).
- **Deliverables**: blocked transitively, though the approval mechanics
  themselves (independent of what's being approved) are low complexity.
- **Estimated Complexity**: M.
- **Risk**: Medium.
- **Owner**: Engineering.

ADW-05 Stage 1: a passing validation is required before human approval; review is not approval; approver eligibility and separation of duties are decided by the ADW-03/WP29 policy (chapter §6, B3-9). ADW-05 Stage 1 decisions Р-36 to Р-40 (2026-11-29/30); provenance in `00_ARCHITECTURE/05_RUNTIME/ADW_05_DECISION_REGISTER.md`.

## WP30 — Decision Record and Events 🟡

**Slice 3b (AQ):** A-42/A-45/A-48 deliver a bounded immutable Decision,
typed audit and scoped proof. Events remain deferred.

- **Goal**: decision and related events/audit records persisted.
- **Dependencies**: WP18, WP19, WP29 (🟡).
- **Deliverables**: blocked transitively.
- **Estimated Complexity**: M.
- **Risk**: Medium.
- **Owner**: Engineering.

## WP31 — Task and Session Completion 🟡

**Slice 3b (AQ):** A-44 owns a separately governed Task outcome in the same
transaction. Approve completes, Reject cancels and rework retains active.
A-49 shares the start-path Task lock and orders fresh attempts.

- **Goal**: task/session statuses close consistently with result
  references.
- **Dependencies**: WP21 (🔴), WP30 (🟡).
- **Deliverables**: blocked transitively; simple once unblocked (a state
  transition plus a reference write).
- **Estimated Complexity**: S–M.
- **Risk**: Medium — inherits the block, low intrinsic complexity.
- **Owner**: Engineering.

ADW-05 Stage 1: a concluded session never changes its Task; Task completion remains a separate governed act (chapter §4, B1-9). ADW-05 Stage 1 decisions Р-36 to Р-40 (2026-11-29/30); provenance in `00_ARCHITECTURE/05_RUNTIME/ADW_05_DECISION_REGISTER.md`.

## WP32 — Internal End-to-End Demo 🟡

- **Goal**: full scenario runs from request to visible approved result.
- **Dependencies**: WP23–WP31.
- **Deliverables**: integration only — no new logic.
- **Estimated Complexity**: M (integration effort).
- **Risk**: Medium — first time every piece runs together; integration
  risk, not design risk.
- **Owner**: Engineering.


## Recorded cross-reference · S0-N exercise (2026-11-23)

Authority reference: recorded Owner Block `GATE-D-S0-N-SEMANTICS-ACCEPTANCE`, accepted source SHA-256 `238a44be9fdb95c3cc53b444ec50f11766f46707d06bd505196f22e9c0c44c73`. Recording receipt: `workflow_BIZZI/2026-10_adw02/mvp_revision_2_owner_records_audit_2026-10-04/gate_d_s0_n_semantics_2026-11-23_RECORDING.json`, SHA-256 `ce441fbc3904173977acb271de337eb02ab9aa89904d733f0ad31eea0d69bc15`. Recording verified by `workflow_BIZZI/2026-10_adw02/c01_gate_d_s0_n_semantics_recording_claude_verification_2026-11-23/VERIFICATION_RECORDING_GATE_D_S0_N_SEMANTICS_CLAUDE_2026-11-23.md`, SHA-256 `e195e9ec9879bae072ebad8d2c346ec49c72d6a79d512f3851a1cc3ffed90286`. These are external governance records, not repository implementation evidence.

The accepted N boundary is a deterministic offline contract exercise on synthetic fixtures only: no domain reads or writes, real RuntimeSession/ContextPackage, provider/model/SDK, credentials, network, tools, delegation, business effects or retries. AgentDefinition, Task and Workspace are fixture values, not live records or actors. Approve/reject/rework are test observations only and never a business Decision or authorization. Technical evidence requires a separate scope and cannot be a hidden domain store.

N does not demonstrate durable context. PRE-CODING-BRIEF §5.2 remains unchanged for real sessions; N creates no such session. In-memory fixture values or a technical report do not satisfy that requirement. Class A, P, D5 / Q2-ST subject-kind extensions, and persistence models are not accepted by N. Moving to P requires a new architecture decision.

Provider/model remain OPEN. WP statuses, dependencies, deliverables, acceptance criteria and Definition of Done are unchanged: N closes no WP, including WP24–WP29, WP26 or WP32, and does not pass Gate D. A-14/A-12, the unapproved status of A-13 and ADR-0019 admission remain unchanged. Implementation, fixtures and execution are not authorized by this documentary synchronization.

Future fixture shapes must be explicitly test-only: they are not an approved canonical envelope or WP26 adapter interface. Product reuse requires an ACR. A separate implementation/admission scope must locate the stub in test-only code outside product runtime paths, bind exact fixtures and authorize any technical evidence. No run quota is granted here.
