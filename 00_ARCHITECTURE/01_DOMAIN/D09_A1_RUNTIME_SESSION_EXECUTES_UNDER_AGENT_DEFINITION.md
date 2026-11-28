# D09 amendment A1 — Runtime Session executes under AgentDefinition (R12)

- **Purpose** — Record the Class A decision adding the R12 typed reference.
- **Why this exists** — Provide the canonical Runtime Session to AgentDefinition link required by the future WP21 scope.
- **What it changes** — Adds one canonical relationship to D09 and defines its preservation rules.
- **Affected modules** — Runtime Session and AgentDefinition.
- **Affected Work Packages** — WP21 and downstream WP27/WP31.
- **Affected code** — None in this decision record.

**Status:** APPROVED — Class A

- Owner decision dated 2026-11-28, BIZZI-QUEUE-OWNER-PACKET-ACCEPTANCE-2026-11-28.
- Recording receipt SHA-256 `a0564b80c526052a96fbb0575e6964b53268cc039abb74da9a23d86f829da1bb`.
- Approved source Class A R12 ACR rev3, SHA-256 `1ef107168b3a97ab24bbc13658e100edf9ac446ff60f9f009951ebb5d5547c2e`.
- Q-007 DIFF CHECK PASS, SHA-256 `d6bfde73bf4b3ede8d12ee89ef75e7d402b7d22953a7501ea145653aa19ea52f`.

The Owner approved C0–C10 as recommended and §4, including C4-A, C9-A and C10-A. Q-007 satisfied the condition on approval. This amendment adds one canonical relationship. D09's original decision and R1–R11 remain historically available and form the current twelve-row set with this amendment. The alternatives below document the decision rationale.

## 1. Problem

- WP21 goal: "session lifecycle and links to task, agent, context". Task link: R5. Agent link: no approved relationship. Context link: no approved relationship either (WP20 🔴, A-06) — not addressed here (§6).
- ADR-0013: AgentDefinition is a D02 Enterprise Object. No D09 row has Runtime Session as source and Enterprise Object as target (R5/R6 target Work Item and Business Operation; R7–R9 have other sources).
- LAW-D09-15 (Iteration 0.2, "Category Declaration") and D09 §6.9 forbid an untyped link; D09 §2 names the failure mode: "a technical foreign key silently becoming domain law".

Abstraction Justification Rule: a necessary precondition of WP21 and WP27. R12 resolves an independent role-level blocker without itself authorizing implementation (§7). See C0 for the alternatives.

## 2. Existing authority (restated, not changed)

