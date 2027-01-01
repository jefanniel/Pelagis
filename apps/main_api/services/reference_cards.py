"""Pelagis's reference notes per species, and filling a card's gaps from them.

A generated card leaves a field empty when no verified chunk supports it. The
reference notes are the short, hand-written description of each trained
species that the demo lots were seeded with. When a catch is uploaded, the
card keeps every field the sources support and takes only the empty ones from
here, and it says so in its limitations when a field has no citation behind it.

Claims a person approved (approved_cards.py) come before the notes. A note stays
only where it adds something: in a list, next to the approved claims and named
in `uncited_items`.
"""

from apps.main_api.services.approved_cards import APPROVED, source_metadata
from apps.main_api.services.matching import match_terms, phrase_terms
from apps.main_api.services.unresolved import UNRESOLVED, UNRESOLVED_STATUS, is_unresolved

# Indonesian, like the cards the generator writes, and worded so that every chip
# on the buyer preference form matches at least one card
# (evals/tests/unit/test_matching.py checks this). Similar species keep the
# taxonomy name alone: search and the agent look similar fish up by that name.
# gelama_bunga has no notes while its species is unresolved (unresolved.py).
REFERENCE: dict[str, tuple] = {
    "tenggiri": ("Badan memanjang dengan garis tegak samar di sisinya.", "Gurih.", "Padat, berserat halus, dagingnya putih.",
                 ["Fillet", "Ikan asap", "Bakso ikan"], ["Restoran", "Pengolahan bakso ikan", "Katering"], ["Kembung"], ["Pengolah bakso ikan", "Restoran seafood"]),
    "tuna": ("Badan besar seperti cerutu dengan sirip punggung menonjol.", "Gurih dan kuat.", "Padat.",
             ["Loin segar", "Beku", "Kaleng"], ["Ekspor", "Restoran Jepang", "Pabrik pengalengan"], ["Tenggiri"], ["Eksportir", "Restoran premium"]),
    "kembung": ("Ikan kecil dengan punggung kehijauan dan sisi keperakan.", "Gurih dengan rasa laut yang kuat.", "Lembut dan sedikit berminyak.",
                ["Pindang", "Ikan asap", "Goreng"], ["Pasar tradisional", "Pengolahan pindang", "Warung makan"], ["Gembolo"], ["Pengolah pindang", "Pedagang pasar"]),
    "bandeng": ("Badan keperakan dengan ekor bercabang dalam.", "Manis dan ringan.", "Halus dengan banyak duri kecil.",
                ["Presto", "Otak-otak", "Ikan asap"], ["Pengolahan presto", "Katering", "Oleh-oleh"], ["Nila"], ["Pengolah presto", "Produsen oleh-oleh"]),
    "gembolo": ("Ikan kecil keperakan. Nama ini dipakai untuk beberapa spesies, tergantung daerahnya.", "Ringan dan gurih.", "Lembut.",
                ["Goreng", "Pindang", "Kerupuk ikan"], ["Pasar tradisional", "Warung makan", "Pengolahan kerupuk"], ["Kembung"], ["Pedagang pasar", "Pengolah kerupuk"]),
    "gulamah": ("Badan keperakan dengan mulut agak ke bawah.", "Netral dan ringan.", "Lembut dan lembap.",
                ["Surimi", "Bakso ikan", "Pindang"], ["Pengolahan surimi", "Pembuat bakso ikan"], ["Kuniran"], ["Pengolah surimi"]),
    "kuniran": ("Ikan kecil kemerahan dengan garis kuning memanjang.", "Ringan dan sedikit manis.", "Lembut.",
                ["Goreng kering", "Kerupuk ikan", "Surimi"], ["Pengolahan kerupuk", "Pasar tradisional"], ["Gulamah"], ["Pengolah kerupuk", "Pedagang pasar"]),
    "mujair": ("Badan pipih dengan sirip punggung panjang berduri.", "Ringan dengan sedikit rasa tanah.", "Padat dan berserat.",
               ["Goreng", "Bakar", "Pepes"], ["Pasar tradisional", "Warung makan", "Katering"], ["Nila"], ["Pedagang pasar", "Usaha katering"]),
    "senangin": ("Ada empat sungut panjang di bawah kepala.", "Ringan dan bersih.", "Padat dan mudah lepas dari tulang.",
                 ["Fillet", "Gulai", "Bakar"], ["Restoran", "Hotel"], ["Tenggiri"], ["Restoran", "Hotel"]),
    "nila": ("Badan lebar dan pipih dengan garis tegak gelap.", "Ringan dan bersih.", "Padat, berserat, dagingnya putih.",
             ["Fillet", "Bakar", "Goreng"], ["Restoran", "Katering", "Pasar tradisional"], ["Mujair"], ["Restoran", "Usaha katering"]),
}


