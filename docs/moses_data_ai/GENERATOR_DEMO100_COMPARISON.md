# Demo100 source → profile/segment comparison for James

**Offline reference, 3 December 2026. PostgreSQL/API acceptance NOT executed.** No network, DB, production, credentials, commit or push. James code, source artifacts and existing handoff are unchanged. Initial working tree was clean; local `main` and cached `origin/main` were both `8260587`. No fetch was performed, so this is not a claim about current remote state. No tracked AGENTS.md/CLAUDE.md was found. Existing delivery README and synthetic package handoff supply the replay and persistence boundaries.

## Bound reference

Read directly from `fixtures/demo_packages/SINTETIS-demo100-20261203.zip`, not a regenerated dataset. ZIP SHA-256: `c88fb8ee48b001bf2d20eaefdeb413e85650f0b14308f716f5f36c5be1b6449d`.

| Artifact | Delivered SHA-256 |
|---|---|
| profiles.csv | `01cb5e585d2c0c548e7322565d7891d4e4e74b4650159b3fa66e65f79e3b37f6` |
| segments.csv | `a00c5456921eae998a0be2fad74e1a05dfa0d6374dbe6851e050a072cb08be81` |
| package/generation_manifest.json | `f23e574ce9f3ba82bc36b301014897dfe9806bb4148d3d34cb37cb993db751ef` |
| resolution/mapping.csv | `98ee8de9abd4affb0543ebbbdb26c0559ecda330df9adceb010e509fd72b4dca` |

The existing ZIP `evidence.json` binds the other 19 members. The new verifier pins the whole ZIP hash before reading any reference. Existing validation/replay evidence is in [the delivery handoff](SYNTHETIC_DATA_PACKAGE_HANDOFF_2026-12-03.md); it is not a newly executed pipeline replay here.

Source row counts (CSV without headers): CRM **100**, transactions **803**, transaction items **2045**, branches **20**, catalogue **160**, app events **131**, service cases **4**, consent **400**, membership **123**, visits **375**. Profile **100**, segment **100**, equal unique Golden key sets. Each has **100 PROVISIONAL, 0 APPROVED**. First-N CRM is not a representative sample or 100 unique real/latent customers; subset resolution is not full-registry identity truth. No contact may be used for outreach.

Cutoff is **2026-09-06T23:59:59+07:00** (= `2026-09-06T16:59:59+00:00`), not delivery date. Every row has this cutoff. RFM window is 365 days. Monetary values below are exact unscaled source units, not millions or rounded UI currency.

## Exact field aggregates

Numeric sums exclude empty values; empty is not zero. Every numeric field has zero empties unless explicitly stated.

### Profile (all 10 CSV columns accounted for)

| Field | Sum | Min | Max | Empty |
|---|---:|---:|---:|---:|
| source_identity_count | 100 | 1 | 1 | 0 |
| transaction_count | 761 | 0 | 37 | 0 |
| retained_revenue | 1267334972 | 0 | 65019620 | 0 |
| visit_count | 375 | 0 | 20 | 0 |
| renewal_count | 41 | 0 | 2 | 0 |

- `golden_customer_id`: 100 unique; identical set in segments. Public raw IDs intentionally omitted.
- `cutoff_at`: constant above, 100 rows.
- `identity_status`: PROVISIONAL 100.
- `first_join_date`: 0 empty; min `2025-03-10`, max `2026-08-29`.
- `last_transaction_at`: **3 empty**; nonempty min `2025-08-07T00:00:00+07:00`, max `2026-09-06T22:29:07+07:00`.

**Profile retained_revenue is historical retained actual revenue, NOT predicted CLV.** Lifetime qualifying transaction count 761 is not raw transaction rows 803. Profile totals must not be compared to RFM window totals as if they were identical metrics; no CLV/model value is supplied by these CSVs.

### Segment (all 17 CSV columns accounted for)

| Field | Sum | Min | Max | Empty |
|---|---:|---:|---:|---:|
| recency_days | 4317 | 0 | 395 | 3 |
| frequency | 690 | 0 | 32 | 0 |
| monetary | 1147936440 | 0 | 64013820 | 0 |
| rfm_window_days | 36500 | 365 | 365 | 0 |
| tenure_days | 26600 | 8 | 545 | 0 |
| transactions_60d | 214 | 0 | 8 | 0 |
| transactions_90d | 292 | 0 | 10 | 0 |
| revenue_90d | 481757184 | 0 | 16356385 | 0 |

