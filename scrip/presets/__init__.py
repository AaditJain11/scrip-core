"""Bundled source presets loaded from package resources (Self-Host S15, Q3)."""

from __future__ import annotations

from importlib import resources
from typing import Any

import yaml

PRESET_NAMES = ("india", "global", "blank")


def load_preset(name: str) -> dict[str, Any]:
    """Load a bundled preset mapping (india, global, or blank) from package data."""
    if name not in PRESET_NAMES:
        raise ValueError(f"Unknown preset {name!r}; expected one of {PRESET_NAMES}")
    data_file = resources.files("scrip.presets").joinpath(f"{name}.yaml")
    raw = yaml.safe_load(data_file.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Preset {name!r} must be a YAML mapping")
    return raw
