# ADW-05 — Agent Runtime (Stage 1)

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- **Purpose:** the ADW-05 chapter (ARCH-SPEC §7). It records the accepted Stage 1 semantics of the minimal MVP agent runtime path: agent identity, Runtime Session lifecycle, creation and selection, effective Actors and permissions, resolution and effective configuration, tools, context, human intervention and the session output boundary.
- **Why this exists:** OI-001 and Р-27 required ADW-05 before AgentDefinition and RuntimeSession writers, WP24 and WP27 can be scoped. Stage 1 was commissioned by Р-36 and decided in four blocks (Р-37 to Р-40).
- **What it changes:** publishes accepted semantics. It admits no writer, Actor record, permission, policy, schema, table, catalog, credential, adapter, resolver, audit action, Event emission, provider use or execution, and changes no WP field or dependency.
- **Affected modules:** the bounded Gate D agent runtime path (MB-1, outside MS-007); MS-012 as provider-adapter transport only.
- **Affected Work Packages:** WP14 remainder, WP16 remainder, WP17, WP20, WP21 remainder, WP24–WP31.
- **Affected code:** none.

- **Status:** Stage 1 decisions ACCEPTED (Р-37 to Р-40). Stage 1 closure: §11.
- **Decision class:** 2 (each block).
- **Decision register:** `00_ARCHITECTURE/05_RUNTIME/ADW_05_DECISION_REGISTER.md`.

**Canonical-text rule.** Normative content is the adopted external source of each block, pinned in the register. This chapter restates it for navigation; section and item numbers (B1-x … B4-x) refer to those sources. If this chapter and an adopted source differ, the adopted source controls and this chapter must be corrected through the accepted decision record lifecycle.

**Not granted (all blocks).** The full not-granted list of each block is part of its adopted decision: Р-37 (Block 1 §3 inv. 7, §4), Р-38 (Block 2 header and §6 inv. 7), Р-39 (Block 3 header and §6 inv. 9), Р-40 (Block 4 header and §7 inv. 10). In summary: no writer, Actor record or realization, permission, policy, configuration write policy, schema, table, catalog, credential, adapter, resolver, audit action, Event enablement, provider use or execution.

## 1. Scope and authority

- **In scope (charter S1–S8):** the minimal single-agent path of Gate D under MB-1: one AgentDefinition, one session at a time, one provider-adapter boundary, no tools, no delegation, no multi-agent coordination.
- **Out of scope (charter §3):** real-provider selection, credential storage and rotation, residency, cost policy; tools and retrieval; multi-agent coordination; delegation; prompt management; the MS-007 module; ContextPackage semantics (ADW-06/WP20); ActorContext mechanics (ADW-02); role and policy models (ADW-03); event schema changes (ADW-07). Stage 2 opens only with the real-provider trigger (Р-27 D2) plus its own approved disposition.
- **Not reopened:** ADW-01 D01–D10; D09 A1 (R12) with C4–C9; D09 R5, R6 and R10; ADW-07 Blocks 5 and 6; P-A18; Р-27 D1–D5; bounded ADW-02 Owner Records 4/4a. A change to frozen vocabulary (DECISION_0002) or another frozen artifact needs its own authority (DECISION_0003 §11). The DECISION_0002 §3 AgentDefinition row is not edited.

## 2. Terms

| Term | Meaning in this chapter |
|---|---|
| Runtime Session | One execution attempt (ADW-01 D04), owned by its own aggregate. |
| Phase | `running` (non-terminal) → `concluded` (terminal). |
| Execution disposition | `completed` or `failed`: a technical Runtime-Session-State value, set once on entering `concluded`. It is not D07 Outcome, not a Result validation and not a Task state. |
| Requester / effective Actor / initiator / approver | As defined in Block 3 §2. |
| Human-performed | The authenticated human explicitly requests that exact governed mutation, exercises an authority approved for that operation in the current request, and the commit happens synchronously under that request's trusted ActorContext, with nothing deciding the outcome in between except deterministic validation (including the approved B2-6 selection). |
| Service-performed | Any other act: outcome-driven, discretionary, queued, deferred or a runtime hand-off — even while a human request is still open. |
| Service Actor (α) | The one platform runtime service Actor of B3-4, MVP only. |
| Capability / permission | Functional configuration of an AgentDefinition / trusted authorization of an Actor (ADW-03). |
| Pinned configuration / observed execution facts | What an attempt is bound to use, fixed at start / what the provider reported, recorded at conclusion (B4-3). |

