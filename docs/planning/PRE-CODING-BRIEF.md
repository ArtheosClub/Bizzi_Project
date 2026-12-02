# Bizzi_Project — Pre-Coding Brief for Claude Code

**Purpose of this document:** Read this in full before writing any code or modifying WP-planning, ADRs, or C4 diagrams. It resolves open architectural questions and defines the actual MVP build order — which is *not* the same as the PB (playbook) numbering or the full 94-WP catalog.

---

## 1. Architecture Decision (supersedes prior ADR ambiguity)

**This is now a decided stack, not an open question.**

| Layer | Choice |
|---|---|
| Backend | Python + FastAPI |
| Frontend | React + TypeScript |
| MVP deployment | Docker Compose |
| Architecture style | Modular monolith |
| Kubernetes | **Not** part of MVP. Adopted only after the MVP works and scaling need is proven. |

**Guiding principle:** *Kubernetes-ready, but not Kubernetes-dependent.*
Design module boundaries and service interfaces so a future extraction to Kubernetes is possible, but do not build Kubernetes manifests, service mesh, or orchestration complexity now. If the existing ADR still states TypeScript/NestJS as the MVP backend, update it — this Python/FastAPI decision is the one to build against.

---

## 2. Critical distinction: PB numbering ≠ build order

The playbook numbering (PB001–PB054) and the 94 total work packages are a **capability catalog**, not a sequencing plan. Do not build in PB-number order or attempt all 94 WPs before shipping something real.

- **94 total work packages** ≠ 94 prerequisites for MVP.
- **20–25 WP** = mandatory MVP critical path.
- **15–20 WP** = MVP hardening.
- Everything else = post-MVP backlog.

---

## 3. Real dependency chain (what actually blocks what)

```
Product Scenario
  ↓
Repository + Local Environment
  ↓
Canonical Models + Database
  ↓
Minimal API + Authentication
  ↓
Event Log
  ↓
Task Engine
  ↓
Context Package
  ↓
One Agent Runtime
  ↓
Human Approval / Decision
  ↓
Result + Audit
  ↓
One Command Center Screen
  ↓
Memory
  ↓
Graph Projection
```

### Component dependency table

| Component | Depends on | What it blocks |
|---|---|---|
| Repository and environment | nothing | all development |
| Canonical models | Domain Model | DB, API, events |
| PostgreSQL and migrations | models | tasks, decisions, audit |
| Minimal Auth | identity model | user operations |
| API skeleton | models, DB | frontend and runtime |
| Event log | canonical Event | timeline, audit, monitoring |
| Task Engine | API, DB, events | Runtime |
| Context Engine | MVP task, object storage | Agent Runtime |
| Agent Runtime | task, context, permissions | real execution |
| Decision/Approval | MVP runtime result, identity | business cycle completion |
| Command Center | MVP task, events, decisions | user value |
| Memory | result and audit | learning loop |
| Knowledge Graph | stable objects/relations | impact analysis, semantic context |

---

## 4. MVP runtime roles (not the full 83+ agent library)

For the MVP, only **3–5 runtime roles** are needed:

1. **Chief Orchestrator** — routes the scenario.
2. **Execution Agent** — performs the core task.
3. **Reviewer / Auditor** — validates the result.
4. **Human Approver** — makes the critical decision.
5. *(Optional)* **Knowledge Curator** — persists the outcome to memory.

The full 83+ agent specification library remains a **catalog of future roles** — it is not a build list for v1. Do not implement or scaffold agents beyond these 3–5 roles in the MVP phase.

This cap applies to planning ownership, not just implementation.
`50_IMPLEMENTATION/GATE_C_AGENT_CONTEXT_AND_HUMAN_INTERACTION_PLAN.md`'s
refined identity/session/context-envelope model is adopted below (§5.1–5.3)
because it's a genuine improvement on this brief's own original entity list
and fixes a naming mismatch this brief already had between §5 (which used
to say `AgentSession`) and §8 (which already said `RuntimeSession`). What
is **not** adopted from that document: its broader agent roster (Enterprise
Architect, Memory Manager, a dedicated Legal and Regulatory Agent Group as
planning owners) and its legal-source-governance subsystem (its §07) — both
are out of scope until a role beyond the five above is actually approved
for the MVP.

---

## 5. One universal Agent Runtime — not per-agent implementations

