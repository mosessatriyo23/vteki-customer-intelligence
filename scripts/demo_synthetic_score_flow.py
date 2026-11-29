"""Demo Jalan B: impor -> review -> izin -> evaluasi -> cabut izin -> evaluasi.

SEMUA SKOR DI SINI SINTETIS (bukan hasil model). Skrip ini hanya memanggil API;
tidak menulis ke database. Pelanggan demo (Golden ID APPROVED) harus sudah ada.

Pakai (tiga akun berbeda: author=admin/analyst, reviewer=analyst, decider=admin):
  python scripts/demo_synthetic_score_flow.py --base-url http://host:8000 \
      --customers demo_customers.json
demo_customers.json:
  {"A": {"golden_id": "<uuid>", "customer_id": 1},
   "B": {"golden_id": "<uuid>", "customer_id": 2},
   "C": {"golden_id": "<uuid>", "customer_id": 3}}
Kata sandi lewat env: DEMO_AUTHOR_EMAIL/PASSWORD, DEMO_REVIEWER_*, DEMO_DECIDER_*.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

LABEL = "SINTETIS, bukan hasil model"
Call = Callable[[str, str, Any, str | None], tuple[int, Any]]


def _artifact(customers: dict[str, dict]) -> dict:
    versions = {
        "model_version": "SINTETIS-churn-demo-1",
        "feature_set_version": "SINTETIS-features-1",
        "label_version": "SINTETIS-labels-1",
    }
    now = datetime.now(timezone.utc).isoformat()
    base = {
        **versions,
        "cutoff_at": now,
        "reason_codes": ["PURCHASE_FREQUENCY_90D"],
        "contract_status": "CONTRACT_COMPLIANT",
        "serving_ready": False,
        "approved": False,
    }
    complete = {
        "score": 0.92,
        "band": "VERY_HIGH",
        "propensity_purchase": 0.6,
        "propensity_renew": 0.5,
        "clv_amount": 3000000.0,
        "clv_tier": "GOLD",
        "lifecycle_stage": "AT_RISK",
    }
    # B: sengaja tidak lengkap (propensity_renew, clv_*, lifecycle kosong).
    partial = {
        "score": 0.55,
        "band": "MEDIUM",
        "propensity_purchase": 0.4,
        "propensity_renew": None,
        "clv_amount": None,
        "clv_tier": None,
        "lifecycle_stage": None,
    }
    rows = [
        {**base, "customer_id": customers["A"]["golden_id"], **complete},
        {**base, "customer_id": customers["B"]["golden_id"], **partial},
    ]
    canonical = b"".join(
        (json.dumps(r, sort_keys=True, allow_nan=False) + "\n").encode() for r in rows
    )
    manifest = {
        **versions,
        "prediction_type": "CHURN",
        "producer_version": "SINTETIS-producer-1",
        "development_only": True,
        "serving_ready": False,
        "approved": False,
        "prediction_id_produced": False,
        "rows": len(rows),
        "output_sha256": {"records.jsonl": hashlib.sha256(canonical).hexdigest()},
    }
    return {"manifest": manifest, "records": rows}


def run_demo(
    call: Call, tokens: dict[str, str], customers: dict[str, dict]
) -> list[dict]:
    """Return one result per step: actual status and what the API said."""
    log: list[dict] = []

    def step(name: str, method: str, path: str, body: Any, who: str) -> Any:
        status, data = call(method, path, body, tokens[who])
        log.append({"step": name, "http": status, "label": LABEL, "response": data})
        return status, data

    def evaluate(name: str, key: str) -> None:
        step(
            name,
            "POST",
            "/decisions/next-best-actions/evaluate",
            {"customer_id": customers[key]["customer_id"]},
            "decider",
        )

    status, run = step(
        "1 impor (author)",
        "POST",
        "/model-predictions/runs/import",
        _artifact(customers),
        "author",
    )
    if status != 201:
        return log
    run_id = run["id"]
    for key in "ABC":
        evaluate(f"2 evaluasi {key} sebelum review", key)
    step(
        "3 review (reviewer independen)",
        "POST",
        f"/model-predictions/runs/{run_id}/review",
        {"decision": "reviewed", "review_note": f"{LABEL}; evaluasi demo"},
        "reviewer",
    )
    author = run.get("submitted_by") or run.get("model_author")
    status, _ = step(
        "4 izin pakai (admin)",
        "POST",
        f"/model-predictions/runs/{run_id}/usage",
        {"approved": True, "model_author": author, "note": f"{LABEL}; hanya demo"},
        "decider",
    )
    for key in "ABC":
        evaluate(f"5 evaluasi {key} setelah izin", key)
    step(
        "6 cabut izin (admin)",
        "POST",
        f"/model-predictions/runs/{run_id}/usage",
        {"approved": False, "note": f"{LABEL}; demo selesai"},
        "decider",
    )
    for key in "ABC":
        evaluate(f"7 evaluasi {key} setelah dicabut", key)
    return log


def _http_call(base_url: str) -> Call:
    def call(method: str, path: str, body: Any, token: str | None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            base_url.rstrip("/") + path, data=data, method=method
        )
        request.add_header("Content-Type", "application/json")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode(errors="replace")

    return call


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--customers", required=True)
    parser.add_argument("--out", default="demo_synthetic_result.json")
    args = parser.parse_args()
    customers = json.load(open(args.customers, encoding="utf-8"))
    call = _http_call(args.base_url)
    tokens = {}
    for role in ("author", "reviewer", "decider"):
        status, data = call(
            "POST",
            "/auth/login",
            {
                "email": os.environ[f"DEMO_{role.upper()}_EMAIL"],
                "password": os.environ[f"DEMO_{role.upper()}_PASSWORD"],
            },
            None,
        )
        if status != 200:
            raise SystemExit(f"Login {role} gagal: HTTP {status}")
        tokens[role] = data["access_token"]
    log = run_demo(call, tokens, customers)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(log, handle, indent=1, ensure_ascii=False)
    for item in log:
        print(item["http"], item["step"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
