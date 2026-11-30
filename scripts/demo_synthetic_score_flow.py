"""Run the Jalan B synthetic permission lifecycle against an API deployment.

All scores are synthetic and this script only calls the API. It never writes to
the database directly. Use three separately authorized accounts and approved
Golden ID mappings for the demo customers.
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
from uuid import uuid4

LABEL = "SINTETIS, bukan hasil model"
Call = Callable[[str, str, Any, str | None, str], tuple[int | None, Any, str | None]]
RECONSTRUCTION_EVENTS = {
    "model.prediction_run.imported_for_review",
    "model.prediction_run.reviewed",
    "model.prediction_run.usage_approved",
    "model.prediction_run.usage_revoked",
    "nba.engine_evaluated",
}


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
        "synthetic_label": LABEL,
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
    # B is intentionally incomplete. C intentionally has no score row.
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
        "synthetic_label": LABEL,
        "rows": len(rows),
        "output_sha256": {"records.jsonl": hashlib.sha256(canonical).hexdigest()},
    }
    return {"manifest": manifest, "records": rows}


def _body_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def run_demo(
    call: Call,
    tokens: dict[str, str],
    customers: dict[str, dict],
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Run dependent steps only after their prerequisites succeed.

    HTTP results, validation results, skipped steps, and trace-header evidence
    are recorded separately. A successful HTTP response is not itself a PASS.
    """
    correlation_id = correlation_id or f"jalan-b-{uuid4().hex}"
    result: dict[str, Any] = {
        "status": "RUNNING",
        "demo_run_id": correlation_id,
        "synthetic_label": LABEL,
        "correlation_id": correlation_id,
        "actors": {},
        "run_id": None,
        "model_version": None,
        "customers": {
            key: {
                "customer_id": value.get("customer_id"),
                "golden_id": value.get("golden_id"),
            }
            for key, value in customers.items()
            if key in "ABC"
        },
        "steps": [],
        "limitations": [
            "NBA action/EV is not inferred from SCORE_READY; consent, complaints, eligibility, and product suitability may be unavailable.",
            "A missing or mismatched response correlation header makes trace evidence incomplete.",
        ],
    }

    def record_step(
        name: str,
        method: str,
        path: str,
        body: Any,
        actor: str,
        expected: str,
    ) -> dict[str, Any]:
        item: dict[str, Any] = {
            "name": name,
            "method": method,
            "path": path,
            "actor_role": actor,
            "expected": expected,
            "correlation_id": correlation_id,
            "response_correlation_id": None,
            "correlation_status": "NOT_RECEIVED",
            "http_status": None,
            "http_outcome": "NOT_RUN",
            "validation": "NOT_EVALUATED",
            "actual_response": None,
            "error": None,
        }
        result["steps"].append(item)
        try:
            status, response, response_correlation_id = call(
                method, path, body, tokens.get(actor), correlation_id
            )
        except Exception as error:  # Preserve evidence instead of hiding exceptions.
            item["http_outcome"] = "EXCEPTION"
            item["validation"] = "NOT_EVALUATED"
            item["error"] = type(error).__name__
            return item

        item["http_status"] = status
        item["actual_response"] = response
        item["response_correlation_id"] = response_correlation_id
        item["http_outcome"] = (
            "SUCCESS" if status is not None and 200 <= status < 300 else "HTTP_ERROR"
        )
        if response_correlation_id is None:
            item["correlation_status"] = "MISSING"
        elif response_correlation_id != correlation_id:
            item["correlation_status"] = "MISMATCH"
        else:
            item["correlation_status"] = "MATCH"
        return item

    def validate(item: dict[str, Any], condition: bool) -> bool:
        matched = item["http_outcome"] == "SUCCESS" and condition
        item["validation"] = "MATCH" if matched else "MISMATCH"
        return matched

    def skip(name: str, expected: str, reason: str) -> None:
        result["steps"].append(
            {
                "name": name,
                "expected": expected,
                "actual_response": None,
                "http_status": None,
                "http_outcome": "NOT_RUN",
                "validation": "SKIPPED",
                "skip_reason": reason,
                "correlation_id": correlation_id,
                "response_correlation_id": None,
                "correlation_status": "NOT_RECEIVED",
            }
        )

    def evaluate(key: str, phase: str, expected_state: str) -> dict[str, Any]:
        item = record_step(
            f"NBA evaluation {phase} — {key}",
            "POST",
            "/decisions/next-best-actions/evaluate",
            {"customer_id": customers[key]["customer_id"]},
            "decider",
            f"HTTP 201; score_state={expected_state}; selected action and EV are reported as returned by API.",
        )
        payload = _body_dict(item["actual_response"])
        if item["http_status"] == 201:
            validate(item, payload.get("score_state") == expected_state)
        else:
            item["validation"] = "MISMATCH"
        return item

    def skip_evaluations(phase: str, reason: str) -> None:
        for key in "ABC":
            skip(
                f"NBA evaluation {phase} — {key}",
                "HTTP 201 with the score state expected for this phase",
                reason,
            )

    required = {"author", "reviewer", "decider"}
    if not required.issubset(tokens) or not all(key in customers for key in "ABC"):
        result["status"] = "BLOCKED"
        result["blocker"] = (
            "Three actor tokens and customer mappings A/B/C are required."
        )
        return result

    artifact = _artifact(customers)
    result["model_version"] = artifact["manifest"]["model_version"]
    imported = record_step(
        "Import synthetic prediction run",
        "POST",
        "/model-predictions/runs/import",
        artifact,
        "author",
        "HTTP 201; run is stored pending review and usage permission is not granted.",
    )
    import_body = _body_dict(imported["actual_response"])
    import_ok = validate(
        imported,
        imported["http_status"] == 201
        and isinstance(import_body.get("id"), int)
        and import_body.get("review_status") == "pending_review"
        and import_body.get("usage_approved") is None,
    )
    if not import_ok:
        result["status"] = "BLOCKED"
        result["blocker"] = (
            "Import did not return a new pending-review run; dependent actions were skipped."
        )
        for name, expected in (
            ("Independent review", "HTTP 200; review_status=reviewed"),
            ("Grant usage permission", "HTTP 200; usage_approved=true"),
            ("Revoke usage permission", "HTTP 200; usage_approved=false"),
            (
                "Audit reconstruction",
                "HTTP 200; shared correlation ID and expected events",
            ),
        ):
            skip(name, expected, "Import prerequisite did not succeed.")
        skip_evaluations("before review", "Import prerequisite did not succeed.")
        skip_evaluations("after grant", "Import prerequisite did not succeed.")
        skip_evaluations("after revoke", "Import prerequisite did not succeed.")
        return result

    run_id = import_body["id"]
    result["run_id"] = run_id
    result["actors"]["author_id"] = import_body.get("submitted_by")

    for key in "ABC":
        expected = "SCORE_PRESENT_NOT_APPROVED" if key in "AB" else "SCORE_MISSING"
        evaluate(key, "before review", expected)

    reviewed = record_step(
        "Independent review",
        "POST",
        f"/model-predictions/runs/{run_id}/review",
        {"decision": "reviewed", "review_note": f"{LABEL}; evaluasi demo"},
        "reviewer",
        "HTTP 200; review_status=reviewed and reviewer differs from submitter.",
    )
    review_body = _body_dict(reviewed["actual_response"])
    review_ok = validate(
        reviewed,
        reviewed["http_status"] == 200
        and review_body.get("review_status") == "reviewed"
        and review_body.get("reviewed_by") is not None
        and review_body.get("reviewed_by") != import_body.get("submitted_by")
        and review_body.get("usage_approved") is None,
    )
    result["actors"]["reviewer_id"] = review_body.get("reviewed_by")
    result["review_note"] = review_body.get("review_note")
    if not review_ok:
        result["status"] = "BLOCKED"
        result["blocker"] = (
            "Independent review was not confirmed; grant and dependent evaluations were skipped."
        )
        skip(
            "Grant usage permission",
            "HTTP 200; usage_approved=true",
            "Independent review prerequisite did not succeed.",
        )
        skip_evaluations("after grant", "Usage permission was not granted.")
        skip(
            "Revoke usage permission",
            "HTTP 200; usage_approved=false",
            "No confirmed grant exists to revoke.",
        )
        skip_evaluations(
            "after revoke", "No confirmed grant/revocation sequence exists."
        )
        skip(
            "Audit reconstruction",
            "HTTP 200; shared correlation ID and expected events",
            "The required review/permission/evaluation sequence did not complete.",
        )
        return result

    result["actors"]["review_actor"] = review_body.get("reviewed_by")
    grant = record_step(
        "Grant usage permission",
        "POST",
        f"/model-predictions/runs/{run_id}/usage",
        {
            "approved": True,
            "model_author": import_body.get("submitted_by"),
            "note": f"{LABEL}; hanya demo",
        },
        "decider",
        "HTTP 200; usage_approved=true and model_author is the explicitly assigned synthetic author.",
    )
    grant_body = _body_dict(grant["actual_response"])
    grant_ok = validate(
        grant,
        grant["http_status"] == 200
        and grant_body.get("usage_approved") is True
        and grant_body.get("model_author") == import_body.get("submitted_by"),
    )
    result["actors"]["grant_actor_id"] = grant_body.get("usage_decided_by")
    result["actors"]["model_author_id"] = grant_body.get("model_author")
    result["grant_note"] = grant_body.get("usage_note")
    if not grant_ok:
        result["status"] = "BLOCKED"
        result["blocker"] = (
            "Grant was not confirmed by the API; permission-dependent evaluation and revocation were skipped. Check actual run state before retrying."
        )
        skip_evaluations(
            "after grant", "Grant response did not confirm usage_approved=true."
        )
        skip(
            "Revoke usage permission",
            "HTTP 200; usage_approved=false",
            "Grant response did not confirm permission; verify actual run state before any further mutation.",
        )
        skip_evaluations(
            "after revoke", "No confirmed grant/revocation sequence exists."
        )
        skip(
            "Audit reconstruction",
            "HTTP 200; shared correlation ID and expected events",
            "The required grant/revocation sequence did not complete.",
        )
        return result

    result["actors"]["grant_actor"] = grant_body.get("usage_decided_by")
    for key, expected in (
        ("A", "SCORE_READY"),
        ("B", "SCORE_PRESENT_NOT_APPROVED"),
        ("C", "SCORE_MISSING"),
    ):
        evaluate(key, "after grant", expected)

    revoked = record_step(
        "Revoke usage permission",
        "POST",
        f"/model-predictions/runs/{run_id}/usage",
        {"approved": False, "note": f"{LABEL}; demo selesai"},
        "decider",
        "HTTP 200; usage_approved=false. This records permission state, not the result of a later NBA evaluation.",
    )
    revoke_body = _body_dict(revoked["actual_response"])
    revoke_ok = validate(
        revoked,
        revoked["http_status"] == 200 and revoke_body.get("usage_approved") is False,
    )
    result["actors"]["revoke_actor_id"] = revoke_body.get("usage_decided_by")
    result["revoke_note"] = revoke_body.get("usage_note")
    if not revoke_ok:
        result["status"] = "BLOCKED"
        result["blocker"] = (
            "Revocation was not confirmed; do not claim the score is no longer usable."
        )
        skip_evaluations(
            "after revoke", "Revocation response did not confirm usage_approved=false."
        )
        skip(
            "Audit reconstruction",
            "HTTP 200; shared correlation ID and expected events",
            "Revocation was not confirmed.",
        )
        return result

    result["actors"]["revoke_actor"] = revoke_body.get("usage_decided_by")
    for key in "ABC":
        expected = "SCORE_PRESENT_NOT_APPROVED" if key in "AB" else "SCORE_MISSING"
        evaluate(key, "after revoke", expected)

    reconstruction = record_step(
        "Audit reconstruction",
        "GET",
        f"/governance/reconstruct/{correlation_id}",
        None,
        "decider",
        "HTTP 200; response correlation matches and import/review/grant/revoke/NBA events are present if emitted.",
    )
    reconstruction_body = _body_dict(reconstruction["actual_response"])
    events = reconstruction_body.get("audit_events", [])
    event_types = {
        event.get("event_type")
        for event in events
        if isinstance(event, dict) and isinstance(event.get("event_type"), str)
    }
    result["evidence"] = {
        "reconstruction_correlation_id": reconstruction_body.get("correlation_id"),
        "reconstructed_in_seconds": reconstruction_body.get("reconstructed_in_seconds"),
        "audit_event_types": sorted(event_types),
        "required_event_types_found": sorted(RECONSTRUCTION_EVENTS & event_types),
        "required_event_types_missing": sorted(RECONSTRUCTION_EVENTS - event_types),
    }
    validate(
        reconstruction,
        reconstruction["http_status"] == 200
        and reconstruction_body.get("correlation_id") == correlation_id
        and RECONSTRUCTION_EVENTS.issubset(event_types),
    )

    issues = [
        step
        for step in result["steps"]
        if step.get("validation") == "MISMATCH"
        or step.get("http_outcome") == "HTTP_ERROR"
        or step.get("http_outcome") == "EXCEPTION"
        or step.get("correlation_status") != "MATCH"
    ]
    result["status"] = "COMPLETED" if not issues else "COMPLETED_WITH_ISSUES"
    result["issue_steps"] = [step["name"] for step in issues]
    result["limitations"].append(
        "SCORE_READY reports score-gate readiness only; it does not prove an NBA action or expected value was produced."
    )
    return result


