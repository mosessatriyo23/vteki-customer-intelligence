# Golden Customer server-side page (backend slice)

`GET /customers/golden/page` is additive and read-only. Roles: `admin`, `analyst`, `campaign_manager`, `operator` (401 unauthenticated, 403 without a read role). The legacy `GET /customers/golden` array (default 50, max 200, status pattern without `REVIEW_REQUIRED`), summary, detail and provenance contracts are unchanged. The static route is registered before `/{golden_id}`.

Query parameters: `limit` (1–200, default 50), `offset` (0–2147483647, default 0), `source_batch_id` (exact; 1–128 chars, `[A-Za-z0-9._-]`), `identity_status` (case-sensitive `PROVISIONAL|REVIEW_REQUIRED|APPROVED|REJECTED`). Invalid values return 422; an unknown batch or offset beyond the end returns 200 with `items: []`.

```json
{
  "items": [ /* same fields as GoldenCustomerResponse */ ],
  "total": 0,
  "limit": 50,
  "offset": 0,
  "filters": {"source_batch_id": null, "identity_status": null},
  "source_projection_status": "available"
}
```

Semantics:

- Filters apply **before** ranking one snapshot per Golden ID (cutoff, generated time, ID, all descending), the same selection as the legacy list and `/summary`. `total` is the number of distinct winners in that scope, computed in SQL (`COUNT(*)`), not from the page.
- Order is `cutoff_at DESC, golden_customer_id ASC`. A Golden ID occurs once per scope, so the order is total and paging has no duplicates or gaps on unchanged data. Across requests this is a live view.
- Items reuse the legacy batched enrichment (`_enrich`: RFM, core customer, optional source name). Its statement count does not depend on page size. If the optional source projection query fails, core mappings still return and `source_projection_status` is `"unavailable"`. `"available"` means no optional-source query failure was observed; it also applies to empty pages, pages with only core matches, and optional lookups that find no source row. This is not a source health probe.
- Count and page share one SQL statement snapshot. Enrichment reads follow in the same transaction, but under PostgreSQL `READ COMMITTED` each later statement can see newer committed state; they are not guaranteed to share the count/page snapshot.

Evidence (2026-12-04, uncommitted worktree):

- Independent static review: no blockers. Prior full suite: 2269 passed, 25 skipped.
- Read-only PostgreSQL runtime check against approved demo100 staging. The `/page` endpoint function was called directly in a `SET TRANSACTION READ ONLY` session (verified `transaction_read_only = on`), and the transaction was rolled back. Only aggregates were recorded: 10/10 checks passed, with 0 write statements observed.
  - `limit` 1/50/100/200: `total` 100, items 1/50/100/100, `source_projection_status` `"available"`, about 0.20–0.34 s each. Each run made 6 cursor executions: page+count, RFM, core customer, and the optional-source query with its SAVEPOINT/RELEASE.
  - Paging through 2×50 returned 100 items with 100 unique IDs, in the same order as a single `limit=100` page.
  - For limits 1/50/100/200, `items` were identical to the legacy `GET /customers/golden` array.
  - `offset=200`: `total` 100, 0 items, 1 statement, about 0.03 s. `identity_status=REVIEW_REQUIRED`: `total` 0, 0 items, 1 statement.

**Deferred** (not in this slice): `q` search, `lifecycle` filter, `/batches` discovery, frontend migration, exports. Search needs the display projection applied *before* matching (core/source name selection, with PII-minimal projection and a 503 rule when the source projection is unavailable). Adding it on top of the enriched page would give wrong totals, so it is left to a separate slice. The page scans the filtered scope to count; deep offsets are not constant-time, and no index was added.
