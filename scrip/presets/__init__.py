"""Bundled source presets loaded from package resources (Self-Host S15, Tracks T3)."""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Any

import yaml

PRESET_NAMES = ("india", "global", "blank")


def load_preset(
    name: str,
    *,
    track: str | None = None,
    presets_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Load a bundled preset mapping from package data or an override directory.

    Supports both legacy finance-only names (``load_preset("india")``) and
    track-scoped lookups (``load_preset("default", track="ai-ml")`` or
    ``load_preset("ai-ml/default")``).
    """
    if "/" in name and track is None:
        track_part, preset_name = name.split("/", 1)
    else:
        track_part = track or "finance"
        preset_name = name

    if not preset_name or "/" in preset_name or ".." in preset_name or ".." in track_part:
        raise ValueError(f"Invalid preset name {name!r}")

    if presets_dir is not None:
        base = Path(presets_dir)
        candidate = base / track_part / f"{preset_name}.yaml"
        if not candidate.is_file():
            fallback = base / f"{preset_name}.yaml"
            if track is None and fallback.is_file():
                candidate = fallback
            else:
                raise ValueError(
                    f"Unknown preset {preset_name!r} for track {track_part!r}"
                )
        raw = yaml.safe_load(candidate.read_text(encoding="utf-8"))
    else:
        pkg = resources.files("scrip.presets")
        data_file = pkg.joinpath(track_part).joinpath(f"{preset_name}.yaml")
        if not data_file.is_file():
            fallback_file = pkg.joinpath(f"{preset_name}.yaml")
            if track is None and fallback_file.is_file():
                data_file = fallback_file
            else:
                raise ValueError(
                    f"Unknown preset {preset_name!r} for track {track_part!r}"
                )
        raw = yaml.safe_load(data_file.read_text(encoding="utf-8"))

    if not isinstance(raw, dict):
        raise ValueError(f"Preset {track_part}/{preset_name!r} must be a YAML mapping")
    return raw
