# ADW-07 Block 5 — Minimal MVP Event Record

- **Purpose** — Record the minimum persisted Domain Event contract for the MVP.
- **Why this exists** — Provide the approved semantic and field-shape source for the WP18 amendment.
- **What it changes** — Defines Block 5 scope, Event fields and invariants.
- **Affected modules** — Domain Event, audit and timeline.
- **Affected Work Packages** — WP02, WP04, WP18 and the dependent work identified in §7.
- **Affected code** — None in this decision record.

**Status:** APPROVED

- Owner decision dated 2026-11-28, BIZZI-QUEUE-OWNER-PACKET-ACCEPTANCE-2026-11-28.
- Recording receipt SHA-256 `a0564b80c526052a96fbb0575e6964b53268cc039abb74da9a23d86f829da1bb`.
- Approved source Block 5 rev4, SHA-256 `8c32e9b7012941458cc3981b8d1de4a90c130b476ca1303e531e8401c9d5c231`.
- Q-002 DIFF CHECK PASS, SHA-256 `ebaa2dd42423f5b3427d76528d6f0f0ac877a0e0be65c113694809f2de0261a6`.

The Owner approved E1, E2-D and E4–E10 as recommended, the normative contract in §4, and the invariants in §5. The alternatives below document the decision rationale. The approved text is the semantic and field-shape source for the separate WP18 amendment. ADR-0005 remains in force.

## 1. Scope

The minimum semantics and the normative persisted contract of the Domain Event record **for the MVP scenario only** (WP02, verified by WP04). It narrows, but does not close, Block 1 OQ1 and OQ3 and Block 2 R3. It does **not** decide Block 2 R1 or R2. Everything else in the Block 1–2 Non-Goals stays open (§6).

Design rule: the smallest shape that lets WP04 §3.2 ("Event records"), §3.5 ("key timestamps", "event timeline") and Step 7 ("correlation identity, and consistent workspace identity across records") pass, and nothing more (CLAUDE.md Abstraction Justification Rule).

## 2. Existing authority (restated, not changed)

- Event is immutable and never physically deleted once committed (D10 §6, §7.4, §8 Inv. 7; Block 1 Inv. 1).
- Event records a committed significant fact; it does not authorize or mutate state (AP-12; LAW-D07-08; Block 1 Inv. 2).
- Event is scoped to exactly one Workspace (Block 1 Inv. 4). Not every mutation produces one (Block 1 Inv. 5).
- Event exists durably before publication is attempted; its existence does not depend on publication (Block 2).
- Aggregate mutation and durable audit/publication intent share an **explicit** consistency boundary (D07 §10, D07.5; AP-11). The physical mechanism (transactions, outbox) belongs to ADW-08 (D07 §14; Block 2 R2).
- D07 §11 ranks "Audit and publication intent" and Domain Events as separate items in reconstruction order.
- Workspace scope is derived from trusted execution context (ARCHITECTURE_SPECIFICATION §10 Inv. 2; ADR-0004).
- A Runtime Session may be physically deleted once its significant facts are committed elsewhere (D10 §6, §8 item 3).
- ADR-0005: `RuntimeEvent` is emitted after commit "for coordination/observability", is "not the audit record", and its delivery is not guaranteed. No approved source equates `RuntimeEvent` with Domain Event; A-11 reconciled ADR-0005's other term (AuditEvent → AuditRecord) by explicit statement, without supersession.
- `request_id` is not correlation, causation, provenance or tracing (ADR-0012 §1; A-07).
- WP02 §1: the scenario's flow "constitutes one Business Operation" (D06), coordinating the single Task in scope.
- Product contract (Gate A PASS 2026-07-20): WP04 §3.2, §3.5, Step 7. These are product requirements, not architecture authority.

## 3. Decisions

### E1 — Which occurrences produce an Event in MVP (narrows Block 1 OQ1)

**Selected: A.** Closed MVP list (below).

B duplicates AuditRecord with no MVP consumer; C is not needed for WP04.

Approved closed list (subject kind in brackets, see E5):

| event_type | subject kind | WP02/WP04 step |
|---|---|---|
| `task.created` | Task | request accepted, Task created |
| `runtime_session.started` | RuntimeSession | RuntimeSession executes |
| `runtime_session.completed` | RuntimeSession | session ends with output |
| `runtime_session.failed` | RuntimeSession | WP02 §9 "visible failure state" |
| `result.produced` | Result | structured recommendation produced |
| `result.review_passed` | Result | Reviewer/Auditor validates |
| `result.review_failed` | Result | WP02 §9 "reviewer rejection" |
| `decision.approved` | Decision | WP02 §8 Approve |
| `decision.rejected` | Decision | WP02 §8 Reject |
| `decision.rework_requested` | Decision | WP02 §8 Request Rework |
| `task.completed` | Task | Task phase → `completed` (ADR-0011) |
| `task.cancelled` | Task | Task phase → `cancelled` (ADR-0011) |