# Card field -> position in a REFERENCE tuple.
_FIELDS = {
    "physical_characteristics": 0,
    "taste": 1,
    "texture": 2,
    "processing_methods": 3,
    "commercial_uses": 4,
    "similar_or_substitute_species": 5,
    "potential_buyer_segments": 6,
}

_FIELD_NAMES = {
    "physical_characteristics": "ciri fisik",
    "taste": "rasa",
    "texture": "tekstur",
    "processing_methods": "cara pengolahan",
    "commercial_uses": "kegunaan untuk usaha",
    "similar_or_substitute_species": "ikan pengganti",
    "potential_buyer_segments": "calon pembeli",
}


# Cards published before the switch to Indonesian carry the English wording.
_SUBSTITUTE_NOTES = (("catatan rujukan", "ikan pengganti"), ("reference notes", "similar species"))


def substitutes_from_reference(card: dict) -> bool:
    """Whether a limitation says the card's substitutes came from the notes."""
    notes = " ".join(card.get("limitations") or [])
    return any(source in notes and field in notes for source, field in _SUBSTITUTE_NOTES)


def _adds(note: str, claims: list[str]) -> bool:
    """Whether a note says anything the approved claims do not."""
    terms = phrase_terms(note)
    return not terms or not terms <= match_terms(claims)


def species_fields(label: str) -> dict:
    """What Pelagis can state about a species: approved claims with their
    sources, and the notes for what those leave open."""
    fields: dict = {"safety_warnings": [], "field_sources": {}, "uncited_items": {}}
    claims = APPROVED.get(label, ())
    for field, index in _FIELDS.items():
        note = REFERENCE[label][index]
        texts = [c.text for c in claims if c.field == field]
        if isinstance(note, list):
            # A substitute is always kept: the agent acts on the species name alone.
            kept = [item for item in note
                    if field == "similar_or_substitute_species" or not texts or _adds(item, texts)]
            fields[field] = [*texts, *kept]
            if texts and kept:
                fields["uncited_items"][field] = kept
        else:
            fields[field] = " ".join(texts) or note
    fields["safety_warnings"] = [c.text for c in claims if c.field == "safety_warnings"]
    for claim in claims:
        ids = fields["field_sources"].setdefault(claim.field, [])
        if claim.source_id not in ids:
            ids.append(claim.source_id)
    return fields


def _sources(fields: dict) -> list[dict]:
    ids = dict.fromkeys(sid for sids in fields["field_sources"].values() for sid in sids)
    return [source_metadata(sid) for sid in ids]


def unsourced_substitutes(card: dict) -> list[str]:
    """The card's substitutes that no source supports."""
    field = "similar_or_substitute_species"
    items = list(card.get(field) or [])
    if not card.get("sources") or substitutes_from_reference(card):
        return items
    if card.get("field_sources") and field not in card["field_sources"]:
        return items
    uncited = (card.get("uncited_items") or {}).get(field) or []
    return [item for item in items if item in uncited]


