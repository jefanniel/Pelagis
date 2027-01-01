"""Iteration-2 writer-critic workflow and claim verifier (no model, no network)."""

import json
from dataclasses import replace

from apps.main_api.contracts import RetrievedChunk, SpeciesRecord
from apps.main_api.services import claim_verifier, workflow

NILA = SpeciesRecord("species_nila", "nila", "Nila", "Oreochromis niloticus", "species", "VERIFIED_TAXONOMY", None)
TASTE = RetrievedChunk(
    chunk_id="chunk_nila_taste_001", species_id="species_nila", source_id="fao_en_niletilapia",
    source_type="species_fact_sheet", category="taste_texture", content="Nile tilapia fillets have a mild flavour.",
    distance=0.1, chunk_verification_status="verified", source_verification_status="verified",
    source_title="FAO", source_publisher="FAO", source_url="https://fao.org", source_reviewed_at=None,
)
PHYSICAL = replace(TASTE, chunk_id="chunk_nila_physical_001", category="physical_characteristics",
                   content="Nile tilapia reaches 60 cm SL and 4.3 kg.")
EVIDENCE = [TASTE, PHYSICAL]


class _Script:
    """Writer and verifier replies in order; records every prompt."""

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return json.dumps(reply) if isinstance(reply, dict) else reply


def _writer(*claims):
    return {"claims": [{"field": f, "chunk_ids": ids, "text": t} for f, ids, t in claims]}


def _verdicts(*labels):
    return {"verdicts": [{"id": i, "reason": "x", "label": lab} for i, lab in enumerate(labels)]}


def test_only_supported_claims_reach_the_card():
    llm = _Script(
        _writer(("taste", ["chunk_nila_taste_001"], "Nile tilapia fillets taste mild."),
                ("physical_characteristics", ["chunk_nila_physical_001"], "Panjang baku mencapai 60 cm.")),
        _verdicts("supported", "inferred"),
    )
    out = workflow.generate(NILA, EVIDENCE, llm)
    card = workflow.assemble(NILA, EVIDENCE, out["result"])
    assert card.taste == "Nile tilapia fillets taste mild."
    assert card.physical_characteristics is None  # "inferred" never reaches a card
    assert out["llm_calls"] == 2 and not out["revised"]


def test_numbers_missing_from_the_cited_chunk_are_rejected_without_the_llm():
    claims = [claim_verifier.Claim(0, "physical_characteristics", "Panjang baku mencapai 80 cm.", ["chunk_nila_physical_001"])]
    llm = _Script()  # would fail if called
    res = claim_verifier.verify(claims, EVIDENCE, llm)
    assert res.claims[0].label == "unsupported" and res.claims[0].stage == "deterministic" and not llm.prompts


def test_a_citation_from_another_category_is_rejected():
    claims = [claim_verifier.Claim(0, "taste", "Mild flavour.", ["chunk_nila_physical_001"])]
    res = claim_verifier.verify(claims, EVIDENCE, _Script())
    assert res.claims[0].label == "unsupported"


def test_verifier_outage_is_fail_closed_and_reported():
    claims = [claim_verifier.Claim(0, "taste", "Nile tilapia fillets taste mild.", ["chunk_nila_taste_001"])]
    res = claim_verifier.verify(claims, EVIDENCE, _Script(TimeoutError(), TimeoutError()))
    assert res.claims[0].label == "unsupported" and res.llm_error == "TimeoutError" and res.llm_calls == 2


def test_revision_happens_at_most_once():
    llm = _Script(
        _writer(("taste", ["chunk_nila_taste_001"], "Tebakan pertama."),
                ("taste", ["chunk_nila_taste_001"], "Tebakan kedua.")),
        _verdicts("unsupported", "unsupported"),
        _writer(("taste", ["chunk_nila_taste_001"], "Nile tilapia fillets taste mild.")),
        _verdicts("supported"),
    )
    out = workflow.generate(NILA, EVIDENCE, llm)
    assert out["revised"] and out["llm_calls"] == 4 and not llm.replies
    assert [c.text for c in out["result"].supported()] == ["Nile tilapia fillets taste mild."]


def test_writer_prompt_requires_english_and_keeping_scope():
    assert "in everyday Indonesian" in workflow.WRITER_PROMPT and "scope" in workflow.WRITER_PROMPT


def test_prose_fields_are_split_into_sentences():
    assert claim_verifier.split_field("physical_characteristics", "Body compressed. Length 60 cm.") == ["Body compressed.", "Length 60 cm."]
    assert claim_verifier.split_field("commercial_uses", ["Fresh", " ", "Frozen"]) == ["Fresh", "Frozen"]


def test_abbreviated_binomial_and_family_adjective_in_evidence_count_as_named():
    chunk = replace(TASTE, chunk_id="chunk_tenggiri_processing_001", category="processing_methods",
                    content="S. commerson is a large pelagic scombrid, commonly made into fish balls.")
    claims = [claim_verifier.Claim(0, "processing_methods", "Scomberomorus commerson (Scombridae) is made into fish balls.",
                                   [chunk.chunk_id])]
    res = claim_verifier.verify(claims, [chunk], _Script(_verdicts("supported")), known_binomials=("Scomberomorus commerson",))
    assert res.claims[0].label == "supported"
    other = [claim_verifier.Claim(0, "processing_methods", "Scomberomorus guttatus is made into fish balls.", [chunk.chunk_id])]
    res = claim_verifier.verify(other, [chunk], _Script(), known_binomials=("Scomberomorus guttatus",))
    assert res.claims[0].label == "unsupported" and res.claims[0].stage == "deterministic"


def test_a_toxin_gets_its_own_field_and_each_field_names_its_source():
    toxin = replace(PHYSICAL, chunk_id="chunk_nila_processing_001", source_id="fishbase_x", category="processing_methods",
                    content="A toxin has been found in the flesh.")
    evidence = [TASTE, toxin]
    llm = _Script(
        _writer(("taste", ["chunk_nila_taste_001"], "Rasa filetnya ringan."),
                ("safety_warnings", ["chunk_nila_processing_001"], "Racun pernah ditemukan pada dagingnya."),
                ("taste_texture", ["chunk_nila_taste_001"], "Ringan.")),
        _verdicts("supported", "supported"),
    )
    card = workflow.assemble(NILA, evidence, workflow.generate(NILA, evidence, llm)["result"])
    assert card.safety_warnings == ["Racun pernah ditemukan pada dagingnya."] and card.processing_methods == []
    assert card.field_sources == {"taste": ["fao_en_niletilapia"], "safety_warnings": ["fishbase_x"]}
    assert {source.source_id for source in card.sources} == {"fao_en_niletilapia", "fishbase_x"}


def test_the_writer_is_told_each_field_name():
    for field in claim_verifier.FIELD_EVIDENCE:
        assert f"{field} <-" in workflow.WRITER_PROMPT, field


def test_an_unknown_field_is_logged(monkeypatch):
    logged = []
    monkeypatch.setattr(workflow.logger, "warning", lambda message, *args: logged.append(message % args))
    workflow.generate(NILA, EVIDENCE, _Script(
        _writer(("taste_texture", ["chunk_nila_taste_001"], "Ringan."), ("taste", ["chunk_nila_taste_001"], "Rasa ringan.")),
        _verdicts("supported")))
    assert logged == ["writer claim dropped: unknown field 'taste_texture'"]
