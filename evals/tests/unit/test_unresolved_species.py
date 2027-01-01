"""gelama_bunga: the CV label stays, but its card states nothing until the species is confirmed."""

import csv

import pytest

from apps.main_api.contracts import SpeciesRecord
from apps.main_api.db.repositories import TAXONOMY_STATUS_BY_LABEL, load_taxonomy_csv
from apps.main_api.services import workflow
from apps.main_api.services.embeddings import E5_DIMENSION, E5_MODEL_NAME
from apps.main_api.services.lots import fill_from_reference
from apps.main_api.services.reference_cards import reference_card
from apps.main_api.services.retrieval import VerifiedRetriever
from evals.tests.unit.test_workflow import NILA, TASTE

pytestmark = pytest.mark.unit

# As a database seeded before the change holds it.
STALE = SpeciesRecord("species_gelama_bunga", "gelama_bunga", "Gelama Bunga", "Nibea albiflora", "species",
                      "VERIFIED_TAXONOMY", None)
CLAIM_FIELDS = ("physical_characteristics", "taste", "texture", "processing_methods", "commercial_uses",
                "similar_or_substitute_species", "potential_buyer_segments", "sources")


class _Embedder:
    model_name = E5_MODEL_NAME

    def embed_query(self, _text):
        return [1.0] + [0.0] * (E5_DIMENSION - 1)


class _Store:
    """Holds a verified passage for whichever species is asked for."""

    def search_verified(self, *_args, **_kwargs):
        return [TASTE]


class _SpeciesRepo:
    def get_by_id(self, species_id):
        return {STALE.id: STALE, NILA.id: NILA}[species_id]

    def list_all(self):
        return [STALE, NILA]


class _NoLLM:
    def invoke(self, _prompt):
        raise AssertionError("the card must not be written")


def _assert_closed(card: dict):
    assert card["scientific_name"] is None and card["taxonomy_status"] == "TAXONOMY_REVIEW_REQUIRED"
    assert not any(card[field] for field in CLAIM_FIELDS)
    assert any("Spesies ilmiah belum dipastikan" in item for item in card["limitations"])
    assert "albiflora" not in str(card)


def test_the_generated_card_is_empty_and_never_reaches_the_model():
    out = workflow.workflow_card(STALE.id, prediction_id="p1", knowledge_repo=_Store(), embedder=_Embedder(),
                                 llm=_NoLLM(), species_repo=_SpeciesRepo())
    assert out["error"] is None and out["trace"]["evidence"] == []
    card = out["final_card"].model_dump(mode="json")
    _assert_closed(card)
    # Publishing fills empty fields from the reference notes; not here.
    _assert_closed(fill_from_reference(card, STALE.id))


def test_other_species_still_get_their_evidence():
    assert VerifiedRetriever(_Store(), _Embedder()).card_evidence(NILA.id, "q") == [TASTE]


def test_the_card_without_a_model_key_is_closed_too():
    _assert_closed(reference_card(STALE.id, common_name="Gelama Bunga", scientific_name="Nibea albiflora",
                                  taxonomy_status="VERIFIED_TAXONOMY"))


def test_an_old_taxonomy_file_cannot_bring_the_name_back(tmp_path):
    path = tmp_path / "taxonomy.csv"
    fields = ["raw_folder", "raw_label", "normalized_label", "scientific_name", "common_name_id", "taxonomic_rank",
              "confidence", "source", "notes"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(fields)
        for label in TAXONOMY_STATUS_BY_LABEL:
            writer.writerow([label, label, label, "Nibea albiflora", label, "SPECIES", "medium", "test", ""])
    rows = {row.normalized_label: row for row in load_taxonomy_csv(path)}
    assert len(rows) == 11  # the CV label is still a supported species
    gelama = rows["gelama_bunga"]
    assert (gelama.scientific_name, gelama.taxonomic_rank, gelama.taxonomy_status) == (
        None, "UNRESOLVED", "TAXONOMY_REVIEW_REQUIRED")
    assert rows["nila"].scientific_name == "Nibea albiflora"  # only the unresolved label is overridden