Build a single generic runtime with these core entities:

- `AgentDefinition`
- `AgentInstance`
- `Provider`
- `Model`
- `RuntimeSession`
- `AgentCapability`
- `PermissionProfile`
- `PromptConfiguration`
- `ToolBinding`

Every one of the 3–5 MVP roles should be a *configuration* of this runtime, not a separately coded implementation.

### 5.1 Identity split

Keep these identities separate (refined from
`50_IMPLEMENTATION/GATE_C_AGENT_CONTEXT_AND_HUMAN_INTERACTION_PLAN.md`
§02.6 — this replaces the single `AgentSession` entity the original version
of this section used, and aligns §5 with §8's `RuntimeSession`, which was
already inconsistent with the old §5 wording):

```text
AgentDefinition = enterprise role (e.g. "Execution Agent")
AgentInstance   = one configured, executable instance of that role
Provider        = external or internal model provider
Model           = provider model/version
RuntimeSession  = one temporary execution
```

A provider or model can be swapped without changing `AgentDefinition`
identity. `RuntimeSession` is disposable; `AgentDefinition`/`AgentInstance`
configuration is not.

For the MVP agent path: no AgentInstance; a session executes under an AgentDefinition (R12). Provider/Model identity semantics follow GC-001 A as ratified at Tier 2; effective configuration is pinned at session start. See `00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md` §§3, 7. ADW-05 Stage 1 decisions Р-36 to Р-40 (2026-11-29/30); provenance in `00_ARCHITECTURE/05_RUNTIME/ADW_05_DECISION_REGISTER.md`.

### 5.2 Context survives session termination

An agent session is disposable; context is not. When a `RuntimeSession`
ends or fails:

```text
RuntimeSession closes
  -> its context snapshot remains immutable
  -> result and evidence stay linked to the task, not the session
  -> an unfinished task remains recoverable
  -> a replacement agent gets a freshly assembled context package
  -> it does not inherit undocumented hidden state from the dead session
```

This rules out relying on provider-side chat history or in-process memory
as the system of record — the durable Bizzi objects (task, context
snapshot, decision, audit record) are.

For the MVP agent path, ADW-06 Stage 1 defines the context snapshot as an immutable ContextPackage held by value, bound by exactly one session start and created together with it (P1); a replacement attempt gets a new package. See `00_ARCHITECTURE/06_KNOWLEDGE/KNOWLEDGE_AND_MEMORY.md`. Semantics only; implementation remains separately admitted. Decisions Р-44, Р-49, Р-50, Р-53 (2026-12-01); provenance in `00_ARCHITECTURE/06_KNOWLEDGE/ADW_06_DECISION_REGISTER.md`.

### 5.3 Provider-neutral context and result envelopes

No provider-specific conversation format becomes the canonical enterprise
memory format. Every agent call goes through a canonical envelope,
converted per-provider by an adapter:

```text
Canonical Context Envelope -> Provider Adapter -> Provider-specific request -> Model execution -> Canonical Result Envelope
```