## 3. Agent identity (S1) — Block 1

- **B1-1:** no AgentInstance in MVP. A session executes under an AgentDefinition (R12, target unchanged); one AgentDefinition is one executable role. DECISION_0002 unchanged. Reopen: the first need for two simultaneously usable, differently configured executable instances of the same AgentDefinition **in one Workspace**; a canonical AgentInstance target would then need a Class A D09 amendment.

## 4. Runtime Session lifecycle (S2) — Block 1

- **B1-2/B1-3:** phase applies plus an attempt-local execution disposition; Status, Progress and Health do not apply in MVP. A session comes into existence at start, in `running`. R12 C4/C5 apply at the creator boundary: mandatory for MVP agent sessions, canonically 0..1 otherwise; existence, trusted Workspace and usable phase checked at start; fixed for the attempt.
- **B1-4:** disposition unset while `running`, set exactly once on entering `concluded`, immutable. `completed`: ended technically and produced output for the S8 hand-off (no accepted Result implied). `failed`: ended without usable output under the technical execution contract. `cancelled` deferred. The executing process reports; only the Runtime Session aggregate commits (LAW-D07-04).
- **B1-5 legal transitions:** — → `running`; `running` → `concluded` + `completed`; `running` → `concluded` + `failed` (also by competent reconciliation under B1-7). Nothing leaves `concluded`.
- **B1-6 significant transitions:** start and conclusion each require an immutable first-class transition record (subject, from/to, disposition, reason/causation, authority basis, requested and effective attribution, state version), committed with the state change and any required durable audit and publication intent in one explicit consistency boundary. Audit records and Block 5 vocabulary do not by themselves satisfy this. Emission and audit-action admission stay separate: Block 5 E4/E5a require Task correlation, trusted Workspace agreement and a validated subject; A-15 enables only Task events; P-A18 and Block 6 grant no runtime writer or emission authority.
- **B1-7 concurrency, replay, reconciliation:**
  - every transition, start included, is version-guarded; a stale or conflicting request is rejected **without changing history**;
  - a replay returns the existing committed state only when authority context, subject, requested effect, operation/time boundary and material evidence all match; a matching disposition label alone is not a match;
  - at most one effect: replaying a start never creates a second session;
  - unknown response after commit: look up authoritative state **and** the idempotency record before acting;
  - apparent process loss leads to `concluded` + `failed` only when a competent reconciliation authority acts, with evidence sufficient to establish technical failure, under the same version guard; a missing signal alone decides nothing.
- **B1-8:** a retry is always a new session (D10 §6 temporal succession); no persisted predecessor link (a canonical one needs Class A review).
- **B1-9:** "concluded" is necessary, not sufficient, for D10 §6 / Inv. 3: all significant facts must also be in the owning aggregates' durable transition history and required Domain Events. The R12 C6 hold stays **unconditional** until a separately approved release; Stage 1 admits no purge. Conclusion never changes the Task, creates a Decision or completes a Business Operation.

## 5. Creation, validation and selection (S5) — Block 2, with Block 3 resolution

