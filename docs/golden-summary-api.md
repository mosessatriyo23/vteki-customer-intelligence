# Golden Customer global summary (initial backend slice)

`GET /customers/golden/summary` is an additive, read-only endpoint. Requires an authenticated `admin`, `analyst`, `campaign_manager`, or `operator` role (401 otherwise; 403 for an authenticated user without a read role). The existing `GET /customers/golden` array, limits, status validation, detail and provenance contracts are unchanged.

Optional query parameters: `source_batch_id` (exact batch, 1–128 characters, ASCII letters/digits/`.`/`_`/`-`) and `identity_status` (case-sensitive `PROVISIONAL`, `REVIEW_REQUIRED`, `APPROVED`, `REJECTED`). Invalid parameters return 422. Omission means all batches/statuses; a valid but unknown batch returns 200 with zeros and empty buckets.

Response:

```json
{
  "filters": {"source_batch_id": null, "identity_status": null},
  "source_projection_status": "not_used",
  "total": 0,
  "transaction_count": 0,
  "retained_revenue": 0,
  "visit_count": 0,
  "renewal_count": 0,
  "identity_status_counts": [],
  "lifecycle_counts": [],
  "rfm_counts": []
}
```

Bucket entries are `{ "identity_status": "APPROVED", "count": 1 }`, `{ "lifecycle": null, "count": 1 }`, or `{ "rfm_code": null, "count": 1 }`. Buckets are ordered by count descending, then raw key ascending (null last). Missing RFM is **null**, not a new lifecycle label. Each distribution sums to `total`. Counts and sums are global across matching latest profiles, not limited by the legacy 200-row cap. Filters apply **before** ranking one profile per Golden ID by cutoff, generated time, then snapshot ID descending. Exact RFM match uses Golden ID, cutoff, registry version and batch, selecting generated time/ID descending; RFM rule version may differ. Revenue is historical retained revenue in integer IDR units, not predicted CLV. One database statement supplies totals and buckets from a consistent statement snapshot; no CRM/source identity is read. These integer JSON fields assume totals remain within the JavaScript safe-integer range; beyond that requires a separate contract decision.

**Deferred:** search (`q`), lifecycle filtering, page/batch discovery, display identity projection, frontend migration, and exports. This endpoint does not take those filters, and it must not be presented as a filtered summary for them. This slice deliberately implements only the two filters above; the broader full-dataset API remains a proposal, not an implemented contract.

## Verification evidence

- Full local pytest suite (SQLite/test-only configuration): **2,253 passed, 25 skipped, 0 failed**, 43 warnings, 286.41 seconds. Completion recorded for shell `sh_240f086c3001zvqMgMGSLpnrSN`.
- Coordinating session reported a read-only invocation of the actual summary function against runtime Neon PostgreSQL 16: total **100**, transactions **761**, retained revenue **1,267,334,972**, visits **375**, renewals **41**; all distributions matched. Observed execution was approximately **0.178 seconds** (one verification run, not a general performance guarantee). No cloud writes were performed.
- Coordinating session reported independent review with **no blockers**. No commit or push performed for this slice.
