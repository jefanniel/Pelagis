"""Evaluate the zero-shot CLIP fish gate on photos we can license, without the old dataset.

    python -m evaluation.cv.prep.fetch_fish_gate_test      # once
    python -m evaluation.cv.fish_gate_eval --model ViT-B-32 --pretrained openai

Photos:
- evaluation/cv/data/fish_gate_test/{fish,not_fish}/  iNaturalist / Openverse,
  minus the label-ambiguous ones in protocol/fish_gate_exclusions.csv (decided
  from contact sheets before any photo was scored).
- evaluation/cv/data/team_photos/{fish,not_fish}/     the team's own photos;
  skipped when empty.

Protocol (locked in protocol/fish_gate_threshold.lock, 2026-12-19): the prompts
in apps/cv_service/fish_gate.py are fixed. Every internet stratum (source x
class x species or query) is split at random (fixed seed) into a calibration
half and a test half. The threshold is the midpoint between the highest
not-fish score and the lowest fish score of the calibration half. Team photos
are never calibrated on: all of them form a separate test set ("team_test").
Each test set is reported with Wilson 95% intervals. Targets: non-fish
accepted <= 10%, fish rejected <= 5%.

Writes evaluation/cv/results/fish_gate/<model>__<pretrained>/{summary.json,scores.csv}.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
import time
from collections import defaultdict
from pathlib import Path

from evaluation.cv.common import DATA_DIR, PROTOCOL_DIR, RESULTS_DIR

TEST_DIR = DATA_DIR / "fish_gate_test"
TEAM_DIR = DATA_DIR / "team_photos"
EXCLUSIONS = PROTOCOL_DIR / "fish_gate_exclusions.csv"
THRESHOLD_LOCK = PROTOCOL_DIR / "fish_gate_threshold.lock"
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
TARGET_NONFISH_ACCEPT = 0.10
TARGET_FISH_REJECT = 0.05
SEED = 0


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 1.0]
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def collect() -> list[dict]:
    excluded = set()
    if EXCLUSIONS.exists():
        with EXCLUSIONS.open(encoding="utf-8") as f:
            excluded = {row["file"] for row in csv.DictReader(f)}
    attribution = {}
    attr_path = TEST_DIR / "attribution.csv"
    if attr_path.exists():
        with attr_path.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                attribution[Path(row["file"]).name] = row

    samples = []
    for cls in ("fish", "not_fish"):
        for path in sorted((TEST_DIR / cls).glob("*")):
            if path.suffix.lower() not in IMAGE_EXT or f"{cls}/{path.name}" in excluded:
                continue
            meta = attribution.get(path.name, {})
            samples.append({"path": path, "is_fish": cls == "fish", "source": meta.get("source", "internet"),
                            "group": meta.get("label", "")})
        for path in sorted((TEAM_DIR / cls).glob("*")):
            if path.suffix.lower() in IMAGE_EXT:
                samples.append({"path": path, "is_fish": cls == "fish", "source": "team", "group": "team"})
    return samples


def split(samples: list[dict]) -> None:
    strata = defaultdict(list)
    for s in samples:
        strata[(s["source"], s["is_fish"], s["group"])].append(s)
    rng = random.Random(SEED)
    offset = 0
    for key in sorted(strata, key=str):
        members = strata[key]
        if key[0] == "team":
            for s in members:
                s["half"] = "team_test"
            continue
        rng.shuffle(members)
        for i, s in enumerate(members):
            # Alternate, carrying parity across strata so odd-sized strata
            # do not all land their extra photo in the same half.
            s["half"] = "calib" if (i + offset) % 2 == 0 else "test"
        offset += len(members)


def pick_threshold(calib: list[dict]) -> float:
    """Midpoint between the highest not-fish and the lowest fish calibration score."""
    max_not_fish = max(s["fish_prob"] for s in calib if not s["is_fish"])
    min_fish = min(s["fish_prob"] for s in calib if s["is_fish"])
    return (max_not_fish + min_fish) / 2


def locked_threshold() -> float | None:
    if not THRESHOLD_LOCK.exists():
        return None
    for line in THRESHOLD_LOCK.read_text(encoding="utf-8").splitlines():
        if line.startswith("threshold="):
            return float(line.split("=", 1)[1])
    return None


def rates(rows: list[dict], threshold: float) -> dict:
    fish = [r for r in rows if r["is_fish"]]
    nonfish = [r for r in rows if not r["is_fish"]]
    rejected = sum(r["fish_prob"] < threshold for r in fish)
    accepted = sum(r["fish_prob"] >= threshold for r in nonfish)
    return {
        "n_fish": len(fish), "n_not_fish": len(nonfish),
        "fish_rejected": rejected, "fish_rejected_rate": round(rejected / max(1, len(fish)), 4),
        "fish_rejected_ci95": wilson(rejected, len(fish)),
        "not_fish_accepted": accepted, "not_fish_accepted_rate": round(accepted / max(1, len(nonfish)), 4),
        "not_fish_accepted_ci95": wilson(accepted, len(nonfish)),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="ViT-B-32")
    parser.add_argument("--pretrained", default="openai")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--export", help="also time the full ViT-L + gate predict() with this export dir")
    args = parser.parse_args()

    import torch

    torch.set_num_threads(args.threads)
    from PIL import Image

    from apps.cv_service.fish_gate import FISH_PROMPTS, NOT_FISH_PROMPTS, FishGate

    samples = collect()
    split(samples)
    t0 = time.perf_counter()
    gate = FishGate(args.model, args.pretrained, threshold=0.5, device="cpu")
    load_s = time.perf_counter() - t0
    for _ in range(3):
        gate.fish_prob(Image.open(samples[0]["path"]))  # warm-up

    timings = []
    for s in samples:
        image = Image.open(s["path"])
        image.load()
        t = time.perf_counter()
        s["fish_prob"] = gate.fish_prob(image)
        timings.append((time.perf_counter() - t) * 1000)

    calib = [s for s in samples if s["half"] == "calib"]
    test = [s for s in samples if s["half"] == "test"]
    team = [s for s in samples if s["half"] == "team_test"]
    derived = pick_threshold(calib)
    locked = locked_threshold()
    if locked is not None and args.model == "ViT-B-16-SigLIP":
        # The calibration half is fixed, so the rule must reproduce the lock.
        assert abs(derived - locked) < 5e-4, f"calibration gives {derived:.4f}, lock says {locked}"
        threshold = locked
    else:
        threshold = derived
    test_rates = rates(test, threshold)
    team_rates = rates(team, threshold) if team else None

    per_group = defaultdict(lambda: [0, 0])
    for s in test + team:
        wrong = (s["fish_prob"] < threshold) if s["is_fish"] else (s["fish_prob"] >= threshold)
        key = f"{s['half']}/{'fish' if s['is_fish'] else 'not_fish'}/{s['group'] or s['source']}"
        per_group[key][0] += wrong
        per_group[key][1] += 1

    full_latency = None
    if args.export:
        from apps.cv_service.fish_gate import GatedClassifier
        from apps.cv_service.runtime import load_classifier

        clf = GatedClassifier(load_classifier(Path(args.export), device="cpu"), gate)
        for _ in range(2):
            clf.predict(Image.open(samples[0]["path"]))
        full = []
        for s in samples[:: max(1, len(samples) // 20)]:
            image = Image.open(s["path"])
            image.load()
            t = time.perf_counter()
            clf.predict(image)
            full.append((time.perf_counter() - t) * 1000)
        full_latency = {"n": len(full), "p50_ms": round(statistics.median(full), 1),
                        "p95_ms": round(sorted(full)[math.ceil(0.95 * len(full)) - 1], 1)}

    counts = defaultdict(int)
    for s in samples:
        counts[f"{s['half']}/{'fish' if s['is_fish'] else 'not_fish'}/{s['source']}"] += 1

    summary = {
        "model": args.model, "pretrained": args.pretrained,
        "prompts": {"fish": list(FISH_PROMPTS), "not_fish": list(NOT_FISH_PROMPTS)},
        "seed": SEED, "threshold": round(threshold, 4),
        "threshold_rule": "midpoint of calibration max not-fish and min fish (protocol/fish_gate_threshold.lock)",
        "counts": dict(sorted(counts.items())),
        "calibration": rates(calib, threshold),
        "test": test_rates,
        "team_test": team_rates,
        "test_errors_by_group": {k: f"{v[0]}/{v[1]}" for k, v in sorted(per_group.items()) if v[0]},
        "targets": {"not_fish_accepted_rate_max": TARGET_NONFISH_ACCEPT, "fish_rejected_rate_max": TARGET_FISH_REJECT},
        "meets_targets": {name: r["not_fish_accepted_rate"] <= TARGET_NONFISH_ACCEPT
                          and r["fish_rejected_rate"] <= TARGET_FISH_REJECT
                          for name, r in (("test", test_rates), ("team_test", team_rates)) if r},
        "latency_gate_only": {"threads": args.threads, "n": len(timings), "load_s": round(load_s, 1),
                              "p50_ms": round(statistics.median(timings), 1),
                              "p95_ms": round(sorted(timings)[math.ceil(0.95 * len(timings)) - 1], 1)},
        "latency_vit_l_plus_gate": full_latency,
    }

    out = RESULTS_DIR / "fish_gate" / f"{args.model}__{args.pretrained}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with (out / "scores.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["file", "is_fish", "source", "group", "half", "fish_prob", "accepted"])
        for s in samples:
            writer.writerow([s["path"].relative_to(DATA_DIR).as_posix(), int(s["is_fish"]), s["source"], s["group"],
                             s["half"], round(s["fish_prob"], 5), int(s["fish_prob"] >= threshold)])
    print(json.dumps({k: summary[k] for k in ("threshold", "counts", "calibration", "test", "team_test", "test_errors_by_group",
                                              "meets_targets", "latency_gate_only", "latency_vit_l_plus_gate")},
                     indent=2))
    print(f"-> {out}")


if __name__ == "__main__":
    main()