- **Layers (Block 2 §1):** request, effective Actor, commit authority and authorization are distinct. Writer admission is cumulative: Block 3, the applicable ADW-02/03/WP17 prerequisites, P-A18 and the writer's own WP amendment; none substitutes for another.
- **B2-1 AgentDefinition creation:** an expressly authorized human-performed action of a Workspace `owner`, through one admitted service; never by an agent, automatic seed or alternate path.
- **B2-2 session creation:** only on an explicit `owner` request for the exact Task; the initiating human is never a fallback Actor for automated acts; automatic creation stays blocked.
- **B2-3 references:** exactly one Task (a scoped WP21 usage rule for this MVP path; canonical R5 0..1 unchanged) and exactly one AgentDefinition (R12 C4, validated at start per C5, fixed; canonical R12 0..1 outside the MVP agent path). Both exist, are in the same trusted Workspace and in phase `active` (Task `active` is a usage guard on ADR-0011's phase, not a permission). R5, R6 and R12 are fixed per attempt under their existing authority; **no reference confers mutation authority** (D09 Principle 7).
- **B2-4:** only `active` AgentDefinitions are selectable and usable; a later phase change never rewrites R12.
- **B2-5:** each first writer meets all six P-A18 obligations; Block 1 lifecycle invariants bind the Runtime Session writer.
- **B2-6 to B2-8 selection (WP24):** eligible = exactly the `active` AgentDefinitions of the trusted Workspace; MVP requires exactly one. Evaluated at the start of a human-requested run before context assembly; passed to WP25 and session start; revalidated at session start for **existence, same Workspace, `active` and still unique**. Zero or several refuse before any write: **no domain row, no mutation audit, no domain Event**, and no suppression of any security or refusal signal required by WP02 §9. No persisted Task-to-agent assignment; no implied R10. Selection is not authorization. WP24 → WP25 → WP26/WP27 preserved.
- **B2-9 (confirmed):** for MVP the deterministic selection realizes WP02's "Chief Orchestrator selects" step; Chief Orchestrator is a configuration, not an agent; WP02 completion stays separate.
- **B2-10 audit and Event seam:** audit through the two Block 6 kinds `AgentDefinition` and `RuntimeSession`, action names per writer amendment; session Events only the Task-correlated Block 5 types `runtime_session.started`, `.completed`, `.failed`, enabled only via the Block 5 path including E4/E5a; A-15 enables Task events only; no Event type for AgentDefinition creation exists and none is added; `result.*` grants no audit or emission authority.
- **Block 3 resolution of the [C3] items** — semantic resolution versus what still blocks each operation (Block 3 §5):

| Operation | Semantic resolution | Still required before admission |
|---|---|---|
| AgentDefinition creation (B2-1) | human-performed; effective Actor = the requesting human; authority basis = standing owner-only policy | exact-operation admission under the owner-only policy; P-A18; WP14 writer amendment |
| Session start (B2-2) | human-performed start: the human is initiator and effective Actor (R10 `issued_by`, `performed_by`). Queued or otherwise non-human start: blocked | exact-operation admission under the owner-only policy; P-A18; WP21 writer amendment |
| Conclusion (B1-5) | the aggregate commits on the report; effective Actor = α | all B3-6 common items + Runtime Session writer items |
| Reconciliation (B1-7) | the human by an explicit, separately authorized operation on the exact session with evidence and version guard; or α | human: a new approved operation (current owner checks do not admit it); α: all of B3-6 |
| Result recording (B2-11) | α | all B3-6 common items + WP28 items |

The WP17 N-only deferral stays confined to N and supplies no permission.

## 6. Effective Actors and permissions (S3, S4) — Block 3

- **B3-1:** the agent performs no governed act in MVP (analogous to Authority Matrix A1, informative only, no matrix change). No agent Actor; execution under an AgentDefinition is an R12 fact only.
- **B3-2/B3-3:** human-performed and service-performed acts as in §5. Request and commit stay separate (D07 §8). Attribution is recorded at the act that occurred and never copied to a later act.
- **B3-4 (α selected, MVP only):** one platform runtime service Actor is the single semantic principal for conclusion, reconciliation and Result recording. Per action, including Result recording, the trusted Workspace is derived from the persisted source session; the writer verifies source, target and relevant persisted facts inside its consistency boundary; authority is constructed only by trusted runtime code, never from authentication, API input or a user-supplied identifier alone, and is never usable by an external caller. Realization (physical identity, Workspace-binding mechanics) belongs to ADW-02; several independently attributable principals need explicit scope approval. **β — distinct Actors per agent role (lawyer, logistician, accountant, secretary and future roles) — is the intended target direction**, with its own ADW-05/02/03 decisions. γ (a system constant as Actor) is excluded; Records 4/4a confine `system_bootstrap` to bootstrap.
- **B3-5:** Actor kind stays extensible; no non-human Actor is assumed to be α; β never rewrites past attribution; no pre-authorization of a registry, type schema or per-agent permissions.
- **B3-6 prerequisites, cumulative:**
  - *Common to every service act:* (1) an ADW-02 decision realizing α (reopens bounded Q02 and Q09), with trusted construction, the B3-4 Workspace binding and reconciliation with the human-only ActorContext; (2) an explicitly approved narrow ADW-03 policy limited to B3-7, enforced centrally in `AuthorizationService`, **deny by default, never borrowing a human membership or the owner check**; (3) a recorded ADR-0006 disposition; (4) the authority-basis and trusted-origin representation (G01, ADW-02) and service attribution in audit (ADW-07); (5) ADR-0010/GC-004 only if a membership role is introduced; GC-008 stays Proposed.
  - *Runtime Session writer (conclusion, reconciliation):* P-A18 obligations 1–6 for `RuntimeSession`; admitted audit action names; the B1-6 transition record; Block 5 enablement for any Event.
  - *WP28 Result writer:* a fixed Result identity; its own D5/Q2-ST audit-subject authority (Block 6 excludes Result); its own admitted action; any later Event enablement. P-A18's two-kind admission is not Result authority, and no Runtime Session transition record is implied for the separate Result write.
  - *Sequencing:* approval of an applicable policy for one operation is distinct from delivery of all of WP17; a later scope decision with the first WP14/WP21 writer amendments and a WP17 amendment sequences admissions. The WP graph is unchanged; WP28 admission cannot block the WP27 hand-off.
- **B3-7 α ceiling:** conclude a `running` session (same Workspace, report, version guard); reconcile a `running` session to `failed` (same Workspace, evidence, version guard); record exactly one Result from a `concluded` + `completed` session's hand-off, idempotent on the source session. Nothing else.
- **B3-8:** Result has no R10 edge; source provenance, concluder's Actor and Result recorder stay distinct.
- **B3-9:** validation is a distinct power and a passing review is required before human approval; a non-human validator is outside α; approval belongs to the Decision (WP29), `approved_by`; approver eligibility, attribution of approval and whether the requester may approve are decided by the ADW-03/WP29 policy, not assumed waived; WP30 keeps Decision persistence.
- **B3-10 (S4):** one agent, one role (Process Analysis Agent), no capabilities model; capabilities never imply permissions; AgentDefinition holds no permissions. A-10 unchanged. WP14/WP17 wording corrections by their own amendments, claiming no RBAC delivered.
- **B3-11 hand-offs:** ADW-02 (α realization and Workspace binding, trusted origin and authority basis G01, ActorContext reconciliation, persisted form of R10 records, later β); ADW-03/WP17 (B3-7 policy and ADR-0006 disposition, human reconciliation authorization, approver eligibility and separation of duties, non-human validation, later per-role permissions); ADW-07 (service attribution in audit, Result audit-subject authority with WP28); Block 4 (capability content as configuration, C7).

## 7. Resolution and effective configuration (S6) — Block 4

- **B4-1:** for the human-performed start, the trusted Workspace comes from the admitted human request and exact Task; Task and the WP24-selected AgentDefinition are validated and the selection revalidated. Path: prospective session → AgentDefinition (R12) → agent configuration → required Model → its Provider → the Workspace provider configuration enabling it. Global identities are read only through the Workspace configuration gate; no independent global resolution path; global identities do not acquire a Workspace; same-Workspace checks for every scoped participant. One deterministic resolver; no fallback, routing or substitution. Order: validate and resolve or refuse before the session commit and any provider call; pin with the first committed start record; only separately admitted execution uses the pin. If any participant or configuration is missing, not `active`/enabled, in another Workspace or ambiguous (including more than one enabled configuration for the required Provider), the start is refused before commit or call: no domain row (the session included), no mutation audit and no domain Event are written, and every required security and refusal signal is preserved (B2-8). After commit, revocation, unavailability or mismatch is a governed runtime outcome, never a retroactive refusal or grounds to change the pin. α gains no start, selection, resolution or provider-choice authority.
- **B4-2 (GC-001 A semantics ratified at Tier 2):** Provider and Model are global, secret-free; a Model belongs to exactly one Provider; Workspace-scoped enablement is the gate for all use. Semantic owners: a platform catalog authority (Provider, Model); the Workspace (its provider configuration, holding only a credentials reference); the AgentDefinition (its agent configuration). Semantic ownership is not write permission: all write policies are deferred. D1's undecided items (cost, residency, permitted models, permission policy), no MVP admin API and the D-15 trigger with its scoped design are unchanged.
- **B4-3 (E1 selected):** the first start record binds, atomically with that Significant Transition, one immutable n-ary fact: AgentDefinition identity (equal to R12), a stable self-describing Provider and Model identity with release/version or equivalent reconstructible selector, and allowlisted execution-relevant non-secret configuration values. Values or aliases that need today's mutable catalog or AgentDefinition do not satisfy C7. R12 stays independently governed; C6 intact; no Class A change. The pin is never re-resolved, replaced or rewritten. Observed execution facts are recorded separately at conclusion as sanitized provider-reported facts, distinguishing matching, reported mismatch and unobserved model identity; a reported mismatch or absence of evidence is never shown as confirmed execution of the pinned model, and observed facts never change the pin; a mismatch known before the call refuses the call; the response policy and terminal disposition for reported mismatch or unobserved identity are defined by the WP27 technical admission **before** provider use. E2 not chosen; E3 rejected. Storage representation needs later scope.
- **B4-4:** only allowlisted non-secret values and stable identifiers; no raw configuration or provider payload copy; no credential or other sensitive input in pin, observed facts, Result, audit, Event or published logs; credential access and rotation need their own approved design and never change the pin.
- **B4-5:** the context an attempt consumed is a separate input, not configuration; its reconstruction belongs to ADW-06/WP20.
- **B4-6:** the adapter alone converts provider-neutral canonical envelopes (PRE-CODING-BRIEF §5.3); it owns no domain data, decides no domain outcome, commits nothing, keeps no relied-upon state and never determines or persists a Result. MS-012 is confirmed as provider-adapter transport only, with no credential retrieval or use authority and none of its configuration schema, API dependency, data ownership, orchestration or implementation. WP26 keeps WP09/WP25 and its independent product-runtime admission (Р-27 D4). MS-007 stays deferred; MB-1 intact.

## 8. Tools, context and human intervention (S7) — Block 4

- **B4-7 context:** an immutable input from durable sources, supplied by WP25 before start; the session is never the system of record of context; no provider-side or in-process state is authoritative. A-06 still blocks WP20; WP25 and WP27 stay blocked through it; an approved ADW-06 source would be necessary but would neither deliver WP20 nor authorize a session↔context relationship. WP17, WP21, WP26, C7 realization and every other admission stay in force.
- **B4-8 tools:** none in MVP (no tool calls, retrieval, function calling, code execution or external actions); reopen only on demonstrated need, then assess β, identity and authorization.
- **B4-9 human intervention:** none inside an attempt (no pause, resume, mid-attempt input, approval step or escalation). Authorized human reconciliation is distinct from in-attempt intervention. `failed` keeps the Task unchanged and preserves evidence; the only continuation is a new attempt via a new admitted human-performed start; no automatic retry. Success: durable hand-off → separately admitted Result recording → passing validation → human Decision (WP29).
- **B4-10:** prompt management, delegation, multi-agent coordination, streaming, cost and residency stay outside Stage 1 or with D2/D4 real-provider admission; stating them authorizes nothing.

## 9. Session output boundary (S8) — Block 2

- **B2-11 option A:**
  1. At conclusion `completed`, the Runtime Session commits inside its conclusion consistency boundary (B1-6) a **durable technical output hand-off: the produced output, or a durable reference to it**, as part of its significant facts. This is what WP27 "stores".
  2. A separate Result-recording authority (WP28 scope) records exactly one Result per `completed` session from that hand-off, idempotent on the source session identity; it may run after conclusion; conclusion does not wait for it (WP27 → WP28 preserved).
- **Result semantics:** an **immutable** record of what execution produced, not part of the session aggregate; Task is its durable lookup root; provenance is recorded as identifiers of the **source attempt and the effective AgentDefinition**, which preserve history without dereferencing a purged session, choose no FK deletion behaviour, release nothing under C6, are not D09 relationships and grant no authority; attribution of the recording act is separate (B3-8). Until its Result is recorded a completed session does not meet D10 Inv. 3; C6 holds anyway. `failed`: no Result; failure evidence stays in the conclusion record. Recording changes no Task, creates no Decision and validates nothing (LAW-D07-07). Validation needs its own scope and a passing review before human approval; review is not approval; the human Decision is WP29 and its persistence WP30, as hand-offs with no new edge, authority or FK behaviour. Option B (synchronous commit with the Result) is rejected.

## 10. Invariants (consolidated; each block's own list governs)

1. A session is one attempt. On the MVP agent path it has exactly one Task (scoped R5 use) and exactly one AgentDefinition (R12 C4), both validated and fixed at start; outside that scoped use canonical R5 0..1 and R12 0..1 are unchanged. No reference confers mutation authority.
2. Phase `running` → `concluded`; disposition set once; nothing leaves `concluded`; a retry is a new session; a replayed start creates none.
3. Start and conclusion are Significant Transitions with an immutable record in one consistency boundary, under a version guard; stale or conflicting requests change nothing.
4. No agent Actor and no agent-performed governed act in MVP; capabilities never grant permissions.
5. Every governed act has an attributable requester, effective Actor and authority basis; a human is effective Actor only of human-performed acts; α acts only within B3-7, per action in one Workspace derived from persisted facts; Actor kind stays extensible.
6. Resolution happens before start, through the Workspace gate, deterministically; the pin is immutable, self-describing and reconstructable without current mutable state; observed facts are recorded separately, never change the pin, and a reported mismatch or absence of evidence is never shown as confirmed execution of the pin.
7. No secret appears in any record, Event, Result or published log.
8. A completed session hands off output durably; at most one Result per session; a Result is immutable, outside the session aggregate and never mutates another aggregate.
9. Semantic decision is not admission: every writer, policy, schema, provider use and execution needs its own approval.

## 11. Stage 1 status and closure

Stage 1 closes (charter §5.3) when **all** of the following hold: (1) the four block decisions are approved and recorded (Р-37 to Р-40, verified); (2) this chapter and the register are published together and consistent; (3) the register's ten-output crosswalk is usable; (4) every deferred question carries an owner and a closure condition (§12 with the indexed block tables). Until this publication is merged, Stage 1 is **not yet closed**. Closure does **not** resolve OI-001 (Р-27 D5: a recorded GC-001 disposition, applicable accepted Stage 1 decisions, an explicit Owner-approved Stage 2 deferred-work disposition and a closure reference with authority and verification), complete any WP, authorize a provider or close Gate D.

**2026-12-05:** The separate Stage 2 disposition is recorded in §12. Owner record `BIZZI-OWNER-PACKETS-BG-BH-R164-R168-2026-12-05`, confirmation `BIZZI-OWNER-CONFIRMATION-Q383-OI001-2026-12-05`, and `workflow_BIZZI/2026-12-05_gate_d_acceptance/GATE_D_ACCEPTANCE_MAP_2026-12-05_rev3.md` (SHA-256 `902195ff6d761745f1d84a77dd24965bb521a86216cb68f44b5cd866141d3e36`).

## 12. Deferred questions

**2026-12-05 — Stage 2 disposition (Р-166).** Owner record `BIZZI-OWNER-PACKETS-BG-BH-R164-R168-2026-12-05`, confirmation `BIZZI-OWNER-CONFIRMATION-Q383-OI001-2026-12-05`, and `workflow_BIZZI/2026-12-05_gate_d_acceptance/GATE_D_ACCEPTANCE_MAP_2026-12-05_rev3.md` (SHA-256 `902195ff6d761745f1d84a77dd24965bb521a86216cb68f44b5cd866141d3e36`). The adopted disposition is `workflow_BIZZI/2026-12-05_gate_d_acceptance/OI001_CLOSURE_DOSSIER_2026-12-05_rev2.md` §4 (SHA-256 `ccf608aca13bbafcc56349a0aad3bef5561faa44ae8e21e0df2f4737a762b81c`). Stage 2 remains open with the owners and reopen conditions in the adopted block tables and chapter §12. Prior work discharges only its exact approved scope. See §11 for Stage 1 closure.

The authoritative deferred inventories are the adopted tables, incorporated by reference: **Block 1 §5, Block 2 §7, Block 3 §8, Block 4 §8**, together with Block 3 §5 (open implementation prerequisites per operation). They are consolidated below with their adopted owners and closure conditions.

| Item | Owner | Reopen / closure condition | Source |
|---|---|---|---|
| AgentInstance | ADW-05 (Class A D09 if R12 target changes) | first need for two simultaneously usable, differently configured instances of one AgentDefinition in one Workspace | B1 §5, B1-1 |
| `cancelled` | ADW-05 + ADW-03 | first human stop control for a running session | B1 §5 |
| Status | ADW-05 | first suspend/resume or in-attempt wait | B1 §5 |
| Progress, Health | ADW-05 | first multi-step attempt reporting partial progress or degradation | B1 §5 |
| Session predecessor relationship | D09 (Class A) | first need to navigate attempts other than via Task and order | B1 §5 |
| Reconciliation mechanism, timeouts, idempotency storage | WP21/WP27 amendment | when the concluder writer is scoped | B1 §5 |
| Lifecycle columns and transition-record representation | WP21 amendment / ADW-08 | when creator/concluder writers are scoped | B1 §5 |
| Choice among several active definitions | WP14 remainder + ADW-05 | demonstrated need to choose among several | B2 §7 |
| Orchestrator as an agent | ADW-05 + Block 3 / ADW-02 | agent-performed selection admitted | B2 §7 |
| Automatic session creation | Block 3 + ADW-02/03 + WP17 | all cumulative prerequisites met | B2 §7 |
| Result-recording writer, fields, table, audit subject (D5/Q2-ST) | WP28 + ADW-07 | WP28 scope with fixed Result identity | B2 §7 |
| Result validation authority and placement | ADW-03 / WP29 scope | WP29 scope | B2 §7 |
| Event type for AgentDefinition creation | ADW-07 | first consumer | B2 §7 |
| β: distinct Actors per agent role — target direction | ADW-05 + ADW-02 + ADW-03 | a second agent role is admitted, or an agent must perform a governed act itself | B3 §8 |
| Capability model, capability-based selection | ADW-05 + WP14 remainder | a second agent role, or selection among several definitions | B3 §8 |
| Non-human Result validation | ADW-03 + WP29 scope | the validation scope proposes a non-human validator | B3 §8 |
| Approver eligibility, separation of duties | ADW-03 / WP29 | WP29 scope, before any approval writer | B3 §8 |
| Human reconciliation operation | ADW-03 + WP21 remainder | first Runtime Session writer amendment | B3 §8 |
| Asynchronous or automatic session start | ADW-05 + ADW-02/03 + WP17 | all cumulative prerequisites and a stated need | B3 §8 |
| Several attributable service principals | ADW-02 + ADW-05 | an ADW-02 realization proposing it | B3 §8 |
| Sequencing of WP14/WP21/WP17 admissions | scope decision with the first writer amendments | first WP14/WP21 writer amendment | B3 §8 |
| Catalog and configuration realization, resolver, ADR-0004 exception | D-15 (Р-27 D2) | first real provider planned for product runtime | B4 §8 |
| Write policy for catalog, Workspace and agent configuration; credential-reference writes | ADW-03 + D-15 design | that design | B4 §8 |
| Cost, residency, permitted models, permission policy, admin | GC-001 / D1 as adopted; real-provider admission (D4) | that admission | B4 §8 |
| Mismatch / unobserved-model rule and terminal disposition | WP27 technical admission scope | before any provider use | B4 §8 |
| Call-time credential access and rotation | real-provider admission + ADW-03 | that admission | B4 §8 |
| Configuration versioning (E2) | ADW-05 + ADW-08 | a consumer needs version history independent of sessions | B4 §8 |
| Context semantics and session↔context link | ADW-06 / WP20 (A-06) | ADW-06 governing source approved, then a WP20 scope | B4 §8 |
| Tools, retrieval | ADW-05 (+ Р-39 β) | demonstrated tool need | B4 §8 |
| Automatic start or retry | ADW-05 + ADW-02/03 + WP17 (B3-6) | stated need with the service-start prerequisites | B4 §8 |
| Pause, resume, in-attempt escalation | ADW-05 + ADW-03 | stated need; own semantics and authority | B4 §8 |

Already resolved semantically by Block 3 (not deferred): the effective Actors of creation, start, conclusion, reconciliation and Result recording (§5 table). Their open implementation prerequisites are listed there and in B3-6.