- D04: Task and Runtime Session are separate aggregates; Runtime Session state is never the authoritative source of Task state.
- D05: Actor "is distinct from User Account, Role, Agent Definition, and Runtime Session".
- DOMAIN_FOUNDATION: Runtime Session "represents an execution context or attempt".
- ADR-0013: AgentDefinition is a D02 Enterprise Object, workspace-owned.
- D09 Principles 1, 4, 7, 10; §5 (inverse views derived; R5/R6 temporary, then historical); §6.2, §6.5, §6.8, §6.9, §6.10; §7.1–§7.3, §7.6; §8 Binding consequence 4 ("nothing classified Historical here may be physically deleted").
- Iteration 0.3 §8: "Inheritance or polymorphic endpoint rules must be explicit."
- D10 §6: Runtime Session physically deletable "freely, once its execution attempt has concluded and any significant facts it produced are committed" elsewhere; §8 Inv. 3, Inv. 5 (Enterprise Object referenced by BO/Decision/Work Item), Inv. 6, Inv. 7 (physical deletion only with zero committed relationships, transitions or attributions referencing the subject); §10.1 (a concluded Runtime Session's execution trace remains resolvable by default).
- DECISION_0002 §3: "AgentDefinition / AgentInstance / Provider / Model — *(absent from ADW-01)* — Future concept — governed by PRE-CODING-BRIEF until ADW-05".
- PRE-CODING-BRIEF §5.1 (Tier 4): AgentDefinition = enterprise role; AgentInstance = "one configured, executable instance of that role"; "A provider or model can be swapped without changing AgentDefinition identity".

## 3. Decisions

### C0 — Now, or together with ADW-05?

**Selected: A.** Adopt R12 now.

Independent blocker; role-level; ADW-05 can retain, refine or supersede it (C2). Cost of B: WP21's agent link waits for ADW-05, which is not yet written.

**Alternatives considered**

- B. Defer and decide it inside ADW-05.

### C1 — Is a canonical relationship needed?
- **Selected: yes, R12.** A snapshot without a reference still needs a typed link and loses queryability; modelling through R10 is excluded by D05.

### C2 — Target
- **Selected: Enterprise Object, restricted to the AgentDefinition specialization (ADR-0013).** This is the first D09 row whose target is a specialization; the polymorphic-endpoint rule is stated explicitly (Iteration 0.3 §8): no other Enterprise Object specialization may be the target of R12.
- Not AgentInstance (unapproved; DECISION_0002 §3), not Enterprise Object generically (over-wide).
- Reopen condition: ADW-05 decides whether R12 is retained beside an AgentInstance relationship, refined, or superseded (explicit Class A decision); historical R12 records are preserved (AP-16; D09 Principle 10).

### C3 — Category, direction, name
- **Selected:** Category **Reference** (Iteration 0.2 §6). Direction Runtime Session → AgentDefinition, role `executes_under`. **No named inverse role; the inverse is a derived projection only** (D09 §5).
- Not Provenance: R12 asserts no origin or production (Iteration 0.2 §12 is about origin). Not Dependency: validation happens at creation only; there is no ongoing precondition. Not Association: Reference already states a stable typed pointer; Association adds nothing.

### C4 — Cardinality

**Selected: A.** D09 level: 1 Runtime Session : 0..1 AgentDefinition; 1 AgentDefinition : 0..N Runtime Sessions. Plus a Tier-4 WP21 rule: every MVP agent session must carry R12.

It matches R5/R6 (0..1) and the Tier-2 Runtime Session concept ("execution context or attempt"), which is not limited to agents. B would narrow the Runtime Session concept on Tier-4 evidence. 0..1 adds no abstraction.

**Alternatives considered**

- B. D09 level: exactly 1.

### C5 — Mutation authority, validation, fixity
- **Selected:** the Runtime Session's own owner creates R12 at session start, after validating that the AgentDefinition exists, is in the same Workspace, and is in a usable `phase` (usable phases: WP21/WP24 rule). Validation happens at creation only (D09 §7.2 analogue). Later archival or supersession of the AgentDefinition never rewrites R12 (§7.3 analogue). R12 is fixed for the attempt (§7.6 extended); a different AgentDefinition means a new Runtime Session. R12 grants no authority over AgentDefinition (§6.10; Principle 7).

### C6 — Persistence class and the deletion tension
- **Selected:** R12 takes the same classification as R5/R6: Authoritative while the session is active, Temporary in operational relevance, Historical once the session ends.
- **Stated openly:** R5/R6 already carry an unresolved tension between D09 §8 Binding consequence 4 (Historical is not physically deleted), D10 §10.1 (a concluded session's trace remains resolvable by default) and D10 §6 / Inv. 3 (a concluded Runtime Session is freely deletable once its significant facts are committed elsewhere). R12 inherits that unresolved tension unchanged.
- **Purge hold for R12:** no Runtime Session carrying R12 may be physically deleted under this decision. The hold is released only by a separately approved authority that (a) resolves how the original Historical assertion, both identities (session and AgentDefinition) and the trace remain durably resolvable, and (b) expressly authorizes the purge. Merely committing a substitute fact elsewhere does not by itself release the hold. This is a restriction carried by this decision on R12 sessions only; it does not change D10 (D10 §6 / Inv. 3 remain as written for sessions without R12).

### C7 — Reconstruction when AgentDefinition changes
- **Selected:** no immutability rule on AgentDefinition from R12. Invariant: reconstruction of what configuration a concluded session ran with must not depend on the referenced AgentDefinition's current state (AP-16).
- **WP27 precondition:** no reproducibility claim for provider/model may be made until ADW-05 decides where effective configuration is recorded. Today the gap is latent: the AgentDefinition schema holds no configuration (A-10: `id`, `workspace_id`, `phase`, `owner_id`, timestamps).
- Note for ADW-05 (LAW-D09-33, N-ary integrity): if the executed configuration (definition, instance, provider, model) is later judged one n-ary fact, R12 must not be read as its binary decomposition.

### C8 — Deletion of AgentDefinition (no D10 change)
- **Selected:** while a committed R12 references an AgentDefinition, D10 §8 Inv. 7 bars its physical deletion; archival and supersession remain available. **Inv. 7, not Inv. 5, is the operative rule for R12;** D10 §6's Enterprise Object row and Inv. 5 enumerate only BO, Decision and Work Item and are not exhaustive with respect to R12.
- Post-purge deletability follows D10 as written. This decision grants no post-purge deletion authority. In practice an AgentDefinition's own committed transitions and attributions will normally bar physical deletion independently.

### C9 — DECISION_0002 §3 vocabulary row

**Selected: A.** The row is unaffected; state the reasons in the decision record. R12 defines no AgentDefinition semantics; it references AgentDefinition only as an Enterprise Object specialization, which ADR-0013 already established on 2026-08-16 without changing DECISION_0002. AgentDefinition's own semantics remain a future concept governed by PRE-CODING-BRIEF until ADW-05.

DECISION_0002 §3 classifies AgentDefinition as "absent from ADW-01 — future concept, governed by PRE-CODING-BRIEF until ADW-05". R12 makes AgentDefinition an endpoint of an ADW-01 (D09) row.
It keeps DECISION_0002 frozen. ADR-0013 is precedent only for applying a D02 classification without defining AgentDefinition semantics; naming AgentDefinition as a D09 endpoint goes further, so the decision record must state: (i) DECISION_0002 §3 describes the adopted ADW-01 baseline and the source of AgentDefinition semantics (PRE-CODING-BRIEF until ADW-05), and that remains true; (ii) exactly what R12 adds — one typed reference to AgentDefinition as an Enterprise Object specialization, and nothing about its semantics, lifecycle beyond D10, configuration or AgentInstance; (iii) the row is left unedited, with this clarification carried in the new decision record and the stabilization pointers (ARCHITECTURE_SPECIFICATION §12: no silent drift).

**Alternatives considered**

- B. Record a DECISION_0002 §3 status update in the stabilization set (a Tier-0 governance change requiring separate scope).

### C10 — Pointer in D09

**Selected: A.** Add one non-substantive header line to `D09_RELATIONSHIP_MODEL.md`: "Amended by <decision record> (R12)". Body unedited (ARCHITECTURE_SPECIFICATION §12 step 7).

No precedent exists for amending a closed D-decision.
- The pointer is a resolvable link naming the effective Class A decision record and R12, written only after Approval and Decision; the Owner's selection of C10-A is recorded with the decision. ARCHITECTURE_SPECIFICATION §12 permits preservation but does not itself grant the header edit; the grant is this decision. The decision register's original "eleven" assertion also gets an adjacent amendment pointer naming the current twelve-row set.

**Alternatives considered**

- B. No edit to D09; only the ARCHITECTURE_SPECIFICATION §8 sentence names both documents.

## 4. Normative R12 row

| # | Relationship | Category | Ownership | Reference direction | Cardinality | Mutation authority | Persistence class |
|---|---|---|---|---|---|---|---|
| R12 | Runtime Session **executes under** AgentDefinition | Reference | Neither owns the other; AgentDefinition owns its own definition state | Runtime Session → Enterprise Object restricted to the AgentDefinition specialization (`executes_under`); no named inverse role, inverse is a derived projection | 1 Runtime Session : 0..1 AgentDefinition; 1 AgentDefinition : 0..N Runtime Sessions | Runtime Session's own owner creates it at session start after creation-time validation; fixed for the attempt; never rewritten by later AgentDefinition archival or supersession; grants no authority over AgentDefinition | Authoritative while active; Temporary in operational relevance; Historical once the session ends (tension per C6 inherited from R5/R6) |

Additional rules carried by the decision record:
1. Both endpoints are in the same Workspace (§6.8, §7.1).
2. The derived-inverse rule (D09 §5) and the back-reference ban (§6.5) apply to Runtime Session references: AgentDefinition holds no authoritative collection of the sessions that ran under it.
3. D09 §8 Deferred responsibilities extend to R12: ADW-03 (who may create it), ADW-07 (event/audit contract), ADW-08 (persistence).
4. C6 purge hold (released only by separately approved authority); C7 WP27 precondition; C8 Inv. 7 statement; C9 reasoning (i)–(iii).

## 5. Preservation check (D09 and D10 supersession rules)

| constraint | effect of R12 |
|---|---|
| D01–D08 ownership | unchanged; Reference only (Principles 1, 4) |
| Historical / append-only (§5, §7.7) | R12 is classified like R5/R6; the pre-existing R5/R6 deletion tension is inherited, not resolved (C6); R10 untouched |
| No super-aggregate (§6.1, §6.5) | §6.5 extended explicitly to Runtime Session references (§4 rule 2) |
| D10 Runtime Session deletion exemption | D10 unchanged; this decision places a purge hold on R12-carrying sessions only (C6), released only by separately approved authority |

## 6. Open decisions outside this amendment

AgentInstance; Provider and Model, GC-001; capabilities vs permissions; the Runtime Session execution-attempt state machine and "concluded" (ADW-05; D10 §14); where effective configuration is recorded (C7); where the R12 fact is committed before purge (C6); agent Actor identity and R10 attribution of sessions (ADW-02/ADW-05); **Runtime Session ↔ ContextPackage (WP20, A-06 — stays unauthorized)**; Result provenance; persistence and FKs (ADW-08; WP21 amendment); usable AgentDefinition phases (WP21/WP24).

## 7. Impact on Work Packages

- **WP21** stays blocked by WP18 (ADW-07 Block 5 → WP18 amendment) and by WP14's deferred runtime/configuration remainder, including ADR-0013's "broader ADW-05 runtime-resolution contract" (GC-001/ADW-05). R12 closes only the agent-link blocker. The later WP21 amendment carries: R12 citation; creation-time validation (existence, same Workspace, usable phase); fixity; no write path from session code to AgentDefinition (D09 BC3, §6.10); derived-only inverse; the WP21 rule "every MVP agent session carries R12" (C4), applied at the admitted agent-execution entry point: the mandatory link is validated there before session creation, D09 optionality is retained for other sessions, and the path STOPs if it cannot classify or resolve the agent under accepted authority; explicit deferral of the context link; the audit obligation for session creation (ADR-0005/WP19); the C6 purge hold (no purge of R12 sessions); validation in the service layer, not the repository (R-ARCH-002).
- **WP27**: C7 precondition.
- **WP14**: no change.

## Stabilization

The stabilization set comprises this record, the D09 header, the ADW-01 Decision Register and Core Domain Semantics, Architecture Specification §§8 and 14, and Domain Foundation §13. DECISION_0002 §3 remains as adopted for the reasons in C9. ADR-0013 remains immutable. Its statement that the relationship was uncovered describes the earlier baseline. Historical Tier-4 references to R1–R11 in MVP_WORK_PACKAGE_PLAN and the Gate C proposals retain their wording. The WP21 amendment is separate and WP21 remains blocked as stated in §7.
