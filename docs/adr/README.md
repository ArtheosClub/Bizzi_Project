# Architecture Decision Records (ADR)

This directory records architecture decisions for **service coding** on the
Bizzi Platform backend — the actual Python/FastAPI implementation (ADR-0007;
supersedes the original TypeScript/NestJS scope in ADR-0002), not the
enterprise-wide specification corpus (`00_RELEASE` … `50_IMPLEMENTATION`).
Those numbered directories describe *what the system should be*; ADRs record
*why we built it a specific way*, tied to git history.

## When an ADR is required

Write an ADR before merging code whenever the change is:

- An architectural or cross-module decision (per `01_GOVERNANCE/GOVERNANCE_MODEL.md`,
  decision level **L3 or higher**).
- A choice among real alternatives, not a mechanical application of an
  already-decided pattern.
- Something the Risk Register (`30_BACKEND_IMPLEMENTATION_PLAN/12_IMPLEMENTATION_RISK_REGISTER.md`)
  flags under **R-ARCH-001 / R-ARCH-002** (architecture drift / CSR boundary
  violation) — i.e. any change to the layering, authorization model, tech
  stack, or a service/repository contract other module code depends on.

Routine module implementation that follows an already-accepted ADR or the
`06_MODULE_IMPLEMENTATION_SEQUENCE.md` plan does **not** need a new ADR.

See the `bizzi-write-adr` skill (`.claude/skills/bizzi-write-adr/SKILL.md`)
for the step-by-step procedure.

## Format