def _decode_body(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return raw.decode(errors="replace")


def _safe_login_error(value: Any) -> str:
    """Keep only the known generic auth error; omit other response details."""
    detail = value.get("detail") if isinstance(value, dict) else None
    if detail == "Invalid email or password":
        return detail
    if detail is not None:
        return "API returned an error detail; omitted from evidence for safety."
    return "API returned a non-JSON or empty error response."


def _http_call(base_url: str) -> Call:
    def call(
        method: str,
        path: str,
        body: Any,
        token: str | None,
        correlation_id: str,
    ) -> tuple[int | None, Any, str | None]:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            base_url.rstrip("/") + path, data=data, method=method
        )
        request.add_header("Accept", "application/json")
        request.add_header("X-Correlation-ID", correlation_id)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return (
                    response.status,
                    _decode_body(response.read()),
                    response.headers.get("X-Correlation-ID"),
                )
        except urllib.error.HTTPError as error:
            return (
                error.code,
                _decode_body(error.read()),
                error.headers.get("X-Correlation-ID"),
            )

    return call


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--customers", required=True)
    parser.add_argument("--out", default="demo_synthetic_result.json")
    args = parser.parse_args()
    correlation_id = f"jalan-b-{uuid4().hex}"
    result: dict[str, Any] = {
        "status": "BLOCKED",
        "synthetic_label": LABEL,
        "correlation_id": correlation_id,
        "authentication": [],
        "steps": [],
        "error": None,
    }
    try:
        with open(args.customers, encoding="utf-8") as handle:
            customers = json.load(handle)
        call = _http_call(args.base_url)
        tokens: dict[str, str] = {}
        for role in ("author", "reviewer", "decider"):
            try:
                status, data, response_correlation_id = call(
                    "POST",
                    "/auth/login",
                    {
                        "email": os.environ[f"DEMO_{role.upper()}_EMAIL"],
                        "password": os.environ[f"DEMO_{role.upper()}_PASSWORD"],
                    },
                    None,
                    correlation_id,
                )
            except Exception as error:
                result["authentication"].append(
                    {
                        "role": role,
                        "http_outcome": "EXCEPTION",
                        "error": type(error).__name__,
                        "correlation_id": correlation_id,
                        "stop_reason": "Login request raised an exception; demo flow was not started.",
                    }
                )
                result["error"] = f"Login {role} gagal: {type(error).__name__}."
                break
            auth_item = {
                "role": role,
                "http_status": status,
                "http_outcome": (
                    "SUCCESS"
                    if status is not None and 200 <= status < 300
                    else "HTTP_ERROR"
                ),
                "correlation_id": correlation_id,
                "response_correlation_id": response_correlation_id,
                "correlation_status": (
                    "MISSING"
                    if response_correlation_id is None
                    else (
                        "MATCH"
                        if response_correlation_id == correlation_id
                        else "MISMATCH"
                    )
                ),
            }
            result["authentication"].append(auth_item)
            if (
                status != 200
                or not isinstance(data, dict)
                or not data.get("access_token")
            ):
                auth_item["response_error"] = _safe_login_error(data)
                auth_item["stop_reason"] = (
                    "Login did not return HTTP 200 with an access token; demo flow was not started."
                )
                result["error"] = (
                    f"Login {role} tidak berhasil; alur demo tidak dijalankan."
                )
                break
            tokens[role] = data["access_token"]
        if len(tokens) == 3:
            authentication = result["authentication"]
            result = run_demo(call, tokens, customers, correlation_id)
            result["authentication"] = authentication
            auth_trace_issues = [
                item["role"]
                for item in authentication
                if item.get("correlation_status") != "MATCH"
            ]
            if auth_trace_issues and result.get("status") == "COMPLETED":
                result["status"] = "COMPLETED_WITH_ISSUES"
                result.setdefault("issue_steps", []).extend(
                    f"login:{role}" for role in auth_trace_issues
                )
    except Exception as error:
        result["status"] = "BLOCKED"
        result["error"] = type(error).__name__

    result["evidence_reference"] = args.out
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(
        json.dumps(
            {
                "status": result.get("status"),
                "correlation_id": result.get("correlation_id"),
                "run_id": result.get("run_id"),
                "evidence_file": args.out,
                "error": result.get("error"),
                "blocker": result.get("blocker"),
                "issue_steps": result.get("issue_steps", []),
            },
            ensure_ascii=False,
        )
    )
    return 0 if result.get("status") == "COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
