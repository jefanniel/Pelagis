"""Labels whose species is not confirmed: their cards fail closed.

The CV model still names the fish and it can still be sold under its market
name. The card states nothing else, because every fact in the corpus is about
one species and nobody has confirmed that this market name is that species.

This wins over the taxonomy CSV and the database, so a stale row cannot bring a
name back. To resolve a label: correct the taxonomy, replace its corpus passages
if they describe another species, then remove it from UNRESOLVED.
"""

UNRESOLVED_STATUS = "TAXONOMY_REVIEW_REQUIRED"
UNRESOLVED_RANK = "UNRESOLVED"

# normalized label -> the limitation its card carries.
UNRESOLVED: dict[str, str] = {
    # The corpus describes Nibea albiflora, a temperate Northwest Pacific
    # species; no source ties it to "gelama bunga" in Indonesian markets.
    "gelama_bunga": (
        "Spesies ilmiah belum dipastikan. Keterangan tentang ikan ini dikosongkan "
        "sampai ada ahli yang memastikan spesiesnya."
    ),
}


def is_unresolved(species_id_or_label: str) -> bool:
    return species_id_or_label.removeprefix("species_") in UNRESOLVED
