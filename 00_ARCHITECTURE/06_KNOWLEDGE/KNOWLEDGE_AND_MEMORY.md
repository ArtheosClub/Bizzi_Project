# ADW-06 — Knowledge and Memory (Stage 1: MVP execution context)

Purpose · Why this exists · What it changes · Affected modules · Affected Work Packages · Affected code

- **Purpose:** the ADW-06 chapter (ARCH-SPEC §7). It records the accepted Stage 1 semantics of the MVP execution context: what the ContextPackage is, how it relates to Task, sources, Runtime Session and Result, when it freezes and how it is preserved, what it may contain, how its sources are scoped and authorized, who assembles and creates it and how creation is bounded with the session start, how it relates to the provider-neutral envelope, and its audit and Event seam.
- **Why this exists:** A-06 blocks WP20 for lack of a governing source, and ADW-05 Stage 1 (Р-40 B4-5, B4-7) routed context semantics to ADW-06. Stage 1 was opened and commissioned by Р-44 and decided in three blocks (Р-49, Р-50, Р-53).
- **What it changes:** publishes accepted semantics. It admits no writer, reader, operation admission, policy, schema, table, audit subject or action, Event, publication, provider use or execution, does not lift A-06 and changes no WP field or dependency.
- **Affected modules:** context assembly for the bounded Gate D agent path (MB-1); interfaces to ADW-05, ADW-02/03, ADW-07, ADW-08 and WP26/WP27.
- **Affected Work Packages:** WP20, WP21 remainder, WP25, WP26, WP27, WP28 (scopes only).
- **Affected code:** none.

- **Status:** Stage 1 decisions ACCEPTED (Р-44 charter; Р-49, Р-50, Р-53 blocks). Stage 1 closure: §12.
- **Draft revision:** rev2 (Claude, Q-215) per Codex Q-212 D-1 to D-3 (fidelity corrections; no decision changed). rev1 `7d282c74…f80f` preserved.
- **Decision class:** 2 (charter and each block).
- **Decision register:** `00_ARCHITECTURE/06_KNOWLEDGE/ADW_06_DECISION_REGISTER.md`.

**Canonical-text rule.** Normative content is the adopted external source of the charter and each block, pinned in the register. This chapter restates it for navigation; item numbers (K1–K8, C1-x, C2-x, C3-x) refer to those sources. If this chapter and an adopted source differ, the adopted source controls and this chapter must be corrected through the accepted decision record lifecycle.

**Not granted (all blocks).** The full not-granted list of each decision is part of its adopted record: Р-44 (charter §6, §8), Р-49 (Block 1 header and §5 inv. 9), Р-50 (Block 2 header, §4 inv. 7 and §6), Р-53 (Block 3 header and §5 inv. 10). In summary: no WP20 amendment (A-06 stays), operation admission, writer, reader, schema, table, ContextPackage audit subject or action, Event, publication, WP25/WP21/WP26/WP27 scope, provider use or execution.

## 1. Scope and authority

- **Opening:** ADW-06 is opened as a Remaining Open Area under DECISION_0003 §8, through §11, **for the bounded Stage 1 only** (Р-44). DECISION_0003 is not edited.
- **In scope (charter K1–K8):** the minimal context input of one attempt on the MB-1 path for the WP02 scenario: one agent, one session at a time, no tools, no retrieval.
- **Out of scope (charter §3):** Enterprise Memory and promotion of results into it; knowledge states, validation of knowledge, learning; retrieval and search; caching; permanent vs temporary context beyond K3; legal and regulatory context; external or connector sources; multi-agent context sharing; context size management and summarization. Other workshops keep Actor and ActorContext (ADW-02), permissions (ADW-03), audit subject authority (ADW-07), persistence shapes (ADW-08) and runtime (ADW-05). **Stage 2** (memory and knowledge) opens only on a recorded consumer need with its own ACR.
- **Not reopened:** ADW-01 D01–D10 (incl. D09, D10); DECISION_0002 vocabulary (the ContextPackage ↔ D09 §5.8 Relationship Context naming note is kept); ADW-05 Stage 1 (Р-37…Р-40); ADW-07 Blocks 5 and 6; P-A18; ADR-0004, ADR-0005, ADR-0006 and bounded Q07. **Class A stop:** any need for a canonical relationship, vocabulary or frozen-model change stops the work and is raised separately.

