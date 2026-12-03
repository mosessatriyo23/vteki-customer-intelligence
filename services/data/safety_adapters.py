"""
safety_adapters.py — adapter murni sumber INTG-v1 ke objek pengaman keputusan
=============================================================================
Mengubah baris mentah `consent_events.csv` dan `service_cases.csv` menjadi
dokumen kontrak K-10 dan `ComplaintTicket` yang dipakai
`services.decision.policy.suppression`. Modul ini **murni**: tidak membaca
file, database, jaringan, atau kredensial, dan tidak mengubah layanan lain.

Prinsip fail-closed (lihat `docs/moses_data_ai/CONSENT_COMPLAINT_ADAPTER_HANDOFF_2026-12-03.md`):

- Pemetaan `source_customer_ref` -> Golden Customer ID **wajib** diberikan
  pemanggil dan sudah terverifikasi. Referensi yang tidak ada di pemetaan
  menolak seluruh batch (ValueError), bukan dilewati diam-diam.
- Feed tidak tersedia (`rows is None`) menghasilkan `None`; feed tersedia tapi
  tanpa baris untuk pelanggan tersebut menghasilkan dokumen/daftar kosong.
  Dua kondisi itu tidak pernah disamakan.
- Hanya `state == "OPT_IN"` yang masih berlaku pada cutoff menghasilkan izin.
  `UNKNOWN`, `OPT_OUT`, kedaluwarsa, dan kanal tanpa data = BLOCKED. Tidak ada
  aturan "catatan terbaru menang": satu penolakan pada kanal yang sama tetap
  memblokir kanal itu (`MOST_RESTRICTIVE_WINS`), termasuk saat timestamp sama.
- Baris dengan `captured_at`/`opened_at` setelah cutoff diabaikan (belum
  diketahui pada cutoff). Nilai yang tidak valid menolak batch.
- Status global consent dan klasifikasi keluhan **tidak** diturunkan dari
  sumber; keduanya harus dinyatakan pemanggil karena sumber tidak memuatnya.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from services.decision.policy.suppression import ComplaintStatus, ComplaintTicket

CONSENT_COLUMNS = (
    "source_consent_id",
    "source_customer_ref",
    "purpose",
    "channel_code",
    "state",
    "captured_at",
    "expires_at",
)
CASE_COLUMNS = (
    "source_case_id",
    "source_customer_ref",
    "category",
    "severity",
    "status",
    "opened_at",
    "closed_at",
)

SOURCE_CONSENT_STATES = frozenset({"OPT_IN", "OPT_OUT", "UNKNOWN"})
SOURCE_PURPOSES = frozenset({"MARKETING", "SERVICE"})
SOURCE_CASE_STATUSES = frozenset({"OPEN", "IN_PROGRESS", "RESOLVED"})
GLOBAL_CONSENT_STATES = frozenset(
    {"OPT_IN", "OPT_OUT", "UNKNOWN", "EXPIRED", "BLOCKED"}
)

# Kanal sumber yang didukung. Kanal K-10 lain (sms, whatsapp, phone) tidak ada
# di feed ini dan sengaja tidak ditulis ke dokumen: `CustomerConsent.from_k10`
# memperlakukan kanal yang tidak tercantum sebagai BLOCKED.
SOURCE_CHANNEL_TO_K10 = {"EMAIL": "email", "PUSH": "push"}

POLICY_SEVERITIES = frozenset({"SEVERE", "MILD", "LOW"})
CLOSED_STATUSES = frozenset({ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED})

# Klasifikasi keluhan: (severity sumber, status sumber) -> (status kebijakan, severity kebijakan)
ComplaintClassification = Mapping[Tuple[str, str], Tuple[ComplaintStatus, str]]


def _require_aware_cutoff(cutoff: datetime) -> datetime:
    if not isinstance(cutoff, datetime) or cutoff.tzinfo is None:
        raise ValueError("cutoff wajib datetime dengan timezone eksplisit")
    return cutoff


def _require_mapped_target(
    customer_id: str, verified_source_to_golden: Mapping[str, str]
) -> None:
    if (
        not isinstance(customer_id, str)
        or not customer_id
        or customer_id.strip() != customer_id
        or not isinstance(verified_source_to_golden, Mapping)
        or any(
            not isinstance(k, str)
            or not k
            or k.strip() != k
            or not isinstance(v, str)
            or not v
            or v.strip() != v
            for k, v in verified_source_to_golden.items()
        )
        or customer_id not in set(verified_source_to_golden.values())
    ):
        raise ValueError(
            f"customer_id {customer_id!r} tidak ada pada pemetaan source->Golden terverifikasi"
        )


def _parse_instant(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(
            f"{field} bukan timestamp ISO-8601 yang valid: {value!r}"
        ) from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} wajib menyertakan timezone: {value!r}")
    return parsed


def _checked_row(row: Mapping[str, Any], columns: Sequence[str]) -> Mapping[str, Any]:
    missing = [name for name in columns if name not in row]
    if missing:
        raise ValueError(f"kolom sumber tidak lengkap: {missing}")
    return row


def _golden_id(
    row: Mapping[str, Any], verified_source_to_golden: Mapping[str, str]
) -> str:
    ref = row["source_customer_ref"]
    if not isinstance(ref, str) or ref not in verified_source_to_golden:
        raise ValueError(
            f"source_customer_ref {ref!r} tidak ada pada pemetaan terverifikasi"
        )
    return verified_source_to_golden[ref]


def consent_to_k10(
    rows: Optional[Iterable[Mapping[str, Any]]],
    *,
    customer_id: str,
    verified_source_to_golden: Mapping[str, str],
    cutoff: datetime,
    global_status: str,
    purpose: str = "MARKETING",
) -> Optional[Dict[str, Any]]:
    """
    Menyusun dokumen K-10 untuk satu pelanggan dari baris `consent_events.csv`.

    Args:
        rows: baris sumber apa adanya, atau `None` bila feed tidak tersedia.
        customer_id: Golden Customer ID target; wajib menjadi nilai pada pemetaan.
        verified_source_to_golden: pemetaan `source_customer_ref` -> Golden ID
            yang sudah diverifikasi pemanggil.
        cutoff: waktu acuan (wajib tz-aware). Baris setelah cutoff diabaikan.
        global_status: status consent global dari pemanggil (K-10 enum). Sumber
            tidak memuat status global, jadi nilainya tidak boleh diterka.
        purpose: purpose sumber yang dipakai (default `MARKETING`).

    Returns:
        Dokumen K-10 siap dipakai `CustomerConsent.from_k10`, atau `None` bila
        `rows is None` (feed tidak tersedia, berbeda dari feed kosong).
    """
    cutoff = _require_aware_cutoff(cutoff)
    _require_mapped_target(customer_id, verified_source_to_golden)
    if global_status not in GLOBAL_CONSENT_STATES:
        raise ValueError(f"global_status di luar enum K-10: {global_status!r}")
    if purpose not in SOURCE_PURPOSES:
        raise ValueError(f"purpose di luar enum sumber: {purpose!r}")
    if rows is None:
        return None

    # state per kanal: None = belum ada data, False = diblokir permanen
    states: Dict[str, Optional[bool]] = {name: None for name in SOURCE_CHANNEL_TO_K10}
    valid_until: Dict[str, Optional[datetime]] = {
        name: None for name in SOURCE_CHANNEL_TO_K10
    }
    last_seen: Optional[datetime] = None
    seen_ids: set[str] = set()

    for raw in rows:
        row = _checked_row(raw, CONSENT_COLUMNS)
        if str(row["state"]) not in SOURCE_CONSENT_STATES:
            raise ValueError(f"state di luar enum sumber: {row['state']!r}")
        if str(row["purpose"]) not in SOURCE_PURPOSES:
            raise ValueError(f"purpose di luar enum sumber: {row['purpose']!r}")
        channel = str(row["channel_code"])
        if channel not in SOURCE_CHANNEL_TO_K10:
            raise ValueError(f"channel_code di luar enum sumber: {channel!r}")
        captured = _parse_instant(row["captured_at"], "captured_at")
        expires = _parse_instant(row["expires_at"], "expires_at")
        if (
            not isinstance(row["source_consent_id"], str)
            or not row["source_consent_id"].strip()
        ):
            raise ValueError("source_consent_id kosong")
        if row["source_consent_id"] in seen_ids:
            raise ValueError(
                f"source_consent_id duplikat: {row['source_consent_id']!r}"
            )
        seen_ids.add(row["source_consent_id"])
        if expires <= captured:
            raise ValueError("expires_at harus setelah captured_at")
        if _golden_id(row, verified_source_to_golden) != customer_id:
            continue
        if str(row["purpose"]) != purpose:
            continue
        if captured > cutoff:
            continue  # belum diketahui pada cutoff
        last_seen = captured if last_seen is None else max(last_seen, captured)

        allowed = str(row["state"]) == "OPT_IN" and expires > cutoff
        if not allowed:
            states[channel] = False  # penolakan tidak pernah tertimpa opt-in
        elif states[channel] is None:
            states[channel] = True
        if states[channel]:
            current = valid_until[channel]
            valid_until[channel] = expires if current is None else min(current, expires)

    channels: Dict[str, Any] = {}
    for source_channel, k10_channel in SOURCE_CHANNEL_TO_K10.items():
        state = states[source_channel]
        if state is None:
            continue  # kanal tanpa data: tidak dicantumkan = BLOCKED di from_k10
        expiry = valid_until[source_channel]
        channels[k10_channel] = {
            "status": "OPT_IN" if state else "BLOCKED",
            "opt_in": bool(state),
            "effective_permission": "ALLOWED" if state else "BLOCKED",
            "valid_until": expiry.isoformat() if state and expiry else None,
        }

    doc: Dict[str, Any] = {
        "customer_id": customer_id,
        "global_consent": {
            "status": global_status,
            "is_global_opt_out": global_status == "OPT_OUT",
        },
        "channels": channels,
        "unknown_expired_policy": "BLOCKED",
        "identity_merge_policy": "MOST_RESTRICTIVE_WINS",
        "most_restrictive_wins": True,
    }
    if last_seen is not None:
        doc["last_updated_at"] = last_seen.isoformat()
    return doc


def service_cases_to_tickets(
    rows: Optional[Iterable[Mapping[str, Any]]],
    *,
    customer_id: str,
    verified_source_to_golden: Mapping[str, str],
    cutoff: datetime,
    classification: ComplaintClassification,
) -> Optional[List[ComplaintTicket]]:
    """
    Menyusun `ComplaintTicket` untuk satu pelanggan dari baris `service_cases.csv`.

    `classification` memetakan `(severity sumber, status sumber)` ke
    `(ComplaintStatus, severity kebijakan)`. Pemetaan ini wajib eksplisit:
    severity sumber (`LOW`/`MEDIUM`/`HIGH`/`SEVERE`) dan status sumber
    (`OPEN`/`IN_PROGRESS`/`RESOLVED`) bukan nilai kebijakan, sehingga
    kombinasi yang belum dipetakan menolak batch.

    Returns:
        Daftar tiket (kosong bila feed tersedia tanpa kasus pelanggan itu),
        atau `None` bila `rows is None` (feed tidak tersedia).
    """
    cutoff = _require_aware_cutoff(cutoff)
    _require_mapped_target(customer_id, verified_source_to_golden)
    if rows is None:
        return None

    tickets: List[ComplaintTicket] = []
    seen_ids: set[str] = set()
    for raw in rows:
        row = _checked_row(raw, CASE_COLUMNS)
        status = str(row["status"])
        if status not in SOURCE_CASE_STATUSES:
            raise ValueError(f"status di luar enum sumber: {status!r}")
        opened_at = _parse_instant(row["opened_at"], "opened_at")
        closed_raw = str(row["closed_at"] or "")
        closed_at = _parse_instant(closed_raw, "closed_at") if closed_raw else None
        if closed_at is not None and closed_at < opened_at:
            raise ValueError("closed_at tidak boleh sebelum opened_at")
        if (status == "RESOLVED") != (closed_at is not None):
            raise ValueError(
                f"status {status!r} tidak konsisten dengan closed_at {closed_raw!r}"
            )
        if (
            not isinstance(row["source_case_id"], str)
            or not row["source_case_id"].strip()
        ):
            raise ValueError("source_case_id kosong")
        if row["source_case_id"] in seen_ids:
            raise ValueError(f"source_case_id duplikat: {row['source_case_id']!r}")
        seen_ids.add(row["source_case_id"])
        if _golden_id(row, verified_source_to_golden) != customer_id:
            continue
        if opened_at > cutoff:
            continue  # belum diketahui pada cutoff
        if closed_at is not None and closed_at > cutoff:
            raise ValueError(
                f"kasus {row['source_case_id']!r} ditutup setelah cutoff; status pada "
                "cutoff tidak dapat direkonstruksi dari snapshot ini"
            )
        severity = str(row["severity"])
        key = (severity, status)
        if key not in classification:
            raise ValueError(
                f"kombinasi (severity, status) {key} belum ada pada classification "
                "yang diberikan pemanggil"
            )
        policy_status, policy_severity = classification[key]
        if (
            not isinstance(policy_status, ComplaintStatus)
            or policy_severity not in POLICY_SEVERITIES
            or (
                policy_status is ComplaintStatus.OPEN_SEVERE
                and policy_severity != "SEVERE"
            )
            or (policy_status in CLOSED_STATUSES) != (closed_at is not None)
        ):
            raise ValueError(
                f"classification tidak valid untuk {key}: {classification[key]!r}"
            )
        tickets.append(
            ComplaintTicket(
                ticket_id=str(row["source_case_id"]),
                customer_id=customer_id,
                status=policy_status,
                severity=str(policy_severity),
                opened_at=opened_at,
                resolved_at=closed_at,
            )
        )
    return tickets
