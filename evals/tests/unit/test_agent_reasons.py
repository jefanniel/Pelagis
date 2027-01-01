"""Proposal reasons state facts from the tools, not quality or freshness judgements."""

import pytest

from apps.main_api.agent.reasons import unsupported_claims
from evals.tests.unit.test_agent_runner import repo  # noqa: F401

pytestmark = pytest.mark.unit

NO_LANDING = {"lot": {"quantity_kg": "20", "landed_at": None}}
LANDED = {"lot": {"quantity_kg": "20", "landed_at": "2026-12-19T01:00:00+00:00"}}

# Every reason a model wrote in the test runs of 2026-12-19 and 2026-12-20 whose text was still on record.
PAST_REASONS = (
    ("Harga penawaran kompetitif Rp67.000 per kg untuk lot 25 kg sesuai dengan rentang pasar dan batas anggaran.", False),
    ("Harga awal bersaing dan sesuai anggaran, di bawah batas maksimum Rp85.000", False),
    ("Harga penawaran saat ini di Rp66.000/kg. Usulan ini Rp67.000/kg, total Rp1.675.000, masih di bawah anggaran "
     "dan rata-rata pasar. Menunggu persetujuan Anda.", False),
    ("Harga awal Rp66.000/kg. Usulan ini Rp67.000/kg, total Rp2.010.000, di bawah anggaran dan rata-rata pasar. "
     "Menunggu persetujuan Anda.", False),
    ("Harga penawaran awal Rp65.000 per kg di bawah median pasar Rp72.000 dan di bawah batas maksimal Rp85.000. "
     "Total Rp1.300.000 untuk 20 kg.", False),
    ("Menaikkan penawaran menjadi Rp69.000 per kg untuk merebut kembali lot ini, masih di bawah median pasar "
     "Rp72.000 dan batas Rp85.000. Total Rp1.725.000 untuk 25 kg.", False),
    ("Harga penawaran kompetitif di bawah median pasar untuk 25 kg tenggiri", False),
    ("Lot tenggiri 20 kg ukuran L di PPI Muara Angke dengan harga awal Rp64.000 per kg (total Rp1.280.000), di bawah "
     "median pasar dan sesuai anggaran.", False),
    ("Lot tenggiri 15 kg ukuran S di PPI Muara Angke dengan harga awal Rp60.000 per kg (total Rp900.000), di bawah "
     "median pasar dan sesuai anggaran.", False),
    ("Lot ikan tenggiri 20 kg di PPI Muara Angke ini kualitas baik dan harganya di bawah median pasar, cocok untuk "
     "memenuhi kekurangan target. Total penawaran Rp1.320.000.", True),
    ("Lot ikan tenggiri 25 kg di PPI Karangsong ini ukuran sedang, harga di bawah median pasar dan masih dalam batas "
     "anggaran. Total penawaran Rp1.675.000.", False),
)


@pytest.mark.parametrize("reason", [
    "Kualitas baik dan harga di bawah median.",
    "Ikan segar, harga Rp60.000 per kg.",
    "Kesegaran terjaga, total Rp1.200.000.",
    "Tenggiri bermutu tinggi, cocok untuk bakso.",
    "Kondisi ikan bagus.",
    "Ikannya masih bagus dan murah.",
    "Lot premium dengan harga awal rendah.",
    "Lot terbaik untuk target Anda.",
    "Fresh dari laut.",
    "Belum ada bid lain dan kualitas baik.",  # the "belum ada" is about bids, not the claim
    "Kualitas baik belum ada bid lain.",
    "Kualitas tidak diketahui tetapi ikannya bagus.",
])
@pytest.mark.parametrize("evidence", [NO_LANDING, LANDED, {}, None])
def test_a_quality_or_freshness_judgement_is_flagged(reason, evidence):
    # No field records quality, and a landing time is a time, not a grade of freshness.
    assert unsupported_claims(reason, evidence)


def test_a_landing_claim_needs_a_landing_time_in_the_evidence():
    reason = "Didaratkan 2 jam lalu, harga awal Rp60.000 per kg."
    assert unsupported_claims(reason, LANDED) == []
    assert unsupported_claims(reason, NO_LANDING) and unsupported_claims(reason, {})


@pytest.mark.parametrize("reason", [
    "Harga terbaik saat ini Rp66.000 per kg, 12 bid dalam 2 jam.",
    "Harganya bagus: Rp8.000 di bawah median.",
    "Harga awal Rp60.000 per kg, lebih baik dari median Rp72.000.",
    "Lot 30 kg ini memenuhi sisa target dengan baik.",
    "Belum ada data kesegaran, harga awal Rp60.000 per kg.",
    "Lelang selesai dalam 40 menit, belum ada bid lain.",
    "Harga di bawah median. Waktu pendaratan tidak tercatat.",
    "Kesegaran belum diketahui, harga awal Rp60.000 per kg.",
])
def test_price_facts_and_honest_unknowns_pass(reason):
    assert unsupported_claims(reason, NO_LANDING) == []


def test_one_of_the_eleven_past_reasons_would_have_failed():
    flagged = [bool(unsupported_claims(reason, NO_LANDING)) for reason, _ in PAST_REASONS]
    assert flagged == [expected for _, expected in PAST_REASONS]
    assert (len(flagged), sum(flagged)) == (11, 1)


