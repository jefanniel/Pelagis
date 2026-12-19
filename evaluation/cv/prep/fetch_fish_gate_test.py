"""Fetch the small, openly licensed test set for the CLIP fish gate.

    python -m evaluation.cv.prep.fetch_fish_gate_test

Writes evaluation/cv/data/fish_gate_test/:

- fish/       iNaturalist research-grade photos (CC0 / CC-BY / CC-BY-NC / CC-BY-SA),
              FISH_PER_SPECIES of each of the 11 supported species (dead-annotated
              catch and market photos first), plus one photo of each of six fish
              outside the 11: the gate decides "fish", not "one of ours".
- not_fish/   Openverse Creative Commons photos, NONFISH_PER_QUERY per query:
              landing-site objects and the non-fish catch (shrimp, squid, crab).
- attribution.csv  source URL, license and author of every photo.

It also creates evaluation/cv/data/team_photos/{fish,not_fish}/ for the team's
own photos. The evaluation reads that folder when it has files and runs on the
internet photos alone when it is empty.

None of this uses the old training dataset.
"""

from __future__ import annotations

import csv

import httpx

from evaluation.cv.common import DATA_DIR
from evaluation.cv.prep.fetch_external_data import (
    ATTRIBUTION_FIELDS, FIELD_TAXA, NONFISH_QUERIES, UNKNOWN_FISH_TAXA, fetch_inat, fetch_openverse,
)

OUT_DIR = DATA_DIR / "fish_gate_test"
TEAM_DIR = DATA_DIR / "team_photos"
FISH_PER_SPECIES = 5
UNKNOWN_FISH = ("lele", "kakap", "bawal", "cakalang", "kerapu", "gurame")
NONFISH_PER_QUERY = 6


def main() -> None:
    for sub in ("fish", "not_fish"):
        (TEAM_DIR / sub).mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    headers = {"User-Agent": "pelagis-eval/0.1 (research evaluation)"}
    with httpx.Client(timeout=30, follow_redirects=True, headers=headers) as client:
        print("fish: the 11 supported species")
        for label, taxon in FIELD_TAXA.items():
            rows += fetch_inat(client, taxon, FISH_PER_SPECIES, OUT_DIR / "fish", "fish", label)
        print("fish: outside the 11")
        for label in UNKNOWN_FISH:
            rows += fetch_inat(client, UNKNOWN_FISH_TAXA[label], 1, OUT_DIR / "fish", "fish_unknown", label)
        print("not fish")
        for query in NONFISH_QUERIES:
            for row in fetch_openverse(client, query, NONFISH_PER_QUERY, OUT_DIR / "not_fish"):
                rows.append({**row, "set": "not_fish"})

    out = OUT_DIR / "attribution.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=ATTRIBUTION_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} rows -> {out}")


if __name__ == "__main__":
    main()
