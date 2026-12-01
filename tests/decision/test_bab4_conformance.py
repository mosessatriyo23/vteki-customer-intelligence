"""
test_bab4_conformance.py — Kelayakan aksi sesuai Requirement Bab 4 (Katalog Aksi).

Atas arahan mentor (Kak Gio, 29 Nov 2026: "Sesuaikan saja dengan bab 4"), empat penyimpangan
yang sebelumnya disengaja (target_definitions v1.4 §3.2) dikembalikan ke Bab 4:

  1. RETENTION_OUTREACH     : Churn Risk HIGH saja (VERY_HIGH tidak termasuk).
  2. EDUCATION              : hanya lifecycle NEW (OCCASIONAL tidak lagi).
  3. RENEWAL_REMINDER       : butuh Propensity Renew tinggi (>= 0.6), selain sisa <= 15 hari.
  4. RELATIONSHIP_MANAGER_CONTACT : PLATINUM dengan Churn HIGH/VERY_HIGH ATAU keluhan aktif.

  5. WIN_BACK_OFFER         : mengikuti jendela lifecycle Bab 1 (DORMANT = recency 181-365), BUKAN
                              "91-180 hari" yang tertulis di contoh Bab 4. Keputusan (mentor, 30 Nov):
                              ikuti kode pihak lain; klasifikasi lifecycle milik Moses (snapshot.py)
                              memakai Bab 1 (DORMANT > 180 hari, AT_RISK 91-180).

Konsekuensi yang diterima mentor: pelanggan GOLD berisiko VERY_HIGH dan pelanggan OCCASIONAL
tidak mendapat aksi segmen; pengingat renewal baru menyala bila propensity_renew tersedia.

Jalankan: python -m pytest tests/decision/test_bab4_conformance.py -v
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from services.data.segmentation.snapshot import lifecycle as classify_lifecycle
from services.decision.nba.engine import EligibilityProfile
from services.decision.nba.evaluator import check_business_eligibility
from services.decision.policy.suppression import (
    UNRESOLVED_COMPLAINT_STATUSES,
    ComplaintStatus,
    ComplaintTicket,
    has_unresolved_complaint,
)
from tests.decision.test_phase4_hardening import CID, NOW, _decide, _scores


def _elig(days: int = 100, active: bool = False) -> EligibilityProfile:
    return EligibilityProfile(CID, 400, days, active, [], False, 3)


def _ticket(status: ComplaintStatus, customer: str = CID) -> ComplaintTicket:
    return ComplaintTicket("T-1", customer, status, "MILD", NOW - timedelta(days=1))


# --------------------------------------------------------------------------- 1. RETENTION
class TestRetentionHighOnly:
    @pytest.mark.parametrize("band,ok", [("HIGH", True), ("VERY_HIGH", False)])
    def test_band_boundary(self, band, ok):
        scores = _scores(
            lifecycle_stage="AT_RISK", clv_tier="GOLD", churn_risk_band=band
        )
        result = check_business_eligibility("RETENTION_OUTREACH", scores, _elig())
        assert (result is None) is ok

    def test_gold_very_high_gets_no_segment_action(self):
        scores = _scores(
            lifecycle_stage="AT_RISK",
            clv_tier="GOLD",
            churn_risk_band="VERY_HIGH",
            churn_score=0.9,
        )
        record = _decide(scores, eligibility=_elig())
        assert record.selected_action_id == "NO_ACTION"

    def test_platinum_very_high_is_still_served_by_rm_contact(self):
        scores = _scores(
            lifecycle_stage="AT_RISK",
            clv_tier="PLATINUM",
            churn_risk_band="VERY_HIGH",
            churn_score=0.9,
        )
        assert (
            _decide(scores, eligibility=_elig()).selected_action_id
            == "RELATIONSHIP_MANAGER_CONTACT"
        )

    def test_high_risk_gold_is_served_by_retention(self):
        scores = _scores(
            lifecycle_stage="AT_RISK", clv_tier="GOLD", churn_risk_band="HIGH"
        )
        assert (
            _decide(scores, eligibility=_elig()).selected_action_id
            == "RETENTION_OUTREACH"
        )


# --------------------------------------------------------------------------- 2. EDUCATION
class TestEducationNewOnly:
    @pytest.mark.parametrize(
        "stage,ok",
        [
            ("NEW", True),
            ("OCCASIONAL", False),
            ("ACTIVE", False),
            ("LOYAL", False),
            ("AT_RISK", False),
            ("DORMANT", False),
            ("NEVER_TRANSACTED", False),
        ],
    )
    def test_only_new_is_eligible(self, stage, ok):
        scores = _scores(lifecycle_stage=stage, churn_risk_band="LOW", churn_score=0.1)
        result = check_business_eligibility("EDUCATION", scores, _elig())
        assert (result is None) is ok

    def test_occasional_low_risk_gets_no_action(self):
        scores = _scores(
            lifecycle_stage="OCCASIONAL",
            clv_tier="SILVER",
            churn_risk_band="LOW",
            churn_score=0.1,
        )
        assert _decide(scores, eligibility=_elig()).selected_action_id == "NO_ACTION"


# --------------------------------------------------------------------------- 3. RENEWAL
class TestRenewalNeedsHighPropensity:
    @pytest.mark.parametrize("p,ok", [(0.59, False), (0.6, True), (0.9, True)])
    def test_propensity_boundary(self, p, ok):
        scores = _scores(lifecycle_stage="ACTIVE", propensity_renew=p)
        result = check_business_eligibility(
            "RENEWAL_REMINDER", scores, _elig(days=10, active=True)
        )
        assert (result is None) is ok

    @pytest.mark.parametrize("days,ok", [(15, True), (16, False)])
    def test_membership_window_still_applies(self, days, ok):
        scores = _scores(lifecycle_stage="ACTIVE", propensity_renew=0.8)
        result = check_business_eligibility(
            "RENEWAL_REMINDER", scores, _elig(days=days, active=True)
        )
        assert (result is None) is ok

    def test_low_propensity_does_not_trigger_a_reminder(self):
        scores = _scores(
            lifecycle_stage="CHURNED",
            clv_tier="GOLD",
            churn_risk_band="MEDIUM",
            churn_score=0.4,
            propensity_renew=0.1,
        )
        record = _decide(scores, eligibility=_elig(days=10, active=True))
        assert record.selected_action_id == "NO_ACTION"


# --------------------------------------------------------------------------- 4. RM + keluhan
class TestRmContactComplaintTrigger:
    @pytest.mark.parametrize(
        "status",
        [ComplaintStatus.OPEN_MILD, ComplaintStatus.IN_PROGRESS],
    )
    def test_platinum_with_unresolved_complaint_is_eligible_even_at_medium_risk(
        self, status
    ):
        scores = _scores(clv_tier="PLATINUM", churn_risk_band="MEDIUM", churn_score=0.4)
        record = _decide(
            scores, eligibility=_elig(), complaint_tickets=[_ticket(status)]
        )
        assert record.selected_action_id == "RELATIONSHIP_MANAGER_CONTACT"

    def test_platinum_medium_without_complaint_is_not_eligible(self):
        scores = _scores(clv_tier="PLATINUM", churn_risk_band="MEDIUM", churn_score=0.4)
        result = check_business_eligibility(
            "RELATIONSHIP_MANAGER_CONTACT", scores, _elig(), has_active_complaint=False
        )
        assert result is not None

    def test_complaint_does_not_make_a_non_platinum_customer_eligible(self):
        scores = _scores(clv_tier="GOLD", churn_risk_band="MEDIUM", churn_score=0.4)
        result = check_business_eligibility(
            "RELATIONSHIP_MANAGER_CONTACT", scores, _elig(), has_active_complaint=True
        )
        assert result is not None

    def test_resolved_or_closed_tickets_do_not_trigger(self):
        scores = _scores(clv_tier="PLATINUM", churn_risk_band="MEDIUM", churn_score=0.4)
        for status in (ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED):
            record = _decide(
                scores, eligibility=_elig(), complaint_tickets=[_ticket(status)]
            )
            assert record.selected_action_id != "RELATIONSHIP_MANAGER_CONTACT"

    def test_other_customers_ticket_is_ignored(self):
        scores = _scores(clv_tier="PLATINUM", churn_risk_band="MEDIUM", churn_score=0.4)
        tickets = [_ticket(ComplaintStatus.OPEN_MILD, customer="ORANG-LAIN")]
        record = _decide(scores, eligibility=_elig(), complaint_tickets=tickets)
        assert record.selected_action_id != "RELATIONSHIP_MANAGER_CONTACT"

    def test_severe_complaint_still_goes_to_complaint_resolution_first(self):
        scores = _scores(clv_tier="PLATINUM", churn_risk_band="HIGH")
        record = _decide(
            scores,
            eligibility=_elig(),
            complaint_tickets=[_ticket(ComplaintStatus.OPEN_SEVERE)],
        )
        assert record.selected_action_id == "COMPLAINT_RESOLUTION"


# --------------------------------------------------------------------------- definisi bersama
class TestSharedComplaintDefinition:
    def test_unresolved_statuses_are_exactly_the_three_open_ones(self):
        assert UNRESOLVED_COMPLAINT_STATUSES == {
            ComplaintStatus.OPEN_SEVERE,
            ComplaintStatus.OPEN_MILD,
            ComplaintStatus.IN_PROGRESS,
        }

    def test_none_source_means_no_complaint_not_a_guess(self):
        assert has_unresolved_complaint(CID, None) is False
        assert has_unresolved_complaint(CID, []) is False

    def test_rm_trigger_and_context_factor_use_the_same_definition(self):
        from services.decision.nba.context_factors import compute_context_factors

        for status in ComplaintStatus:
            tickets = [_ticket(status)]
            flagged = bool(
                compute_context_factors(
                    customer_ref=CID, eligibility=None, complaint_tickets=tickets
                )
            )
            assert flagged == has_unresolved_complaint(CID, tickets), status


# --------------------------------------------------------------------------- 5. WIN_BACK
class TestWinBackFollowsBab1LifecycleWindow:
    """WIN_BACK_OFFER hanya untuk DORMANT sesuai klasifikator lifecycle Moses (Bab 1)."""

    @staticmethod
    def _stage(recency: int) -> str:
        return classify_lifecycle(
            400,  # tenure
            recency,
            0,  # count60
            0,  # count90
            0,  # revenue90
            False,  # reactivated
            None,  # membership_expired_days
            lifetime_count=5,
        )

    @pytest.mark.parametrize("recency", [91, 120, 180])
    def test_recency_91_to_180_is_at_risk_and_gets_no_win_back(self, recency):
        stage = self._stage(recency)
        assert stage == "AT_RISK"  # klasifikator Moses: 91-180 = AT_RISK (Bab 1)
        scores = _scores(lifecycle_stage=stage, clv_tier="GOLD")
        assert check_business_eligibility("WIN_BACK_OFFER", scores, _elig()) is not None

    @pytest.mark.parametrize("recency", [181, 200, 365])
    def test_recency_181_to_365_is_dormant_and_gets_win_back(self, recency):
        stage = self._stage(recency)
        assert stage == "DORMANT"  # klasifikator Moses: 181-365 = DORMANT (Bab 1)
        scores = _scores(lifecycle_stage=stage, clv_tier="GOLD")
        assert check_business_eligibility("WIN_BACK_OFFER", scores, _elig()) is None

    def test_boundary_180_vs_181_flips_both_sides_together(self):
        at_risk, dormant = self._stage(180), self._stage(181)
        assert (at_risk, dormant) == ("AT_RISK", "DORMANT")
        assert (
            check_business_eligibility(
                "WIN_BACK_OFFER",
                _scores(lifecycle_stage=at_risk, clv_tier="GOLD"),
                _elig(),
            )
            is not None
        )
        assert (
            check_business_eligibility(
                "WIN_BACK_OFFER",
                _scores(lifecycle_stage=dormant, clv_tier="GOLD"),
                _elig(),
            )
            is None
        )

    def test_dormant_still_needs_valuable_clv_and_no_active_offer(self):
        base = _scores(lifecycle_stage="DORMANT", clv_tier="GOLD")
        assert check_business_eligibility("WIN_BACK_OFFER", base, _elig()) is None
        silver = _scores(lifecycle_stage="DORMANT", clv_tier="SILVER")
        assert check_business_eligibility("WIN_BACK_OFFER", silver, _elig()) is not None
        active_offer = EligibilityProfile(
            CID, 400, 100, False, [], True, 3
        )  # has_active_win_back_offer
        assert (
            check_business_eligibility("WIN_BACK_OFFER", base, active_offer) is not None
        )
