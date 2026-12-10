"""Pembacaan consent untuk tampilan Customer 360 (fungsi murni, fail-closed).

Berbeda dengan jalur keputusan (`load_customer_consent_doc`), modul ini TIDAK memakai
feed sintetis dan TIDAK mengasumsikan OPT_IN global. Hanya catatan `source.consent_events`
yang valid yang menghasilkan OPT_IN. Aturan:
- Tidak ada catatan untuk kombinasi (tujuan, kanal)          -> NO_RECORD
- Catatan terbaru berstatus UNKNOWN atau tidak dikenal         -> UNKNOWN
- OPT_IN yang sudah lewat expires_at (atau tanpa expires_at)  -> EXPIRED / UNKNOWN
- OPT_OUT berlaku walau kedaluwarsa                            -> OPT_OUT
- Catatan dengan captured_at di masa depan diabaikan          -> dihitung di ignored_future
- Kegagalan membaca sumber                                     -> status UNAVAILABLE, tanpa izin
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

BASELINE_PURPOSES = ("MARKETING",)
BASELINE_CHANNELS = ("EMAIL", "PUSH", "SMS")

EFFECTIVE_OPT_IN = "OPT_IN"
EFFECTIVE_OPT_OUT = "OPT_OUT"
EFFECTIVE_EXPIRED = "EXPIRED"
EFFECTIVE_UNKNOWN = "UNKNOWN"
EFFECTIVE_NO_RECORD = "NO_RECORD"

STATUS_AVAILABLE = "AVAILABLE"
STATUS_NO_RECORD = "NO_CONSENT_RECORD"
STATUS_UNAVAILABLE = "UNAVAILABLE"


def _aware(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _view(
    status: str, now: datetime, channels: list[dict], ignored_future: int
) -> dict:
    return {
        "status": status,
        "evaluated_at": now.isoformat(),
        "read_mode": "source.consent_events",
        "fail_closed": True,
        "ignored_future_records": ignored_future,
        "channels": channels,
    }


def unavailable_view(now: datetime) -> dict:
    """Dipakai saat sumber consent tidak bisa dibaca: tidak ada izin yang diberikan."""
    return _view(STATUS_UNAVAILABLE, now, [], 0)


def evaluate_consent(rows: Iterable[Mapping[str, Any]], now: datetime) -> dict:
    now = _aware(now) or datetime.now(timezone.utc)
    latest: dict[tuple[str, str], tuple] = {}
    ignored_future = 0
    purposes = set(BASELINE_PURPOSES)
    channels = set(BASELINE_CHANNELS)
    for row in rows:
        purpose = str(row.get("purpose") or "").upper()
        channel = str(row.get("channel_code") or "").upper()
        captured = _aware(row.get("captured_at"))
        if not purpose or not channel or captured is None:
            continue  # catatan tidak lengkap bukan bukti izin
        if captured > now:
            ignored_future += 1
            continue
        purposes.add(purpose)
        channels.add(channel)
        key = (purpose, channel)
        marker = (captured, str(row.get("source_consent_id") or ""))
        if key not in latest or marker > latest[key][0]:
            latest[key] = (marker, row)

    result: list[dict] = []
    for purpose in sorted(purposes):
        for channel in sorted(channels):
            entry = latest.get((purpose, channel))
            if entry is None:
                result.append(
                    _channel_row(
                        purpose, channel, EFFECTIVE_NO_RECORD, None, None, None
                    )
                )
                continue
            _, row = entry
            state = str(row.get("state") or "").upper()
            expires = _aware(row.get("expires_at"))
            if state == "OPT_OUT":
                effective = EFFECTIVE_OPT_OUT
            elif state == "OPT_IN":
                if expires is None:
                    effective = EFFECTIVE_UNKNOWN
                elif expires <= now:
                    effective = EFFECTIVE_EXPIRED
                else:
                    effective = EFFECTIVE_OPT_IN
            else:
                effective = EFFECTIVE_UNKNOWN
            result.append(
                _channel_row(
                    purpose,
                    channel,
                    effective,
                    state or None,
                    _aware(row.get("captured_at")),
                    expires,
                )
            )

    any_record = bool(latest)
    return _view(
        STATUS_AVAILABLE if any_record else STATUS_NO_RECORD,
        now,
        result,
        ignored_future,
    )


def _channel_row(purpose, channel, effective, latest_state, captured, expires) -> dict:
    return {
        "purpose": purpose,
        "channel_code": channel,
        "effective_state": effective,
        "allows_commercial_contact": effective == EFFECTIVE_OPT_IN,
        "latest_recorded_state": latest_state,
        "captured_at": captured.isoformat() if captured else None,
        "expires_at": expires.isoformat() if expires else None,
    }