[Michael Nygard's ADR format](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions),
one decision per file. Template: `0000-adr-template.md`.

## Numbering and lifecycle

- Sequential, zero-padded 4 digits: `0001-`, `0002-`, …
- Status is one of: `Proposed`, `Accepted`, `Superseded by ADR-XXXX`, `Deprecated`.
- **ADRs are immutable once Accepted.** To change a decision, write a new
  ADR that supersedes it; do not edit the old one except to update its
  Status line.

## Index

| ADR | Title | Status |
|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-bizzi-mvp-backend-stack-scope.md) | Scope the Bizzi Platform MVP backend to TypeScript/NestJS/PostgreSQL/Prisma | **Superseded by ADR-0007** |
| [0003](0003-controller-service-repository-layering.md) | Controller-Service-Repository layering enforced by import boundaries | Accepted |
| [0004](0004-workspace-scoped-multi-tenancy.md) | Workspace as root aggregate / mandatory multi-tenant scoping | Accepted |
| [0005](0005-audit-first-mutations.md) | Audit-first mutations via AuditService + RuntimeEventService | Accepted |
| [0006](0006-authorization-model-mvp.md) | Owner-only authorization for MVP, RBAC-ready extension path | Accepted |
| [0007](0007-bizzi-mvp-backend-stack-python-fastapi.md) | Bizzi MVP backend stack is Python + FastAPI, not TypeScript/NestJS | Accepted |
| [0008](0008-document-status-vocabulary.md) | One document-status vocabulary — Draft / Active / Deferred / Superseded / Historical | Accepted |
| [0009](0009-enterprise-object-phase-lifecycle.md) | EnterpriseObject carries a three-value `phase`, not a universal `status` | Accepted |
| [0010](0010-workspace-membership-mvp-scope.md) | WorkspaceMembership MVP scope — no WorkspaceInvitation; `role` column ships, GC-004 stays unapproved | Accepted |
| [0011](0011-task-phase-transition-graph.md) | Task phase transition graph — `archived` reachable only from `active` | Accepted |
| [0012](0012-wp22-api-contract-request-id-envelope-pagination-invariants.md) | WP22 API contract — request-ID propagation, error envelope shape, pagination invariants | Accepted |
| [0013](0013-agentdefinition-is-a-d02-enterprise-object.md) | AgentDefinition is a D02 EnterpriseObject | Accepted |
| [0014](0014-auditrecord-must-durably-identify-its-subject.md) | AuditRecord must durably identify its audited subject | Accepted |
| [0015](0015-standalone-persistence-default-for-d02-specializations.md) | Standalone persistence is the default for D02 EnterpriseObject specializations in the MVP | Accepted |
| [0016](0016-synthetic-execution-boundary.md) | Explicit synthetic execution policy | Superseded by ADR-0018 |
| [0017](0017-wp23-synthetic-endpoint-transaction-exception.md) | Bounded synthetic WP23 transaction exception | Accepted |
| [0018](0018-compose-synthetic-execution-boundary.md) | Synthetic execution boundary including compose migration/health | Superseded by ADR-0019 |
| [0019](0019-main-push-ci-reinstatement.md) | Event-discriminated PR and main-push synthetic CI | Accepted — PR-head clause superseded by ADR-0020 |
| [0020](0020-same-repository-wp-pr-ci-admission.md) | Admit same-repository WP pull requests to synthetic CI | Accepted |
| [0021](0021-bounded-synthetic-task-created-emission.md) | Place `task.created` emission in TaskService for bounded synthetic intake (P4-A17) | Accepted |
| [0022](0022-bounded-synthetic-wp23-content-and-r9.md) | Store durable request content and the exact R9 link in the bounded synthetic WP23 intake (P4-A20) | Accepted |
| [0023](0023-synthetic-no-call-catalog-and-e1.md) | Bounded synthetic no-call catalog, ADR-0004 exception and E1 pin | Accepted |
| [0024](0024-context-package-audit-subject.md) | ContextPackage audit subject and first-writer obligations | Accepted |
| [0023 addendum](0023-addendum-executable-synthetic-e1.md) | Executable synthetic E1 and its start binding | Accepted |
| [0025](0025-bounded-runtime-alpha-and-exact-grants.md) | Bounded runtime α and exact-operation grants | Accepted |
| [0026](0026-runtime-conclusion-audit-service-attribution.md) | RuntimeSession conclusion audit service attribution | Accepted |
| [0025 addendum](0025-addendum-wp28-result-grant.md) | Exact WP28 Result grant and S4d replay | Accepted |
| [0026 addendum](0026-addendum-result-audit-attribution.md) | Total attribution check for Result audit | Accepted |
| [0027](0027-result-audit-subject.md) | Explicit Result audit subject | Accepted |
| [0026 addendum 2](0026-addendum-2-review-audit-attribution.md) | Total attribution check for Review audit | Accepted |
| [0028](0028-bounded-result-review-validator.md) | Bounded synthetic Result validator and exact grant | Accepted |
| [0029](0029-result-review-audit-subject.md) | Explicit Result Review audit subject | Accepted |
| [0030](0030-bounded-human-decision-and-task-outcome.md) | Bounded human Decision and Task outcome | Accepted |
| [0031](0031-decision-audit-subject.md) | Explicit Decision audit subject and human action pairs | Accepted |
| [0032](0032-bounded-slice4a-domain-event-emitters.md) | Bounded slice 4a Domain Event emitters | Accepted |
| [0033](0033-bounded-slice4b-domain-event-emitters.md) | Bounded slice 4b Review and Decision Event emitters | Accepted |
| [0034](0034-bounded-wp26-provider-neutral-seam.md) | Bounded WP26 provider-neutral seam | Accepted |
| [0035](0035-bounded-task-journey-api-and-read.md) | Bounded Task journey API and Task read | Accepted |
| [0036](0036-d2-p1-provider-model-catalog-exception.md) | D2-1 Provider and Model catalog exception | Accepted |
| [0037](0037-d2-2-catalog-writer-authorities.md) | D2-2 catalog writer authorities and audit placement | Accepted |
| [0038](0038-bounded-task-list-and-decision-rationale.md) | Bounded Task list and decision rationale | Accepted |
| [0039](0039-d2-4-dispatch-fence-transport-and-audit.md) | D2-4 durable dispatch fence, stdlib transport and dispatch audit placement | Accepted |
| [0040](0040-v1-login-venue-and-bootstrap-recovery.md) | V1 login venue and bootstrap recovery | Accepted |
| [0041](0041-v2-intake-transaction-and-request-key.md) | V2 intake service-owned transaction and durable request key | Accepted |
| [0042](0042-v1-product-execution-boundary.md) | V1 product execution boundary on the Owner's Mac | Accepted |
| [0043](0043-v1-product-schema-migration-operator.md) | V1 product schema migration operator | Accepted |
