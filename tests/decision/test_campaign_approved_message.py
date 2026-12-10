"""Item #4 di level pipeline: hanya body versi yang disetujui manusia yang dikirim.

Data pelanggan 100% sintetis dan berasal dari helper test pipeline yang ada.
"""

from services.decision.campaign.pipeline import (
    SKIP_DRAFT_NOT_SAFE,
    SKIP_MESSAGE_NOT_APPROVED_FOR_MEMBER,
    ApprovedMessage,
    run_campaign,
)
from services.decision.simulator.channel_sim import ChannelSimulator
from tests.decision.test_campaign_pipeline import CAMPAIGN, SENT_AT, make_member

APPROVED_BODY = "Halo, penawaran khusus untuk Anda di cabang kami."


def _approved(**overrides):
    values = {
        "version_id": 7,
        "body": APPROVED_BODY,
        "channel": "email_sim",
        "approved_by": "approver-7",
    }
    return ApprovedMessage(**(values | overrides))


def _run(members, approved):
    return run_campaign(
        campaign=CAMPAIGN,
        audience=members,
        correlation_id="corr-approved-message-1",
        sent_at=SENT_AT,
        approved_message=approved,
    )


def test_only_the_approved_body_is_sent(monkeypatch):
    bodies: list[str] = []
    original = ChannelSimulator.send

    def spy(self, draft, **kwargs):
        bodies.append(draft.body)
        return original(self, draft, **kwargs)

    monkeypatch.setattr(ChannelSimulator, "send", spy)
    result = _run([make_member(f"G-{i:03d}") for i in range(30)], _approved())
    assert result.sent_count > 0
    assert bodies and set(bodies) == {APPROVED_BODY}
    assert result.message_version_id == 7
    assert result.to_job_result()["message_version_id"] == 7
    sent = [d for d in result.deliveries if d["exposure_recorded"]]
    assert all(d["approved_by"] == "approver-7" for d in sent)


def test_version_scoped_to_one_customer_skips_others():
    members = [make_member("G-A"), make_member("G-B")]
    result = _run(members, _approved(target_customer_ref="G-A"))
    skipped = {row["customer_id"]: row["reason"] for row in result.skipped}
    assert skipped.get("G-B") == SKIP_MESSAGE_NOT_APPROVED_FOR_MEMBER


def test_version_locked_to_other_action_sends_nothing():
    result = _run(
        [make_member(f"G-{i:03d}") for i in range(5)],
        _approved(action_id="ACTION_NOT_IN_AUDIENCE"),
    )
    assert result.sent_count == 0
    reasons = {row["reason"] for row in result.skipped}
    assert SKIP_MESSAGE_NOT_APPROVED_FOR_MEMBER in reasons


def test_unsafe_approved_body_is_rechecked_and_not_sent():
    unsafe = (
        "Produk ini terbukti secara klinis dapat menyembuhkan semua penyakit kulit."
    )
    result = _run([make_member(f"G-{i:03d}") for i in range(5)], _approved(body=unsafe))
    assert result.sent_count == 0
    assert SKIP_DRAFT_NOT_SAFE in {row["reason"] for row in result.skipped}
