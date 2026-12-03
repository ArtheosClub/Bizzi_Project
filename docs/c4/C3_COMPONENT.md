# C3 — current bounded synthetic backend components

Baseline before slice 2b: 3539e32a02ff89349f3c70e2e47c3b549551a7fa.
This view includes the A-50–A-53 synthetic Event paths through slice 4b.
This document describes implementation structure, not production exposure,
completion of entire WPs, full D07 compliance or non-authority certification.
A-13 is NOT APPROVED; its erroneous approval was corrected with external audit
trail. A-12 remains historical WP13 authority without retroactive expansion.
Later MVP records and scoped implementation grants are independent authority.
Publication authority is the separately recorded Owner adoption of exact A-14
bytes; this component view grants no code/runtime/provider/CI/compose operations.

## Component path

```mermaid
flowchart TB
    factory["app.main.create_application / default health-only"]
    health["app.api.health"]
    router["app.api.business_request_intake / owner check before bounded DTO"]
    identity["IdentityService / verified identity and ActorContext"]
    auth["authenticate / TokenVerifier boundary"]
    authorization["AuthorizationService / persisted owner facts"]
    ur["user_repository"]
    wr["workspace_repository"]
    mr["workspace_membership_repository"]
    ar["audit_record_repository"]
    cli["app.cli.bootstrap_owner / test-invoked wrapper"]
    verifier["TokenVerifier / default reject; synthetic claims test double"]
    intake["BusinessRequestIntakeService.create"]
    eo["EnterpriseObjectService / A-20 creation proof and A-12 lifecycle"]
    task["TaskService / create; bounded A-20 R9"]
    er["enterprise_object_repository"]
    tr["task_repository / add only"]
    audit["AuditService / human and typed service attribution"]
    bootstrap["Bootstrap service / own new User, Workspace, Membership"]
    baudit["AuditService / separate bootstrap operation"]
    db["guarded SQLAlchemy Session / PostgreSQL"]
    tests["admitted synthetic tests only"]
    start["runtime_start_service / P1 transaction owner"]
    reader["S4c exact Task and R9 reader"]
    assembly["WP25 context assembly / closed allowlist"]
    resolver["B4-1 Workspace-gated synthetic resolver"]
    pkg["WP20 create-only ContextPackage writer"]
    rr["A-24 persistence / session, transition and idempotency"]
    run["start_and_execute / confirmed start then one-use continuation"]
    projection["WP26 canonical projection and hand-off conversion"]
    response["Pure synthetic responder"]
    writer["WP21 conclusion / guarded version and α audit"]
    conclusionRepo["Scoped conclusion repository"]
    tests --> run
    tests --> start
    run --> start
    run --> authorization
    run --> projection
    run --> response
    run --> writer
    record["WP28 Result recorder / separate transaction"]
    resultRepo["Scoped immutable Result repository"]
    run -->|after confirmed completion commit| record
    record --> authorization
    record --> resultRepo
    record --> audit
    resultRepo --> db
    review["Synthetic Review writer / separate ν transaction"]
    reviewRepo["Scoped immutable Review repository"]
    run -->|after confirmed fresh Result commit| review
    review --> authorization
    review --> reviewRepo
    review --> audit
    audit --> reviewRepo
    reviewRepo --> db
    decide["Synthetic human Decision service / transaction owner"]
    outcome["Task outcome service / separate human act"]
    decisionRepo["Scoped Decision, lineage and outcome repository"]
    tests --> decide
    decide -->|fresh owner and exact grants| authorization
    decide --> decisionRepo
    decide --> outcome
    decide --> audit
    outcome --> authorization
    outcome --> decisionRepo
    outcome --> audit
    audit --> decisionRepo
    decisionRepo --> db
    events["EventService / exact Block 5 admission and correlation"]
    eventRepo["Append-only event_repository"]
    scopedTask["Non-locking Workspace + Task read"]
    task -->|task.created| events
    start -->|runtime_session.started| events
    writer -->|completed or failed| events
    record -->|result.produced| events
    outcome -->|completed or cancelled| events
    review -->|result.review passed or failed| events
    decide -->|decision outcome| events
    review --> scopedTask
    events --> eventRepo
    eventRepo --> db
    writer --> scopedTask
    record --> scopedTask
    scopedTask --> db
    writer --> conclusionRepo
    writer --> audit
    conclusionRepo --> db
    start --> identity
    start --> wr
    start --> reader
    start --> assembly
    start --> resolver
    start --> pkg
    start --> rr
    start --> audit
    pkg --> audit
    reader --> db
    resolver --> db
    pkg --> db
    rr --> db
    assembly -. "value type dependency" .-> reader
    factory --> health
    factory -. admitted test policy .-> router
    router --> identity
    identity --> auth
    auth --> verifier
    identity --> ur
    identity --> mr
    identity --> authorization
    cli --> auth
    cli --> bootstrap
    bootstrap --> ur
    bootstrap --> wr
    bootstrap --> mr
    router --> intake
    intake --> eo
    intake --> task
    eo --> er
    task -->|claim fresh request proof| eo
    task --> tr
    eo --> audit
    task --> audit
    bootstrap --> baudit
    bootstrap -->|"single-bootstrap AuditRecord query"| db
    er --> db
    tr --> db
    audit --> ar
    baudit --> ar
    ar --> db
    ur --> db
    wr --> db
    mr --> db
```

