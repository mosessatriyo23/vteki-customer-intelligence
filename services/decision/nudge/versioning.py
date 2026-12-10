"""Validasi body versi pesan campaign (fungsi murni, tanpa database).

Dipakai dua kali: saat versi dibuat/diedit (API) dan saat campaign dijalankan
(pipeline), agar pesan yang lolos di awal tetap diperiksa ulang sebelum dikirim.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from services.decision.nudge.generator import discount_cap_for_action
from services.decision.nudge.safety import ESCALATION_CODE, scan_message

MIN_BODY_LENGTH = 5
MAX_BODY_LENGTH = 1000
# Kurung kurawal dilarang agar teks manual tidak bisa menyisipkan placeholder template.
_FORBIDDEN = re.compile(r"[\x00-\x1f\x7f{}]")


@dataclass(frozen=True)
class BodyCheck:
    ok: bool
    reason: str
    rule_ids: tuple[str, ...] = ()
    escalation: Optional[str] = None


def check_message_body(body: str, action_id: Optional[str]) -> BodyCheck:
    """Periksa body: panjang, karakter terlarang, lalu Safety Scanner dengan pagu aksi."""
    text = (body or "").strip()
    if not MIN_BODY_LENGTH <= len(text) <= MAX_BODY_LENGTH:
        return BodyCheck(False, "BODY_LENGTH_INVALID")
    if _FORBIDDEN.search(text):
        return BodyCheck(False, "BODY_CONTAINS_FORBIDDEN_CHARACTERS")
    scan = scan_message(text, max_discount_percent=discount_cap_for_action(action_id))
    if not scan.is_safe:
        return BodyCheck(
            False,
            "MESSAGE_BLOCKED_BY_GUARDRAIL",
            tuple(scan.rule_ids),
            ESCALATION_CODE if scan.requires_escalation else None,
        )
    return BodyCheck(True, "OK")
