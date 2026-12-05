# MVP Work Package Plan

Version: 1.0
Status: Active Implementation Plan
Implementation Track: 50_IMPLEMENTATION
Scope: WP00–WP93

Related Documents:
- PB050_Bizzi_Reference_Implementation_Architecture.md
- PB051_Backend_Service_Architecture.md
- PB052_Agent_Runtime_Implementation.md
- PB053_Context_Engine_Implementation.md
- PB054_Knowledge_Graph_Implementation.md
- PB055_Decision_Engine_Implementation.md
- PB056_Command_Center_Implementation.md
- PB057_API_and_Integration_Implementation.md
- PB058_Authentication_and_Authorization_Implementation.md
- PB059_Event_Bus_and_Observability_Implementation.md
- CORE_Canonical_Data_Model.md
- CORE_Architecture_Traceability_Matrix.md
- CORE_Simplicity_and_Usability_Principles.md

Primary Owner:
- AG009 Enterprise Architect

Product Owner:
- AG002 Chief Orchestrator

Implementation Owner:
- AG080 Runtime Manager

Audit Owner:
- AG003 AI Auditor

---

## 00. Executive Summary

This document converts the full WP00–WP93 roadmap into a dependency-driven implementation plan.

The 94 work packages are not a single linear prerequisite chain.

They are divided into:

- MVP Critical Path;
- MVP Hardening;
- Post-MVP Platform Expansion;
- Future Productization.

Core principle:

```text
94 work packages describe the roadmap.
Only the critical path blocks the first working product.
```

The first Bizzi MVP must prove one complete business flow:

```text
User Request
  -> Enterprise Object
  -> Task
  -> Context Package
  -> One Agent Runtime Session
  -> Recommendation / Result
  -> Human Approval or Rejection
  -> Decision Record
  -> Event and Audit Trail
  -> Command Center View
  -> Memory Entry
```

---

## 01. MVP Product Scenario

### First Business Scenario

A user submits a business-process problem.

Bizzi:

1. creates an enterprise object and task;
2. assigns one configured analysis agent;
3. assembles relevant context;
4. executes an agent session;
5. returns a structured recommendation;
6. requests human approval when required;
7. records the decision and outcome;
8. emits events and audit records;
9. displays the result in the Command Center;
10. stores the validated lesson in Enterprise Memory.

### MVP Agent Scope

The MVP does not implement 83+ independent coded agents.

It implements one generic runtime and a minimal set of configured roles:

- Chief Orchestrator;
- Process Analysis Agent;
- Reviewer / Auditor;
- Human Approver;
- optional Knowledge Curator.

Agent differences should initially be configuration, prompts, capabilities, permissions, and tool bindings — not separate software architectures.

---

## 02. Priority Classes

| Priority | Meaning |
|---|---|
| P0 — Critical | Blocks the first end-to-end MVP demonstration |
| P1 — Required | Required for MVP release quality but may not block the earliest internal demo |
| P2 — Next | Valuable immediately after MVP validation |
| P3 — Later | Post-MVP platform expansion |
| P4 — Future | Productization, scale, or advanced enterprise features |

---

## 03. Delivery Gates

| Gate | Scope | Exit Condition |
|---|---|---|
| Gate A — Product Definition | WP00–WP04 | Scenario, user, value, acceptance criteria approved |
| Gate B — Engineering Foundation | WP05–WP12 | Local stack runs with API, DB, migrations, tests, CI |
| Gate C — Platform Backbone | WP13–WP22 | Core objects, auth, events, audit, tasks, context records work |
| Gate D — First Vertical Slice | WP23–WP32 | Request-to-result-to-approval flow works end to end |
| Gate E — MVP Completion | WP33–WP39 | UI, memory, resilience, tests, deployment, documentation ready |
| Gate F — Post-MVP Platform | WP40–WP69 | Graph, orchestration, decision intelligence, integrations expanded |
| Gate G — Productization | WP70–WP93 | Multi-tenancy, marketplace, scale, enterprise deployment |

---

## 04. Critical Path

```text
WP00
  -> WP01
  -> WP02
  -> WP03
  -> WP04
  -> WP05
  -> WP06
  -> WP07
  -> WP08
  -> WP09
  -> WP13
  -> WP14
  -> WP15
  -> WP16
  -> WP18
  -> WP19
  -> WP20
  -> WP23
  -> WP24
  -> WP25
  -> WP26
  -> WP27
  -> WP28
  -> WP29
  -> WP30
  -> WP31
  -> WP32
  -> WP33
  -> WP34
  -> WP35
  -> WP36
  -> WP37
  -> WP38
  -> WP39
```

The earliest useful internal demo ends at WP32.
The release-quality MVP ends at WP39.

---

## 05. Infrastructure Boundary

Infrastructure and scaffolding end after WP22.

At that point Bizzi has:

- a runnable repository;
- backend and frontend shells;
- PostgreSQL and migrations;
- configuration and secrets handling;
- minimal authentication;
- canonical object models;
- task, event, audit, context, and runtime-session records;
- structured logging and health checks.

The first real business functionality starts at WP23, when a user can submit an actual business request that enters the execution flow.

---

## 06. Work Package Standard

Each work package follows this structure:

```yaml
id:
title:
priority:
phase:
depends_on:
blocks:
deliverable:
acceptance_criteria:
demo_value:
status:
```

Default status for all packages in this version: `Planned`.

---

# 07. Detailed Work Packages

## Gate A — Product Definition

| ID | Title | Priority | Depends On | Blocks | Deliverable / Acceptance Criteria |
|---|---|---:|---|---|---|
| WP00 | MVP Charter | P0 | — | WP01 | One-page scope, non-goals, owner, release definition approved |
| WP01 | Primary User Definition | P0 | WP00 | WP02 | Primary user persona and top pain documented |
| WP02 | First Business Scenario | P0 | WP01 | WP03 | Request-to-decision scenario written with example input/output |
| WP03 | MVP Value Hypothesis | P0 | WP02 | WP04 | Measurable user value and success signal defined |
| WP04 | Acceptance and Demo Criteria | P0 | WP03 | WP05 | End-to-end acceptance checklist and demo script approved |

**2026-07-20 — Gate A status:** WP00–WP04 Approved. Andrew recorded the retrospective PASS for PR #3 at approved commit 4166910 in [Gate A §8](GATE_A/GATE_A_REVIEW_AND_APPROVAL.md#8-project-owner-decision); merge 009ec90.

## Gate B — Engineering Foundation

| ID | Title | Priority | Depends On | Blocks | Deliverable / Acceptance Criteria |
|---|---|---:|---|---|---|
| WP05 | Repository Code Structure | P0 | WP04 | WP06 | `/backend`, `/frontend`, `/infra`, `/tests` structure committed |
| WP06 | Python and FastAPI Skeleton | P0 | WP05 | WP07, WP13 | API boots locally and exposes `/health` |
| WP07 | PostgreSQL Local Service | P0 | WP06 | WP08, WP14 | Database runs through Docker Compose and accepts connections |
| WP08 | ORM and Migration Setup | P0 | WP07 | WP13–WP20 | Initial migration applies and rolls back cleanly |
| WP09 | Configuration and Environment Model | P0 | WP06 | WP10, WP16 | Typed settings, `.env.example`, environment separation |
| WP10 | Structured Logging Foundation | P1 | WP09 | WP21, WP36 | JSON logs — see Amendment A-07 |
| WP11 | Test Framework and Quality Checks | P1 | WP06 | WP37 | Unit test command and lint/type checks pass |
| WP12 | CI Foundation | P1 | WP11 | WP39 | CI runs tests and quality checks on push/PR |

## Gate C — Platform Backbone

