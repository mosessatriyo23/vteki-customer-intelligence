# Final model readiness evidence — 7 December 2026

For the Thursday, 10 December review. **Offline evidence only; no model approval, serving permission, or UAT acceptance.**

## Scope and verdict

Audit base: fetched `origin/main` at `b6c77f0`; isolated branch `docs/final-model-evidence`. The Golden pagination commit `134b32c` is already in this base. Main workspace edits and frozen contracts were not changed. No external/service DB or cloud service accessed. No private credential files or deployed application were accessed; no churn79 records were imported. Git fetch was the only remote operation.

**Do not import the unchanged churn79 package into demo100 on the assumption that its Golden identities match.** The portable demo100 mapping has **zero overlap** with the 79 churn identities. The approved local `moses-package-20261203` directory is a **full-registry artifact, not a demo100 registry export**. It contains all 79 identities, but that does not establish their presence in the owned staging DB. A current authorized offline staging mapping was not found in that directory: **cannot compare to the actual staging registry**. No IDs may be remapped, fabricated, or approved to bypass this boundary.

## Direct checks performed

Read ZIPs in memory without printing records. Fresh extraction of churn79 to a new approved temporary directory was used for the existing read-only verifier.

| Artifact/check | Observed result |
|---|---|
| Churn ZIP | 12,294 bytes; SHA-256 `3543376b077837ecc2091ef97c3314af24330e2ed425e9258ecd52a654c65b91`; matches sidecar; ZIP CRC passes |
| ZIP inventory | Exactly `contract_manifest.json` and `records.jsonl` |
| Manifest | 4,547 bytes; SHA-256 `a4a3b0f276bc08cac17599fb4772b6c8d053286e0955b0f418d2f4578b768bcb` |
| Records | 321,486 bytes; SHA-256 `9f41adde866ccc6d35bdd347c77d7a062e41bb98cf0ce397c2c5b42f34e5e187`; matches manifest |
| Rows / distinct Golden identities | 79 / 79 |
| Bands | LOW 25; MEDIUM 25; HIGH 25; VERY_HIGH 4 |
| Contract statuses | SCHEMA_PARTIAL 79; compliant 0 |
| K-04 Draft7Validator + FormatChecker | 79 valid, 0 invalid; schema hash `7953b28e46b24fe83ecaf0504ee0dd20330aab1f34d64876fcaf2711c47ff811` |
| Pure `validate_prediction_import` | Pass, 79 records; limits explicitly 100,000 records, 1,048,576 manifest bytes, 26,214,400 record bytes |
| Compact form-equivalent JSON | 310,905 bytes; format/size evidence only, not an HTTP upload |
| Reason flags | 78 meet three-code count; 74 meet count plus three-distinct-concept flag |

`python -m scripts.verify_churn_artifacts <fresh-extracted-directory>` exited 0 on a fresh extraction: rows 79, hash match true, 79 null `valid_until`, zero records containing `prediction_id`. Sanitized aggregate output and ZIP CRC/hash check: [`evidence/churn79-readiness-verifier-2026-12-07.txt`](evidence/churn79-readiness-verifier-2026-12-07.txt). Status reasons: MISSING_BUSINESS_TEXT 79; MISSING_PREDICTION_ID 79; MISSING_PRODUCER_EXPIRY 79; UNAPPROVED_TAXONOMY 79; UNCALIBRATED 79; FEWER_THAN_3_REASON_CODES 1; INSUFFICIENT_EXPLANATION 1. Reason counts overlap and are not additive row counts.

Producer metadata: `moses-fitted-churn-dev-1.0`, `prediction-contract-dev-v4`, feature set `event-time-dev-1.0`, label `christ-churn90-three-events-dev-1.2`; prediction date 2026-09-06, horizon 90 days. `development_only=true`; `approved=false`, `serving_ready=false`, `approved_taxonomy=false`, `score_is_calibrated=false`. No producer prediction identity or CLV fields; proposed expiry is not producer-authorized expiry. Business reason text/taxonomy reconciliation and calibrated probability claims remain unresolved. Passing the development schema explicitly does not close these gaps.

## Offline identity comparison (aggregates only)

Set fingerprints below are SHA-256 of sorted distinct Golden UUID strings joined with LF, without a trailing LF. No identifiers or contacts are included.

| Set | Distinct count | SHA-256 set fingerprint | Intersection with churn79 |
|---|---:|---|---:|
| churn79 | 79 | `7e58fb0027ce4cc4ed83b26cef1e86b6c400601b3825ca14f9d4c9b400f68fea` | 79 |
| Approved-temp full mapping | 50,640 | `94dbee69b691efd5e78f43d4ac43530d2045bc734d6f4ea1571e7e0f90439774` | 79 |
| Portable demo100 ZIP mapping | 100 | `abb19724f3b91c38e9a3a04d6fab625a93a6d2cf1b26fb1a955d0efee6cebecc` | **0** |