- Decision outcome is encoded in the type, so no outcome column is needed.
- Which terminal Task event follows `decision.rejected` (`task.completed` or `task.cancelled`) is a WP29/WP31 choice under ADR-0011; this Block does not decide it.
- The timeline for one business request starts at `task.created`. `EnterpriseObject` creation is outside the closed MVP Event list. Confirmation of this WP04 Step 4 disposition is pending Owner confirmation in the merge batch.
- `result.*` names and the kind `Result` are fixed by this Block. If WP28 later names its record differently, WP28 maps its table to the kind `Result`; renaming the kind or the types requires a separate ADW-07 identifier-correction record (Lifecycle Decision §3: "corrects an identifier … without changing substantive meaning").
- Rework (note for WP29): under ADR-0011 there is no rework phase, so the Task stays `active`; rework is shown by `decision.rework_requested` followed by a new `runtime_session.started`.

**Change path for the list:** adding or removing a type requires a separate, explicit ADW-07 authority record that names Block 5 and states whether it amends it (ADW-07 Accepted Decision Record Lifecycle Decision §3; Tier 2 over Tier 4, ARCHITECTURE_SPECIFICATION §3). A WP amendment may only **schedule enabling** a type already on the approved list.

**Alternatives considered**

- B. Every audited mutation produces an Event.
- C. Write the general significance rule now.

### E2 — What the persisted Event is (narrows Block 2 R3; leaves R1 open)

**Selected: D.** The persisted Event record is the Domain Event, written in the same explicit consistency boundary as the state change it records. It is not ADR-0005's `RuntimeEvent`. ADR-0005 is not amended or superseded; `RuntimeEvent` obligations stay deferred exactly as A-12 (WP13) and A-14 (Task and bootstrap `RuntimeEvent`, "bounded deferrals, not waivers") record them. MVP has no Domain Event publication: timeline reads are queries over committed Events, not publication. Block 2 R1 stays OPEN until a publication consumer exists.

Commit moment (narrows Block 2 R3 for MVP Events): **an Event is committed when the boundary that commits its state change commits.** For MVP the selected explicit boundary is one database transaction containing the state change, its AuditRecord (ADR-0005) and its Event(s); if any part fails, none commits. This is an MVP engineering selection in the A-11 style. It does not close Block 2 R2 or decide anything for ADW-08. D10's immutability attaches at that commit.

**Alternatives considered**

- A. Combine the Domain Event and durable publication intent in one row and supersede the ADR-0005 event clause. This would decide Block 2 R1 and change ADR-0005.
- B. Two artifacts in MVP: Event plus a separate outbox-intent record.
- C. No durable Domain Event in MVP. Conflicts with Block 2.

### E3 — (folded into E2)

### E4 — Correlation

**Selected: A.** The semantic correlation unit is the D06 Business Operation. In MVP its proxy is the Task it coordinates (1:1 per WP02 §1). Every Event carries its Task reference; no new identifier is introduced. Causation is not represented.

- Reopen conditions (any one): a Business Operation coordinates more than one Work Item; Business Operation becomes persisted; delegation (MS-007, paused) enters MVP; the Owner reads WP04 Step 7 as requiring a distinct identifier.
- AuditRecords under the same correlation: WP04 Step 7 shows audit records through each Event's subject (Event → subject → that subject's audit records). Because a kind is enabled only once its mutations are auditable under accepted AuditRecord subject-kind authority (E5a condition 2), this path exists by construction for every enabled event type. Today only Task qualifies; RuntimeSession, Result and Decision event types stay disabled until D5 / Q2-ST authority adds those AuditRecord kinds. Not decided here.
- WP04 §3.1 "request/correlation identity" on invalid input is met by `request_id` (ADR-0012), not by Events.

**Alternatives considered**

- B. New opaque `correlation_id` assigned at intake and copied to downstream records.
- C. Both `correlation_id` and `causation_event_id`.

### E5a — Subject (what the Event is about)

**Selected: A.** `subject_kind` + `subject_id`, kind from the closed set {Task, RuntimeSession, Result, Decision}; no database foreign key on `subject_id`.

