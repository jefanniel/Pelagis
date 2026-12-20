"""Proposal reasons state facts from the tools, not quality or freshness judgements."""

import pytest

from apps.main_api.agent.reasons import unsupported_claims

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