def fill_from_reference(card: dict | None, species_id: str) -> dict | None:
    """The card with each empty field taken from the approved claims, or else
    from the species' reference notes.

    Fields the sources support are never replaced. Returns the card unchanged
    when nothing was missing or the species has no notes. A card stored before
    sources were kept per field takes notes only: there is nowhere to say which
    of its fields an added source supports.
    """
    if not card:
        return card
    entry = REFERENCE.get(species_id.removeprefix("species_"))
    if entry is None:
        return card
    filled = dict(card)
    names = []
    per_field = bool(card.get("field_sources")) or not card.get("sources")
    known = species_fields(species_id.removeprefix("species_")) if per_field else None
    added = {"field_sources": {}}
    for field, index in _FIELDS.items():
        if filled.get(field):
            continue
        if known and field in known["field_sources"]:
            filled[field] = known[field]
            added["field_sources"][field] = known["field_sources"][field]
            if field in known["uncited_items"]:
                filled["uncited_items"] = {**(filled.get("uncited_items") or {}), field: known["uncited_items"][field]}
            continue
        value = entry[index]
        filled[field] = list(value) if isinstance(value, list) else value
        names.append(_FIELD_NAMES[field])
    if known and known["safety_warnings"] and not filled.get("safety_warnings"):
        filled["safety_warnings"] = known["safety_warnings"]
        added["field_sources"]["safety_warnings"] = known["field_sources"]["safety_warnings"]
    if added["field_sources"]:
        filled["field_sources"] = {**(filled.get("field_sources") or {}), **added["field_sources"]}
        present = {source["source_id"] for source in filled.get("sources") or []}
        filled["sources"] = [*(filled.get("sources") or []),
                             *(s for s in _sources(added) if s["source_id"] not in present)]
    if not names:
        return filled if added["field_sources"] else card
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " dan " + names[-1]
    note = f"Keterangan {listed} diambil dari catatan rujukan Pelagis untuk ikan ini, bukan dari sumber yang dikutip."
    filled["limitations"] = [*(filled.get("limitations") or []), note]
    return filled


# The label on every card built wholly from the reference notes: the demo seed's
# cards and a lot published while card generation is unavailable. It names the
# fields without a source, since the page adds a protein value that has one.
SAMPLE_CARD_LIMITATION = (
    "Kartu ini data contoh. Ciri fisik, rasa, tekstur, cara pengolahan, kegunaan untuk usaha, "
    "ikan pengganti, dan calon pembeli diambil dari catatan rujukan Pelagis, tanpa sumber yang dikutip."
)

# On a card where only some parts have a source. The page marks each part, so
# this only says what an unmarked reader (the agent, the API) cannot see there.
PARTLY_SOURCED_LIMITATION = "Bagian tanpa sumber berasal dari catatan Pelagis dan belum bersumber."


def unresolved_card(label: str, common_name: str | None = None) -> dict:
    """The card of a label whose species is not confirmed: its name and why the
    rest is empty."""
    return {
        "common_name": common_name or label.replace("_", " ").title(),
        "scientific_name": None,
        "taxonomy_status": UNRESOLVED_STATUS,
        "physical_characteristics": None,
        "taste": None,
        "texture": None,
        "processing_methods": [],
        "commercial_uses": [],
        "similar_or_substitute_species": [],
        "potential_buyer_segments": [],
        "limitations": [UNRESOLVED[label]],
        "sources": [],
    }


def reference_card(species_id: str, *, common_name: str | None = None, scientific_name: str | None = None,
                   taxonomy_status: str | None = None) -> dict | None:
    """A whole card from the approved claims and the reference notes. None for a
    species without notes.

    Used for the demo lots, and when no generated card exists, e.g. publishing
    with no OpenCode Go key. `field_sources` names the source of each field that
    has one. A species with no approved claim is labelled as sample data, with
    no sources, so everything that reads the card (the lot page, the agent's
    get_knowledge_card) can tell it is unverified."""
    label = species_id.removeprefix("species_")
    if is_unresolved(label):
        return unresolved_card(label, common_name)
    if label not in REFERENCE:
        return None
    fields = species_fields(label)
    sources = _sources(fields)
    return {
        "common_name": common_name or label.replace("_", " ").title(),
        "scientific_name": scientific_name,
        "taxonomy_status": taxonomy_status or "unverified",
        **fields,
        "limitations": [PARTLY_SOURCED_LIMITATION if sources else SAMPLE_CARD_LIMITATION],
        "sources": sources,
    }
