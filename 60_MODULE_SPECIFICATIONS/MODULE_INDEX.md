# Module Index

Document ID: MSF-INDEX
Title: Module Specification Index
Version: 1.0
Status: ACTIVE
Document Type: Governance Catalog
Part of: Module Specification Framework
Repository: ArtheosClub/Bizzi_Project

This document SHALL catalog every Module Specification created under
this framework. This document does not itself define module
responsibilities; each module's own specification is authoritative for
its content. This document records status only.

---

## Catalog

| Identifier | Module ID | Name | Purpose | Dependencies | Version | Status | Review | Approval | Implementation | Verification | Gate D |
|---|---|---|---|---|---|---|---|---|---|---|---|
| MS-001 | MOD-001 | Foundation | Provide the shared technical substrate every other module depends upon. | None | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |
| MS-002 | MOD-002 | Identity | Establish authentication, authorization, and identity lifecycle. | Foundation | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |
| MS-003 | MOD-003 | Organization | Model tenants, companies, teams, and membership. | Identity | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |
| MS-004 | MOD-004 | Workspace | Provide the bounded working context and navigation for users. | Organization | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |
| MS-005 | MOD-005 | Documents | Manage document and file storage, versioning, and metadata. | Workspace | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |
| MS-006 | MOD-006 | Workflow | Model and execute business processes and state transitions. | Documents | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |
| MS-007 | MOD-007 | AI | Orchestrate AI-assisted capability atop platform processes. | Workflow | 1.0 | **Deferred — post-MVP** | Not Started | Pending | Not Started | Not Started | Pending |
| MS-008 | MOD-008 | Notification | Deliver information across communication channels. | Workflow; AI | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |
| MS-009 | MOD-009 | API | Expose module capability through public interfaces. | Identity; Organization; Workspace; Documents; Workflow; AI; Notification; Administration | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |
| MS-010 | MOD-010 | Frontend | Present platform capability to human users. | API | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |
| MS-011 | MOD-011 | Administration | Provide operational configuration and oversight. | Identity; Organization | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |
| MS-012 | MOD-012 | Integrations | Connect the platform to external systems and services. | API | 1.0 | Draft | Not Started | Pending | Not Started | Not Started | Pending |

---

## Identifier Coexistence

Every module carries two identifiers, which SHALL coexist permanently:

- **Identifier** (`MS-00X`) — the Specification ID, identifying the
  module's specification document.
- **Module ID** (`MOD-00X`) — the permanent engineering identifier.
  Future ADRs, Issues, Pull Requests, and Tests MAY reference the Module
  ID.

Neither identifier SHALL be removed in favor of the other.

---

## MVP Scope Note

**MS-007 (AI) remains deferred post-MVP** under the Project Owner decision
of 2026-07-28, pending resolution of OI-001. GC-001 has a provisional target shape and deferred realization. ADW-05
remains unwritten. No other module's MVP delivery may depend on MS-007.
Under MB-1, Gate D's bounded single-agent WP24–WP27 path is outside
MS-007. Gate D WP scopes and ADW-05 govern orchestration. MS-012 is a
provisional candidate for provider-adapter transport only, pending
confirmation and scope approval. See `MS-007_AI/README.md` for the boundary.

Owner decision Р-27 (`BIZZI-OWNER-PACKET-N-R27-R28-2026-11-29`), 2026-11-29. External adopted source `workflow_BIZZI/2026-11-26_audit/DRAFT_ACR_GC001_ADW05_2026-11-29_rev5.md`, SHA-256 `ee9149b1e7e7266a5b181883087228629263c1a5e142f1c89841591db1f9278d`. Recording receipt SHA-256 `afe0411af700bf19517b9003414d004e865e05e912d5ef857e3be81d495f7958`.

**2026-11-30:** ADW-05 Stage 1 is published (`00_ARCHITECTURE/05_RUNTIME/AGENT_RUNTIME.md`). For the published Stage 1 this supersedes "ADW-05 remains unwritten" above; for identity semantics it supersedes "provisional target shape" (GC-001 A semantics ratified at Tier 2; realization still deferred, D-15); and it supersedes "pending confirmation" for MS-012, now confirmed as provider-adapter transport only, with later scope approval still required. MS-012 remains Draft. MS-007 remains deferred; OI-001 remains Open; module fields unchanged. Owner decision Р-40 (`BIZZI-OWNER-PACKET-V-R40-2026-11-30`), 2026-11-30. External adopted source `workflow_BIZZI/2026-11-26_audit/DRAFT_ADW05_BLOCK4_RESOLUTION_CONFIGURATION_TOOLS_CONTEXT_2026-11-30_rev2.md`, SHA-256 `08fe498c04fbe09e9769a8b36978492066cfe12200f6cc998bcc4324f983a762`. Recording receipt SHA-256 `4c3a24652d708c9cb22ea60af3adf316642fab507aeb61d271eada00e2a99330`.

**2026-12-05:** OI-001 is Closed by the verified Owner decision (Р-166). The MS-007 post-MVP deferral continues. Its module status, dependencies and ownership are unchanged. Owner record `BIZZI-OWNER-PACKETS-BG-BH-R164-R168-2026-12-05`, confirmation `BIZZI-OWNER-CONFIRMATION-Q383-OI001-2026-12-05`, and `workflow_BIZZI/2026-12-05_gate_d_acceptance/GATE_D_ACCEPTANCE_MAP_2026-12-05_rev3.md` (SHA-256 `902195ff6d761745f1d84a77dd24965bb521a86216cb68f44b5cd866141d3e36`).

The remaining eleven modules are unaffected by that deferral.

---

## Status Field Definitions

- **Version**: the Specification Version of the module's specification
  document, per its own Module Metadata section.
- **Status**: the module specification's own lifecycle status —
  `Draft` until it has completed Architecture Review and Approval.
- **Review**: `Not Started` until the module's specification has
  undergone Architecture Review, per `README.md` §7.
- **Approval**: `Pending` until the module's specification has completed
  Approval, per `README.md` §7.
- **Implementation**: `Not Started` until implementation of the module
  has commenced under an approved Module Specification.
- **Verification**: `Not Started` until the module's implementation has
  been verified, per `README.md` §7.
- **Gate D**: `Pending` until the module has been presented to, and
  certified by, Gate D Certification — a future certification checkpoint
  not yet established.

All status fields above carry their initial value for every module. No
status field in this catalog authorizes implementation, approval, or
certification by itself; each requires the corresponding governance act
recorded elsewhere.
