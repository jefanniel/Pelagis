"""The reference notes: Indonesian text, and how readers tell notes from sources."""

import pytest

from apps.main_api.services.generation import SYSTEM_PROMPT
from apps.main_api.services.reference_cards import REFERENCE, fill_from_reference, substitutes_from_reference

pytestmark = pytest.mark.unit


def test_the_system_prompt_requires_indonesian():
    assert "everyday Indonesian" in SYSTEM_PROMPT and "plain English" not in SYSTEM_PROMPT


def test_every_reference_substitute_is_a_known_label():
    labels = {label.replace("_", " ") for label in REFERENCE}
    for entry in REFERENCE.values():
        assert {name.casefold() for name in entry[5]} <= labels


def test_filled_substitutes_are_recognised_as_notes():
    card = fill_from_reference({"taste": "Gurih.", "sources": [{"source_id": "s"}]}, "species_nila")
    assert substitutes_from_reference(card)
    sourced = fill_from_reference({"similar_or_substitute_species": ["Mujair"]}, "species_nila")
    assert not substitutes_from_reference(sourced)


def test_older_english_snapshots_are_still_recognised():
    note = "The taste and similar species come from Pelagis's reference notes for this species, not from a cited source."
    assert substitutes_from_reference({"limitations": [note]})
    assert not substitutes_from_reference({"limitations": ["The taste come from Pelagis's reference notes."]})


def test_the_language_check_flags_english_cards():
    from evals.cost_eval import language_leak

    assert language_leak({"taste": "Mild and slightly sweet, with a taste of the sea."})
    assert not language_leak({"taste": "Ringan dan sedikit manis, dengan rasa laut yang kuat."})