This is what makes the provider/model swap in §5.1 safe: the same task can
be re-sent to a different provider while the context and comparison stay
traceable. No LLM provider is selected by this brief; provider/model choice
is deliberately deferred (see `docs/planning/TECH_STACK.md`, "Explicitly
not included").

### 5.4 Recorded S0-N contract-exercise boundary (2026-11-23)

Authority reference: recorded Owner Block `GATE-D-S0-N-SEMANTICS-ACCEPTANCE`, accepted source SHA-256 `238a44be9fdb95c3cc53b444ec50f11766f46707d06bd505196f22e9c0c44c73`. Recording receipt: `workflow_BIZZI/2026-10_adw02/mvp_revision_2_owner_records_audit_2026-10-04/gate_d_s0_n_semantics_2026-11-23_RECORDING.json`, SHA-256 `ce441fbc3904173977acb271de337eb02ab9aa89904d733f0ad31eea0d69bc15`. Recording verified by `workflow_BIZZI/2026-10_adw02/c01_gate_d_s0_n_semantics_recording_claude_verification_2026-11-23/VERIFICATION_RECORDING_GATE_D_S0_N_SEMANTICS_CLAUDE_2026-11-23.md`, SHA-256 `e195e9ec9879bae072ebad8d2c346ec49c72d6a79d512f3851a1cc3ffed90286`. These are external governance records, not repository implementation evidence.

The accepted N boundary is a deterministic offline contract exercise on synthetic fixtures only: no domain reads or writes, real RuntimeSession/ContextPackage, provider/model/SDK, credentials, network, tools, delegation, business effects or retries. AgentDefinition, Task and Workspace are fixture values, not live records or actors. Approve/reject/rework are test observations only and never a business Decision or authorization. Technical evidence requires a separate scope and cannot be a hidden domain store.

N does not demonstrate durable context. PRE-CODING-BRIEF §5.2 remains unchanged for real sessions; N creates no such session. In-memory fixture values or a technical report do not satisfy that requirement. Class A, P, D5 / Q2-ST subject-kind extensions, and persistence models are not accepted by N. Moving to P requires a new architecture decision.

Provider/model remain OPEN. WP statuses, dependencies, deliverables, acceptance criteria and Definition of Done are unchanged: N closes no WP, including WP24–WP29, WP26 or WP32, and does not pass Gate D. A-14/A-12, the unapproved status of A-13 and ADR-0019 admission remain unchanged. Implementation, fixtures and execution are not authorized by this documentary synchronization.

Future fixture shapes must be explicitly test-only: they are not an approved canonical envelope or WP26 adapter interface. Product reuse requires an ACR. A separate implementation/admission scope must locate the stub in test-only code outside product runtime paths, bind exact fixtures and authorize any technical evidence. No run quota is granted here.

---

## 6. Definition of "scaffolding is done" (exit criteria for infra phase)

Infrastructure and scaffolding work is complete — and business-logic work can begin — once the following exist and run:

- Runnable backend
- Frontend shell
- PostgreSQL with migrations
- Redis (only if there's a real, demonstrated need — do not add speculatively)
- Docker Compose setup
- Health endpoint
- Minimal authentication
- Base models: `Object`, `Task`, `Event`, `Agent`
- Structured logging
- One CI workflow
- One local-run command

Do not let scaffolding open-endedly expand beyond this list before moving to Gate D (first vertical slice).

---

## 7. First real business scenario (the actual "hello world" of Bizzi)

The first end-to-end flow to implement is:

```
User creates a request
  → Bizzi creates a Task
  → selects an Agent
  → assembles Context
  → Agent produces a Result
  → (if required) user approves
  → Result is stored
  → Event appears in Command Center
```

**Concrete first scenario to build:**
> "Analyze a described business process, identify a problem, propose an improvement, and pass the recommendation to the owner for approval."

This maps well to the already-mature **PB032** and exercises nearly the entire minimal contour:
`Object → Task → Agent → Context → Recommendation → Decision → Event → Audit → Memory → Command Center`

---

## 8. Recommended WP-plan structure (Gates)

Restructure/interpret the WP plan as five gates, not a flat 0–93 sequence:

**Gate A — Product Definition** (WP00–WP04)
- MVP scenario, user, problem, expected outcome, acceptance criteria

**Gate B — Engineering Foundation** (WP05–WP12)
- Repo structure, Python/FastAPI skeleton, PostgreSQL, migrations, Docker Compose, configuration, CI, health checks

**Gate C — Platform Backbone** (WP13–WP22)
- `EnterpriseObject`, `AgentDefinition`, `Task`, `Event`, `Auth`, `Audit`, `API`, `RuntimeSession`, `ContextPackage`
- Agent identity model (`AgentDefinition`/`AgentInstance`/`Provider`/`Model`/`RuntimeSession`), context-survives-session-death behavior, and provider-neutral context/result envelopes: see §5.1–5.3.
- Multi-tenancy (ADR-0004): every entity above carries `workspace_id`,
  except Auth/identity, where the workspace relationship lives on a
  `WorkspaceMembership` join entity rather than a flat field on `User` —
  confirmed shape in `docs/c4/C3_COMPONENT.md` "Multi-tenancy" section.
  The provisional global Provider/Model target in GC-001 would require a
  future narrow ADR-0004 exception before table realization. The current
  Workspace rule applies in full. Owner decision Р-27 (`BIZZI-OWNER-PACKET-N-R27-R28-2026-11-29`), 2026-11-29. External adopted source `workflow_BIZZI/2026-11-26_audit/DRAFT_ACR_GC001_ADW05_2026-11-29_rev5.md`, SHA-256 `ee9149b1e7e7266a5b181883087228629263c1a5e142f1c89841591db1f9278d`. Recording receipt SHA-256 `afe0411af700bf19517b9003414d004e865e05e912d5ef857e3be81d495f7958`.

**Gate D — First Vertical Slice** (WP23–WP32)
- Create request → create task → assign one agent → build context → execute → return result → human approve/reject → store decision → emit event → display result

**Gate E — MVP Completion** (WP33–WP39)
- Memory entry, basic timeline, error handling, integration tests, demo data, deployment, user documentation

Everything beyond WP39 in the current 94-WP catalog is post-MVP backlog and should not block Gate A–E execution.

---

## 9. Stack decision supersedes PR #1 — explicit resolution required

PR #1 already merged (or is about to merge) a full governance scaffold built around **TypeScript/NestJS/PostgreSQL/Prisma**, formalized in `docs/adr/0002-bizzi-mvp-backend-stack-scope.md`. This brief **overrides that decision**: the MVP backend stack is now **Python + FastAPI**, per Section 1.

This must be handled as a proper ADR supersession, not a silent rewrite:

1. **Do not edit ADR-0002 in place.** Create a new ADR — e.g. `docs/adr/0007-bizzi-mvp-backend-stack-python-fastapi.md` — that:
   - States the new decision (Python + FastAPI + PostgreSQL, modular monolith, Docker Compose, Kubernetes-ready-not-dependent per Section 1)
   - Explicitly marks ADR-0002 as **Superseded by ADR-0007**
   - Explains the rationale for the change
2. **Update ADR-0002's status header** to `Superseded by ADR-0007` (status line only — do not delete or rewrite its original content; it stays as a historical record).
3. **Carry over what is stack-agnostic** — these ADRs and diagrams encode architectural principles, not NestJS-specific implementation, and remain valid as-is:
   - ADR-0003 (Controller-Service-Repository layering) — reinterpret as Router/Endpoint → Service → Repository for FastAPI
   - ADR-0004 (workspace-scoped multi-tenancy)
   - ADR-0005 (audit-first mutations)
   - ADR-0006 (authorization model for MVP)
   - `docs/c4/C1_CONTEXT.md` (system context)
   - `docs/c4/C4_DYNAMIC_CANONICAL_FLOW.md` — the canonical mutation flow (Controller → Service → Authorization → Validation → Transaction → Repository → Audit → Event) is a valid pattern for FastAPI; only relabel "Controller" as "Router/Endpoint" if needed.
4. **Must be rewritten for the new stack:**
   - `docs/c4/C2_CONTAINER.md` — if it names NestJS-specific containers
   - `docs/c4/C3_COMPONENT.md` — this is explicitly NestJS-module-based (ConfigModule → HealthModule) and has no FastAPI equivalent; rewrite for the actual Python module/router structure once it exists
   - Any source code already written against NestJS/Prisma (audit what exists before writing new code; do not leave orphaned NestJS files in the repo)
   - `WORK_PACKAGES.md` / `DEVELOPMENT_PLAN.md` where they reference NestJS/Prisma-specific deliverables (e.g. Prisma migrations → replace with SQLAlchemy/Alembic or equivalent)
5. **`CLAUDE.md` governance gates and stop conditions stay valid** (workspace isolation, authorization bypass, missing audit records, CI failures as hard blockers) — these are stack-agnostic and should not be touched.

## 10. Instructions to Claude Code

1. Treat the backend stack question as **resolved in favor of Python/FastAPI**, per Section 9. Do not re-litigate NestJS vs. FastAPI — implement the ADR supersession described above, then proceed.
2. Do not begin coding until Gate A (WP00–WP04) product-definition artifacts exist and are reviewed.
3. Do not implement more than the 3–5 MVP runtime roles listed in Section 4, even if playbooks reference other agents — reference them as future catalog entries only.
4. Follow the dependency chain in Section 3 strictly; do not start a component before its dependencies exist and pass their own checks.
5. Before making any change to `docs/adr/`, `docs/c4/`, or `docs/planning/`, list out exactly what will change and why, and flag anything ambiguous, rather than silently overwriting content.
6. Report back explicitly on what (if any) NestJS/Prisma source code already exists in the repo before writing new FastAPI code, so nothing orphaned is left behind.
