"""Data-driven track catalog loader and validator (Tracks PRD T2, T3)."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

import yaml


class TrackCatalogError(ValueError):
    """Raised when a track catalog file or preset reference is invalid."""


@dataclass(frozen=True)
class PromptPackStance:
    label: str
    body: str


@dataclass(frozen=True)
class TrackPromptRules:
    rank_penalty_rule: str
    prompt_pack_footer: str
    prompt_pack_stances: tuple[PromptPackStance, ...]


@dataclass(frozen=True)
class TrackSpec:
    id: str
    display_name: str
    domain_label: str
    region_enabled: bool
    topics: dict[str, list[str]]
    arxiv_categories: list[str]
    allowed_arxiv_prefixes: list[str]
    arxiv_default_topic: str
    blocked_keywords: list[str]
    presets: list[str]
    prompt_rules: TrackPromptRules

    @property
    def topic_names(self) -> list[str]:
        return list(self.topics.keys())


_REQUIRED_TRACK_KEYS = frozenset(
    (
        "id",
        "display_name",
        "domain_label",
        "region_enabled",
        "topics",
        "arxiv_categories",
        "allowed_arxiv_prefixes",
        "arxiv_default_topic",
        "blocked_keywords",
        "presets",
        "prompt_rules",
    )
)


def _is_valid_track_id(val: str) -> bool:
    return bool(val) and all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in val)


def _parse_track_spec(raw: Any, ctx: str) -> TrackSpec:
    if not isinstance(raw, dict):
        raise TrackCatalogError(f"{ctx}: track file must be a YAML mapping")
    for key in sorted(_REQUIRED_TRACK_KEYS):
        if key not in raw:
            raise TrackCatalogError(f"{ctx}: missing required key '{key}'")
    for key in raw:
        if key not in _REQUIRED_TRACK_KEYS:
            raise TrackCatalogError(f"{ctx}: unknown key '{key}'")

    tid = raw["id"]
    if not isinstance(tid, str) or not _is_valid_track_id(tid.strip()):
        raise TrackCatalogError(f"{ctx}: invalid track 'id' {tid!r}")
    tid = tid.strip()

    display_name = raw["display_name"]
    if not isinstance(display_name, str) or not display_name.strip():
        raise TrackCatalogError(f"{ctx}: 'display_name' must be a non-empty string")
    display_name = display_name.strip()

    domain_label = raw["domain_label"]
    if not isinstance(domain_label, str) or not domain_label.strip():
        raise TrackCatalogError(f"{ctx}: 'domain_label' must be a non-empty string")
    domain_label = domain_label.strip()

    region_enabled = raw["region_enabled"]
    if not isinstance(region_enabled, bool):
        raise TrackCatalogError(f"{ctx}: 'region_enabled' must be a boolean")

    topics_raw = raw["topics"]
    if not isinstance(topics_raw, dict) or not topics_raw:
        raise TrackCatalogError(f"{ctx}: 'topics' must be a non-empty mapping")
    topics: dict[str, list[str]] = {}
    for tname, kw_list in topics_raw.items():
        if not isinstance(tname, str) or not tname.strip():
            raise TrackCatalogError(f"{ctx}: topic name must be a non-empty string")
        if (
            not isinstance(kw_list, list)
            or not kw_list
            or not all(isinstance(k, str) and k.strip() for k in kw_list)
        ):
            raise TrackCatalogError(
                f"{ctx}: topic '{tname}' must have a non-empty list of keyword strings"
            )
        topics[tname.strip()] = [k.strip() for k in kw_list]

    allowed_prefixes = raw["allowed_arxiv_prefixes"]
    if (
        not isinstance(allowed_prefixes, list)
        or not allowed_prefixes
        or not all(isinstance(p, str) and p.strip() for p in allowed_prefixes)
    ):
        raise TrackCatalogError(
            f"{ctx}: 'allowed_arxiv_prefixes' must be a non-empty list of strings"
        )
    allowed_prefixes = [p.strip() for p in allowed_prefixes]

    arxiv_cats = raw["arxiv_categories"]
    if (
        not isinstance(arxiv_cats, list)
        or not arxiv_cats
        or not all(isinstance(c, str) and c.strip() for c in arxiv_cats)
    ):
        raise TrackCatalogError(f"{ctx}: 'arxiv_categories' must be a non-empty list of strings")
    arxiv_cats = [c.strip() for c in arxiv_cats]
    for cat in arxiv_cats:
        if not any(cat.startswith(pref) for pref in allowed_prefixes):
            raise TrackCatalogError(
                f"{ctx}: arxiv category '{cat}' does not match allowed_arxiv_prefixes "
                f"{allowed_prefixes}"
            )

    default_topic = raw["arxiv_default_topic"]
    if not isinstance(default_topic, str) or default_topic.strip() not in topics:
        raise TrackCatalogError(
            f"{ctx}: 'arxiv_default_topic' {default_topic!r} must be in track topics"
        )
    default_topic = default_topic.strip()

    blocked_kw = raw["blocked_keywords"]
    if not isinstance(blocked_kw, list) or not all(
        isinstance(k, str) and k.strip() for k in blocked_kw
    ):
        raise TrackCatalogError(f"{ctx}: 'blocked_keywords' must be a list of strings")
    blocked_kw = [k.strip() for k in blocked_kw]

    presets = raw["presets"]
    if (
        not isinstance(presets, list)
        or not presets
        or not all(isinstance(p, str) and p.strip() for p in presets)
    ):
        raise TrackCatalogError(f"{ctx}: 'presets' must be a non-empty list of strings")
    presets = [p.strip() for p in presets]

    pr_raw = raw["prompt_rules"]
    if not isinstance(pr_raw, dict):
        raise TrackCatalogError(f"{ctx}: 'prompt_rules' must be a mapping")
    rank_penalty = pr_raw.get("rank_penalty_rule")
    footer = pr_raw.get("prompt_pack_footer")
    stances_raw = pr_raw.get("prompt_pack_stances")
    if not isinstance(rank_penalty, str) or not rank_penalty.strip():
        raise TrackCatalogError(f"{ctx}: prompt_rules.rank_penalty_rule must be non-empty")
    if not isinstance(footer, str) or not footer.strip():
        raise TrackCatalogError(f"{ctx}: prompt_rules.prompt_pack_footer must be non-empty")
    if not isinstance(stances_raw, list) or len(stances_raw) != 3:
        raise TrackCatalogError(f"{ctx}: prompt_rules.prompt_pack_stances must have 3 entries")
    stances: list[PromptPackStance] = []
    for st in stances_raw:
        if not isinstance(st, dict):
            raise TrackCatalogError(f"{ctx}: each prompt_pack_stance must be a mapping")
        lbl = st.get("label")
        bdy = st.get("body")
        if not isinstance(lbl, str) or not lbl.strip():
            raise TrackCatalogError(f"{ctx}: stance 'label' must be non-empty")
        if not isinstance(bdy, str) or not bdy.strip():
            raise TrackCatalogError(f"{ctx}: stance 'body' must be non-empty")
        stances.append(PromptPackStance(label=lbl.strip(), body=bdy.strip()))

    return TrackSpec(
        id=tid,
        display_name=display_name,
        domain_label=domain_label,
        region_enabled=region_enabled,
        topics=topics,
        arxiv_categories=arxiv_cats,
        allowed_arxiv_prefixes=allowed_prefixes,
        arxiv_default_topic=default_topic,
        blocked_keywords=blocked_kw,
        presets=presets,
        prompt_rules=TrackPromptRules(
            rank_penalty_rule=rank_penalty.strip(),
            prompt_pack_footer=footer.strip(),
            prompt_pack_stances=tuple(stances),
        ),
    )


def load_track_catalog(catalog_dir: str | Path | None = None) -> dict[str, TrackSpec]:
    """Load all track YAML specs from package data or an override directory (T2, T3)."""
    catalog: dict[str, TrackSpec] = {}
    if catalog_dir is not None:
        base = Path(catalog_dir)
        if not base.is_dir():
            raise TrackCatalogError(f"Track catalog directory not found: {base}")
        yaml_files = sorted(base.glob("*.yaml"))
        for yf in yaml_files:
            raw = yaml.safe_load(yf.read_text(encoding="utf-8"))
            spec = _parse_track_spec(raw, str(yf))
            if spec.id != yf.stem:
                raise TrackCatalogError(
                    f"{yf}: track id '{spec.id}' must match filename stem '{yf.stem}'"
                )
            catalog[spec.id] = spec
    else:
        pkg = resources.files("scrip.tracks")
        entries = sorted(
            (e for e in pkg.iterdir() if e.name.endswith(".yaml")),
            key=lambda e: e.name,
        )
        for entry in entries:
            raw = yaml.safe_load(entry.read_text(encoding="utf-8"))
            spec = _parse_track_spec(raw, f"scrip.tracks/{entry.name}")
            stem = entry.name[:-5]
            if spec.id != stem:
                raise TrackCatalogError(
                    f"scrip.tracks/{entry.name}: track id '{spec.id}' must match '{stem}'"
                )
            catalog[spec.id] = spec

    if not catalog:
        raise TrackCatalogError("Track catalog is empty")
    return catalog


def load_track(track_id: str, catalog_dir: str | Path | None = None) -> TrackSpec:
    """Load a single track spec by ID."""
    catalog = load_track_catalog(catalog_dir=catalog_dir)
    if track_id not in catalog:
        raise TrackCatalogError(
            f"Unknown track {track_id!r}; expected one of {sorted(catalog.keys())}"
        )
    return catalog[track_id]


def validate_track_catalog(
    catalog: dict[str, TrackSpec] | None = None,
    *,
    catalog_dir: str | Path | None = None,
    presets_dir: str | Path | None = None,
) -> dict[str, TrackSpec]:
    """Validate all tracks and cross-check every referenced preset's sources and tracks."""
    from scrip.presets import load_preset

    cat = catalog if catalog is not None else load_track_catalog(catalog_dir=catalog_dir)
    for tid, spec in cat.items():
        for preset_name in spec.presets:
            preset = load_preset(preset_name, track=tid, presets_dir=presets_dir)
            sources = preset.get("sources")
            if not isinstance(sources, list):
                raise TrackCatalogError(
                    f"Preset '{tid}/{preset_name}' must contain a 'sources' list"
                )
            for idx, src in enumerate(sources):
                if not isinstance(src, dict):
                    raise TrackCatalogError(
                        f"Preset '{tid}/{preset_name}' source[{idx}] must be a mapping"
                    )
                src_track = src.get("track")
                if src_track not in cat:
                    raise TrackCatalogError(
                        f"Preset '{tid}/{preset_name}' source[{idx}] references unknown "
                        f"track {src_track!r}"
                    )
                if src_track != tid:
                    raise TrackCatalogError(
                        f"Preset '{tid}/{preset_name}' source[{idx}] has track {src_track!r} "
                        f"but belongs to track '{tid}'"
                    )
                src_region = src.get("region")
                if spec.region_enabled and src_region not in ("india", "global"):
                    raise TrackCatalogError(
                        f"Preset '{tid}/{preset_name}' source[{idx}] requires region in "
                        f"('india', 'global'), got {src_region!r}"
                    )
                if not spec.region_enabled and src_region is not None:
                    raise TrackCatalogError(
                        f"Preset '{tid}/{preset_name}' source[{idx}] must have region=null "
                        f"for track '{tid}'"
                    )
                for th in src.get("topic_hints") or []:
                    if th not in spec.topics:
                        raise TrackCatalogError(
                            f"Preset '{tid}/{preset_name}' source[{idx}] references unknown "
                            f"topic '{th}'"
                        )
    return cat
