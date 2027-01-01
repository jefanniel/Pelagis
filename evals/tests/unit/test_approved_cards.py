"""The demo cards: only approved rows carry a source, and the rest says it has none."""

from pathlib import Path

import pytest

from apps.main_api.services.approved_cards import APPROVED, SOURCES
from apps.main_api.services.generation import KnowledgeCard
from apps.main_api.services.reference_cards import (
    REFERENCE,
    SAMPLE_CARD_LIMITATION,
    fill_from_reference,
    reference_card,
    unsourced_substitutes,
)

pytestmark = pytest.mark.unit

ROWS = {
    "tenggiri": "TG1 TG2 TG3 TG5 TG8 TG10 TG12",
    "tuna": "TN1 TN2 TN4 TN5 TN6 TN7 TN9 TN11 TN12",
    "kembung": "KB1 KB3",
    "bandeng": "BD1 BD2 BD4 BD5 BD6 BD7 BD8 BD9",
    "gulamah": "GL1 GL2 GL4 GL6 GL7 GL8",
    "kuniran": "KN1 KN2 KN5 KN6",
    "mujair": "MJ2",
    "senangin": "SN1 SN2 SN3 SN6 SN7 SN8",
    "nila": "NL1 NL2 NL3 NL4 NL6 NL7 NL8",
}


def test_exactly_the_approved_rows_are_used():
    assert {label: sorted(c.row for c in claims) for label, claims in APPROVED.items()} \
        == {label: sorted(rows.split()) for label, rows in ROWS.items()}


def test_the_review_record_lists_every_claim_as_shown():
    record = (Path(__file__).parents[3] / "docs" / "card-review.md").read_text(encoding="utf-8")
    for claims in APPROVED.values():
        for c in claims:
            assert f"| {c.row} |" in record and c.text in record and SOURCES[c.source_id][3] in record, c.row


@pytest.mark.parametrize("label", REFERENCE)
def test_every_field_is_sourced_or_known_to_have_no_source(label):
    card = reference_card(label)
    KnowledgeCard.model_validate(card)
    listed = {source["source_id"] for source in card["sources"]}
    assert listed == {sid for ids in card["field_sources"].values() for sid in ids}
    for c in APPROVED.get(label, ()):
        assert c.text in card[c.field] and c.source_id in card["field_sources"][c.field]
    for field, items in card["uncited_items"].items():
        assert field in card["field_sources"] and set(items) < set(card[field])


def test_kembung_is_about_one_species_and_warns_that_the_name_covers_more():
    from apps.main_api.db.repositories import TAXONOMY_STATUS_BY_LABEL

    card = reference_card("kembung")
    assert "kanagurta" not in str(card)
    assert card["field_sources"] == {"physical_characteristics": ["fishbase_rastrelliger_faughni"]}
    assert TAXONOMY_STATUS_BY_LABEL["kembung"] == TAXONOMY_STATUS_BY_LABEL["tenggiri"]


def test_gembolo_stays_uncited():
    card = reference_card("gembolo")
    assert card["sources"] == [] and card["field_sources"] == {} and card["limitations"] == [SAMPLE_CARD_LIMITATION]


def test_the_toxin_warning_is_its_own_field():
    card = reference_card("tenggiri")
    assert "ciguatoxin" in card["safety_warnings"][0]
    assert "racun" not in " ".join(card["processing_methods"]).casefold()


def test_the_oiliness_note_is_gone():
    assert "tidak terlalu berminyak" not in str(reference_card("tenggiri")) + str(REFERENCE)


def test_kembung_is_the_uncited_substitute_next_to_the_sourced_list():
    assert unsourced_substitutes(reference_card("tenggiri")) == ["Kembung"]


GENERATED = {"taste": "Gurih.", "sources": [{"source_id": "s"}], "field_sources": {"taste": ["s"]}, "limitations": []}


def test_a_generated_card_keeps_its_claims_and_takes_approved_ones_for_the_gaps():
    card = fill_from_reference(GENERATED, "species_tenggiri")
    assert card["taste"] == "Gurih." and card["field_sources"]["taste"] == ["s"]
    assert card["field_sources"]["texture"] == ["sfm_spanish_mackerel"]
    assert "ciguatoxin" in card["safety_warnings"][0]
    assert {s["source_id"] for s in card["sources"]} == {sid for ids in card["field_sources"].values() for sid in ids}
    assert GENERATED["field_sources"] == {"taste": ["s"]}  # the stored card is not changed


def test_a_card_from_before_field_sources_gets_notes_only():
    old = {"taste": "Gurih.", "sources": [{"source_id": "s"}], "limitations": []}
    card = fill_from_reference(old, "species_tenggiri")
    assert card["sources"] == old["sources"] and "field_sources" not in card
    assert card["texture"] == REFERENCE["tenggiri"][2] and unsourced_substitutes(card) == ["Kembung"]