`golden_customer_id`, `cutoff_at`, `identity_status`: same cardinality/constant/status as profiles. `rule_version`: `lifecycle-proposed-1.2-christ-new-lifetime-guard` on all 100 rows.

| Score | Count 1 | Count 2 | Count 3 | Count 4 | Count 5 |
|---|---:|---:|---:|---:|---:|
| r_score | 9 | 4 | 5 | 24 | 58 |
| f_score | 4 | 31 | 21 | 23 | 21 |
| m_score | 4 | 3 | 15 | 20 | 58 |

Exact `rfm_code` histogram: `111:4, 123:2, 124:3, 222:1, 223:2, 234:1, 322:2, 323:2, 345:1, 423:3, 424:3, 434:2, 435:3, 445:11, 455:2, 523:6, 524:6, 525:1, 534:5, 535:10, 545:11, 555:19`.

Exact `lifecycle` histogram: ACTIVE **20**, AT_RISK **4**, CHURNED **1**, DORMANT **5**, LOYAL **19**, NEVER_TRANSACTED **1**, NEW **2**, OCCASIONAL **48**. All other labels zero. Labels are proposed rules, not governance approval. Recency considers qualifying transaction/visit/renewal activity; do not substitute only last POS transaction date.

## Private sample checks (no names, contacts or raw IDs)

Select these rows locally using the stated predicates; each selects exactly one delivered row. Join the profile and segment privately on Golden ID. Do not publish that join key. Alternatively use `sha256(golden_id.strip().encode('utf-8')).hexdigest()[:12]` as a stable pseudonym. Hashing is pseudonymization, not anonymization; do not publish a raw-ID crosswalk.

| Private selector | Profile transactions / retained revenue / visits / renewals | Segment recency / frequency / monetary / RFM / lifecycle | 90d transactions / revenue |
|---|---|---|---|
| Maximum profile retained_revenue | 37 / 65019620 / 11 / 0 | 4 / 28 / 47199204 / 555 / LOYAL | 6 / 10185426 |
| Segment lifecycle NEVER_TRANSACTED | 0 / 0 / 0 / 0 | empty / 0 / 0 / 111 / NEVER_TRANSACTED | 0 / 0 |
| Segment lifecycle CHURNED | 1 / 939943 / 0 / 0 | 395 / 0 / 0 / 111 / CHURNED | 0 / 0 |

The first and last samples specifically distinguish lifetime profile values from windowed segment values. Three null recencies do not imply three NEVER_TRANSACTED lifecycle labels.

## Repeatable offline comparison

Run from repo root with the existing environment (no install/network required):

```powershell
.venv/Scripts/python.exe -m scripts.verify_demo100_reference
if ($LASTEXITCODE -ne 0) { throw 'Reference verification failed' }
```

This prints only aggregate JSON and hashes. Expected normalized full-row hashes:

- profiles: `e2502e329d389d7c7a9bdcfca32f3a8dd74febd73872588a6494df163dc3e2ad`
- segments: `56210920eafcbdf272addc3fff83f8b1cfbbe68f12d801afb6a96021940310e9`
- shared fingerprint-key-set hash: `5d5aa01761edb8981f4d1b8e1431b2e3a6ea4d9487139f4062b037d9b024bb53`

These are semantic hashes, not CSV byte hashes: keys use the fingerprint above; fields sort lexicographically, rows sort lexicographically, fields join with `|`, rows with newline and no trailing newline, then SHA-256 UTF-8. Numeric decimal formatting is normalized, aware timestamps normalize to UTC, empty/null/None normalize to empty. Status/rules/score codes remain exact strings. First-join and last-transaction fields participate in row equality even though reference JSON's aggregate section only summarizes numeric/categorical fields.

### James's PostgreSQL checkpoint and limited API check (not run here)