Justification: Event is non-authoritative and never used ahead of aggregate state for reconstruction (AP-12, AP-13); the kind set is closed and changes only by ADW-07 authority (E1); a RuntimeSession may be physically deleted (D10 §6), so an FK would either block that deletion or force a delete-behaviour decision. Extensibility cost is not used as an argument (cf. D5 §5). Q2, Q2-EX and D5 are scoped to AuditRecord and are neither changed nor extended.
- Normative conditions:
  1. Canonical identity per kind: the primary key of that kind's own table (`tasks` for Task; the WP21, WP28 and WP30 tables for RuntimeSession, Result, Decision).
  2. A kind is enabled only when its table exists **and** its mutations are auditable under accepted AuditRecord subject-kind authority (D5 / Q2-ST); event types whose kind is not enabled are not produced.
  3. Write-time validation contract: the owning service writes the Event in the same transaction, from the subject it has loaded in that transaction; `subject_kind` must match the kind fixed for `event_type`; the subject's workspace must equal the Event's workspace (see §5 Inv. 4); the subject must belong to the Event's Task — for kind Task, `subject_id` = `task_id`; for other kinds, the subject's own Task reference equals `task_id` (see §5 Inv. 10). A mismatch fails the whole transaction.

**Alternatives considered**

- B. AuditRecord's Q2 BR3/N3 pattern (one typed column per kind, exactly-one CHECK).
- C. No subject; Task reference plus type only.

### E5b — Producer (who/what caused it)
- **Selected: not represented in MVP.** Same ADW-02 deferral as AuditRecord's actor attribution. Reopen when ADW-02 closes.

### E6 — Timestamp and order

**Selected: A.** `recorded_at` = the database transaction timestamp (identical for all Events written in one transaction), plus `sequence`, a monotonically increasing integer assigned at insert, unique across Events. Timeline order = (`recorded_at`, `sequence`).

Under E2-D, occurrence and recording are the same transaction, so `occurred_at` adds nothing in MVP. Published/delivered times are not represented (no publication).
- Precisions: (a) "transaction timestamp" means the transaction's start time; (b) within one transaction the service inserts Events in the order of the facts (e.g. `decision.approved` before `task.completed`); (c) `sequence` is internal ordering only, may have gaps, and is never exposed outside the workspace (a global counter would leak cross-tenant volume).
- Stated limit: timeline order is a display order, not authoritative ordering; aggregate version remains authoritative (D07). Two concurrent transactions touching one Task may appear in start-time order.

**Alternatives considered**

- B. `recorded_at` only, order within a transaction unspecified. Fails WP34 "chronological events".
- C. `occurred_at` + `recorded_at`.

### E7 — Sensitive data
- **Selected: no free-form payload.** Only the §4 columns. Any detail is reached through the subject under that subject's own access rules. An Event's meaning comes from `event_type` alone and must not depend on dereferencing its subject (a RuntimeSession may be deleted, D10 §6).

### E8 — Correction (narrows Block 1 OQ3)
- **Selected: no correction mechanism in MVP.** Append-only; no update or delete path; an incorrect Event stays as recorded. OQ3 stays OPEN.

### E9 — trace ID
- **Selected: architecture does not require a trace ID for the MVP Event.** Distributed tracing stays where A-07 / ADR-0012 left it (ADW-07/ADW-08, undecided) and with WP67. Removing "trace ID" from WP18's goal is done in the WP18 amendment, not here.

### E10 — Event ↔ AuditRecord relationship
- **Selected: none persisted in MVP.** Both may be written in the same transaction; neither references the other. Consequence for WP04 Step 7: see E4. The relationship question stays OPEN.

## 4. Normative minimal persisted contract

| field | required | meaning | from |
|---|---|---|---|
| `id` | yes | the Event's identity | standard |
| `sequence` | yes | monotonic insert order, unique | E6 |
| `workspace_id` | yes | owning Workspace, derived by the service | Block 1 Inv. 4; §5 Inv. 4 |
| `event_type` | yes | one value from the approved closed list | E1 |
| `task_id` | yes | the Task the Event belongs to (MVP correlation) | E4 |
| `subject_kind` | yes | one of {Task, RuntimeSession, Result, Decision}, fixed by `event_type` | E5a |
| `subject_id` | yes | canonical identity of the subject, no FK | E5a |
| `recorded_at` | yes | database transaction timestamp | E6 |

Not part of the contract and not permitted without further ADW-07 authority: `updated_at`, payload or detail columns, actor/producer, trace, correlation or causation identifiers, published/delivered times.

Left to the WP18 schema-scope amendment (engineering, Owner-approved there): physical column types and names, index definitions, and whether `workspace_id` and `task_id` carry FKs (A-11-CLAR-01 precedent for `workspace_id`; for `task_id`, every Task with an Event already has committed, audited history and is therefore not physically deletable (D10 §12), so an FK with `NO ACTION` blocks no permitted deletion).

