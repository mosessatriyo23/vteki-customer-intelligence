"""Batch allowlist for the source-transaction revenue forecast.

Single backend source of truth. The default is the user's generator batch
(fixtures/demo_packages/SINTETIS-demo100-20261205.zip ->
PostgresIngestionLoader.compute_batch_id(package/generation_manifest.json));
tests recompute it from the ZIP. The previous package's batch
(SINTETIS-demo100-20261203.zip) stays accepted so a database that still holds it
keeps working during the switch. Operators may replace the allowlist with
FORECAST_SOURCE_BATCH_ALLOWLIST (comma-separated 64-hex batch ids). There is no
"latest batch" fallback: a batch that is not listed is never read.
The web app pins the current batch in web/src/generatorDataset.ts.
"""

import os
import re

DEFAULT_APPROVED_BATCH_ID = (
    "159972783102139e427e8c3d86c4a398f750e56a866a043e934e90b4d9a09345"
)
PREVIOUS_APPROVED_BATCH_ID = (
    "96c661afeeadbafd9e892ef0c271e30beac5f5d4ca9dbafc962e5f4d2a43d1ea"
)
ALLOWLIST_ENV = "FORECAST_SOURCE_BATCH_ALLOWLIST"
_BATCH_ID = re.compile(r"^[a-f0-9]{64}$")


def approved_batch_ids() -> frozenset[str]:
    raw = os.getenv(ALLOWLIST_ENV)
    if raw is None or not raw.strip():
        return frozenset({DEFAULT_APPROVED_BATCH_ID, PREVIOUS_APPROVED_BATCH_ID})
    ids = {item.strip() for item in raw.split(",") if item.strip()}
    if not ids or not all(_BATCH_ID.match(item) for item in ids):
        # Misconfiguration must not silently widen or disable the allowlist.
        return frozenset()
    return frozenset(ids)