**Full comparison supports PostgreSQL exports only.** The current Golden API omits `first_join_date`, `last_transaction_at`, and most segment fields. Its `rule_version` is the profile version, not the segment version. Do not run a full-field comparison on an API response and interpret missing-field mismatches as bad serving data. API acceptance must separately compare only fields it actually returns: Golden ID/cutoff/status, source identity count, transaction count, retained revenue, visit/renewal count, lifecycle and RFM code. Record unavailable fields as NOT CHECKED. Never fill an API export using DB values and call it API verification.

1. Only on an authorized isolated demo environment, privately read back the **delivered batch, registry mapping and exact cutoff**, not an arbitrary UI first page, latest snapshots, production rows or fixture display sample. Validate source counts/checksums against manifest before comparing serving values. Obtain all rows by a controlled query; deduplicate nothing silently. The current Golden API has `limit <= 200`, no paging or batch filter, so it cannot prove an arbitrary full-DB total.
2. Export **PostgreSQL read-back** profiles and segments into private local UTF-8 CSVs with the exact delivered CSV column names. Use exact numeric values, ISO aware timestamps and empty cells for SQL null. Keep raw Golden IDs only locally to join. The verifier does no HTTP/SQL/authentication and requires all reference fields. Do not invent unavailable fields or map CLV into retained_revenue.
3. If persistent registry IDs differ from fresh resolver IDs, reconcile using the authorized source→Golden mapping in private and project both exports to the delivered Golden IDs before comparing. Do not infer identity from names/contacts or force IDs/status in the DB. If mappings cannot be reconciled one-to-one, stop: this exact reference is inapplicable until reviewed.
4. Run full-field comparison **only for PostgreSQL**:

```powershell
$private = 'C:/Users/asus/AppData/Local/Temp/opencode/james-demo100-private'
# James supplies these files through his authorized read-only PostgreSQL export process.
.venv/Scripts/python.exe -m scripts.verify_demo100_reference --profiles "$private/pg-profiles.csv" --segments "$private/pg-segments.csv"
if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL comparison failed' }
```

Expected for the same mapped batch: `ok=true`, each actual/expected rows 100, missing/unexpected keys zero, mismatched_fields `{}`, row_set_sha256_match true. Separately, for API read-back, compare only exposed fields on the same IDs/cutoff against the private PostgreSQL result and list fields NOT CHECKED; verify UI against that API response. This is **partial API verification**, not a full reference hash match. Keep input CSVs, authenticated responses, export queries with sensitive parameters and credentials out of tickets/git/terminal transcripts. On malformed input, investigate locally without posting raw traceback or exports. Aggregate equality alone is insufficient; verifier checks every expected field per fingerprint and rejects duplicate keys. Extra export columns are ignored, so exclude PII at extraction rather than relying on the verifier to remove it.

## Actual verification in this change

- CSV inspection used Python stdlib `zipfile`, `csv`, `Decimal`, `Counter` against the delivered ZIP; all tables above are observed, not estimated.
- TDD: focused pytest collection failed before the new module existed; then **6 passed**. Tests cover exact totals, no raw ID in reference JSON, decimal-format equivalence, changed-field mismatch, missing row and ZIP checksum rejection.
- Ran `.venv/Scripts/python.exe -m scripts.verify_demo100_reference` (exit 0).
- Extracted the ZIP to a fresh `C:/Users/asus/AppData/Local/Temp/opencode/demo100-cmp-<guid>` and ran the comparison with its `profiles.csv` / `segments.csv`: `ok=true`, 100/100 each, no key/field differences. This is an offline positive control, **not PostgreSQL/API evidence**.
- Focused verification command:

```powershell
.venv/Scripts/python.exe -m pytest tests/data/test_verify_demo100_reference.py -q -p no:cacheprovider --basetemp=C:/Users/asus/AppData/Local/Temp/opencode/demo100-ref-tests
.venv/Scripts/python.exe -m ruff check scripts/verify_demo100_reference.py tests/data/test_verify_demo100_reference.py
.venv/Scripts/python.exe -m black --check scripts/verify_demo100_reference.py tests/data/test_verify_demo100_reference.py
git diff --check
```

No full suite, PostgreSQL/API/UI acceptance, fresh ingestion/resolver replay or production action is claimed. Existing handoff's persistence/preflight boundaries still apply.
