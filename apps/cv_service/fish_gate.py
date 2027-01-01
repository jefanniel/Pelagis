"""Zero-shot "fish / not a fish" gate in front of the species classifier.

The gated ViT-B export (trained fish head + kNN bank) is gone, and retraining it
needs the training dataset. This gate needs no data: an open_clip image embedding (SigLIP ViT-B/16 by default; CLIP
ViT-B/32 was tried first and missed the fish-rejection target) is
compared with text prompts, and the summed softmax over the fish prompts is the
fish probability. Below the threshold the photo is `rejected_not_fish`, which
the API and the operator UI already handle.

Shrimp, squid and crab are deliberately on the not-fish side: they are the
non-fish catch most often photographed at a landing site. If the marketplace
ever lists non-fish seafood, move them (and their evaluation photos) over.

The prompt lists are locked: evaluation/cv/fish_gate_eval.py picks the
threshold on a calibration half and reports on a held-out half, which is only
honest if the prompts were not tuned on either.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

FISH_PROMPTS = (
    "a photo of a whole fish",
    "a photo of a dead fish on ice at a fish market",
    "a photo of a fish lying on a cloth",
    "a photo of a fish held in a hand",
)
NOT_FISH_PROMPTS = (
    "a photo of a shrimp",
    "a photo of a squid",
    "a photo of a crab",
    "a photo of a plastic bucket",
    "a photo of a woven basket",
    "a photo of a person's hand",
    "a photo of an empty table",
    "a photo of ice cubes",
    "a photo of a market floor",
    "a photo of a tarpaulin",
)


class FishGate:
    """Zero-shot fish probability for one photo. Text embeddings are computed
    once at load; a call costs one image-encoder pass."""

    def __init__(self, model_name: str, pretrained: str, threshold: float, device: str | None = None):
        import open_clip
        import torch

        self.model_name, self.pretrained, self.threshold = model_name, pretrained, float(threshold)
        self.device = torch.device(device or "cpu")
        model, _, self.preprocess = open_clip.create_model_and_transforms(model_name, pretrained=pretrained)
        self.model = model.to(self.device).eval()
        tokens = open_clip.get_tokenizer(model_name)(list(FISH_PROMPTS + NOT_FISH_PROMPTS)).to(self.device)
        with torch.inference_mode():
            text = self.model.encode_text(tokens).float()
        self.text = text / text.norm(dim=-1, keepdim=True)
        self.logit_scale = float(self.model.logit_scale.detach().exp())
        self.n_fish = len(FISH_PROMPTS)

    def fish_prob(self, image: Image.Image | str | Path) -> float:
        import torch

        if isinstance(image, (str, Path)):
            image = Image.open(image)
        image = ImageOps.exif_transpose(image).convert("RGB")
        x = self.preprocess(image).unsqueeze(0).to(self.device)
        with torch.inference_mode():
            emb = self.model.encode_image(x).float()
        emb = emb / emb.norm(dim=-1, keepdim=True)
        probs = (self.logit_scale * emb @ self.text.T).softmax(dim=-1)[0]
        return float(probs[: self.n_fish].sum())


class GatedClassifier:
    """The species classifier behind the fish gate. Both always run, because the
    envelope carries the top-3 candidates even for a rejected photo; the API
    discards them when the status starts with `rejected_`."""

    def __init__(self, classifier, gate: FishGate):
        self.classifier, self.gate = classifier, gate

    def predict(self, image: Image.Image | str | Path, top_k: int = 3) -> dict[str, object]:
        if isinstance(image, (str, Path)):
            image = Image.open(image)
        fish_prob = self.gate.fish_prob(image)
        result = self.classifier.predict(image, top_k=top_k)
        if fish_prob < self.gate.threshold:
            result["status"] = "rejected_not_fish"
        result["gate"] = {"fish_prob": fish_prob, "fish_threshold": self.gate.threshold}
        return result