## 2. Terms

| Term | Meaning in this chapter |
|---|---|
| ContextPackage (package) | The MVP context unit: a standalone, immutable, create-only, Workspace-scoped record aggregate, authoritative only for the input it captured (C1-1 O2, final per C3-6). Not an Enterprise Object, not part of the Task or the session. |
| Binding | The fixing of one package as the input of one attempt by the session's first start record (C1-2). Binding never claims provider receipt. |
| Original / derived / materialized | Values copied as read with provenance markers / transformations (none in MVP) / the ordered original values with markers, held by value (C2-2). |
| Read and assemble | Deterministic read of the exact Task and its one admitted R9 source and materialization; writes nothing (C3-1 step 1). |
| Canonical Context Envelope | A derived, provider-neutral transport form produced by a deterministic projection from the bound package and the allowlisted pinned configuration; never canonical storage (C3-7). |
| Projection definition | The immutable, resolvable rule set that produces the envelope; identified per attempt (C3-8). |
| Requester / effective Actor / human-performed / service-performed | As defined in ADW-05 (AGENT_RUNTIME.md §2). |

## 3. Identity and classification (K1) — Block 1, confirmed by Block 3

- **C1-1 (O2 selected):** the package is a standalone, immutable, create-only, Workspace-scoped aggregate. Rejected: O1 (the session start record as the only copy — contrary to B4-7; a provenance identifier in the start record is allowed), O3 (an Enterprise Object specialization — would import business semantics and the ADR-0009 phase lifecycle), O4 (part of the Task aggregate — couples every attempt to a Task mutation). Authority assessment: not D02; belongs to one attempt's input (D04); no mutable state dimension (D07), but creation is a governed commit with requester, effective Actor, authority basis and audit; no vocabulary row; no D09 relationship.
- **C1-2:** an admitted MVP start binds exactly one validated, immutable package; a package is bound by at most one start, never reused or re-bound. Binding fixes the input; provider receipt is an observed fact. A package may be durably accepted and never bound — for example if a later, separate start refuses; such an independently durable package is preserved (C1-7). P1 produces no committed unbound package (C3-6).
- **C3-6 (K1 final):** O2 confirmed. Creation has the human as requester and effective Actor, its own creation service as commit authority, its own owner-only operation admission as authority basis, and an audit. No new canonical kind, D09 edge or cardinality, ownership transfer, Task mutation or lifecycle coupling.

## 4. Relationships and traceability (K2) — Block 1

