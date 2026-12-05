# WP04 — Acceptance and Demo Criteria

Version: 1.0  
Status: Proposed for Retrospective Approval  
Gate: A — Product Definition  
Priority: P0  
Depends On: WP03  
Blocks: WP05

## 1. Purpose

This document defines the product-level PASS/FAIL contract for the first Bizzi MVP scenario. It does not replace implementation-level acceptance criteria in Gates B–E.

**Relationship to Gate D/E exit criteria:** the criteria in Section 3 are the Gate A-level statement of the same exit condition that `50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md` §08 (MVP Exit Criteria) and WP32 (Internal End-to-End Demo, Gate D) implement in engineering terms. Gate A defines *what* must be true of the scenario for it to count as delivered; WP32/§08 are where that same condition is actually built and demonstrated. They are restatements of one contract at two altitudes, not two independent criteria sets.

## 2. Gate A Acceptance Checklist

Gate A is ready for approval when all items below are true:

- [x] MVP scope and non-goals are explicit in WP00.
- [x] One primary user and top pain are defined in WP01.
- [x] One first business scenario with example input/output is defined in WP02.
- [x] Measurable value and guardrails are defined in WP03.
- [x] Product acceptance criteria and demo sequence are defined here.
- [x] Human approval remains explicit and mandatory where required.
- [x] The full future agent catalog is excluded from the MVP critical path.
- [x] The stack and gate sequence align with the accepted Pre-Coding Brief and ADR-0007.

## 3. End-to-End MVP Acceptance Criteria

The release-quality scenario receives PASS only when all mandatory criteria are demonstrated.

### 3.1 Request and Identity

- An authenticated primary user can submit the WP02 example problem.
- The request is associated with exactly one resolved workspace.
- A user without active workspace membership cannot submit or read the request.
- Invalid input returns a consistent validation response with request/correlation identity.

### 3.2 Records and Traceability

The flow creates or links:

- EnterpriseObject;
- Task;
- AgentDefinition;
- ContextPackage;
- RuntimeSession;
- structured recommendation/result;
- human Decision Record;
- Event records;
- immutable AuditRecord entries;
- optional Memory Entry after approval.

Every workspace-scoped record must carry or enforce the same workspace identity.

### 3.3 Recommendation Quality Contract

The result contains:

- problem statement;
- symptoms;
- likely root cause;
- one primary recommendation;
- first action;
- expected benefit;
- assumptions;
- risks/dependencies;
- confidence;
- approval requirement.

Missing mandatory fields produce an incomplete/rework state, not a successful completion.

### 3.4 Human Decision

The approver can:

- approve;
- reject with reason;
- request rework with comments.

Each action changes state consistently and creates an audit record. The system never infers approval from inactivity or agent output.

### 3.5 Visibility

The Command Center or equivalent MVP view shows:

- request/task identity;
- current status;
- assigned agent configuration;
- recommendation;
- human decision;
- key timestamps;
- visible failure or rework state;
- event timeline.

### 3.6 Failure and Security

The demo must prove at least these negative cases:

1. unauthenticated request is denied;
2. cross-workspace lookup is denied;
3. malformed request is rejected;
4. simulated runtime/provider failure remains visible and recoverable;
5. rejected or rework result cannot be marked approved;
6. missing-audit behavior is covered by an automated failing test or hard stop.

### 3.7 Reproducibility

- A clean environment starts with the documented command.
- Database migrations apply successfully.
- Demo data can be created deterministically.
- The automated integration scenario passes in CI.
- No tests are skipped to obtain PASS.

## 4. Demo Script

### Step 1 — Start

Start the documented Docker Compose environment and verify the health endpoint and database migration state.

### Step 2 — Authenticate

Sign in as the approved demo business owner and select the demo workspace.

### Step 3 — Submit

Submit the WP02 quotation-delay problem, including urgency and desired outcome.

### Step 4 — Observe Execution

Show creation of the EnterpriseObject and Task, agent assignment, ContextPackage, and RuntimeSession status.

### Step 5 — Review Result

Open the structured recommendation and verify every mandatory field.

### Step 6 — Human Decision

First demonstrate Request Rework or Reject on one run. Then execute a second controlled run and Approve it.

### Step 7 — Verify Traceability

Show the decision, events, audit records, correlation identity, and consistent workspace identity across records.

### Step 8 — Verify Visibility

Show the final approved state and timeline in the Command Center view.

### Step 9 — Verify Memory

Where Gate E memory is enabled, show that only the approved result is eligible for validated memory storage.

### Step 10 — Negative Test

Attempt access from a user or context without membership in the workspace and demonstrate denial without data disclosure.

## 5. PASS / FAIL Rule

### PASS

PASS requires:

- all Gate A artifacts approved;
- all mandatory end-to-end criteria demonstrated or covered by approved automated evidence;
- no active critical stop condition;
- explicit project-owner approval.

### CONDITIONAL PASS

Not permitted for Gate A. Open product-definition ambiguity must be resolved before PASS.

### FAIL

FAIL applies when any mandatory product artifact is absent, the user/value/scenario is ambiguous, or the acceptance contract permits silent approval, missing audit, or cross-workspace access.

## 6. Evidence Register

Future Gate D/E review must record:

- commit and deployment reference;
- integration test run;
- demo date;
- reviewer;
- project-owner decision;
- open non-blocking observations;
- links to defects or follow-up WPs.

### Gate D evidence — internal synthetic venue

- **Commit** `024ec87f8e0f72d86dfa4ca65cf3aa5f947f256b`. **Deployment reference: N/A — in-process bounded synthetic tests; Compose health and migration evidence are separate**.
- **Integration run** [47434370780](https://github.com/ArtheosClub/Bizzi_Project/actions/runs/47434370780), exact native main CI. Backend 1,438 passed, mandatory partition and zero-skip PASS. Compose independently proved health and migration `wp29_01` in the admitted CI profile.
- **Demo date** 2026-12-04 (CI run). **Reviewers** Claude Q-376, Q-378 and Q-383, Codex Q-379 and Q-380.
- **Owner decision** Р-165 accepts the inventory-review fixture and WP04 evidence crosswalk for this venue. Р-166 closes OI-001 by verified decision. Р-167 accepts Gate D for the internal synthetic venue. Owner record `BIZZI-OWNER-PACKETS-BG-BH-R164-R168-2026-12-05`, confirmation `BIZZI-OWNER-CONFIRMATION-Q383-OI001-2026-12-05`, and `workflow_BIZZI/2026-12-05_gate_d_acceptance/GATE_D_ACCEPTANCE_MAP_2026-12-05_rev3.md` (SHA-256 `902195ff6d761745f1d84a77dd24965bb521a86216cb68f44b5cd866141d3e36`).
- **Observations** Q-376 N1–N5 remain non-blocking (event-name lookup by catalog order, indirect read authorization selection, lazy Engine creation before token check, post-load Event cap, and RC's CI visibility via Codex evidence). The literal WP02 quotation-delay example remains a separate product check.
- **Follow-ups** Map rev3 §4 preserves C2 (WP16/G01 and route enablement), A-14, A-12/ADR-0018, ADR-0017 P4, D-26/D-27/D-28, and D-15/Р-27 D2/D4 at their own triggers. This record concerns the internal synthetic venue and leaves the Gate A approval status and §08 MVP exit outside its scope.