| ID | Title | Priority | Depends On | Blocks | Deliverable / Acceptance Criteria |
|---|---|---:|---|---|---|
| WP13 | EnterpriseObject Model | P0 | WP06, WP08 | WP14, WP23 | `EnterpriseObject` model and migration plus a bounded audited repository/service — see Amendments A-01, A-02, A-12; proposed A-13 boundary is unapproved |
| WP14 | AgentDefinition Model | P0 | WP13 | WP24, WP27 | Configurable agent definition with capabilities and permissions |
| WP15 | Task Model and Lifecycle | P0 | WP13 | WP23–WP32 | A-04 schema plus separately recorded create-only synthetic implementation; see publication amendment A-14; A-13 not approved |
| WP16 | Minimal Identity and Authentication | P0 | WP09 | WP17, WP23, WP29 | One authenticated human user and service/agent identities supported — see Amendment A-03 |
| WP17 | Role and Permission Checks | P1 | WP14, WP16 | WP27, WP29 | Basic RBAC for user, agent, reviewer, approver |
| WP18 | Event Model and Persistence 🟡 | P0 | WP08, WP13, WP15, WP19, ADW-07 Block 5 (approved) | WP21, WP30, WP34 | A-15 minimal MVP Event core: same-transaction Task mutation, AuditRecord and Event, with workspace-scoped ordered reads. See the [WP18 acceptance criteria](IMPLEMENTATION_BACKLOG.md#wp18-a15). |
| WP19 | AuditRecord Model | P0 | WP13, WP16 | WP30, WP36 | High-impact actions create immutable audit records — see Amendments A-09, A-11 |
| WP20 | ContextPackage Model | P0 | WP13, WP15 | WP25, WP27 | Context package stores sources, constraints, confidence, expiry — see Amendment A-06 |
| WP21 | RuntimeSession Model | P1 | WP14, WP15, WP18 | WP27, WP31 | Session lifecycle and links to task, agent, context implemented |
| WP22 | API Error and Response Standard | P1 | WP06, WP10 | WP23–WP39 | Consistent errors, validation responses, request IDs, pagination rules — see Amendments A-07, A-08 |

### Amendments

Amendments are recorded rather than applied silently: the original wording is
preserved here so the change and its reason remain auditable. Each requires
Project Owner approval before the amended criteria are binding.

**Date convention:** each Approval Record's `Decision Date` records when
the Project Owner decided; `Approved Commit or PR` records when that
decision was committed — these are two distinct events and are not
expected to fall on the same calendar date.

**WP13 historical A-13 proposal note (not the current import matrix).** Unapproved proposed integration boundary: A-13 proposes applying the common WP13/WP15 implementation limitations to EnterpriseObjectService and its repository. The mandatory `backend/tests/test_bounded_service_import_boundary.py` would prohibit production consumers outside the proposed pair; reopening follows decision item 9 of A-13. A-12 is unchanged.

| ID | WP | Date | Status | Change |
|---|---|---|---|---|
| A-01 | WP13 | 2026-08-02 | **Approved** | Acceptance criteria field `status` → `phase`. Original wording: *"CRUD model with canonical ID, type, status, owner, timestamps."* |
| A-02 | WP13 | 2026-08-03 | **Approved** | Deliverables field `EnterpriseObject model/repository/service, migration` → `EnterpriseObject model, migration`. Original wording (`IMPLEMENTATION_BACKLOG.md`): *"EnterpriseObject model/repository/service, migration."* |
| A-03 | WP16 | 2026-08-03 | **Approved** | Splits WP16 into a schema foundation (this PR: `User`, `WorkspaceMembership`, migration, tests, plus the `owner_id` FK backfills on `Workspace`/`EnterpriseObject` both prior migrations promised) and a deferred remainder (login, auth middleware, `ActorContext` resolution — blocked on ADW-02 and on ADR-0005/WP19). Original wording: *"One authenticated human user and service/agent identities supported"* stated as a single undivided deliverable. |
| A-04 | WP15 | 2026-08-04 | **Approved** | Deliverables field narrowed to model/migration/tests only, and the field list fixed to `id`, `workspace_id`, `phase`, `source_object_id`, `created_at`, `updated_at`. Original wording: *"`Task` model/repository/service implementing D07's state constitution (transition rules, authority, concurrency)"* with acceptance criteria *"Task states, owner, priority, source object, timestamps."* |
| A-05 | WP18 | 2026-08-05 | **Approved** | Not a field-list narrowing (there is no approved field set to narrow to) — a readiness and scope correction: WP18 status `🟢` → `🔴`, blocked pending ADW-07. Deliverables field `Event model/repository/service` withdrawn; no model, migration, repository, service, API, or field list is authorized until ADW-07 defines event semantics, correlation, provenance, relationships, and sensitive-data rules. Original wording (`IMPLEMENTATION_BACKLOG.md`): *"Deliverables: `Event` model/repository/service"*, acceptance criteria *"trace ID, correlation ID, type, source, timestamp."* |
| A-06 | WP20 | 2026-08-08 | **Approved** | Not a field-list narrowing (there is no approved field set to narrow to) — a readiness and scope correction: WP20 status `🟢` → `🔴`, blocked pending clarification of the governing domain source (candidate governing workshop: ADW-06). Deliverables field `ContextPackage model/repository/service` withdrawn; no model, migration, repository, service, API, or field list is authorized until the governing workshop defines context/knowledge semantics, retention, and relationships. Original wording (`IMPLEMENTATION_BACKLOG.md`): *"Deliverables: `ContextPackage` model/repository/service per `docs/planning/PRE-CODING-BRIEF.md` §5.2"*, acceptance criteria *"a context package created for a task remains readable after the originating session ends."* |
| A-07 | WP10, WP22 | 2026-08-11 | **Approved** | Transfers per-HTTP-request identifier generation and propagation from WP10 to WP22 — the first between-WP scope transfer in this amendment series (A-01–A-06 only narrowed or withdrew scope within one WP). WP10's Deliverables narrow to structured JSON logging only; status remains `🟢`, since the narrowed scope is genuinely delivered (`backend/app/core/logging.py`). WP22's Deliverables gain identifier generation/propagation, with an explicit Tier-6 boundary against Domain Event correlation, causation, provenance, distributed tracing, and cross-request workflow identity. Original wording (`MVP_WORK_PACKAGE_PLAN.md`, WP10): *"JSON logs with request and correlation identifiers."* |
| A-08 | WP22 | 2026-08-11 | **Approved** | Narrows WP22's Definition of Done and Acceptance Criteria from their unqualified `every endpoint`/`whole API` wording to the scope ADR-0012 actually establishes: the standardized error envelope and the one-error-shape guarantee both apply to domain-facing API endpoints; operational/infrastructure endpoints (e.g. `/health`) are outside both. A scope correction, not an editorial clarification — the prior wording on each field committed to more than ADR-0012 delivers. Widened from its original single-field draft (Definition of Done only) once Acceptance Criteria was found to carry the same over-broad claim from the same cause (ADR-0012 §2) — recorded as deliberate, not an accumulation. Original wording (`IMPLEMENTATION_BACKLOG.md`): Definition of Done — *"every endpoint returns the standard envelope shape."*; Acceptance Criteria — *"a client can rely on one error shape across the whole API."* |
| A-09 | WP19 | 2026-08-19 | **Approved** | Readiness and scope correction, per **ADR-0014** (Accepted): WP19 status `🟢` → `🔴`, blocked pending Q2 (the persisted `AuditRecord` subject-reference shape) under ADR-0014's routing obligation, which uses ADW-07 as the future semantic destination named by `DECISION_0002` — not inherited from WP18; PR #31 already established WP19 does not depend on WP18. Deliverables gain an explicit requirement: the persisted `AuditRecord` must durably identify its audited subject (ADR-0014 Q1, shape-neutral — no dedicated reference column mandated). Also corrects two citation errors in the Deliverables field, found while verifying this amendment and unrelated to ADR-0014's own content: "GC-006's own conservative Alternative B" and "GC-007's diff-only shape" both attributed an interim default to the wrong proposal's recommendation — GC-006 recommends Alternative A, GC-007 recommends Alternative C. The interim defaults themselves (Alternative B; plain diff) are unchanged; only the attribution is corrected to WP19's own choice rather than either GC item's recommendation, so `Risk`'s "diff-only default" language stays coherent. Original wording (`IMPLEMENTATION_BACKLOG.md`): Deliverables — *"GC-006 (which mutations count as high-impact) and GC-007 (snapshot vs. diff shape) are open but non-blocking for this WP specifically: use GC-006's own conservative Alternative B (treat every mutation as high-impact) and GC-007's diff-only shape as the interim default."* |
| A-10 | WP14 | 2026-08-24 | **Approved** | Readiness and scope correction: WP14 status `🔴` → `🟡`. ADR-0013, ADR-0015, ADR-0009 and ADR-0004 authorize the schema foundation with exactly `id`, `workspace_id`, `phase`, `owner_id`, `created_at`, `updated_at`. GC-001 and ADW-05 remain open and unresolved; they are removed as schema-foundation blockers only. No repository, service, or API is authorized in this scope; ADR-0005/WP19 still applies. Original wording (`IMPLEMENTATION_BACKLOG.md`): *"Dependencies: WP13; GC-001 approval (Critical Path); ADW-05 (Critical Path — not yet written)."* Deliverables, Definition of Done, and Acceptance Criteria were *"not determinable until both Critical Path items close."* |
| A-11 | WP19 | 2026-09-06 | **Approved** | Readiness and scope correction approved under the accepted ADR-0014 Q2 persisted-representation decision (`00_ARCHITECTURE/07_AUDIT/ADW07_Q2_PERSISTED_REPRESENTATION_DECISION.md`, ACCEPTED 2026-09-05), which closes the Q2 blocker A-09 recorded. Moves WP19 status `🔴` → `🟡` and narrows WP19 to a **minimal operational audit core**: `AuditRecord` model, migration, tests; an append-only repository (insert and read only); a minimal `AuditService.record(...)`; the business mutation and its audit record written through one SQLAlchemy session and one transaction; a required, indexed `workspace_id` (ADR-0004); five nullable subject-reference columns for `Workspace`, `EnterpriseObject`, `User`, `WorkspaceMembership`, `Task`, with database-enforced exactly-one and no persisted `subject_type`; action as a named constant; content as a field-level diff; every state-changing mutation within the authorized operational slice is treated as requiring atomic audit — WP19's own conservative interim choice, and GC-006's curated allowlist is still not adopted within that slice; the initial callable slice covers `EnterpriseObject` and `Task` mutations needed by WP13 and WP15, while other subject kinds remain schema-supported but require their own applicable workspace/context and service authorization before use. **Schema-only would not discharge the blocker**: a callable `AuditService` — not a table — is the unblocking unit. **Unblocking effect, precisely**: a callable `AuditService` is required to unlock the deferred audited-service work for WP13 and WP15. It also removes one prerequisite for later WP14 service work, but does **not** authorize or unblock audited `AgentDefinition` mutations: standalone `AgentDefinition` (ADR-0015, no `enterprise_objects` row) is not covered by the current five-kind AuditRecord subject contract and requires separate D5 / Q2-ST subject-kind or mapping authority, in addition to WP14's other unresolved runtime/configuration gates. Subject-reference columns are **not** FK constraints: Q2-RI admits absent database FK enforcement only "where durable correctness, validation, and historical subject resolvability are established through another explicit, recorded mechanism", which this amendment supplies as a write-time validation contract; creating real FKs would additionally require selecting a delete behavior, which the Q2 decision §8 neither selects nor pre-approves and which D3 §5 leaves expressly undecided. Actor attribution is **excluded** and remains with WP16's deferred remainder and ADW-02; D09 R10 remains unmodeled. Original opening wording (`IMPLEMENTATION_BACKLOG.md`, Deliverables, first sentence of a longer field): *"`AuditRecord` model/repository/service, atomic with the mutation it audits (ADR-0005)."* |
| A-12 | WP13 | 2026-09-24 | **Approved** | Restores to WP13's Deliverables the audited-service half that A-02 deferred while `AuditService` did not exist, and narrows the Acceptance Criteria from the unqualified `CRUD works` to a bounded operation set. Records a bounded deferral of ADR-0005's post-commit `RuntimeEvent` emission. Wording being widened (`IMPLEMENTATION_BACKLOG.md`, as amended by A-02): *"EnterpriseObject model, migration."* |
| A-13 | WP15, WP13 | — | **Not approved; deferred** | Adds bounded Task create/archive/unarchive and scoped repository without schema changes; common internal-use import gate for both Task and EnterpriseObject service/repository pairs; records retained D07 limitations, R9 exclusion and WP15-specific RuntimeEvent deferral. No production integration authority. The approval attribution was erroneous and is withdrawn. Original wording (`MVP_WORK_PACKAGE_PLAN.md`, WP15 row): *"Task states, owner, priority, source object, timestamps implemented — see Amendment A-04"*. |
| A-14 | WP13, WP15, WP16, WP19, WP23 | 2026-10-11 | **Exact-byte adoption recorded separately** | Current bounded synthetic disposition; A-13 remains unapproved, A-12 unchanged; publication authority is the Owner register/write record, not the historical proposal. |
| A-15 | WP18 | 2026-11-28 | **Approved** | Readiness and scope correction under ADW-07 Block 5 ([approved decision](../00_ARCHITECTURE/07_AUDIT/ADW07_BLOCK5_MINIMAL_MVP_EVENT_RECORD_DECISION.md), 2026-11-28). WP18 `🔴` → `🟡`, narrowed to a **minimal MVP Event core** (see WP18 in IMPLEMENTATION_BACKLOG.md). Unblock DoD item "ADW-07 is completed and approved" replaced by "ADW-07 Block 5 approved". Goal no longer includes trace ID; correlation = Task; source = subject. Emission from existing services is excluded and requires a separate decision. Original wording (`IMPLEMENTATION_BACKLOG.md`): Goal *"events stored with trace ID, correlation ID, type, source, timestamp"*; DoD for unblock *"ADW-07 is completed and approved. / Event semantics and field shape have an approved source. / WP18 receives a subsequent schema-scope amendment. / Only then may model/migration/tests begin."* |
| A-16 | WP21 | 2026-11-29 | **Approved by Owner, Р-21** | WP21 `🔴` → `🟡` for the five-field RuntimeSession schema foundation with simple typed FKs (record `BIZZI-OWNER-PACKET-K-R21-R22-2026-11-29`; A-16 rev2 SHA-256 `0b86c0dd3dc2186742af4c354278dae895539ec4dbaa62a1c283bac251a3e9c6`). R12 resolves the agent-link prerequisite and A-15 delivers the Event core. WP14's deferred runtime/configuration remainder is removed as a blocker for the foundation only; it still blocks runtime, lifecycle and creation. See the WP21 backlog for scope and original wording. |
| A-17 | WP15, WP23 | 2026-11-29 | **Approved by Owner, Р-22** | Within the A-14 synthetic intake, `TaskService.create` records exactly one `task.created` after the Task audit. [ADR-0021](../docs/adr/0021-bounded-synthetic-task-created-emission.md) records the placement and bounded P4-A17 decision. The existing endpoint transaction includes the Event and rolls back the entire intake if it fails. A-14 expiry and separate execution admissions remain in force. |
| A-18 | WP19 | 2026-11-29 | **Approved by Owner, Р-31 / Р-32** | Option A adds two nullable UUID audit subject paths and the seven-path CHECK without admitting writers. P-A18 moves validation, Workspace rejection and atomic rollback evidence from Block 6 §7 step 2 to each kind’s first admitted writer amendment in step 3. WP19 stays 🟡. Record `BIZZI-OWNER-PACKET-P-R31-R32-2026-11-29`, receipt SHA-256 `23aeffe24cbfca74c8dfdfaed8ae07a8fb867412da2b39978e5077c90f6f0206`; A-18 rev2 SHA-256 `cff27be1a40afd567b80922c1d5b6af74520b3f7eacde0d767b4037368fcdb72`. |
| A-19 | WP14 | 2026-12-01 | **Approved by Owner, Р-43** | Admit one internal human-performed AgentDefinition creation service under Q07 owner-only policy, reading the trusted request scope and auditing the same-transaction typed subject under P-A18. Creation starts in `active`. No endpoint, lifecycle changes, schema, config or Event. WP14 stays 🟡, existing dependency graph preserved. |
| A-20 | WP13, WP15, WP23 | 2026-12-01 | **Approved by Owner, Р-47** | For the admitted synthetic intake, commit six bounded immutable request fields on the existing business_request EO and the Task’s R9 pointer to that exact fresh EO. Keep the endpoint-owned transaction, both audits, existing Task creation Event and task-id-only response. [ADR-0022](../docs/adr/0022-bounded-synthetic-wp23-content-and-r9.md) records P4-A20. |
| A-21 | WP14 | 2026-12-02 | **Approved by Owner, Р-57** | Synthetic-only no-call catalog and Workspace enablement; one resolver; reconstructable immutable E1 pin; [ADR-0023](../docs/adr/0023-synthetic-no-call-catalog-and-e1.md). WP graph unchanged. |
| A-22 | WP20 | 2026-12-02 | **Approved by Owner, Р-58** | Replaces A-06 for the admitted P1 synthetic slice only. One immutable ContextPackage, exact C2-1 content and provenance, and an independently authorized, audited create in the start transaction. Bounded ADR-0005 no-emission disposition. |
| A-23 | WP24, WP14 A-19 lock only | 2026-12-02 | **Approved by Owner, Р-61** | Exactly one active AgentDefinition in the trusted Workspace, selected before assembly and revalidated at commit. A-19 and start take the same Workspace FOR NO KEY UPDATE lock. No persisted assignment. |
| A-24 | WP21 | 2026-12-02 | **Approved by Owner, Р-62** | One synthetic, human-requested P1 start with immutable transition, E1, package binding, audit and idempotency. Existing typed links retained. Bounded no-emission disposition for runtime_session.started. |
| A-25 | WP25 | 2026-12-02 | **Approved by Owner, Р-63** | Assembly inside P1, one consistent exact Task/R9 view. Effective only with the S4c reader implemented and evidenced before assembly. |

**A-01 rationale.** WP13's original criteria were written before D07
(`D07_STATE_SEMANTICS.md`) was approved and closed on 2026-07-22. D07 §6
defines Phase, Status, Outcome, Progress, and Health as orthogonal dimensions
and LAW-D07-15 prohibits collapsing them into "one universal authoritative
`status` field" — so a `status` column carrying lifecycle values cannot be
implemented as literally specified. D07 §6.1 defines Phase as "where is the
subject in its governed lifecycle," which is the dimension WP13 actually
needs.

Under the Authority Hierarchy (`00_ARCHITECTURE/ARCHITECTURE_SPECIFICATION.md`
§3), D07 is a Tier 2 constitutional decision and this plan is Tier 4, so the
plan is what gives way. The amendment applies an approved decision; it does
not make a new one, and requires no Architecture Change Request under
DECISION_0003 §11.

Governed by `docs/adr/0009-enterprise-object-phase-lifecycle.md`, which fixes
the three permitted values (`active`, `archived`, `superseded`), the permitted
transitions, and the entities that do **not** inherit this lifecycle. Derived
in `docs/adr/DOMAIN_REVIEW_ENTERPRISE_OBJECT.md`.

**A-02 rationale.** `IMPLEMENTATION_BACKLOG.md`'s WP13 Deliverables field, as
originally written, instructs a future reader to build a repository and
service layer for `EnterpriseObject`. ADR-0005 requires audit-inside-transaction
for every state-changing service method, and `AuditService` does not exist
until WP19 — writing the service now would either violate ADR-0005 or
silently pull WP19's dependency forward. This is the same failure mode A-01
corrected for `status`: a live planning document instructing a breach of an
accepted ADR. WP13's actual implementation already scopes correctly — model
and migration only, no repository or service, matching WP12a's precedent —
this amendment brings the written Deliverables field into agreement with
what was built and with ADR-0005.

### Amendment Approval Record (A-01, A-02)

```text
Decision: Approved (A-01, A-02)
Decider: Andrew (Project Owner)
Decision Date: 2026-08-03
Approved Commit or PR: PR #13 (`docs/domain-review-enterprise-object`)
```

**A-03 rationale.** WP16's Deliverables were written as one undivided
line before two of its prerequisites were confirmed unresolved: ADR-0010
(this session) scopes `WorkspaceMembership` but explicitly does not
approve GC-004 itself, and `User`'s field shape has no approved source at
all — ADW-02 (Identity and Workspace Boundary), the domain workshop that
owns identity and credential mechanics, is unwritten
(`ADW_01_CORE_DOMAIN_SEMANTICS.md` §10 lists it as deferred beyond
ADW-01). Shipping `User` with credential fields now would settle ADW-02's
scope by migration rather than by decision — the same irreversibility
Architecture Review Checklist question 4 exists to catch, and the same
treatment `EnterpriseObject.type` already got for its own unenumerated
values. The schema foundation (bare `User` identity, the already-scoped
`WorkspaceMembership`, and the two FK backfills two earlier migrations
already promised) has no such gap and proceeds; login, auth middleware,
and `ActorContext` resolution do not, until ADW-02 exists for the
credential model and `AuditService` (WP19) exists for anything
state-changing (ADR-0005).

### Amendment Approval Record (A-03)

```text
Decision: Approved (A-03)
Decider: Andrew (Project Owner)
Decision Date: 2026-08-03
Approved Commit or PR: PR #19 (`feat/wp16-user-workspace-membership`)
```

**A-04 rationale.** Two separate corrections converge on this amendment.

First, the same failure mode A-02 already corrected for WP13:
`IMPLEMENTATION_BACKLOG.md`'s WP15 entry specifies "`Task`
model/repository/service implementing D07's state constitution
(transition rules, authority, concurrency)" and "every D07-defined
transition implemented; invalid transitions rejected at the service
layer" — a service layer now, which ADR-0005 still forbids until
`AuditService` exists at WP19.

Second, `docs/adr/DOMAIN_REVIEW_TASK_LIFECYCLE.md` re-derived WP15's
field list from D01–D10 and WP02 directly. Against the original stated
criteria ("Task states, owner, priority, source object, timestamps"),
by category:

- **Excluded**, of the originally stated fields: `owner` (Domain Review
  §6 — a column that can only reference `users` would be a false
  contract, since WP02's actual assignee is an agent, not a human; also
  no demonstrated need for a human-only target) and `priority` (§5 — no
  approved source and no demonstrated need; WP02 is one task, nothing to
  prioritize against).
- **Replaced**: `states` becomes the precise `phase` — five values
  derived from D10 §6/§8 Invariant 6 (§3), with its transition graph
  fixed separately by `docs/adr/0011-task-phase-transition-graph.md`
  (§3a identified the graph, not just the value list, as underdetermined
  by the sources alone).
- **Retained, in a limited form**: `source object` becomes
  `source_object_id`, the N≤1 subset of D09 R9's approved 0..N
  cardinality (§7) — a recorded simplification, not a domain limit.
- **Retained as-is**: timestamps (`created_at`, `updated_at`).
- **Additionally examined and not added** — none of these were in
  WP15's original stated criteria, so their absence is a considered
  exclusion, not a removal: `progress` (§4 — an approved D07 dimension
  with no approved value shape), `title`, `description` (§8 — not
  attested by WP02 or any approved source; the descriptive content
  belongs to the `EnterpriseObject`/recommendation, not `Task`).

Field list fixed to exactly `id`, `workspace_id`, `phase`,
`source_object_id`, `created_at`, `updated_at` — six fields, all with a
sourced basis (§10 of the Domain Review). Model, migration, and tests
only; no repository, service, or API, matching WP12a/WP13/WP16's
precedent.

### Amendment Approval Record (A-04)

```text
Decision: Approved (A-04)
Decider: Andrew (Project Owner)
Decision Date: 2026-08-04
Approved Commit or PR: PR #20 (`docs/task-lifecycle-domain-review`)
```

**A-05 rationale.** WP18's stated criteria — "events stored with trace
ID, correlation ID, type, source, timestamp" — were checked directly
against every candidate source, the same standard A-04 applied to WP15,
and none held up:

- **D01–D10**: zero hits for "trace id" or "correlation id" anywhere in
  `00_ARCHITECTURE/01_DOMAIN/`. `D07_STATE_SEMANTICS.md` mentions only
  "Event Delivery State" as technical messaging infrastructure, unrelated
  to this entity's persisted fields.
- **`docs/c4/C3_COMPONENT.md`**: names the same five fields, but its own
  Source column cites `MVP_WORK_PACKAGE_PLAN.md` for them — it quotes the
  WP plan rather than grounding it, the same circularity the Task Domain
  Review found for `priority`.
- **ADW-07** (Events, Audit, and Provenance): `ARCHITECTURE_SPECIFICATION.md`
  names it as owning "event semantics... correlation" — exactly what
  WP18 needs — and it is unwritten. `00_ARCHITECTURE/07_AUDIT/` does not
  exist as a directory.
- **Relationship to Task/EnterpriseObject** (the `source` field's
  implied semantics): GC-002 (`GATE_C_ARCHITECTURE_DECISION_PROPOSALS.md`)
  remains an unapproved proposal. Its governance note originally cited
  `D09_RELATIONSHIP_MODEL.md` as governing `Event`→`Task`/source; D09
  scopes itself to six other concepts and never mentions Event. That
  citation was incorrect and has since been corrected in GC-002's
  governance note (2026-08-06), along with two further misattributions
  found in the same paragraph (`AuditRecord`→aggregate,
  `ContextPackage`→`Task`; see WP18's entry for the full enumeration).
  Correcting the citation does not resolve the underlying domain gap:
  `Event`'s relationship to `Task`/source still has no approved source.

Unlike A-02/A-04, this is not a narrowing to an approved subset — there
is no approved subset to narrow to. The amendment records WP18 as
blocked and withdraws the premature `Event` model/repository/service
deliverable wording (the same over-scope pattern A-02 corrected for WP13
and A-04 for WP15), pending ADW-07.

### Amendment Approval Record (A-05)

```text
Decision: Approved (A-05)
Decider: Andrew (Project Owner)
Decision Date: 2026-08-05
Approved Commit or PR: PR #22 (`docs/wp18-adw07-readiness-correction`)
```

**A-06 rationale.** WP20's stated criteria — "context package stores
sources, constraints, confidence, expiry" — were checked directly
against every candidate source, the same standard A-04/A-05 applied to
WP15/WP18, and none held up:

- **D01–D10**: `ContextPackage` is absent from D09's six declared
  concepts (Enterprise Object, Actor, Work Item, Decision, Business
  Operation, Runtime Session) and from its complete R1–R11 relationship
  matrix.
- **`docs/planning/PRE-CODING-BRIEF.md` §5.2**: this entry's own cited
  source. §5.2 describes a context snapshot surviving `RuntimeSession`
  termination, but never states the four-field list; `ContextPackage`
  otherwise appears in the document only once, as a bare entity name in
  the Architecture Traceability list.
- **Relationship to Task**: GC-002 (`GATE_C_ARCHITECTURE_DECISION_PROPOSALS.md`)
  remains an unapproved proposal. Its governance note originally cited
  `D09_RELATIONSHIP_MODEL.md` as governing `ContextPackage`→`Task`; D09
  scopes itself to six other concepts and never mentions ContextPackage.
  That citation was incorrect and has since been corrected in GC-002's
  governance note (2026-08-06), alongside the same source-attribution
  discrepancy found for `Event` and `AuditRecord` in the same paragraph.
  Correcting the citation does not resolve the underlying domain gap:
  `ContextPackage`'s relationship to `Task` still has no approved
  source.
- **No interim stand-in**: unlike WP19, which has GC-006/GC-007 as
  named non-blocking interim defaults, WP20 has no equivalent — nothing
  stands in for the missing field-set source.

**Important distinction from A-05.** Unlike WP18, no approved document
explicitly assigns `ContextPackage` to ADW-06. ADW-06 is identified only
as the best-supported candidate governing workshop, inferred from its
published scope (`ARCHITECTURE_SPECIFICATION.md`: "knowledge states,
memory, context, validation, learning, retention, and retrieval")
overlapping "context" (and loosely "retention"). This amendment
therefore records an inference rather than an established authority
attribution.

A-05's ADW-07 dependency rests on a direct citation:
`ARCHITECTURE_SPECIFICATION.md` names ADW-07 as owning "event
semantics... correlation," a field-level match to WP18's correlation
ID. A-06's ADW-06 dependency rests on inference alone: none of WP20's
four stated fields appears in ADW-06's description, "ContextPackage"
does not appear in `ARCHITECTURE_SPECIFICATION.md` at all, and the link
is drawn from the shared word "context." "Retention" loosely maps to
"expiry"; the other three fields have no match.

Unlike A-02/A-04, this is not a narrowing to an approved subset — there
is no approved subset to narrow to. The amendment records WP20 as
blocked pending clarification of the governing domain source (candidate
governing workshop: ADW-06) and withdraws the premature `ContextPackage`
model/repository/service deliverable wording (the same over-scope
pattern A-02 corrected for WP13 and A-04 for WP15).

Unlike WP18, the blocking conclusion does not depend on ADW-06
ultimately proving to be the governing workshop. Even if another
workshop is later identified, the underlying problem is unchanged: the
field set, relationship semantics, and persistence shape currently have
no approved source. This amendment blocks implementation because the
authoritative source is missing — not because ADW-06 has been
established as that source.

### Amendment Approval Record (A-06)

```text
Decision: Approved (A-06)
Decider: Andrew (Project Owner)
Decision Date: 2026-08-08
Approved Commit or PR: PR #23 (`docs/wp20-adw06-readiness-correction`)
```

**A-07 rationale.** A WP10↔WP22 identifier-ownership audit found that no
approved source establishes who generates the per-HTTP-request identifier
both WPs name: WP10's deliverable ("JSON logs with request and
correlation identifiers") is the only place in the current plan claiming
it as an output, and WP22 depends on WP10 — a dependency order consistent
with WP10 as generator, WP22 as consumer, but not stated outright
anywhere.

**Planning ownership model selected:** WP10 nominally owns identifier
support; WP22 will own generation and propagation through this explicit
scope transfer. Existing authority does not independently establish that
WP10 must generate the identifier — an earlier draft of this finding
overstated a well-supported inference as a repository fact, corrected
here.

Verified against `backend/`: `app/core/logging.py` implements the JSON
formatter WP10 promised; no request or correlation identifier exists
anywhere in the codebase. WP10's narrowed scope (JSON logging alone) is
genuinely delivered — its status marker is not corrected to `🔴`, only
its written Deliverables are narrowed to match what's actually there,
consistent with the marker staying accurate rather than the WP being
reopened.

No precedent exists in A-01 through A-06 for transferring scope between
WP numbers — each prior amendment narrowed, withdrew, or split scope
within a single WP. This is recorded as the first instance of that shape,
not as an application of an existing one.

**Boundary recorded for WP22's transferred scope:** the identifier
identifies one HTTP request lifecycle only. It is a Tier-6 API/runtime
observability concern. It does not define, implement, alias, or
constrain Domain Event correlation, causation, provenance, distributed
tracing, or cross-request workflow identity — those remain ADW-07 and
ADW-08 territory, undecided. This boundary is a scope clarification, not
a new architectural decision — it asserts nothing about Tier-2 domain
concepts, only declines to claim anything about them.

### Amendment Approval Record (A-07)

```text
Decision: Approved (A-07)
Decider: Andrew (Project Owner)
Decision Date: 2026-08-11
Approved Commit or PR: PR #27 (`docs/a07-wp10-wp22-identifier-scope-transfer`)
```

**A-08 rationale.** ADR-0012 resolves WP22's envelope-scope alternative
as error-only, and explicitly places operational/infrastructure
endpoints such as `/health` outside that envelope's scope — they have no
current error path to govern and are consumed by orchestration tooling,
not application clients.

WP22's Definition of Done and Acceptance Criteria, as originally
recorded, both stated a broader guarantee than ADR-0012 establishes:
Definition of Done read "every endpoint returns the standard envelope
shape"; Acceptance Criteria read "a client can rely on one error shape
across the whole API." Both are unqualified, and both are broader than
the scope ADR-0012 §2 delivers. This narrows both to match the scope
established by ADR-0012 and WP22's existing planning boundary.

Classified as a scope correction, not an editorial clarification, on the
same reasoning A-02 and A-04 established: a WP's Definition of Done and
Acceptance Criteria are each read by a future auditor as a commitment in
their own right, and this repository's own convention (A-05, A-06) treats
"Definition of Done" as an independently authoritative clause, not a
silent restatement of Deliverables — the same reasoning extends to
Acceptance Criteria, which A-01 and A-04 already amended directly as
scope-bearing text, not descriptive prose. Excluding operational
endpoints and narrowing both fields' scope to the domain-facing API
withdraws recorded scope from what a literal reading of the prior text
promised on each — it is not merely restating what was already
understood.

This amendment does not define "domain-facing endpoint" as equivalent to
"WP13–WP21." WP13–WP21 is Deliverables' own historical scoping phrase,
for a different purpose, and is left untouched here; it is not reused as
the definition of either corrected field's scope, since WP13–WP21 is not
itself a durable semantic definition of "domain-facing API" — A-02/A-04
already removed API scope from some of those model WPs, and future
WP23–WP39 endpoints are domain-facing too. The corrected text for both
fields instead uses the semantic term "domain-facing API," matching
ADR-0012 §2's own boundary (application clients, not
operational/infrastructure consumers), not a WP-number list.

**Scope note:** as first drafted, this amendment narrowed only the
Definition of Done. Reviewing the full WP22 entry before commit surfaced
that Acceptance Criteria carries the identical over-broad claim, from
the identical cause (ADR-0012 §2) — leaving it uncorrected would have
left WP22's own entry internally inconsistent immediately after this
amendment landed: a domain-facing-scoped Definition of Done sitting next
to a whole-API-scoped Acceptance Criteria two lines below it. A-08 is
widened to cover both fields for that reason. This amendment has not yet
been merged or numbered against a PR, so no re-approval is formally
required — recorded here so the widening reads as deliberate, not as an
accumulation of unrelated changes.

**Definition of Done, corrected:** every domain-facing API endpoint
returns the standard error envelope on failure, per ADR-0012;
operational/infrastructure endpoints (e.g. `/health`) are outside that
envelope's scope.

**Acceptance Criteria, corrected:** a client can rely on one error shape
across the domain-facing API; operational/infrastructure endpoints (e.g.
`/health`) are outside that guarantee.

### Amendment Approval Record (A-08)

```text
Decision: Approved (A-08)
Decider: Andrew (Project Owner)
Decision Date: 2026-08-11
Approved Commit or PR: PR #28 (`docs/adr0012-a08-wp22-api-contract`)
```

**A-09 rationale.** ADR-0014 (Accepted, 2026-08-19) resolved Q1 of
WP19's subject-reference question — whether a persisted `AuditRecord`
must durably identify what it audited — as a new, shape-neutral Project
Owner decision, while leaving Q2 (the persisted structural shape of
that reference) explicitly open and creating a routing obligation that
uses ADW-07 — the future semantic destination already named by
`DECISION_0002` — as its resolution point. Unlike A-05/A-06, this is
not a case of an unwritten workshop leaving zero established
requirement — ADR-0014 itself is the requirement's authority. What it
shares with A-05/A-06 is the practical consequence: no model,
migration, repository, service, or field list satisfying the
requirement is authorized until Q2 resolves or an interim
representation is explicitly authorized, so WP19's status moves `🟢` →
`🔴` on the same readiness-and-scope-correction basis.

While drafting this amendment, the existing Deliverables wording —
"GC-006's own conservative Alternative B" and "GC-007's diff-only
shape" — was checked directly against GC-006 and GC-007's own
Recommendation sections (`GATE_C_ARCHITECTURE_DECISION_PROPOSALS.md`)
and found to misattribute both: GC-006 recommends Alternative A (a
curated allowlist), not B; GC-007 recommends Alternative C (diff-based,
with field-sensitivity marking), not diff-only B alone, and GC-007's
own text argues against B alone specifically on secret-exposure
grounds. Both interim defaults WP19 actually uses (Alternative B; plain
diff) are unchanged by this correction — only their attribution is,
from "the proposal's own recommendation" to "WP19's own conservative
interim choice." This keeps `Risk`'s existing "diff-only default is
only safe until then" language coherent rather than contradicted.

### Amendment Approval Record (A-09)

```text
Decision: Approved (A-09)
Decider: Andrew (Project Owner)
Decision Date: 2026-08-19
Approved Commit or PR: PR #32 (`docs/adr0014-auditrecord-subject-reference`)
```

**A-10 rationale.** ADR-0013 (Accepted, 2026-08-16) classified
AgentDefinition as a D02 EnterpriseObject; ADR-0015 (Accepted,
2026-08-23) resolved the physical-persistence question ADR-0013 itself
left open — standalone persistence is the MVP default for D02
EnterpriseObject specializations, and AgentDefinition uses it. Together
with ADR-0009 §5's phase-lifecycle rule (made applicable to
AgentDefinition by ADR-0013's own stated scope) and ADR-0004's
independent workspace-scoping rule, the minimum physical schema for
AgentDefinition is now authorized by the accepted domain decisions
together with the established Gate C schema conventions: `id`,
`workspace_id`, `phase`, `owner_id`, `created_at`, `updated_at` — no
more, no fewer.

What they jointly establish is narrower than WP14's original stated goal
("configurable agent definition with capabilities and permissions") —
this amendment authorizes only the six-field schema foundation, not
capabilities, permissions, Provider/Model-referencing fields, runtime
configuration, or RuntimeSession wiring.

GC-001 (Provider/Model catalog scope) and ADW-05 (capabilities-versus-
permissions boundary and AgentDefinition's broader runtime semantics)
are **not resolved** by this amendment or by ADR-0013/ADR-0015. Both
remain genuinely open. What changes is narrower and specific: neither
is a blocker for the six fields above, because none of those fields
references a Provider, a Model, a capability, or a permission. Each
concern remains deferred to the later Work Package or architecture
decision that actually consumes it; A-10 does not re-route or resolve
those concerns.

No repository, service, or API is authorized in this schema-foundation
scope. ADR-0005/WP19 prevents unaudited state-changing service work,
consistent with the schema-first treatment already used in Gate C.

Status moves `🔴` → `🟡`: a schema foundation is unblocked while a real
runtime/configuration remainder stays open. WP14 does not become `🟢`;
the schema foundation's readiness does not imply the WP is complete.

### Amendment Approval Record (A-10)

```text
Decision: Approved (A-10)
Decider: Andrew (Project Owner)
Decision Date: 2026-08-24
Approved Commit or PR: PR #35 (`docs/wp14-a10-planning-sync`)
```

**A-11 rationale.** The accepted Q2 persisted-representation
decision (2026-09-05) discharges ADR-0014's routing obligation and closes the
blocker A-09 recorded. What it does not do is authorize WP19's currently
recorded deliverable, which still reads `model/repository/service`. A-11
therefore adopts the narrowest scope that actually changes the critical path.

**Why not schema-only.** A-02 and A-04 deferred their repository/service work
specifically because ADR-0005 requires `AuditService`. A-10 likewise kept
repository/service work outside its schema foundation, with ADR-0005/WP19 as one
boundary alongside WP14's independent unresolved runtime/configuration concerns.
Narrowing WP19 to schema-only would create the table without providing the
callable audit boundary required by WP13 and WP15, and would remove none of
WP14's independent blockers. The unblocking unit is a callable service, not a
table.

**What it unblocks, and what it does not.** A callable `AuditService` unlocks
the deferred audited-service work for WP13 and WP15. For WP14 it removes one
prerequisite only: audited `AgentDefinition` mutations remain unauthorized,
because ADR-0015 gives `AgentDefinition` standalone persistence with no
`enterprise_objects` row, and the accepted Q2 contract covers five subject kinds
that do not include it. Extending coverage requires separate D5 / Q2-ST
subject-kind or mapping authority, and WP14's runtime/configuration gates
(GC-001, ADW-05) are untouched by this amendment.

**Why no foreign keys.** Q2-RI admits absent database FK enforcement only where
durable correctness, validation and historical subject resolvability come from
another explicit, recorded mechanism. A-11 supplies that mechanism as a
write-time validation contract rather than leaving the gap open. The positive
reason to avoid FKs is narrower and firmer: a real FK requires a delete
behavior, including by omission — `NO ACTION` is a behavior — and the accepted
Q2 decision §8 selects none and pre-approves none, while D3 §5 leaves FK action
expressly undecided and D3 §3 forbids implicit cascade deletion of
AuditRecords. `CASCADE` is excluded by D3 §3; `SET NULL` is excluded twice, by
D3 §1 and by Q2-EX-O1's exactly-one contract. Adding FK constraints later
remains available as a separate decision under §8's own conformance test.

**Workspace scoping.** ADR-0004 requires `workspace_id` on every MVP table
beyond `users` and `sessions`, and workspace-scoped repository signatures.
`AuditRecord` is not exempt. `User` is the one subject kind with no
`workspace_id` of its own, and multi-workspace audit semantics for a User
subject are unresolved pending `ActorContext`/ADW-02 — so while the table
carries all five subject columns, the first service slice is bounded to
subjects whose workspace is established without new semantics, primarily
`EnterpriseObject` and `Task`, which are what WP13 and WP15 need.

**Terminology.** ADR-0005 names the authoritative trail `AuditEvent`;
ADR-0014 and ADW-07 name the persisted artifact `AuditRecord`. A-11 does not
resolve that, and does not amend ADR-0005, but it cannot leave the
implementation target ambiguous either — an implementation whose ADR-0005
conformance is undecidable is not a conformant implementation. The bounded
reconciliation is stated in the approved Deliverables text.

#### A-11 approved WP19 field text

**Deliverables** (approved):

> Minimal operational audit core, per Amendment A-11:
> - `AuditRecord` model, migration, tests.
> - An **append-only** repository: insert and read only; no update or delete path is implemented. Read methods are workspace-scoped (ADR-0004).
> - A minimal `AuditService.record(...)`, called by state-changing service methods per ADR-0005.
> - The business mutation and its audit record are written through **one SQLAlchemy session and one transaction** — if the mutation does not commit, neither does its audit record, and vice versa.
> - `workspace_id` is **required and indexed** (ADR-0004). An ordinary caller does not pass it as a free value: `AuditService` derives it from the already-loaded workspace-scoped subject or from a trusted mutation envelope.
> - Five nullable subject-reference columns, one per accepted D1 subject kind: `Workspace`, `EnterpriseObject`, `User`, `WorkspaceMembership`, `Task`. Each holds that kind's canonical audited-subject identity per the accepted Q2 decision §3.
> - **Exactly one** subject-reference column populated per committed record, enforced at the database persistence boundary (accepted Q2-EX-O1).
> - **No persisted `subject_type` or kind token.** Subject kind is determined structurally by which column is populated.
> - **Write-time validation contract** (the explicit recorded mechanism Q2-RI requires where database FK enforcement is absent): a caller does not pass an arbitrary subject UUID; `AuditService` accepts a trusted loaded subject or mutation envelope; the service determines the permitted subject path, the canonical primary key and the workspace; the repository accepts an already-validated representation; a workspace mismatch or an unsupported subject kind rejects the whole transaction. Without this, the exactly-one constraint guarantees only that one UUID is present, not that it ever denoted a real subject.
> - **These columns are not foreign-key constraints** — see the A-11 rationale.
> - Action recorded as a **named constant** (`AuditActions.*` per ADR-0005), never an ad-hoc string.
> - Content recorded as a **field-level diff**, not a full snapshot — WP19's own conservative interim choice, narrower than GC-007's recommended Alternative C.
> - **Every state-changing mutation within the authorized operational slice** is treated as requiring atomic audit — WP19's own conservative interim choice, more conservative than GC-006's recommended Alternative A, which is not adopted inside the slice either. The initial callable slice covers `EnterpriseObject` and `Task` mutations, the ones WP13 and WP15 need. Other subject kinds remain schema-supported — all five columns exist — but require their own applicable workspace/context source and service authorization before use. `User` in particular has no `workspace_id` of its own, so the source of the required `AuditRecord.workspace_id` is not established for it pending `ActorContext`/ADW-02.
>
> **Not in scope**: actor attribution (`ActorContext`, WP16's deferred remainder, blocked on ADW-02) and D09 R10 attribution modeling; foreign-key constraints and any delete behavior; audit query or API surface; GC-006's curated allowlist; GC-007's field-sensitivity marking; any relationship to `Event`/WP18; audited `AgentDefinition` mutations.
>
> **Naming reconciliation, bounded**: for the bounded A-11 implementation, `AuditService.record(...)` persists an `AuditRecord`. This is the implementation target for ADR-0005's authoritative audit-trail write. It does not identify `AuditRecord` with Domain Event, resolve the Event/AuditRecord relationship, or amend ADR-0005's accepted text.

**Definition of Done** (approved):

> - A state-changing service method and its audit record commit or fail together, through one session and one transaction.
> - `workspace_id` is present, non-null and indexed on every committed record, and is derived by the service rather than supplied freely by the caller.
> - Repository read methods are workspace-scoped.
> - Every committed `AuditRecord` has exactly one populated subject-reference column, and the database rejects zero or more than one.
> - Subject kind is derivable from the populated column alone; no `subject_type` column exists.
> - The repository exposes no update or delete path.
> - The write-time validation contract rejects an unsupported subject kind or a workspace mismatch by failing the whole transaction.
> - Actions are recorded from named constants only; audit content is a field-level diff.
> - No foreign-key constraint is created on any subject-reference column, and no delete behavior is selected.

**Acceptance Criteria** (approved):

> - A mutation without its audit record cannot commit — atomicity test in both directions.
> - A committed `AuditRecord` retains its populated subject-reference value and its structural subject-kind determination independently of later subject lifecycle state or loss of live dereferenceability. This criterion neither requires nor authorizes physical subject deletion.
> - Inserting a record with zero populated subject-reference columns is rejected by the database; so is inserting one with two or more.
> - A record whose subject reference was never validated against a loaded subject cannot be produced through the service path.
> - An `AuditRecord` that cannot be resolved to what it audited is not a complete audit record (ADR-0014).

**Blocked on** (approved): nothing for the scope above; the deferred remainder — actor attribution — remains blocked on ADW-02.

### Amendment Approval Record (A-11)

```text
Decision: Approved (A-11)
Decider: Andrew (Project Owner)
Decision Date: 2026-09-06
Approved Commit or PR: PR #47 (`docs/wp19-a11-approved`)
```

### A-11-CLAR-01 — scope of the foreign-key exclusion, and the scoping-FK choice

```text
Status: Accepted
Decision Owner / Decider: Andrew (Project Owner)
Decision Date: 2026-09-07
```

This record clarifies A-11's wording **and** makes one binding implementation
choice. It does not amend A-11 and does not reopen the accepted Q2 persisted
representation decision, D3, or Q2-RI.

**The ambiguity.** A-11's Deliverables bullet excludes foreign keys for *the
five subject-reference columns*. Its `Not in scope` bullet reads `foreign-key
constraints and any delete behavior` without qualification. The two readings
differ on `audit_records.workspace_id`.

1. A-11's foreign-key exclusion is read narrowly: it applies to the five
   subject-reference columns and to them only.
2. Those five columns remain free of foreign-key constraints, and no delete
   behavior is selected or pre-approved for them. The accepted Q2 decision §8
   selects none; D3 §5 leaves FK action expressly undecided.
3. `audit_records.workspace_id` is outside that exclusion. It is ADR-0004
   workspace scoping, not an audited-subject reference.
4. As a Project Owner implementation decision recorded here — not as a
   consequence of ADR-0004, which requires the column and workspace-scoped
   access but no foreign key — `audit_records.workspace_id` carries a real
   foreign key to `workspaces.id`, matching every currently implemented
   workspace-scoped Gate C table (`enterprise_objects`, `tasks`,
   `agent_definitions`, `workspace_memberships`).
5. No explicit `ON DELETE` action is specified for it, matching those same
   tables, where `ondelete` appears in no model and no migration. Absence of an
   explicit clause is not absence of behavior: the resulting behavior is
   PostgreSQL's `NO ACTION`.
6. The consequence is accepted explicitly: while any audit records scoped to
   a workspace exist, that `workspaces` row cannot be physically deleted. This
   record selects no delete behavior for the audited-subject references, which
   remain foreign-key-free.

**A-12 rationale.** WP13's deferred audited-service half is unblocked and
unauthorized at the same time. A-12 restores it to WP13's Deliverables, narrows
the Acceptance Criteria to the bounded operation set A-12 authorizes, and
records a bounded deferral of ADR-0005's post-commit `RuntimeEvent` emission.
What follows establishes each of those.

**The narrowing was temporal, and its condition has expired.** A-02's recorded
reason is that `ADR-0005 requires audit-inside-transaction for every
state-changing service method, and AuditService does not exist until WP19`.
A-11's rationale states the converse directly: `A callable AuditService unlocks
the deferred audited-service work for WP13 and WP15`. WP19 is delivered and
merged as `2e8512d7`.

**No work package currently carries this scope.** A-02 removed repository and
service from WP13's Deliverables; A-11's approved Deliverables text lists only
the audit repository and `AuditService`, so the work is not in WP19 either. The
deferral phrase `deferred to WP19` in `IMPLEMENTATION_BACKLOG.md` means deferred
until WP19 exists, not transferred into WP19's scope — A-02's rationale says
`does not exist until WP19`, a date, not a destination. The work is therefore
unblocked and unauthorized at the same time, and A-12 is what removes that
gap.

**The code says the same.** `app/services/audit_actions.py` states that `a
constant existing here authorizes nothing by itself -- the create/update code
paths on EnterpriseObject and Task remain WP13/WP15 work`. `AuditService.record`
has no production caller; the static architecture test asserts that
`audit_service.py` is the only consumer of the repository write API. The audit
core is delivered and unused.

**No new action constants are required.** `ENTERPRISE_OBJECT_CREATED` and
`ENTERPRISE_OBJECT_UPDATED` already exist and are already admissible for the
`EnterpriseObject` subject type. An archive is an `updated` with the field-level
diff `{"phase": ["active", "archived"]}`. A-11's admissibility surface is
therefore not widened by A-12 — an important property, since widening it would
require revisiting A-11 rather than amending WP13.

**ADR-0005's `RuntimeEvent`, and why A-12 defers rather than reinterprets it.**
ADR-0005 (Accepted, 2026-07-11) states in its Decision section:

> After the transaction commits, the service emits a `RuntimeEvent` via
> `RuntimeEventService` for coordination/observability purposes.

`RuntimeEventService` does not exist. `Event` is WP18, whose Deliverables A-05
withdrew entirely pending ADW-07, and `ADW07_DECISION_INDEX.md` records ADW-07
as OPEN. A state-changing `EnterpriseObject` service written today cannot
satisfy that bullet, and an implementer deciding on its own that the emission
is not needed would be reinterpreting an accepted ADR without authority.

Three ways out. Only the Project Owner can choose.

**O1 — bounded, recorded deferral.** A-12's approved text states that WP13's
service does not emit a `RuntimeEvent`, that the obligation is not discharged,
and that it is inherited by whichever work package delivers
`RuntimeEventService`. The absence is made discoverable in the source, the way
`audit_actions.py` already documents `TASK_COMPLETED`'s deliberate absence.
Precedent is direct: A-11 performed exactly this kind of bounded reconciliation
for ADR-0005's own vocabulary, stating that `AuditService.record(...)` persists
an `AuditRecord` as the implementation target for ADR-0005's authoritative
audit-trail write, without amending ADR-0005. ADR-0005 also names
`TransactionManager.runInTransaction`, a mechanism that does not exist either,
and A-11 substituted one SQLAlchemy session and one transaction the same way.

**O2 — implement a minimal `RuntimeEventService` now.** Rejected on the same
ground A-05 used to withdraw WP18's Deliverables: event semantics,
correlation, provenance, relationships and sensitive-data rules are undefined
until ADW-07, so anything built now would either invent them or be replaced.

**O3 — amend ADR-0005.** Heavier than the situation needs, and it means editing
an accepted decision record. If the RuntimeEvent obligation is ever to be
dropped rather than deferred, that is the correct route, but nothing here
argues for dropping it.

**A-12 takes O1.** It is the only option that neither invents undecided
semantics nor edits an accepted record, and it leaves an explicit, attributable
trace of a known incompleteness rather than a silent one. WP13 neither
implements nor emits a `RuntimeEvent`; ADR-0005's obligation stands and passes
to the future work package that delivers `RuntimeEventService` once ADW-07 is
settled. The absence is held in place by a static test and by explanatory text
in the production module.

**Scope: WP13 alone.** WP15 goes to its own later decision. Its transition
authority, concurrency and the deliberately absent `TASK_COMPLETED` form an
independent area of risk, and combining the two would make the boundaries — and
the cause of any defect — harder to establish.

#### A-12 approved WP13 field text

**Deliverables** (approved, replacing the A-02 text):

> WP13's complete Deliverables, as amended. The first item was delivered under A-01/A-02; the remainder is the audited-service half restored by Amendment A-12:
>
> - The existing `EnterpriseObject` model and its Alembic migration, unchanged by A-12.
> - A workspace-scoped `EnterpriseObject` repository: insert, get-by-id within a workspace, and list-by-workspace. The two read methods take `workspace_id` explicitly (ADR-0004). Insert accepts an already-formed instance whose `workspace_id` the service has established, and takes no second `workspace_id` parameter of its own — a competing source of the same truth is a defect, not a safeguard. No delete path. No update method — an update mutates a loaded instance and is flushed, matching the audit repository's shape.
> - A bounded `EnterpriseObjectService` with exactly three operations: `create`, `archive`, `unarchive`.
> - `create` persists `workspace_id`, `type` and `owner_id`, and forces `phase` to `active` — ADR-0009 §3 admits only `creation -> active`. The instance is flushed before the audit write, because `AuditService.record(...)` requires a persistent subject with a persisted identity. Audited as `AuditActions.ENTERPRISE_OBJECT_CREATED` with a field-level diff whose `before` values are null.
> - `archive` and `unarchive` perform `active -> archived` and `archived -> active` only, audited as `AuditActions.ENTERPRISE_OBJECT_UPDATED` with the diff `{"phase": [before, after]}`.
> - `archive` and `unarchive` take `workspace_id` and the `EnterpriseObject` identity, load the subject through the repository's workspace-scoped get, and return not-found when the identity belongs to another workspace. They do not accept a freely supplied ORM subject.
> - All audit writes occur in the caller's session and transaction. Neither the service nor the repository commits or rolls back; the caller owns the transaction, matching the audit layer's contract.
> - No method on a mutation path returns a mutable ORM instance. `create` returns the new identity; callers that need the row read it back through the repository's workspace-scoped read.
> - No new action constants. The two existing `EnterpriseObject` constants and their A-11 admissibility entry are sufficient and unchanged.
>
> **Transitions into `superseded` are out of scope, and not because ADR-0009 forbids them.** ADR-0009 §3 permits `active -> superseded` and `archived -> superseded`. They are excluded because D10 §12 Binding consequence 4 requires supersession to record a D09-typed relationship, the general relationship mechanism is not designed, and the model deliberately carries no `superseded_by_id`. Unimplementable today, not prohibited.
>
> **Not in scope**: any API, controller or route — that is WP23, itself blocked through WP16 on ADW-02; mutation of `type` or `owner_id`, neither of which has approved change semantics; any delete path, since D10 §5.1 forbids unqualified deletion, D10 §12 Binding consequence 3 makes a generic `is_deleted` a defect, and physical deletion is separately constrained by D10 §8 Invariant 5; WP15's `Task` service; actor attribution, still blocked on ADW-02.
>
> **RuntimeEvent, deferred and recorded**: WP13's service does not emit a `RuntimeEvent`. ADR-0005's post-commit emission obligation is neither discharged nor reinterpreted by A-12; it is inherited by whichever work package delivers `RuntimeEventService`, which cannot be WP18 until ADW-07 defines event semantics. The absence is stated in the service module so a future reader finds it without reading this amendment.

**Definition of Done** (approved):

> - Every mutation and its audit write use the caller's same session and transaction. Neither module commits or rolls back. When the caller rolls back after any mutation or audit failure, neither change becomes durable; the modules do not and cannot enforce that the caller handles the failure correctly.
> - Every repository read takes `workspace_id`; a request for another workspace's object returns not-found because the query never matches, with no special code path.
> - `create` yields `phase = active`, with the migration's `server_default` proven by a direct-insert test rather than by the Python default alone.
> - `archive` and `unarchive` reject every transition other than the two they implement, including any attempt to reach `superseded`.
> - No mutation-path method returns a mutable ORM instance.
> - Neither module contains an executable commit or rollback call, asserted statically in the shape WP19 already uses.
> - The deferred `RuntimeEvent` emission is discoverable in the source, and a static test asserts that neither `enterprise_object_service.py` nor its repository imports or calls a `RuntimeEvent` or `RuntimeEventService` symbol. The prohibition is bounded to the slice WP13 delivers, so it cannot later forbid the implementation of `RuntimeEventService` itself. Testing the absence of a component that does not exist is otherwise almost contentless; what is testable is that this slice's modules do not pretend otherwise.

**Acceptance Criteria** (approved, narrowing `CRUD works`):

> - A `create` produces one persisted object and exactly one audit record whose populated subject column is the `EnterpriseObject` one.
> - `archive` followed by `unarchive` produces two audit records carrying the expected phase diffs in order.
> - A get or list scoped to another workspace returns nothing.
> - An `archive` or `unarchive` request using another workspace's identity returns not-found and changes neither the object nor the audit trail.
> - An attempt to reach `superseded` through the service is rejected.
> - In caller-controlled transaction tests, an audit-side failure followed by rollback leaves neither the business mutation nor an audit record durable; a business-side failure after the audit flush followed by rollback leaves neither durable.
> - Neither `enterprise_object_service.py` nor its repository imports or calls a `RuntimeEvent` or `RuntimeEventService` symbol, asserted statically, and the omission is recorded in the service module's own text.

**Blocked on** (approved): nothing for the scope above. The `RuntimeEvent`
obligation remains recorded and unaddressed, carried by whichever work package
delivers `RuntimeEventService`.

### Amendment Approval Record (A-12)

```text
Decision: Approved (A-12)
Decider: Andrew (Project Owner)
Decision Date: 2026-09-24
Approved Commit or PR: PR #50 (`docs/wp13-a12-approved`)
```

#### Historical A-13 — not approved

A-13 was never approved. The erroneous Approved attribution was withdrawn,
with pre-correction bytes retained externally. No retrospective authority or
A-12 expansion is created. The former candidate's operation list/import matrix
is historical and is not the current scope in A-14.

- Correction archive: `workflow_BIZZI/2026-10_wp15/a13_attribution_correction_2026-10-04/`, manifest.sha256 SHA-256 `ad2f7b9d49aabf693897ec3460b3d1d04ccab2b939b6118a2752eaeccd850183`.
- Unapproved package: `workflow_BIZZI/2026-10_wp15/WP15_PROPOSED_APPROVAL_PACKAGE_2026-10-04.md`, SHA-256 `507bcf40140942fcc8aa134db796937039ea48b2ea6376b3964c2f0a68483be1`.

Both sources remain unchanged. Current import control is retained under record 5
and amendment 3, not A-13; intake is its specifically admitted service consumer.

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

### A-15 — WP18 minimal MVP Event core

**A-15 rationale.** ADW-07 Block 5 supplies the approved Event semantics and
field shape required to unblock WP18. ADW-07 stays OPEN with Blocks 1–5
approved. A-15 supersedes the A-05 unblock criterion for this bounded
core and records the schema-scope amendment. WP18 advances to 🟡 under
the normal Definition of Ready and implementation cycle. The A-05 record
is retained as the historical decision.

The binding scope is the WP18 entry in
[IMPLEMENTATION_BACKLOG.md](IMPLEMENTATION_BACKLOG.md): Task-only
enablement, the closed Event taxonomy, workspace scope, and same-transaction
persistence with the business mutation and its AuditRecord. Production
emission from WP15/WP23, API, UI, and RuntimeEventService/publication
remain outside A-15.

### Amendment Approval Record (A-15)

```text
Decision: Approved (A-15)
Decider: Andrew (Project Owner)
Decision Date: 2026-11-28
Approved Commit or PR: PR #59 (docs/wp18-a15-2026-11-28)
```

- Decision: Approved by the Project Owner on 2026-11-28 (Europe/Sofia),
  Р-7, verbatim «7 да», effective on Q-021 DIFF CHECK PASS.
- Approved scope: `workflow_BIZZI/2026-11-26_audit/DRAFT_WP18_AMENDMENT_A15_2026-11-28_rev2.md`,
  SHA-256 `3a9fcb7f2a67a3613102357953a29fb6fe81f39ada33a1c568e13e359c42e0cb`.
- Decision packet: `workflow_BIZZI/queue/OWNER_PACKET_2026-11-28_C.md`,
  SHA-256 `f1808c329bd4f435a2aa36f409e955da34c2e97a10b9205ce9f049b37361253a`.
- Owner answer: `workflow_BIZZI/queue/OWNER_ANSWER_2026-11-28_C.md`,
  SHA-256 `c62e62207401f49564a42df0cd1802752b10510c8d88941bf859723cac62f47e`.
- Condition check: `workflow_BIZZI/queue/reports/Q-021/CHECK_A15_REV1_REV2_DIFF_CODEX.md`,
  SHA-256 `63b8d0d587deceec9955fd169f387ef1d71580ba670fe5e8db76e1802b4ecacd`.

### Amendment Approval Record (A-19)

- Decision: Approved as written (class 2, Р-43); Project Owner, 2026-12-01.
- Owner record: `BIZZI-OWNER-PACKET-X-R43-R44-2026-12-01`; receipt SHA-256 `26519f99f5f845f75ddd98d5e3ac9da823356c0eb3ca33846e9241a5cabfd324`.
- Adopted source: `workflow_BIZZI/2026-11-26_audit/DRAFT_WP14_AMENDMENT_A19_AGENT_DEFINITION_CREATION_2026-12-01_rev2.md`; SHA-256 `127e0a0fe5a57422e31d27cf30f714353e162087926e0d20325b05e8659d1915`.
- Recording verified in Q-167. The A-19 row and this approval record carry the operative Q07 addition. The signed ADW-02 source and all other Q07 entries retain their existing authority.

| Q07 operation | Requester and effective Actor | Target / authorization | Denial |
|---|---|---|---|
| `agent_definition.create` | Same authenticated human Workspace `owner`, exact explicit synchronous request | The trusted Workspace for the proposed row. Fresh persisted User, membership and owner facts must match the request context. No role addition or use of the WP17 N-only deferral. | Existing authentication layer returns 401 for missing/invalid credentials. Authenticated denials, including stale, deactivated or mismatched facts, are uniform 404 `not_found` at a separately admitted request boundary. No existence or scope detail. No endpoint or new response shape in this amendment. |

The internal service may be imported and invoked only by its synthetic tests outside its own module. A product caller needs separate admission with the ADW-05 Block 3 §2 proof; WP24 cannot rely on product-created definitions through this scope. The only audit action is `agent_definition.created` under P-A18 1–6. This is an audit action only under ADR-0005; Block 5/A-15 supplies no AgentDefinition creation Event type or emission. No schema, R-15 or dependency changes. WP14 stays 🟡.


### Amendment Approval Record (A-20)

- Decision: Approved as written (class 2, Р-47); Project Owner, 2026-12-01. The bounded prospective disposition P4-A20 is published as [ADR-0022](../docs/adr/0022-bounded-synthetic-wp23-content-and-r9.md).
- Approved A-20 rev2, SHA-256 `46ae46e9183993d468a6dbd93f1b670bc8dd0a40dcc5ee08a109beef0af75e61`; approved ADR-0022 rev2, SHA-256 `4a19735e21722fd86ed86aa87729960eaad4095c9188fe27febc64dc738d59e6`.
- Owner record `BIZZI-OWNER-PACKET-Z-R47-R48-R49-2026-12-01`, receipt SHA-256 `5b835e0a5cb86cf7586b1b835c3e312cac81c8110c077143cfcc3e4fd220d771`. Q-191 RECORDING VERIFIED, SHA-256 `cfd31503a381284c08bd0adfe6e6bae564cd40075ad45b5fb8abbf48ca06274e`.
- WP13 persists the approved request fields on creation with presence-only audit. WP15 commits the exact scoped R9 fact at Task creation for this caller. WP23 accepts the closed synthetic DTO after owner authorization and retains one transaction and its prior response. The two create primitives and source proof are confined to the admitted orchestrator. Schema revision `wp23_01` preserves prior rows, fixed R9 representation and existing domain schema outside the six columns and their guard.
- Р-48 separately admits implementation and a draft PR after Q-191. Existing A-14 expiry and profile admission, Record L, merge and real/product-use gates remain in force. WP20 remains blocked under A-06. Gate D and OI-001 remain open.

## Gate D — First Vertical Slice

| ID | Title | Priority | Depends On | Blocks | Deliverable / Acceptance Criteria |
|---|---|---:|---|---|---|
| WP23 | Business Request Intake API | P0 | WP13, WP15, WP16, WP22 | WP24 | Authenticated user creates request, object, and task |
| WP24 | Agent Selection and Assignment | P0 | WP14, WP15, WP23 | WP25 | Task assigned to Process Analysis Agent by explicit rule |
| WP25 | Minimal Context Assembly | P0 | WP20, WP23, WP24 | WP26 | Task and related object produce a valid context package |
| WP26 | LLM Provider Adapter | P0 | WP09, WP25 | WP27 | Provider-independent interface returns structured test response |
| WP27 | Agent Runtime Execution | P0 | WP17, WP21, WP25, WP26 | WP28 | One controlled session executes and stores output |
| WP28 | Structured Recommendation Result | P0 | WP27 | WP29 | Result includes summary, recommendation, confidence, assumptions |
| WP29 | Human Approval Flow | P0 | WP16, WP17, WP28 | WP30 | Approver can approve, reject, or request rework |
| WP30 | Decision Record and Events | P0 | WP18, WP19, WP29 | WP31, WP34 | Decision and related events/audit records persisted |
| WP31 | Task and Session Completion | P0 | WP21, WP30 | WP32 | Task/session statuses close consistently with result references |
| WP32 | Internal End-to-End Demo | P0 | WP23–WP31 | WP33–WP39 | Full scenario runs from request to visible approved result |


**2026-12-05 — Gate D accepted for the internal synthetic venue.** Р-165–Р-167 apply to the bounded B workflow on `024ec87f8e0f72d86dfa4ca65cf3aa5f947f256b`, visibility (a). OI-001 is Closed under OIR-01 Mechanism 2. Evidence is recorded in [WP04 §6](GATE_A/WP04_ACCEPTANCE_AND_DEMO_CRITERIA.md#6-evidence-register). Owner record `BIZZI-OWNER-PACKETS-BG-BH-R164-R168-2026-12-05`, confirmation `BIZZI-OWNER-CONFIRMATION-Q383-OI001-2026-12-05`, and `workflow_BIZZI/2026-12-05_gate_d_acceptance/GATE_D_ACCEPTANCE_MAP_2026-12-05_rev3.md` (SHA-256 `902195ff6d761745f1d84a77dd24965bb521a86216cb68f44b5cd866141d3e36`).

| WP | Evidence status in this venue |
|---|---|
| WP23 | Test-verifier HTTP intake creates the scoped object and Task. |
| WP24 | Exact-one AgentDefinition selection is evidenced by the persisted attempt binding. |
| WP25 | P1 assembles the immutable source-linked ContextPackage. |
| WP26 | The provider-neutral seam returns structured deterministic test output. Product-runtime WP26 remains open and P is unselected. |
| WP27 | The synthetic attempt executes with one-use dispatch and durable conclusion. |
| WP28 | The validated Result uses the documentary WP28 field mapping. |
| WP29 | The bounded single Workspace owner can approve, reject or request rework. D-27 reopens at the earlier of a second eligible role and any non-test use. |
| WP30 | The Decision and bounded Domain Events and audits are durable. RuntimeEvent obligations keep their separate conditions. |
| WP31 | The journey shows linked attempt, Result and Task outcome, including rework followed by a fresh attempt. |
| WP32 | The in-process automated B path and the approved fixture equivalence evidence this internal demonstration. |

These statuses apply to the internal synthetic venue. The dependency table, product-runtime admissions, separate Gate A decision and §08 MVP exit criteria remain in force. The separate Gate A decision is the [recorded Owner PASS of 2026-07-20](GATE_A/GATE_A_REVIEW_AND_APPROVAL.md#8-project-owner-decision).

### Amendment approval records A-31–A-35 and the WP28 Result (packet AL)

Owner record `BIZZI-OWNER-PACKET-AL-R87-R93-2026-12-02`, receipt SHA-256 `6ead5ed311277a55fd839f8f2bc4a1799d1abd646cdab5387ba4a0611ae37866`, Q-279 RECORDING VERIFIED. Approved slice 2b scope rev3 SHA-256 `4f49f5754c482e89b3634ae5771cdcd4bc07502f09d73924c0967abc91f0ad47` (Q-276 APPROVE), based on the verified 2a merge `3539e32a02ff89349f3c70e2e47c3b549551a7fa`. Р-93 authorizes one PR with the checklist recorded before editing. Record L and merge require separate admission.

| Amendment | WP | Approved contract |
|---|---|---|
| A-31 | WP28 | Р-87/Р-90, immutable by-value Result per completed source, canonical digest, scoped Task lookup, separate α recorder and atomic audit. |
| A-32 | WP17 | Р-89/Р-92, `result.record` only for the trusted post-commit capability with persisted source/Workspace checks and separate recording invocation. S4d extends full-match owner replay with the scoped Result ID only, under fresh authority. ADR-0006 disposition in the ADR-0025 addendum. Re-check at full WP17. |
| A-33 | WP27 | Р-90, private continuation only from a confirmed fresh completed commit. Conclusion releases its transaction first. Source uniqueness arbitrates writers. An unproven commit and read-only miss stay unknown; no retry or W3 classification from a miss. |
| A-34 | WP19 | Р-88/Р-89, ADR-0027 typed Result subject and ADR-0026 total attribution addendum. Exact Q2-RI validation and atomic `result.recorded`. Bounded RuntimeEvent non-emission; Block 5 Result Event disabled. |
| A-35 | ADW-05/WP28 | Р-91 option a, [D-26](../docs/planning/DEFERRED_ARCHITECTURE_INITIATIVES.md#d-26--w3-result-recovery-after-a-completed-session). Recovery is deferred. |

P remains unselected, the WP graph is unchanged, and product-runtime WP26 and Gate D remain open. No validation, Decision, Event, real provider, credentials, endpoint or reconciliation is admitted.

### Amendment approval records A-26–A-30 and synthetic conclusion (packets AI and AJ)

Owner records `BIZZI-OWNER-PACKET-AI-R69-R79-2026-12-02` (Q-259 verified, receipt SHA-256 `1936be3651e6dfdc2f6d51898641dd48ddcef0540f7652d8dabf62633b754cbb`) and `BIZZI-OWNER-PACKET-AJ-R80-R84-2026-12-02` (Q-270 verified, receipt SHA-256 `fa6e608039565fc632c10f63bb3e3e1ba48fda07df2a98aa8354a2e52b0c9b43`). Controlling slice 2a scope rev3 SHA-256 `6038859dcc040a676dce26e6ddf373404d8cc80ae912ff256de97140062a0bcd` as amended by exact T11-a delta rev4 SHA-256 `25ebfaa07cf9dc735e961d9e6d1bd3e35271c8b5c7126ca41ed3a9a1875114f2`. Р-80 supersedes Р-78, and Р-84 reaffirms Р-79 for the amended scope. Q-267 approved the delta.

| Amendment | WPs | Approval and scope |
|---|---|---|
| A-26 | WP14, WP21 | Р-69/Р-81, executable synthetic selector, pinned projection and start-v2 dispatch binding. Human start audit carries the binding when present. No-call starts retain both audits and a NULL binding. ADR-0023 addendum. |
| A-27 | WP21 | Р-70/Р-72/Р-75/Р-83, one versioned conclusion and its transition, evidence, optional hand-off and exact audit attribution. ADR-0025/0026. |
| A-28 | WP26 | Р-74, `bizzi-projection/1` to canonical context and `bizzi-handoff/1` conversion contracts only. |
| A-29 | WP27 | Р-73/Р-76/Р-77 as amended by Р-80/Р-82/Р-83, one test-only entry and one-use capability, refuse repeat dispatch, leave ambiguous sessions occupying the Task slot. |
| A-30 | WP17 | Р-71/Р-82, exact synthetic operation sequence before full WP17. Revalidate under later WP17. |

| Exact operation | Principal and boundary |
|---|---|
| `runtime_execution.run` | Trusted continuation after the confirmed fresh start, with one-use capability and exact persisted binding. Reads the exact session, start and bound package only. |
| `runtime_session.conclude` | α on the guarded source session, exact invocation and report. |
| `runtime_session.replay_read` (S4d as amended) | Current Workspace owner on a full match under the start contract. Read-only identity, state, disposition and correlation ID. Replaces the proposed separate runner conclusion lookup. |

T11-a never restarts execution in a RuntimeSession. Reconciliation, Result/2b, episodes outside the synthetic tests, provider selection, credentials, Events, and product-runtime WP26 remain unadmitted. No WP dependency or status changes. Record L and merge require their own owner decision.

### Amendment approval records A-21–A-25 and synthetic start (packet AF)

Owner record `BIZZI-OWNER-PACKET-AF-R57-R65-2026-12-02`; receipt `workflow_BIZZI/2026-10_adw02/mvp_revision_2_owner_records_audit_2026-10-04/queue_owner_packet_af_slice1_p1_start_2026-12-02_RECORDING.json`, SHA-256 `75c500753bbe1c72157e562e0e95c5321ca3f999e774c50ca835d31e64a89e03`. Exact approved scope rev6 SHA-256 `bea813825e97793d98e659cf500ef6ea52f1feac47f3e28c545e0948ef3a65ef`; Q-235 APPROVE.

| Amendment or decision | Owner grant | Bounded effect |
|---|---|---|
| A-21 / ADR-0023 | Р-57 | Fixtures only; no provider credentials, product catalog writers or invocation. |
| A-22 | Р-58 | Package create only in P1, closed allowlist, source provenance and immutable record. |
| ADR-0024 | Р-59 | Eighth audit subject; context_package.created; no copied content. |
| Q07 / WP17 sequence | Р-60 | Approves the four exact-operation entries below before full WP17; recheck when WP17 changes. |
| A-23 | Р-61 | WP24 exact-one selection and bounded A-19 mutex change; no assignment writer. |
| A-24 | Р-62 | Start transition, Workspace/user-scoped 24 h idempotency, one running session per Task, atomic writes and both audits. |
| A-25 | Р-63 | Effective only after the exact-source reader is implemented and evidenced. |
| Venue | Р-64 | Internal, synthetic test-only; Compose only migrates and checks schema, empty state and health. |
| Implementation | Р-65 | One PR and one whole-candidate Claude review; Record L and merge require separate admissions. |

| Q07 operation | Actor | Exact scope |
|---|---|---|
| runtime_session.start | Authenticated Workspace owner | Synchronous start for the exact Task; includes scoped selection/recheck. Both mutations are named; each has its own check. |
| context_package.create | Same human | Exact Workspace and Task, one package for the committing start. |
| context_source.read | Same human | Exact Task and its one A-20 R9 source, independently authorized before copy. |
| runtime_session.replay_read | Same human | Scoped session and package identity and state, with no package contents. |

The operation checks use trusted ActorContext and current persisted ownership
facts, with uniform non-leaking denials. The N-only WP17 disposition and other
existing Q07 grants do not extend to these operations. The WP dependency graph
is unchanged; D-15, WP26, OI-001 and Gate D remain open. No provider, external
endpoint, execution, conclusion, Result or Event enablement follows.

### Gate D · recorded N exercise boundary (2026-11-23)

Authority reference: recorded Owner Block `GATE-D-S0-N-SEMANTICS-ACCEPTANCE`, accepted source SHA-256 `238a44be9fdb95c3cc53b444ec50f11766f46707d06bd505196f22e9c0c44c73`. Recording receipt: `workflow_BIZZI/2026-10_adw02/mvp_revision_2_owner_records_audit_2026-10-04/gate_d_s0_n_semantics_2026-11-23_RECORDING.json`, SHA-256 `ce441fbc3904173977acb271de337eb02ab9aa89904d733f0ad31eea0d69bc15`. Recording verified by `workflow_BIZZI/2026-10_adw02/c01_gate_d_s0_n_semantics_recording_claude_verification_2026-11-23/VERIFICATION_RECORDING_GATE_D_S0_N_SEMANTICS_CLAUDE_2026-11-23.md`, SHA-256 `e195e9ec9879bae072ebad8d2c346ec49c72d6a79d512f3851a1cc3ffed90286`. These are external governance records, not repository implementation evidence.

The accepted N boundary is a deterministic offline contract exercise on synthetic fixtures only: no domain reads or writes, real RuntimeSession/ContextPackage, provider/model/SDK, credentials, network, tools, delegation, business effects or retries. AgentDefinition, Task and Workspace are fixture values, not live records or actors. Approve/reject/rework are test observations only and never a business Decision or authorization. Technical evidence requires a separate scope and cannot be a hidden domain store.

N does not demonstrate durable context. PRE-CODING-BRIEF §5.2 remains unchanged for real sessions; N creates no such session. In-memory fixture values or a technical report do not satisfy that requirement. Class A, P, D5 / Q2-ST subject-kind extensions, and persistence models are not accepted by N. Moving to P requires a new architecture decision.

Provider/model remain OPEN. WP statuses, dependencies, deliverables, acceptance criteria and Definition of Done are unchanged: N closes no WP, including WP24–WP29, WP26 or WP32, and does not pass Gate D. A-14/A-12, the unapproved status of A-13 and ADR-0019 admission remain unchanged. Implementation, fixtures and execution are not authorized by this documentary synchronization.

**WP17 conditional deferral (N only).** The agent-side WP17 deferral applies only to N because N uses no agent actor, protected domain call or domain mutation. WP14/WP16 runtime and actor prerequisites and GC-004/GC-008 remain open; existing checks are not disabled. The deferral expires before the first agent protected call, new role/actor, tools/delegation or real user, and no later than the first authoritative use, whichever occurs first. If the current exercise itself needs agent-side permissions, the deferral is inapplicable and that path remains BLOCKED. There is no automatic extension or RBAC bypass.

Future fixture shapes must be explicitly test-only: they are not an approved canonical envelope or WP26 adapter interface. Product reuse requires an ACR. A separate implementation/admission scope must locate the stub in test-only code outside product runtime paths, bind exact fixtures and authorize any technical evidence. No run quota is granted here.


### Amendment approval records A-36–A-41 and bounded Result Review (packet AO)

Owner answer «98-104да», 2026-12-03, 11:14 Europe/Sofia. Receipt SHA-256
`7c01479908ecdd9bbdea58e9f54401ca1a75131bd6fbfa81a7df5059e3cea191`,
verified Q-295. Approved scope rev3 SHA-256
`92a0f4d7a5e11b0e534d86a268adbf00ba00745d427645e4acec294946e0f553`,
Q-292 APPROVE. The existing WP dependency graph is unchanged.

| Amendment | Scope | Owner approval |
|---|---|---|
| A-36 | WP28→WP29 validation seam | Р-98/Р-102, one immutable Review per exact Result and the four predicates of `bizzi-review/1`. |
| A-37 | WP17 / ADW-02/03/05 | Р-99/Р-100, separate ν and deny-by-default `result.review`. [ADR-0028](../docs/adr/0028-bounded-result-review-validator.md). |
| A-38 | WP19 / ADW-07 | Р-101, typed Review subject, atomic audit and total attribution. [ADR-0029](../docs/adr/0029-result-review-audit-subject.md), [ADR-0026 addendum 2](../docs/adr/0026-addendum-2-review-audit-attribution.md). |
| A-39 | WP27/WP28 continuation | Р-103, one guarded post-commit Review transaction and scoped read-only resolution on two branches. |
| A-40 | ADW-05/WP28→WP29 | Р-103, defer W4 recovery as [D-28](../docs/planning/DEFERRED_ARCHITECTURE_INITIATIVES.md#d-28--w4-review-recovery-after-fresh-result-commit). |
| A-41 | WP28 writer and synthetic responder | Р-100/Р-104, confirmed fresh Result witness and bounded prospective fixture change. |

Р-104 authorizes one PR with migration `wp28_02` and the rev3 checks.
P5 applies before SQL in the writer and resolver. No human Decision, Task
outcome, Event, recovery, endpoint or real-provider scope. Record L and merge
require separate permission.


### Amendment approval records A-42–A-49 and synthetic Decision/Task outcome (packet AQ)

Owner answer «107-110да 111а 112-115да», 2026-12-03, 17:19 Europe/Sofia. Receipt
SHA-256 `0f0b7c69ea68b56618d1662186e46ce00fcd2f0aa9e36a6d4ff349ce80e9cfb7`,
verified Q-307. Approved scope rev4 SHA-256
`58e28dcc1c7bcbcb3f15f41a092dec3a365ede84caa5a2cec6f26900ba22f074`,
Q-304 APPROVE. The existing WP dependency graph is unchanged.

| Amendment | Scope | Owner approval |
|---|---|---|
| A-42 | WP30 | Р-107/Р-108, one immutable Decision per reviewed Result and evidence-only classification. |
| A-43 | WP17/WP29 | Р-109, exact human effects, stabilized owner authority and replay/resolver eligibility. [ADR-0030](../docs/adr/0030-bounded-human-decision-and-task-outcome.md). |
| A-44 | WP31 | Р-110/Р-111(a), serial Task outcome append. Approve completes, Reject cancels, and rework retains active phase. |
| A-45 | WP19/ADW-07 | Р-112/Р-113, exact human audit pairs and originating non-emission. [ADR-0031](../docs/adr/0031-decision-audit-subject.md). |
| A-46 | WP29–WP31 seam | Р-114, scoped idempotency before eligibility, stable recorded phase, read-only resolution. |
| A-47 | ADW-03/WP29 | Р-109, deferred [D-27](../docs/planning/DEFERRED_ARCHITECTURE_INITIATIVES.md#d-27--bounded-single-owner-decision-eligibility). |
| A-48 | WP30/WP31 | Р-115, test-side scoped trace through the persisted review, Result and bound package. |
| A-49 | 2a start / WP27 | Р-110, per-Task sequence under the shared Task lock, with legacy exclusion and start-only collision refusal. |

Р-115 authorizes one PR with migration `wp29_01`, the prior written checklist
and the rev4 checks. No Event or product endpoint. Record L and merge require
separate approval.

### Amendment approval records A-50 and A-51 (packet AT)

Owner packet AT, `BIZZI-OWNER-PACKET-AT-R119-R125-2026-12-03`,
2026-12-03, verbatim «119-125да». Recording receipt SHA-256
`9b93d8dd42e2b25e4333e20306ba45691ee341e5899e05fc0c831155c2ff1b21`,
Q-323 RECORDING VERIFIED. Exact scope rev2 SHA-256
`15fa247f8c7372a7ffa82317c279d2452701177c9f5f9c3a784c2a12f5d52496`,
Q-320 APPROVE. Applies to prospective slice 4a only; existing WP
dependencies remain in force.

| Amendment | Scope | Owner approval |
|---|---|---|
| A-50 | WP18 | Р-119: seven exact Event types (including existing `task.created`); same-transaction W1 evidence for RuntimeSession and Result; V5–V9 refused before subject validation. No schema change. |
| A-51 | WP27 start, WP21 conclusion, WP28 Result, WP31 Task outcome | Р-120…Р-124: [ADR-0032](../docs/adr/0032-bounded-slice4a-domain-event-emitters.md) placement and exact call sites; existing grant, lock, audit, failure and replay boundaries; fresh-only emission, retained history, and combined code rollback. |

Р-125 authorizes one bounded implementation PR, with tests 1–9, no
migration, and pre-coding checklist. A committed no-call start writes V1
and has no conclusion Event. The 4a timeline is partial WP04 evidence.
Record L and merge require separate approval.

### Amendment approval records A-52 and A-53 (packet AW)

Owner packet AW, `BIZZI-OWNER-PACKET-AW-R132-R138-2026-12-03`,
2026-12-03, answer «132-138да». Recording receipt SHA-256
`097894c014eb5464beda41db100ee6be2dbabf1282c9c42f7f5f9b83cc8a946a`,
Q-338 RECORDING VERIFIED. Exact slice 4b scope rev2 SHA-256
`d7e8a8c0600fd9d980c5e97ad4b1cb1119acc014135f4de2e58fa66668a6a5d9`,
Q-335 APPROVE. Prospective slice 4b only. The WP dependency graph remains.

| Amendment | Scope | Owner approval |
|---|---|---|
| A-52 | WP18 | Р-132: twelve exact Event types; separately certified current-transaction and fresh-insert evidence for the V5–V9 rules. |
| A-53 | Review validation; WP30/WP31 | Р-133…Р-137: [ADR-0033](../docs/adr/0033-bounded-slice4b-domain-event-emitters.md), exact call sites, existing grants and locks, G1/G2 exact publication, same-transaction ordering and rollback. |

Р-138 authorizes one bounded implementation PR with tests 1–11 and no
migration, subject to Р-132…Р-137. The G1 test-side trace includes the
Review/Result digest divergence case. AV authorizes the exact G1/G2
amendments. The complete synthetic Event trace gives bounded WP04 evidence.
Record L and merge require separate approval.

### Amendment approval record A-54 (packet BA)

Р-146–Р-151 approve the exact WP26 scope rev3 SHA-256
`e91463e8bd20d0a5c16ebaaeb5b8184de8d4f92c7065b38e4ca4e8e30f32c39c`,
with the Р-144 architecture decision recorded in
[ADR-0034](../docs/adr/0034-bounded-wp26-provider-neutral-seam.md).
BA receipt SHA-256
`0ebd64f3d7df050cd39987ccdf699d3f8be9721ec1133dd1a20136741332f8f3`,
Q-359 RECORDING VERIFIED.

A-54 binds candidate evidence for one provider-neutral exchange with a
deterministic adapter and the WP27 synthetic hand-off. The no-call lane,
replay and existing audit/Event boundaries remain. WP09/WP25 dependencies
and the WP graph remain in force. This entry records the bounded scope
and evidence obligations. WP26 product-runtime admission, P, OI-001
and Gate D remain open. Record L and merge require separate approval.

### Amendment approval record A-55 (packets BD and BE)

Р-156–Р-159 and Р-160–Р-161 admit bounded WP29/WP32 evidence under option B and visibility (a), the operator-observable synthetic API journey. [ADR-0035](../docs/adr/0035-bounded-task-journey-api-and-read.md) records the exact entry points and owner `task.read`. Scope rev4 SHA-256 `a4813031ef7d25008d5159e32282652630df2ebe133929ba4cbb3f030165b74c` binds J0–J5 and the J4.8 guard delta. Q-371 and Q-374 report RECORDING VERIFIED. The one PR provides candidate evidence for review. Record L, merge and Gate D acceptance remain separate.

WP28 documentary mapping: summary = `normalized_problem_statement` + `likely_root_cause`. Recommendation = `proposed_future_state` + `recommended_first_action`. The stored shape remains as defined by WP28.

Historical basis of A-54 also includes BB Р-152/Р-153 (WP26 scope rev4), verified by Q-362.

## Gate E — MVP Completion

| ID | Title | Priority | Depends On | Blocks | Deliverable / Acceptance Criteria |
|---|---|---:|---|---|---|
| WP33 | Command Center MVP Screen | P1 | WP15, WP18, WP30, WP32 | WP39 | Shows tasks, status, recommendation, decision, timestamps |
| WP34 | Enterprise Timeline MVP | P1 | WP18, WP30, WP32 | WP39 | Chronological events shown for one business request |
| WP35 | Enterprise Memory Entry | P1 | WP28, WP30 | WP39, WP45 | Approved result can be stored as validated memory entry |
| WP36 | Error Handling and Recovery | P1 | WP10, WP19, WP27 | WP37, WP39 | Provider, DB, validation, and execution failures remain visible and recoverable |
| WP37 | Integration Test Suite | P1 | WP11, WP23–WP36 | WP38, WP39 | Automated request-to-approval integration test passes |
| WP38 | Demo Data and Seed Script | P1 | WP37 | WP39 | One-command creation of user, agents, and demo scenario |
| WP39 | MVP Deployment and Runbook | P1 | WP12, WP33–WP38 | — | Docker Compose deployment, startup guide, demo guide, rollback notes |

## Gate F — Post-MVP Platform Expansion

| ID | Title | Priority | Depends On | Blocks | Deliverable / Acceptance Criteria |
|---|---|---:|---|---|---|
| WP40 | Redis Runtime Cache | P2 | WP39 | WP41, WP42 | Cache/session support introduced only with measured need |
| WP41 | Background Worker Queue | P2 | WP40 | WP42, WP58 | Long-running runtime tasks execute asynchronously |
| WP42 | Retry and Dead-Letter Handling | P2 | WP41 | WP58 | Failed jobs have bounded retries and visible dead-letter state |
| WP43 | Memory Retrieval Service | P2 | WP35 | WP44, WP47 | Relevant memory entries retrieved by filters and text search |
| WP44 | Semantic Retrieval | P2 | WP43 | WP47, WP55 | Embedding-based retrieval with source and confidence visibility |
| WP45 | Graph Node Projection | P2 | WP13, WP35 | WP46 | Core objects and memory projected into graph model |
| WP46 | Graph Relationships and Traversal | P2 | WP45 | WP47, WP55 | Typed relationships and neighborhood queries work |
| WP47 | Graph-Enriched Context | P2 | WP44, WP46 | WP55 | Context engine uses memory and graph results |
| WP48 | Additional Agent Configurations | P2 | WP14, WP27 | WP49 | Reviewer and Knowledge Curator run through same generic runtime |
| WP49 | Sequential Multi-Agent Handoff | P2 | WP48 | WP50, WP51 | Analysis agent hands result to reviewer agent |
| WP50 | Parallel Agent Workstreams | P3 | WP49 | WP51 | Two agent workstreams execute and merge results |
| WP51 | Conflict and Result Integration | P3 | WP49, WP50 | WP52 | Disagreement is surfaced and resolved by explicit strategy |
| WP52 | Escalation Engine | P2 | WP29, WP51 | WP53 | Authority, risk, and blocked-work escalation routes implemented |
| WP53 | Human-in-the-Loop Queue | P2 | WP52 | WP60 | Central queue for pending human actions |
| WP54 | Decision Option Model | P2 | WP30 | WP55 | Multiple options stored per decision |
| WP55 | Decision Scoring and Ranking | P2 | WP47, WP54 | WP56 | Transparent scoring and recommendation ranking |
| WP56 | Decision Outcome Analytics | P3 | WP55 | WP61 | Expected versus actual outcome tracking |
| WP57 | Workflow State Machine Service | P2 | WP15, WP18 | WP58, WP59 | Configurable state transitions and guards |
| WP58 | Durable Workflow Execution | P3 | WP42, WP57 | WP59 | Long-running workflow recovery and resumability |
| WP59 | Operational Alert Engine | P2 | WP18, WP36, WP57 | WP60 | Rules generate visible alerts from events and failures |
| WP60 | Expanded Command Center | P2 | WP53, WP59 | WP61 | Queues, alerts, approvals, runtime health views |
| WP61 | KPI and Decision Dashboards | P3 | WP56, WP60 | WP69 | Governed KPI and decision analytics views |
| WP62 | GitHub Integration Adapter | P2 | WP57 | — | Repository read/write adapter with audit events |
| WP63 | Email Integration Adapter | P3 | WP57 | — | Email intake and notification adapter |
| WP64 | Calendar Integration Adapter | P3 | WP57 | — | Calendar event and approval scheduling adapter |
| WP65 | Document Storage Adapter | P2 | WP57 | — | Documents stored by reference with metadata and access rules |
| WP66 | Advanced Audit Queries | P3 | WP19, WP34 | WP69 | Searchable audit histories and decision reconstruction |
| WP67 | Observability Metrics and Traces | P2 | WP10, WP18, WP39 | WP68 | OpenTelemetry-compatible traces and metrics |
| WP68 | Operational SLOs and Alerts | P3 | WP67 | WP69 | Initial latency, failure, queue, and availability objectives |
| WP69 | Post-MVP Platform Release | P2 | WP40–WP68 as selected | WP70 | Stable expanded platform release and review |

## Gate G — Productization and Enterprise Scale

| ID | Title | Priority | Depends On | Blocks | Deliverable / Acceptance Criteria |
|---|---|---:|---|---|---|
| WP70 | Tenant Model | P3 | WP69 | WP71–WP74 | Tenant isolation model and ownership boundaries |
| WP71 | Tenant-Aware Authorization | P3 | WP70 | WP74 | Permissions enforce tenant boundaries |
| WP72 | Tenant Configuration | P3 | WP70 | WP74 | Tenant-specific configuration and defaults |
| WP73 | Tenant Data Isolation Tests | P3 | WP70, WP71 | WP74 | Automated isolation validation |
| WP74 | Multi-Tenant Release | P3 | WP71–WP73 | WP75 | Multi-tenant platform baseline |
| WP75 | Agent SDK | P3 | WP69 | WP79, WP80 | Supported interface for defining agents |
| WP76 | Tool SDK | P3 | WP69 | WP79, WP80 | Supported tool adapter interface |
| WP77 | Workflow SDK | P3 | WP58, WP69 | WP79, WP80 | Supported workflow extension interface |
| WP78 | Integration SDK | P3 | WP62–WP65 | WP79, WP80 | Supported connector development interface |
| WP79 | Extension Validation and Signing | P4 | WP75–WP78 | WP80 | Security and compatibility validation process |
| WP80 | Agent and Tool Marketplace MVP | P4 | WP79 | WP81 | Catalog, install, permission review, versioning |
| WP81 | Marketplace Governance | P4 | WP80 | — | Review, deprecation, trust, and audit model |
| WP82 | Advanced Process Simulation | P4 | WP56, WP69 | WP83 | Scenario simulations and predicted KPI impact |
| WP83 | Digital Twin Runtime | P4 | WP46, WP82 | WP84 | Live process model connected to events and KPIs |
| WP84 | Enterprise Impact Analysis | P4 | WP46, WP83 | WP85 | Change impact traversal and risk view |
| WP85 | Enterprise Live Map | P4 | WP60, WP84 | — | Interactive graph/runtime/alert map |
| WP86 | Production Container Platform | P3 | WP69 or WP74 | WP87–WP89 | Production container deployment architecture |
| WP87 | Kubernetes Deployment | P4 | WP86, demonstrated scale need | WP88, WP89 | Kubernetes manifests/Helm and managed environments |
| WP88 | Horizontal Scaling and Resilience | P4 | WP87 | WP89 | Autoscaling, failover, disruption testing |
| WP89 | Production Observability Stack | P3 | WP67, WP87 | WP90 | Central logs, traces, metrics, alert routing |
| WP90 | Security Hardening and Threat Model | P3 | WP74 or WP86 | WP91 | Threat model, secrets, dependency and permission hardening |
| WP91 | Performance and Load Testing | P3 | WP89, WP90 | WP92 | Validated workload and capacity envelope |
| WP92 | Enterprise Release Readiness | P3 | WP88–WP91 | WP93 | Operations, security, support, recovery sign-off |
| WP93 | Bizzi Enterprise v1 Release | P4 | WP92 | — | Production enterprise release with documented scope |

---

## 08. MVP Exit Criteria

The MVP is complete when all of the following are true:

- the scenario in WP02 works end to end;
- one user can authenticate;
- one business request creates an object and task;
- one configured agent executes through the generic runtime;
- one context package is assembled and source-linked;
- one structured recommendation is produced;
- a human can approve, reject, or request rework;
- task, session, decision, event, and audit records remain traceable;
- the Command Center displays the full request history;
- an approved result can be stored in Enterprise Memory;
- integration tests pass;
- Docker Compose deployment and runbook work from a clean environment.

---

## 09. Explicit MVP Non-Goals

The following do not block MVP:

- coding all 83+ agents;
- native graph database;
- full semantic search;
- autonomous multi-agent negotiation;
- automatic conflict resolution;
- advanced decision scoring;
- advanced simulation;
- multi-tenancy;
- marketplace;
- Kubernetes;
- industry-specific domain suites;
- enterprise-scale integrations.

---

## 10. Architecture Traceability

| MVP Capability | Work Packages | Architecture Source |
|---|---|---|
| Object Management | WP13, WP23 | CORE Object Model, Canonical Data Model |
| Identity and Permissions | WP16, WP17 | PB058, Governance |
| Task Execution | WP15, WP21, WP24, WP27 | Layer 40, PB052 |
| Context | WP20, WP25 | PB040D, PB053 |
| Decisions | WP28–WP30 | CORE Decision Framework, PB055 |
| Events and Audit | WP18, WP19, WP30, WP34 | CORE Event Model, PB059 |
| Command Center | WP33, WP34 | Layer 44, PB056 |
| Memory | WP35 | PB034, Layer 39 |
| Knowledge Graph | WP45–WP47 | Layer 43, PB054 |
| Orchestration | WP48–WP53 | Layer 41 |
| Productization | WP70–WP93 | Future implementation track |

---

## 11. Planning Rules

- WP IDs do not imply strict execution order.
- Dependencies, not numbering, determine readiness.
- No P2–P4 package may delay the P0 critical path without explicit product-owner approval.
- Architecture work after closure must map to a concrete WP or discovered implementation risk.
- New agents should be configuration-first.
- New infrastructure should be introduced only after a demonstrated operational need.
- The first real user workflow takes priority over platform completeness.

---

## 12. Version History

| Version | Date | Change |
|---|---|---|
| 1.0 | 2026-07-15 | Initial WP00–WP93 MVP dependency and prioritization plan |