## Layer/authority matrix

| Component | Implemented surface | Boundary |
|---|---|---|
| User/Workspace/Membership | Models, scoped persistence, identity/bootstrap | Synthetic verifier only; no real signature/provider |
| EnterpriseObject | create/archive/unarchive, scoped repository, A-20 request content | Content is immutable after creation. Audit records field presence. |
| Task | create, repository add | A-20 links only the fresh intake source through its single-use proof. Other creates remain unlinked. |
| Business request | Bounded content, EO+Task create with exact R9, Task ID response | One endpoint transaction under ADR-0017 and P4-A20. |
| Audit | ActorContext ordinary record and separate bootstrap record set | Bootstrap actions rejected by ordinary path; caller transaction |
| AgentDefinition | WP24 exact-one active selection and A-19 test-only creation | Shared Workspace mutex, revalidate at commit |
| P1 start | Internal synthetic service, one transaction and scoped replay | Executable fixtures bind the confirmed invocation |
| Runtime continuation | One-use synthetic dispatch and audited WP21 conclusion | Test-only, no endpoint or provider call |
| Result | Independent WP28 transaction after completed conclusion | Atomic α audit and scoped S4d ID. Confirmed fresh insert can issue one private Review witness. |
| Review | Separate synthetic ν transaction after confirmed fresh Result commit | Atomic typed audit. No mutation of Result, Task or session. Emits a scoped Result review Event. D-28 recovery deferred. |
| Decision and Task outcome | One test-only human request, two owning acts in one transaction | Passing reviewed Result, R8/R10, exact effects, separate audits and bounded replay. Decision Event first, then any terminal Task Event. No endpoint. |
| ContextPackage | Exact-source assembly, audited create-only package | No independent writer or package content on replay |
| E1 resolution | One synthetic catalog/configuration path | Workspace-gated; global identities under ADR-0023 |
| Domain Event | ADR-0021 intake and eleven A-50–A-53 Events | Each follows its audit in the owning transaction; no historical repair or publication. |
| RuntimeEvent | Post-commit coordination path deferred | ADR-0005 and existing scoped non-emission dispositions. |

Default application omits intake (404). In explicitly admitted test composition,
missing/invalid token is 401; authenticated denial is uniform 404. The endpoint
owns begin/commit/rollback only; intake delegates to guarded primitives. Audit
and mutation share the caller Session/transaction, actor context resolved from
persisted authorization facts. G01 is not globally closed by this bounded design.
Bootstrap directly queries AuditRecord through the guarded Session for the
single-bootstrap check. It creates its own new subjects and three linked audit records, one
bootstrap only; no ordinary-audit spoofing and no retrospective authority.

## Boundaries and unresolved gates

The import checker permits business_request_intake_service to call both bounded
services and permits each protected repository only from its own service.
TaskService uses the A-20 request proof to verify the exact source through the
EO service; it has no direct EO repository access.
Computed reflection/arbitrary Session/raw SQL remain outside static coverage.
ExecutionPolicy guards named paths, actual bind/role/libpq; profile is not an
authority/provenance/non-authority label. Migration preflight is guarded too.
CI inventory and exactly one local-only lock file form a recursive partition.
Every exact-head formal local gate and applicable exact-head CI remain required.
The latest positive lock evidence is prior-byte WORKTREE_VALIDATION, not a gate
for current HEAD. No completed CI/compose/production gate claimed here.
History UNKNOWNs and deferred real execution, reconciliation and non-P1 runtime behavior; expiry
before first real user/authoritative use remain. See ADR-0016, ADR-0017 and plan A-14.

## Historical correction trail

Prior working C3 bytes and full SHA-256 are preserved in this publication
package's baseline copy and the original A-13 attribution correction at
workflow_BIZZI/2026-10_wp15/a13_attribution_correction_2026-10-04/.
This replaces stale current diagrams, not the historical correction or A-12.

## Decision references

