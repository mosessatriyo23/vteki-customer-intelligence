# Identity Singleton Approval Governance — Decision Tracker

## Checkpoint

- **Overall status:** GOVERNANCE DECISION PENDING
- **Governance brief:** READY FOR GOVERNANCE OWNER REVIEW
- **Owner-approved policy:** Not approved
- **Technical implementation:** Pending policy approval
- **Runtime verification:** Pending implementation and a separately approved runtime plan
- **Scope:** Identity Singleton Approval Governance; Demo Jalan B full readiness dependency

This document records external policy decisions. It does not authorize implementation, database changes, migration, runtime activity, or Demo Jalan B execution.

## Decision register

For each item, the owner should select **Accept**, **Reject**, or **Amend**, provide any conditions, and record the decision date and decision-maker. Until recorded, status remains **OWNER DECISION PENDING**.

| ID | Topic | Proposed default | Owner decision | Status |
|---|---|---|---|---|
| GD-01 | Identity validity and minimum evidence | Require traceable source batch, exact mapping, registry version, reviewable evidence, conflict checks, explicit reviewer rationale, and decision timestamps. Absence of duplicate candidates alone is insufficient. | Accept / Reject / Amend: ______ | OWNER DECISION PENDING |
| GD-02 | Actor authority | Separate proposer, identity reviewer, administrator, and auditor responsibilities. Admin role alone does not grant identity approval. | Accept / Reject / Amend: ______ | OWNER DECISION PENDING |
| GD-03 | Separation of duties | A proposer cannot review or approve their own case; enforce this in the server-side decision path. | Accept / Reject / Amend: ______ | OWNER DECISION PENDING |
| GD-04 | Mapping and registry-version scope | Approval covers only the reviewed mapping scope and registry version. Material scope changes require review before the approval can support serving. | Accept / Reject / Amend: ______ | OWNER DECISION PENDING |
| GD-05 | Rejection and identity invalidation | Rejection declines a submission; it does not automatically delete mappings or invalidate the Golden Customer. Identity invalidation is a distinct disposition. | Accept / Reject / Amend: ______ | OWNER DECISION PENDING |
| GD-06 | Correction and revocation | Preserve decisions append-only. Record correction/revocation with actor, rationale, correlation ID, effective time, and recorded time. A revoked or stale approval must not satisfy serving eligibility. | Accept / Reject / Amend: ______ | OWNER DECISION PENDING |
| GD-07 | Previously merged Golden Customers | Do not approve a previously merged Golden as a singleton without an explicit policy resolving its merge and mapping history. | Accept / Reject / Amend: ______ | OWNER DECISION PENDING |
| GD-08 | Evidence retention and access | Store evidence references and necessary metadata; restrict access by role and keep sensitive evidence out of general audit logs. Retention and access rules require owner definition. | Accept / Reject / Amend: ______ | OWNER DECISION PENDING |
| GD-09 | Target scope | Decide whether the first implementation addresses the Demo Jalan B blocker only or establishes general production governance. | Accept / Reject / Amend: ______ | OWNER DECISION PENDING |

### Owner decision record

- Decision: Pending
- Decision-maker: Pending
- Date: Pending
- Conditions / amendments: Pending
- Reference to approved policy record: Pending

## Existing audit conclusions retained

- The audited registry review path is pair-oriented and provides `APPROVE_MERGE` and `REJECT_KEEP_SEPARATE`; no singleton approval governance path was found in the completed audit.
- Merge approval changes identity mappings and is not an appropriate substitute for singleton approval.
- Directly inserting an `APPROVED` Golden Customer in a test fixture does not demonstrate governance approval.
- Customer linking and NBA require an `APPROVED` Golden Customer and exact mapping under the audited contract.
- Identity approval does not approve consent, product eligibility, a score, or NBA action.
- Demo Jalan B full flow remains blocked until a valid singleton approval path is implemented and verified. This tracker does not change that conclusion.

## Implementation status gates

| Gate | Status | Exit condition |
|---|---|---|
| Owner-approved policy | PENDING | All GD-01–GD-09 decisions are recorded, including any amended defaults. |
| Technical design | PENDING | State, API/service, schema, RBAC, evidence, scope, and serving contracts are finalized against the approved policy. |
| Technical implementation | PENDING | Additive singleton review aggregate, migration, service operations, authorization, validation, idempotency/concurrency, serving integration, and reconstruction are implemented and reviewed. |
| Automated verification | PENDING | IG-01 through IG-15 and existing merge regression coverage pass in an approved isolated test setup. |
| Runtime verification | PENDING | Runtime prerequisites and evidence are verified under a separately approved, isolated execution plan. |
| Demo Jalan B full readiness | BLOCKED | Singleton approval, exact mapping, current serving eligibility, and reconstruction are demonstrated; score/permission UAT remains a separate concern. |

## Dependencies after policy approval

1. Finalize the policy and state-transition contract from GD-01–GD-09.
2. Produce a technical design for a singleton review aggregate separate from pair-oriented merge review, unless the approved design justifies another safe model.
3. Implement an additive schema migration, explicit service operations, API authorization/RBAC, evidence validation, idempotency, and concurrency controls.
4. Integrate current approval and mapping-scope validity with customer-link/NBA serving gates; provide scoped reconstruction.
5. Verify IG-01 through IG-15, including merge regression and customer-link/NBA compatibility.
6. Only then plan isolated runtime initialization and Demo Jalan B UAT through a separate approval step.

Resolver redesign, Customer360 redesign, NBA evaluator redesign, consent policy changes, and production model changes remain out of scope.
