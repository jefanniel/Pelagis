"""Pelagis's reference notes per species, and filling a card's gaps from them.

A generated card leaves a field empty when no verified chunk supports it. The
reference notes are the short, hand-written description of each trained
species that the demo lots were seeded with. When a catch is uploaded, the
card keeps every field the sources support and takes only the empty ones from
these notes, and it says so in its limitations, because a filled-in field has
no citation behind it.
"""

from apps.main_api.services.unresolved import UNRESOLVED, UNRESOLVED_STATUS, is_unresolved

# Indonesian, like the cards the generator writes, and worded so that every chip
# on the buyer preference form matches at least one card
# (evals/tests/unit/test_matching.py checks this). Similar species keep the
# taxonomy name alone: search and the agent look similar fish up by that name.
# gelama_bunga has no notes while its species is unresolved (unresolved.py).
REFERENCE: dict[str, tuple] = {
    "tenggiri": ("Badan memanjang dengan garis tegak samar di sisinya.", "Gurih dan tidak terlalu berminyak.", "Padat, berserat halus, dagingnya putih.",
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


def fill_from_reference(card: dict | None, species_id: str) -> dict | None:
    """The card with each empty field taken from the species' reference notes.

    Fields the sources support are never replaced. Returns the card unchanged
    when nothing was empty or the species has no notes.
    """
    if not card:
        return card
    entry = REFERENCE.get(species_id.removeprefix("species_"))
    if entry is None:
        return card
    filled = dict(card)
    names = []
    for field, index in _FIELDS.items():
        if not filled.get(field):
            value = entry[index]
            filled[field] = list(value) if isinstance(value, list) else value
            names.append(_FIELD_NAMES[field])
    if not names:
        return card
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
    """A whole card from the reference notes, labelled as sample data, with no
    sources. None for a species without notes.

    Used when no generated card exists, e.g. publishing with no OpenCode Go key.
    It never claims a citation: `sources` stays empty, so everything that reads
    the card (the lot page, the agent's get_knowledge_card) can tell it is
    unverified."""
    label = species_id.removeprefix("species_")
    if is_unresolved(label):
        return unresolved_card(label, common_name)
    entry = REFERENCE.get(label)
    if entry is None:
        return None
    physical, taste, texture, processing, uses, similar, segments = entry
    return {
        "common_name": common_name or label.replace("_", " ").title(),
        "scientific_name": scientific_name,
        "taxonomy_status": taxonomy_status or "unverified",
        "physical_characteristics": physical,
        "taste": taste,
        "texture": texture,
        "processing_methods": list(processing),
        "commercial_uses": list(uses),
        "similar_or_substitute_species": list(similar),
        "potential_buyer_segments": list(segments),
        "limitations": [SAMPLE_CARD_LIMITATION],
        "sources": [],
    }