# --- numbers: a comparison with the median, starting price, cap or highest bid must be true ---

PRICED = {"benchmark": {"source": "pelagis_winning_prices", "median_per_kg": "72000.00"},
          "lot": {"quantity_kg": "20", "landed_at": None, "starting_price_per_kg": "60000.00",
                  "highest_per_kg": "72000.00"},
          "mandate": {"max_price_per_kg": "85000.00"}}


def test_a_price_called_below_a_higher_median_is_flagged():
    reason = ("Lot 20 kg, harga tertinggi saat ini Rp72.000/kg. Harga usulan Rp72.500/kg (total Rp1.450.000 "
              "untuk 20 kg) berada di atas harga tertinggi dan di bawah median Rp72.000/kg.")
    assert unsupported_claims(reason, PRICED, price_per_kg="72500") == [
        "price: Rp72.500 di bawah median Rp72.000"]


@pytest.mark.parametrize("reason,claim", [
    # "di bawah" spans "batas ... dan median": both are compared.
    ("Usulan Rp72.500/kg = Rp1.450.000, di atas penawaran tertinggi, masih di bawah batas Rp85.000/kg dan median "
     "30 hari Rp72.000/kg (p75 Rp73.000/kg).", "price: Rp72.500 di bawah median Rp72.000"),
    ("Usulan Rp70.000/kg lebih murah dari harga awal.", "price: Rp70.000 lebih murah harga awal Rp60.000"),
    ("Usulan Rp73.000/kg sama dengan median.", "price: Rp73.000 sama dengan median Rp72.000"),
    ("Rp72.000/kg, di atas penawaran tertinggi.", "price: Rp72.000 di atas penawaran tertinggi Rp72.000"),
    ("Harga Rp86.000/kg masih di bawah batas harga.", "price: Rp86.000 di bawah batas Rp85.000"),
])
def test_wrong_comparisons_are_flagged(reason, claim):
    assert claim in unsupported_claims(reason, PRICED, price_per_kg="73000")


@pytest.mark.parametrize("reason", [
    "Lot 20 kg, harga awal Rp60.000/kg. Harga usulan Rp70.000/kg, di atas harga awal dan di bawah median "
    "Rp72.000/kg. Total lot Rp1.400.000, masih dalam sisa anggaran dan batas Rp85.000/kg.",
    # The subject is the other lot's price, not the proposal.
    "Lot lain sudah di Rp86.000/kg, di atas batas Rp85.000/kg. Usulan Rp70.000/kg untuk lot ini.",
    # The starting price is the subject of its own comparison.
    "Harga awal Rp60.000/kg, di bawah median. Usulan Rp70.000/kg.",
    # No number before the comparison: the proposal is the subject.
    "Penawaran tertinggi Rp72.000/kg dan usulan ini di atas penawaran tertinggi, di bawah batas.",
    "Usulan Rp72.000/kg sama dengan median, tidak di atas batas.",
    "Usulan 70 ribu per kg, di bawah median 72 ribu.",
])
def test_true_comparisons_pass(reason):
    price = "73000" if "di atas penawaran tertinggi, di bawah" in reason else (
        "72000" if "sama dengan median" in reason else "70000")
    assert unsupported_claims(reason, PRICED, price_per_kg=price) == []


def test_a_comparison_without_the_number_in_the_evidence_is_not_judged():
    no_median = {**PRICED, "benchmark": {"source": "lot_prices", "insufficient_data": True}}
    assert unsupported_claims("Usulan Rp90.000/kg di bawah median.", no_median, price_per_kg="90000") == []
    # Stored proposals from before the cap was recorded: the cap comparison is skipped.
    old = {k: v for k, v in PRICED.items() if k != "mandate"}
    assert unsupported_claims("Usulan Rp90.000/kg di bawah batas.", old, price_per_kg="90000") == []


def test_propose_bid_refuses_a_wrong_comparison_and_takes_the_rewrite(repo):  # noqa: F811
    from datetime import datetime, timezone

    from apps.main_api.agent.runner import run_event
    from evals.tests.unit.test_agent_runner import SETTINGS, ScriptedLLM, _event, call, reply

    llm = ScriptedLLM([
        reply(call("propose_bid", {"lot_id": "a", "price_per_kg": 70000,
                                   "reason": "Usulan Rp70.000/kg, di bawah penawaran tertinggi."})),
        reply(call("propose_bid", {"lot_id": "a", "price_per_kg": 70000,
                                   "reason": "Usulan Rp70.000/kg, di atas penawaran tertinggi Rp66.000/kg."})),
        reply(call("finish_turn", {"action": "proposed", "message_to_user": "Ada 1 usulan.",
                                   "wait_reason": "Lot lain di atas median."})),
    ])
    outcome = run_event(repo, SETTINGS, _event(repo), lambda run_id: (llm, {"provider": "eval", "model": "s"}),
                        now=lambda: datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc))
    codes = [s.rejection_code for s in repo.steps([outcome.run_id])[outcome.run_id] if s.rejection_code]
    assert codes == ["UNSUPPORTED_CLAIM"]
    [proposal] = repo.proposals("m1")
    assert proposal.evidence["mandate"]["max_price_per_kg"] == "85000.00"
