from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class CVSettings(BaseSettings):
    """Runtime values for the CV inference service.

    Env vars use the PELAGIS_CV_* family (consistent with PELAGIS_CV_EXPORT_DIR).
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    export_dir: Path = Field(validation_alias=AliasChoices("PELAGIS_CV_EXPORT_DIR", "export_dir"))
    model_version: str = Field(validation_alias=AliasChoices("PELAGIS_CV_MODEL_VERSION", "model_version"))
    device: str | None = Field(default=None, validation_alias=AliasChoices("PELAGIS_CV_DEVICE", "device"))
    max_image_bytes: int = Field(default=10 * 1024 * 1024, validation_alias=AliasChoices("PELAGIS_CV_MAX_IMAGE_BYTES", "max_image_bytes"))
    # Zero-shot "fish / not a fish" gate (apps/cv_service/fish_gate.py), SigLIP via open_clip.
    # The threshold default is locked in evaluation/cv/protocol/fish_gate_threshold.lock.
    fish_gate: bool = Field(default=True, validation_alias=AliasChoices("PELAGIS_CV_FISH_GATE", "fish_gate"))
    fish_gate_model: str = Field(default="ViT-B-16-SigLIP", validation_alias=AliasChoices("PELAGIS_CV_FISH_GATE_MODEL", "fish_gate_model"))
    fish_gate_pretrained: str = Field(default="webli", validation_alias=AliasChoices("PELAGIS_CV_FISH_GATE_PRETRAINED", "fish_gate_pretrained"))
    fish_gate_threshold: float = Field(default=0.4795, validation_alias=AliasChoices("PELAGIS_CV_FISH_GATE_THRESHOLD", "fish_gate_threshold"))