Full mapping source: approved temporary `moses-package-20261203/resolution/mapping.csv`, file SHA-256 `54bb4c62585a65eb48a89466c35c261d5ceb49fb9cec703aecdf5e21ccbf3719`. Its validation artifact reports 61,000 CRM source rows. Demo100 reference: `fixtures/demo_packages/SINTETIS-demo100-20261203.zip`, SHA-256 `c88fb8ee48b001bf2d20eaefdeb413e85650f0b14308f716f5f36c5be1b6449d`. Full mapping and demo100 mapping intersect in 87 identities; demo100 is not an identity-set subset of the full mapping. Shared input provenance is therefore insufficient to assume Golden equality. No matched churn79 subset is available in the portable demo100 reference.

`api/model_predictions.py:257-269` requires every imported identity to exist in the target Golden registry and rejects unknown identities before adding the run. The pure validator checks UUID syntax, not registry presence. SCHEMA_PARTIAL is accepted for a **pending-review, explicitly unapproved/non-serving run**; it is not itself an import prohibition. Whole-package import would require the original identities to exist legitimately in the authorized target, plus deployment/auth/registry prerequisites. These are not established for staging here. Do not execute the persistence path merely to test this; its rejection message can expose identifiers.

## Exact automated test scope

Using the existing local virtualenv interpreter, from the new worktree:

```text
python -m pytest -p no:cacheprovider -q tests/test_verify_churn_artifacts.py tests/test_build_churn_review_sample.py tests/data/test_prediction_review_contract_status.py tests/data/test_prediction_review_roundtrip.py tests/data/test_prediction_review_timestamps.py
```

Retained sequential rerun result: **35 passed, 1 warning, 11.84 seconds**, exit 0. Full sanitized pytest output: [`evidence/churn79-readiness-tests-2026-12-07.txt`](evidence/churn79-readiness-tests-2026-12-07.txt). The earlier 11.12-second result was session output only; the retained log above is the auditable rerun. Warning: Starlette TestClient/httpx deprecation. Bytecode writing was disabled for this run. These are fixture tests, not deployed UAT. Important scope disclosure: the roundtrip tests use **in-memory SQLite and local TestClient**, not an external database; thus this test selection went beyond strictly file-only verification. It did not import the portable churn79 bundle or contact staging. No external/service DB or cloud service accessed. The standalone package verifier and pure schema/import validation above are the read-only bundle checks.

## Historical evidence, not rerun or newly accepted

- `CHURN_REVIEW_PACKAGE_TRANSFER.md` and `CHURN_MODEL_REVIEW_HANDOFF_2026-12-03.md` describe the 50,640-row parent, delivery, and earlier checks. Parent provenance/counts are present in the portable manifest; the full parent model bundle was not rebuilt or independently verified here. The 79-row quota sample is not representative and cannot establish model performance.
- `FINAL_HANDOFF_MOSES.md` records a 4 December owned-staging publication/readback and screenshot, plus unresolved API errors. Those are historical reports, not a fresh DB/API/UI check; deployment SHA, current registry, stability, and acceptance remain unverified by this audit.
- Existing approved Christ business documents do not retroactively approve this historical model's taxonomy, calibration, score use, or run. Do not change historical flags to green.

## Owners and next steps before Thursday

1. **James:** obtain authorized, sanitized offline staging registry counts/set evidence and confirm the deployed revision. Compare original identities without logging IDs. If staging remains the demo100 package, keep churn79 as an offline review exhibit, not a pretend successful import. Any separate compatible target requires explicit owner approval and legitimate identity provenance; no opportunistic registry seeding/remapping.
2. **Moses:** retain bundle hashes and non-serving flags; supply producer prediction identity/expiry and business-text reconciliation through a reviewed contract change, not edits to this historical package. If demo100-specific inference is required, design a separately versioned run from legitimate compatible inputs; do not relabel these 79 outputs.
3. **Christ:** decide taxonomy/text and reason-concept semantics, scope of any usage authorization, and appoint authorized independent UAT reviewers. Record actual outcomes only after execution; no fabricated signature or acceptance.
4. **James + Christ:** schedule real authorized integration/UI/UAT after prerequisites. Import, model approval, usage authorization, and serving are separate gates. This evidence closes none of those gates.

Only this sanitized evidence document and the two linked, aggregate/test-output evidence logs are intended as repository changes. No commit, push, deployment, frozen-contract edit, or credential access was performed.