- External adopted source `workflow_BIZZI/2026-10_adw02/mvp_decision_package_2026-10-04_revision_2/ADW02_MINIMUM_DECISIONS.md`, SHA-256 `d269d192e0793b5b44c94d71ac61ddb9e6e4b9388a47ff2399de0e11d59dd204`.
- External adopted source `workflow_BIZZI/2026-10_adw02/mvp_decision_package_2026-10-04_revision_2/MVP_BOUNDARY_DECISION_WP13_WP15.md`, SHA-256 `99f3bbb4b51207eecc50f076df080ad494c5a8e49910f317322dcb11a57e5fd7`.
- External adopted source `workflow_BIZZI/2026-10_adw02/RC_DRAFT_RECORD_4B_BOOTSTRAP_AUDIT_ACTIONS_2026-10-04_rev3.md`, SHA-256 `b268398011f4e7752b683406bf7996fc0d70a0d1c15a97dbafc2d335cfe84378`.
- External adopted source `workflow_BIZZI/2026-10_adw02/RC_DRAFT_RECORD_4C_SINGLE_BOOTSTRAP_2026-10-04.md`, SHA-256 `3e1396b1e95ff1c83416bb257c0c0eca5c9d425cd5ff4e81cf048446d6697948`.
- External adopted source `workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_RECORD_5_AMENDMENT_4_C1_C2_B5_2026-10-06_rev2.md`, SHA-256 `1b015fa8f805d4c6c914c004f54f2ac601a07fb71a12b45888e1ea4a1b9d7b71`.
- External adopted source `workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_WP23_CONTRACT_SELECTION_2026-10-05_rev2.md`, SHA-256 `30d5f61087d9f6aa54546fbf3dd78d870d7d82940273bf6c59999f1073441f83`.
- External adopted source `workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_WP23_DISABLED_ROUTE_AMENDMENT_2026-10-06_rev2.md`, SHA-256 `14af366e5059b8c4ecc60852bf5930dc325c50924d763cc02ecde21c4520fce0`.
- External adopted source `workflow_BIZZI/2026-10_adw02/RC_DRAFT_OWNER_ARCHITECTURE_DECISIONS_F1_AND_P4_2026-10-07.md`, SHA-256 `9e20ac1b3e418dfb09a8e4685acfba6f4ea2748f9d8e013c2062349c0ad61011`.
- External adopted source `workflow_BIZZI/2026-10_adw02/RC_DRAFT_OWNER_DECISION_BACKEND_CI_APPROVAL_AND_DECISION_2026-10-07.md`, SHA-256 `99d9efcdbd6644035cec2c13d16cb782648a4a114077f851b448cafbc2cb44a2`.
- External adopted source `workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_OWNER_RECORD_L_OPTION_L_ARCHITECTURE_DECISION_2026-10-07_rev2.md`, SHA-256 `0123ced0601f832838cc0d0ccc4ab0c9a13c1bccdea30091d8b1e18b76d149b3`.

Current import-matrix authority: external adopted record-5 amendment 3 source
`workflow_BIZZI/2026-10_adw02/CODEX_DRAFT_RECORD_5_AMENDMENT_3_WP23_IMPORT_MATRIX_2026-10-05_rev2.md`,
SHA-256 `0e04a7ac047aca46f88084520b947daffb47c2b26ea7838827d962524ac6ec29`. This source, not A-13, admits the intake consumer.

- [ADR-0023 synthetic E1 catalog](../adr/0023-synthetic-no-call-catalog-and-e1.md) and [ADR-0024 package audit](../adr/0024-context-package-audit-subject.md). Owner record `BIZZI-OWNER-PACKET-AF-R57-R65-2026-12-02`; receipt `workflow_BIZZI/2026-10_adw02/mvp_revision_2_owner_records_audit_2026-10-04/queue_owner_packet_af_slice1_p1_start_2026-12-02_RECORDING.json`, SHA-256 `75c500753bbe1c72157e562e0e95c5321ca3f999e774c50ca835d31e64a89e03`. Exact approved scope rev6 SHA-256 `bea813825e97793d98e659cf500ef6ea52f1feac47f3e28c545e0948ef3a65ef`; Q-235 APPROVE.

- Slice 2a: [ADR-0023 addendum](../adr/0023-addendum-executable-synthetic-e1.md), [ADR-0025](../adr/0025-bounded-runtime-alpha-and-exact-grants.md), [ADR-0026](../adr/0026-runtime-conclusion-audit-service-attribution.md) and the AI/AJ approval records in the [WP plan](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md).

- Slice 2b: [ADR-0025 addendum](../adr/0025-addendum-wp28-result-grant.md), [ADR-0026 addendum](../adr/0026-addendum-result-audit-attribution.md), [ADR-0027](../adr/0027-result-audit-subject.md) and packet AL in the [WP plan](../../50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md).

- Slice 3a: [ADR-0028](../adr/0028-bounded-result-review-validator.md) and [ADR-0029](../adr/0029-result-review-audit-subject.md).

- Slice 3b: [ADR-0030](../adr/0030-bounded-human-decision-and-task-outcome.md) and [ADR-0031](../adr/0031-decision-audit-subject.md).