## 5. Invariants

1. Only event types on the approved closed list are produced, and only once their subject kind is enabled. [E1, E5a]
2. An Event is written inside the same explicit consistency boundary as the state change it records and is committed exactly when that boundary commits; in MVP that boundary is one database transaction. [E2]
3. Every Event references exactly one Task, its MVP correlation identity. [E4]
4. An Event's `workspace_id` is derived by the owning service from trusted execution context, never supplied by a caller, and equals the workspace of its Task and of its subject; a mismatch fails the whole transaction. [ARCHITECTURE_SPECIFICATION §10 Inv. 2; ADR-0004]
5. Every read of Events is workspace-scoped. [ADR-0004]
6. An Event has no free-form payload, and its meaning does not depend on dereferencing its subject. [E7]
7. Events are append-only; no update or delete path exists. [E8; restates D10]
8. Timeline order is (`recorded_at`, `sequence`) and is a display order only. [E6]
9. The Event is not ADR-0005's `RuntimeEvent`. [E2-D]
10. An Event's subject belongs to the Event's Task (for kind Task, `subject_id` = `task_id`); this is validated at write and a mismatch fails the whole transaction. [E5a]

## 6. Still OPEN after Block 5

| item | owner | closure / reopen condition |
|---|---|---|
| Block 1 OQ1 general significance rule | ADW-07 | before any Event type outside the MVP list is needed |
| Block 1 OQ3 correction/supersession | ADW-07 | before any Event correction is needed, or post-MVP |
| Block 2 R1 Event vs publication-intent identity | ADW-07 with ADW-08 | when a publication consumer exists |
| Block 2 R2 mechanism | ADW-08 (not yet opened) | when ADW-08 opens |
| Causation | ADW-07 | when a consumer needs causal chains |
| Producer/actor attribution | ADW-02 | when ADW-02 closes |
| Distributed tracing | ADW-07/ADW-08; WP67 | WP67 scoping |
| Correlation beyond Task proxy | ADW-07 | E4 reopen conditions |
| Event ↔ AuditRecord relationship | ADW-07 | post-MVP, or if Step 7 gap (E4) must be closed by a link |
| AuditRecord kinds for RuntimeSession/Result/Decision | ADW-07 (D5 / Q2-ST) | before any RuntimeSession, Result or Decision event type is enabled (E5a condition 2) |
| Retention | outside architecture (D10 §9) | — |
| ADW-07 as a whole | Project Owner | — |

## 7. Impact on Work Packages

**WP18** stays 🔴 until a new amendment (not an edit of A-05; original wording preserved per the Amendments rule; A-10 / A-09–A-11 precedents) that:
1. replaces unblock DoD item "ADW-07 is completed and approved" with "ADW-07 Block 5 approved";
2. records the schema scope (§4 plus the engineering choices left to it);
3. rewrites WP18's Goal (no trace ID; correlation = Task; source = subject) and corrects the stale Dependencies text ("ADW-07 … not yet written", "07_AUDIT does not exist");
4. disposes of WP18's "ADW-07 must define, at minimum" list item by item:

| WP18 "at minimum" item | disposition |
|---|---|
| Event identity and semantics | Block 1 + Block 5 |
| Event vs AuditRecord vs delivery state | Block 1 (non-identity) + Block 5 E2-D, E10 |
| correlation and causation | correlation: Block 5 E4; causation: deferred, non-blocking for MVP (§6) |
| source/provenance | Block 5 E5a (subject); producer deferred to ADW-02 |
| relationships to Task, EnterpriseObject, Business Operation, RuntimeSession, Actor | Task: E4; RuntimeSession: E5a kind; Business Operation: via Task proxy (E4); EnterpriseObject: none in MVP; Actor: deferred to ADW-02 |
| occurred/recorded/published/delivered time | recorded: E6; occurred = same transaction (E2-D); published/delivered: not applicable, no publication in MVP |
| immutability, retention, sensitive data | D10 (immutability); retention outside architecture (D10 §9); E7 |

**WP15 / WP23**: emitting `task.created` touches the A-14 bounded WP15/WP23 scope; enabling it needs that scope extended explicitly, not assumed. A-14's Task `RuntimeEvent` deferral is unaffected (E2-D).
**WP13**: no Event type; A-12's `RuntimeEvent` deferral is unaffected.
**WP21, WP30**: WP18 stops being their Event blocker; their other blockers (Class A RuntimeSession ↔ AgentDefinition, GC-001/ADW-05, WP29) are unchanged.
**WP33/WP34**: get a timeline source.