- **C1-3:** no link is a canonical D09 relationship. Identifiers are fixed provenance facts that confer no mutation authority and mandate no FK, deletion behaviour, cardinality, ownership or lifecycle coupling: package → Task (historical pointer); package → sources (identifiers with provenance markers, values held by copy); package Workspace (scoping attribute, ADR-0004); session start record → package (identifier fixed with the start record). Absent: Result → package (provenance goes through the source attempt's start record) and package → session. At start the identified package must match the session's exact Task, trusted Workspace and frozen state; no caller override and no independent link writer.
- **C1-4:** today, under the unconditional R12 C6 hold: Result → source attempt → its start record → the exact package; from a Task, the start records of its sessions identify the bound packages (a Task lookup alone gives candidates). The recommendation → Decision traceability of WP02 §6 stays a requirement on WP29/WP30. Before any change to C6 or to start-record availability, a durable resolution of the original Task–attempt–package association must exist.

## 5. Lifecycle and preservation (K3) — Block 1

- **C1-5:** the freeze point is the commit of the package's creation; content, source pointers and markers, Task pointer and Workspace never change afterwards; no update, correction, append or merge. A refused assembly produces no context mutation; a refused start writes no session row, audit or Event and does not erase an earlier durably accepted package. The package holds its input by value and contains no secrets. Ordering with the start: decided by Block 3 (P1, §8).
- **C1-6:** a new attempt receives a freshly assembled new package; the earlier package is untouched; this is not D10 Supersession.
- **C1-7:** a bound package is preserved at least as long as its start record (today under C6). Losing references grants no deletion; no purge or deletion authority exists. An independently durable unbound package (possible only on a later separately admitted path) needs its own accounting.
- **C1-8:** a package is not Enterprise Memory, not a knowledge item and not a source for later assembly.

## 6. MVP content (K4) — Block 2

- **C2-1 closed allowlist:** (1) Task identity and phase from the exact trusted Task; (2) the problem statement — required, non-empty — from the Task's one admitted R9 source, only if it is the originating `business_request` under the approved intake source contract; (3) the optional request fields from that source — business area, urgency, desired outcome, known constraints, approval required (WP02 §4) — absence preserved as absence, never substituted; (4) the source Enterprise Object's identity and type. Nothing else: no configuration or output contract, secrets, audit records, Events, other Tasks, packages, Results, Decisions, memory, external data, Actor or membership data.
- **C2-2:** original values copied exactly, each with its source identity and the provenance marker defined by the approved source contract (a mutable timestamp alone is insufficient); all values from one consistent view; no derived values in MVP; the materialized input is the by-value historical record; its projection into the envelope is K7.
- **C2-3:** source gaps routed: G-1 (durable request content) and G-2 (R9 write in the intake) are closed by A-20 (Р-47, ADR-0022), delivered on `main` for the admitted synthetic writer; the exact-source reader is a K6/ADW-03 admission. **Block 2 §4 inv. 7:** G-1, G-2 and the exact-source reader must be approved **and implemented** before WP25 admission or execution; A-20 supplies only the admitted synthetic writer, so the reader is still open.
- **C2-4 fail-closed:** assembly refuses — no context row, no mutation audit, no domain Event, authorized signals preserved, no partial package — when the Task is not the exact trusted Task; the R9 source is null, missing, of the wrong kind, not the originating `business_request` under the contract, ambiguous, cross-Workspace or unreadable; the problem statement is missing, empty or whitespace-only; a required value is missing, unauthorized or excluded; an unauthorized or excluded value — including an optional one — would be copied; or a consistent by-value materialization is impossible. Optional absence is preserved, not a refusal; an extra field on a source row does not by itself cause refusal.
- **C2-5 A-06 fields:** sources — kept as a requirement (attribution by identifier and marker); constraints — replaced by the optional "known constraints" field; confidence — dropped (belongs to the Result); expiry — dropped as a field (retention not decided).

## 7. Scope, authorization and safety (K5) — Block 2

- **C2-6:** scope (trusted Workspace from the admitted human request and the exact Task) and read authorization (the effective Actor may read the Task and each exact source) are separate admission conditions, checked before any copy. Sources are reached only from the exact Task through its one admitted R9 link; a client-supplied source identifier is never accepted.
- **C2-7:** any scope or authorization failure refuses the whole assembly; a cross-Workspace attempt is security-signaled (WP02 §9); responses and signals never leak existence, content or scope of the source.
- **C2-8:** closed allowlist and minimization; secrets and prohibited content never copied, rejected before assembly under the intake and read policy; no sensitivity classification model in MVP (deferred), which does not permit copying restricted data.

## 8. Assembly, persistence and start (K6) — Block 3

- **C3-1:** three separate steps — (1) read and assemble (writes nothing); (2) create the package (governed mutation of the ContextPackage aggregate, with its audit); (3) start the session (governed mutation of the Runtime Session aggregate: session, B1-6 start record with the package identifier and the E1 pin, its audit, the durable idempotency fact; no publication intent in MVP).
- **C3-2 (P1 selected):** one human-performed start request whose admitted contract names both mutations; package creation and session start commit atomically in one transaction, package first. Refusal before the commit or failure within it leaves nothing; no committed unbound package on the MVP path. Atomic commit is a consistency boundary, not ownership: the package keeps its own identity, aggregate, audit subject and preservation. P2 (separate package creation before start) and P3 (service-performed assembly and package creation) are not for MVP; both are target options (§13).
- **C3-3:** for all three steps the authenticated Workspace owner is requester and effective Actor. Package creation and start each need their own exact-operation admission under the owner-only policy; neither implies the other. The exact-source read needs its own ADW-03/Q07 admission. As domain input the human supplies the Task only. α and agents take no part; nothing reaches a provider before the commit.
- **C3-4 order:** (1) authenticate, trusted scope, both admissions; (2) same-key arbitration and replay before any fresh work; (3) WP24 selection; (4) read and assemble; (5) start resolution; (6) final validation at the commit boundary — expected-version guard and the step-4 source view, both retained through commit; exact Task; package–session match; the repeated WP24 checks (existence, trusted Workspace, `active`, uniqueness); E1 configuration; both admissions; at-most-one-effect backstop. Loss of the view or any failed final check refuses the whole fresh start; (7) one transaction: package and its audit, then session, start record, its audit and idempotency fact; (8) only then separately admitted execution. After the commit, start record, package and pin are preserved; outcomes follow ADW-05 (B4-3 pre-call mismatch refusal, observed facts separate, WP27 sets mismatch/unobserved disposition, apparent process loss only through competent, evidenced, version-guarded reconciliation under B1-7; B4-9 no automatic retry or intervention).
- **C3-5:** same-key arbitration lets at most one request enter the fresh branch; a contender resolves the first request's durable outcome as replay (full B1-7 match against the immutable facts of the original start) or conflict before any fresh-only check; unknown response is resolved by lookup; an unresolved same-key outcome stays in authoritative lookup, with no fresh execution. A replay never re-selects, re-reads, re-assembles or writes. It returns only the session and package identity and state the caller is authorized to see; releasing package contents needs its own separately admitted read authority. A distinct fresh request follows admission and concurrency rules; a retry after a failed attempt is a new human-performed start with a new package. Mechanisms belong to WP21/WP25; the required tests are listed in C3-5.
- **C3-6:** see §3; under P1 every MVP package is referenced by exactly one committed start record.

## 9. Envelope and reconstruction (K7) — Block 3

- **C3-7:** the bound package's immutable materialized input is authoritative; the E1 pin is the separately pinned configuration. The canonical envelope is a derived, provider-neutral form produced deterministically from the bound package's materialized input and the **admitted, allowlisted subset** of the E1 pin values only; instructions and output contract stay configuration and are never copied into the package; provenance markers enter the payload only as the projection definition fixes; no credentials or raw configuration move into package, pin, envelope record or audit. The adapter only converts (B4-6); no envelope or provider format becomes canonical storage.
- **C3-8:** the projection definition is immutable and resolvable, defined in WP26/WP27, and identified per attempt, immutably and **before any provider use**, as a separately admitted technical fact (E1 unchanged). What each fact proves: start record → package proves the exact input fixed at start; bound input + E1 pin + pinned projection definition allow the canonical envelope to be reproduced; adapter conversion, delivery and receipt are separate observed facts. An exact provider-payload claim needs its own separately admitted **safe** evidence and is never inferred from reconstruction. Historical reconstruction never replaces fresh assembly for a later attempt.

## 10. Audit and Event seam (K8) — Block 3

- **C3-9:** both mutations are audited in the same transaction (ADR-0005), attributed to the human, with trusted Workspace from the exact persisted subject; package audit content is identifiers and presence markers only, no copied content or secrets. The `ContextPackage` audit subject needs its own ADW-07 D5/Q2-ST decision and the action is named under the later writer authority. The first RuntimeSession writer needs the six P-A18 obligations, an admitted RuntimeSession action and the B1-6 transition record. A-12, A-14 and P4-A20 do not extend to either writer. Read-only assembly gets no ordinary mutation audit; authorized refusal and security signals are preserved.
- **C3-10:** no ContextPackage Domain Event; `runtime_session.started` stays disabled until enabled under its own scope, which must keep the established Task-correlation and subject checks; no custom Event payload (a package identifier in an Event needs a distinct ADW-07 decision); no publication intent in MVP. ADR-0005's post-commit RuntimeEvent obligation remains an explicit gate for the WP20 and WP21 writers unless a separately approved bounded disposition applies.

## 11. Invariants (consolidated; each block's own list governs)

1. The MVP context unit is a standalone, immutable, create-only, Workspace-scoped ContextPackage, authoritative only for its captured input; no canonical D09 relationship; identifiers confer no authority.
2. An admitted start binds exactly one package; a package is bound by at most one start; binding fixes the input and never claims provider receipt.
3. The session never holds the only copy of its context; the package survives the session and holds its input by value, without secrets.
4. Only the closed allowlist, as original values with source identity and provenance markers: Task identity and phase from the exact trusted Task; the problem statement, optional request fields and source identity/type from the Task's one admitted R9 `business_request` under the approved contract. No derived values; scope and read authorization checked separately before any copy; traversal only from the exact Task.
5. Refused assembly or start writes no package, session, idempotency fact, mutation audit or domain Event, and preserves required non-leaking signals; no partial package.
6. Under P1, package creation and start are two separately admitted human-performed mutations committed atomically, package first; on the MVP path no committed unbound package exists.
7. Same-key arbitration and replay precede fresh work; at most one effect per request identity; a new attempt gets a new package; no Supersession between packages.
8. The envelope is a derived transport form of the bound package and the allowlisted pinned configuration; exact-input reconstruction never depends on current mutable state; delivery and receipt are separate observed facts.
9. No deletion or purge authority exists; losing references grants none.
10. Semantic decision is not admission: WP20 amendment, operation admissions, writers, reader, schema, audit subject and actions, Events, publication, WP25/WP21/WP26/WP27 scopes, provider use and execution each need their own approval; A-06 stays.

## 12. Stage 1 status and closure

Stage 1 closes (charter §5.3) when **all** of the following hold: (1) the charter and the three block decisions are approved and recorded (Р-44, Р-49, Р-50, Р-53, verified); (2) this chapter and the register are published together and consistent; (3) the register's ten-output crosswalk is usable; (4) every deferred question carries an owner and a closure condition (§13 with the indexed block tables). Until this publication is merged, Stage 1 is **not yet closed**. Closure clears a semantic prerequisite only: it does not lift A-06, admit any WP, writer, reader, schema, audit subject, Event or provider, select P, resolve OI-001 or close Gate D.

## 13. Deferred questions and prerequisites

The authoritative inventories are the adopted tables, incorporated by reference: **Block 1 §6, Block 2 §6 (with its target-compatibility table), Block 3 §6 (prerequisites) and §8 (deferrals and target compatibility)**. Consolidated below with their adopted owners and conditions.

| Item | Owner | Reopen / closure condition | Source |
|---|---|---|---|
| Persistence shape of the package; WP20 scope replacing A-06 (incl. creation service and ADR-0005 RuntimeEvent disposition) | WP20 amendment / ADW-08 | after Stage 1 publication | B1 §6, B3 §6 |
| Exact-operation admissions: package creation, start, exact-source read, replay-response read | ADW-03 / Q07 with WP20/WP25/WP21 amendments | their own approvals | B2 §6, B3 §6 |
| `ContextPackage` audit subject and creation action | ADW-07 (D5/Q2-ST) | before any package writer | B3 §6 |
| WP25 scope (assembly in the start request, one consistent view) | WP25 amendment | after the above | B3 §6 |
| WP21 start writer (start record with package identifier and pin, P1 boundary, final validation, idempotency and at-most-one-effect, P-A18, RuntimeSession action, B1-6 record, RuntimeEvent disposition, C3-5 tests) | WP21 amendment + ADW-05 items | its own approval | B3 §6 |
| Projection definition and per-attempt identification; mismatch/unobserved disposition | WP26/WP27 admission | before any provider use | B3 §6 |
| Enablement of the existing `runtime_session.started` type; any publication | its own Block 5 / A-15 enablement or publication scope (Task-correlation and subject checks kept) | its own approval | B3 §6, C3-10 |
| A new ContextPackage Event, or a package identifier in any Event | ADW-07 (separate decision) | a consumer of that Event | B3 §8, C3-10 |
| Durable Task–attempt–package resolution before any change to C6 or start-record availability | applicable C6 authority + ADW-06 | before any such change is proposed | B1 §6, B3 §6 |
| Retention and deletion policy (bound and unbound packages) | ADW-06 + ADW-08 + D10 (with any C6 release) | first retention or deletion need | B1 §6, B3 §8 |
| Canonical D09 relationship for any link; any vocabulary or frozen-model change | Class A | a demonstrated need (stops the work) | B1 §6, B3 §6 |
| Reuse of a package across attempts | ADW-06 | demonstrated need (contrary to PRE-CODING-BRIEF §5.2 today) | B1 §6 |
| Sensitivity classification model | ADW-06 + ADW-03 | first non-owner reader, external source or regulated data | B2 §6 |
| Derived values; additional content kinds | ADW-06 | demonstrated MVP consumer | B2 §6 |
| Memory and knowledge as context | ADW-06 Stage 2 | a recorded consumer need and its own ACR | B2 §6 |
| External or connector sources | ADW-06 + ADW-03 (+ integration scope) | a demonstrated consumer with separate source, read and isolation admission | B2 §6 |
| Several sources per Task | ADW-06 + WP15/WP25 | a concrete consumer and a reviewed representation and assembly scope; canonical R9 already allows 0..N, but the current single nullable FK and the exact-source MVP path remain; any canonical change → Class A | B2 §6 |
| P2: separate package creation before start | ADW-06 + ADW-03 | a consumer that must see or approve the input before start; brings unbound-package accounting and retention | B3 §8 |
| P3: service-performed assembly and package creation with human start (β, orchestration) | ADW-06 + ADW-02/03 + WP17 (B3-6) | a stated need, with its own identity, policy, reader and writer admissions, unbound-package accounting and its own retention decision (C3-6) | B3 §8 |
| Automatic or non-human session start | ADW-05 (reopening its human-only start rule) + ADW-02/03 + WP17 | a stated need with all service prerequisites | B3 §8 |
| Persisting the exact envelope or provider payload as evidence | WP27 + ADW-07 | an audit or regulatory need | B3 §8 |

Already decided (not deferred): G-1 and G-2 are delivered by A-20 on `main` for the admitted synthetic writer (the exact-source reader remains open, above); the effective Actors of read, package creation and start are the human (C3-3).

**Earlier handoffs and their successor decisions:** C1-1 provisional classification → final in C3-6; ordering with the start and retry (Block 1 §6) → C3-2 and C3-5, with accounting still owed for any later unbound path (P2, P3); content allowlist, A-06 field dispositions (C2-5) and isolation → Р-50; projection into the envelope and output-contract placement (Block 2 §6) → K7 (C3-7, C3-8) and WP27; exact-source reader (Block 2 §6) → C3-3 and the ADW-03 admission above.
