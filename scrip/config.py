"""Configuration loader and strict schema validator for profile.yaml and sources.yaml."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from scrip.tracks import TrackCatalogError, TrackSpec, load_track_catalog


class ConfigError(ValueError):
    """Raised when profile.yaml or sources.yaml is missing or fails schema validation."""


@dataclass(frozen=True)
class DailyConfig:
    deep_count: int
    skim_count: int
    deep_expiry_days: int
    skim_expiry_days: int


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    model: str
    lite_model: str
    temperature: float
    daily_call_budget: int


@dataclass(frozen=True)
class LimitsConfig:
    fresh_window_days: int = 7
    fresh_window_relaxed_days: int = 14
    prefilter_size: int = 40
    title_jaccard: float = 0.8
    dedup_window_days: int = 3
    topic_window_days: int = 30
    region_window_days: int = 7
    region_bonus: float = 0.15
    threads_per_run: int = 3
    stale_days: int = 21
    queue_cap: int = 50
    source_failure_limit: int = 5
    fetch_timeout_seconds: int = 15
    max_items_per_feed: int = 50
    index_cap_per_source: int = 5000
    index_cap_total_mb: int = 20
    more_days: int = 7
    mute_days: int = 30
    min_global_in_prefilter: int = 8
    track_window_days: int = 7
    track_bonus: float = 0.50
    track_guard_gap: float = 0.15
    track_guard_min_score: float = 0.40
    min_per_track_in_prefilter: int = 8


@dataclass(frozen=True)
class TrackProfileConfig:
    """Merged per-track configuration (user choices + catalog defaults + overrides)."""

    id: str
    topics: list[str]
    interests: str
    preset: str
    region_mix: dict[str, float] | None
    topic_keywords: dict[str, list[str]]
    blocked_keywords: list[str]
    arxiv_categories: list[str]
    overrides: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProfileConfig:
    owner_github_username: str
    timezone: str
    interests: str
    level: str
    region_mix: dict[str, float]
    topics: list[str]
    topic_keywords: dict[str, list[str]]
    daily: DailyConfig
    lanes: dict[str, float]
    llm: LLMConfig
    allow_paywalled: bool
    max_excerpt_chars: int
    blocked_domains: list[str] = field(default_factory=list)
    blocked_keywords: list[str] = field(default_factory=list)
    arxiv_categories: list[str] = field(default_factory=list)
    limits: LimitsConfig = field(default_factory=LimitsConfig)
    schema_version: int = 0
    track_mix: dict[str, float] = field(default_factory=lambda: {"finance": 1.0})
    tracks: dict[str, TrackProfileConfig] = field(default_factory=dict)
    catalog_dir: str | None = None

    def active_tracks(self) -> list[str]:
        """Return track IDs with positive weight in track_mix (T5)."""
        return [tid for tid, w in self.track_mix.items() if w > 0.0]

    def is_single_track(self) -> bool:
        return len(self.active_tracks()) == 1

    def primary_track(self) -> str:
        active = self.active_tracks()
        return active[0] if active else "finance"

    def get_catalog(self) -> dict[str, TrackSpec]:
        return load_track_catalog(catalog_dir=self.catalog_dir)

    def get_track_spec(self, track_id: str) -> TrackSpec:
        cat = self.get_catalog()
        if track_id not in cat:
            raise ConfigError(f"Unknown track '{track_id}'")
        return cat[track_id]

    def blocked_keywords_for_track(self, track_id: str) -> list[str]:
        """Return global blocked_keywords plus track-specific blocked_keywords (T16)."""
        out = list(self.blocked_keywords)
        tr = self.tracks.get(track_id)
        if tr is not None:
            for kw in tr.blocked_keywords:
                if kw not in out:
                    out.append(kw)
        return out


_REQUIRED_V1_KEYS = (
    "owner_github_username",
    "timezone",
    "interests",
    "level",
    "region_mix",
    "topics",
    "topic_keywords",
    "daily",
    "lanes",
    "llm",
    "allow_paywalled",
    "max_excerpt_chars",
    "blocked_domains",
    "blocked_keywords",
    "arxiv_categories",
)

_ALLOWED_V1_KEYS = frozenset((*_REQUIRED_V1_KEYS, "limits", "schema_version"))

_REQUIRED_V2_KEYS = (
    "schema_version",
    "owner_github_username",
    "timezone",
    "level",
    "track_mix",
    "tracks",
    "daily",
    "lanes",
    "llm",
)

_ALLOWED_V2_KEYS = frozenset(
    (
        *_REQUIRED_V2_KEYS,
        "allow_paywalled",
        "max_excerpt_chars",
        "blocked_domains",
        "blocked_keywords",
        "limits",
    )
)

_TRACK_ENTRY_ALLOWED_KEYS = frozenset(
    ("topics", "interests", "preset", "region_mix", "overrides")
)
_TRACK_OVERRIDES_ALLOWED_KEYS = frozenset(
    ("topic_keywords", "blocked_keywords", "arxiv_categories")
)

_REGION_KEYS = ("india", "global")
_DAILY_KEYS = ("deep_count", "skim_count", "deep_expiry_days", "skim_expiry_days")
_LANE_KEYS = ("fresh", "thread", "archive", "research")
_LLM_KEYS = ("provider", "model", "lite_model", "temperature", "daily_call_budget")

_LIMIT_DEFAULTS: dict[str, int | float] = {
    "fresh_window_days": 7,
    "fresh_window_relaxed_days": 14,
    "prefilter_size": 40,
    "title_jaccard": 0.8,
    "dedup_window_days": 3,
    "topic_window_days": 30,
    "region_window_days": 7,
    "region_bonus": 0.15,
    "threads_per_run": 3,
    "stale_days": 21,
    "queue_cap": 50,
    "source_failure_limit": 5,
    "fetch_timeout_seconds": 15,
    "max_items_per_feed": 50,
    "index_cap_per_source": 5000,
    "index_cap_total_mb": 20,
    "more_days": 7,
    "mute_days": 30,
    "min_global_in_prefilter": 8,
    "track_window_days": 7,
    "track_bonus": 0.50,
    "track_guard_gap": 0.15,
    "track_guard_min_score": 0.40,
    "min_per_track_in_prefilter": 8,
}

_FLOAT_0_TO_1_LIMITS = frozenset(
    ("region_bonus", "track_bonus", "track_guard_gap", "track_guard_min_score")
)


def _reject_unknown_keys(
    data: dict[str, Any], allowed: set[str] | frozenset[str], ctx: str
) -> None:
    for key in data:
        if key not in allowed:
            raise ConfigError(f"{ctx}: unknown key '{key}'")


def _require_non_empty_str(data: dict[str, Any], key: str, ctx: str) -> str:
    val = data.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ConfigError(f"{ctx}: '{key}' must be a non-empty string")
    return val.strip()


def _require_str_list(
    data: dict[str, Any], key: str, ctx: str, *, allow_empty: bool = False
) -> list[str]:
    val = data.get(key)
    if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
        raise ConfigError(f"{ctx}: '{key}' must be a list of non-empty strings")
    if not allow_empty and len(val) == 0:
        raise ConfigError(f"{ctx}: '{key}' must not be empty")
    return [x.strip() for x in val]


def _require_positive_int(data: dict[str, Any], key: str, ctx: str) -> int:
    val = data.get(key)
    if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
        raise ConfigError(f"{ctx}: '{key}' must be a positive integer")
    return val


def _require_number(data: dict[str, Any], key: str, ctx: str) -> float:
    val = data.get(key)
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ConfigError(f"{ctx}: '{key}' must be a number")
    return float(val)


def _validate_weights(
    raw: Any, expected_keys: tuple[str, ...], ctx: str
) -> dict[str, float]:
    if not isinstance(raw, dict):
        raise ConfigError(f"{ctx}: must be a mapping")
    _reject_unknown_keys(raw, set(expected_keys), ctx)
    weights: dict[str, float] = {}
    for key in expected_keys:
        if key not in raw:
            raise ConfigError(f"{ctx}: missing required key '{key}'")
        val = _require_number(raw, key, ctx)
        if val < 0.0 or val > 1.0:
            raise ConfigError(f"{ctx}: '{key}' must be between 0.0 and 1.0")
        weights[key] = val
    total = sum(weights.values())
    if abs(total - 1.0) > 0.001:
        raise ConfigError(f"{ctx}: weights must sum to 1.0 within 0.001 (got {total:.4f})")
    return weights


def _validate_limits(raw: Any, ctx: str) -> LimitsConfig:
    if raw is None:
        return LimitsConfig()
    if not isinstance(raw, dict):
        raise ConfigError(f"{ctx}: 'limits' must be a mapping")
    _reject_unknown_keys(raw, set(_LIMIT_DEFAULTS), f"{ctx} limits")

    parsed: dict[str, int | float] = {}
    for key, default in _LIMIT_DEFAULTS.items():
        if key not in raw:
            parsed[key] = default
            continue
        if key == "title_jaccard":
            val = _require_number(raw, key, f"{ctx} limits")
            if not (0.0 < val <= 1.0):
                raise ConfigError(f"{ctx} limits: '{key}' must satisfy 0.0 < value <= 1.0")
            parsed[key] = val
        elif key in _FLOAT_0_TO_1_LIMITS:
            val = _require_number(raw, key, f"{ctx} limits")
            if not (0.0 <= val <= 1.0):
                raise ConfigError(f"{ctx} limits: '{key}' must satisfy 0.0 <= value <= 1.0")
            parsed[key] = val
        else:
            parsed[key] = _require_positive_int(raw, key, f"{ctx} limits")

    return LimitsConfig(**parsed)  # type: ignore[arg-type]


def _validate_daily(daily_raw: Any, ctx: str) -> DailyConfig:
    if not isinstance(daily_raw, dict):
        raise ConfigError(f"{ctx}: 'daily' must be a mapping")
    _reject_unknown_keys(daily_raw, set(_DAILY_KEYS), f"{ctx} daily")
    for key in _DAILY_KEYS:
        if key not in daily_raw:
            raise ConfigError(f"{ctx} daily: missing required key '{key}'")
    return DailyConfig(
        deep_count=_require_positive_int(daily_raw, "deep_count", f"{ctx} daily"),
        skim_count=_require_positive_int(daily_raw, "skim_count", f"{ctx} daily"),
        deep_expiry_days=_require_positive_int(daily_raw, "deep_expiry_days", f"{ctx} daily"),
        skim_expiry_days=_require_positive_int(daily_raw, "skim_expiry_days", f"{ctx} daily"),
    )


def _validate_llm(llm_raw: Any, ctx: str) -> LLMConfig:
    if not isinstance(llm_raw, dict):
        raise ConfigError(f"{ctx}: 'llm' must be a mapping")
    _reject_unknown_keys(llm_raw, set(_LLM_KEYS), f"{ctx} llm")
    for key in _LLM_KEYS:
        if key not in llm_raw:
            raise ConfigError(f"{ctx} llm: missing required key '{key}'")
    provider = _require_non_empty_str(llm_raw, "provider", f"{ctx} llm")
    if provider != "gemini":
        raise ConfigError(f"{ctx} llm: 'provider' must be 'gemini' (got '{provider}')")
    model = _require_non_empty_str(llm_raw, "model", f"{ctx} llm")
    lite_model = _require_non_empty_str(llm_raw, "lite_model", f"{ctx} llm")
    temperature = _require_number(llm_raw, "temperature", f"{ctx} llm")
    if not (0.0 <= temperature <= 2.0):
        raise ConfigError(f"{ctx} llm: 'temperature' must be between 0.0 and 2.0")
    daily_call_budget = _require_positive_int(llm_raw, "daily_call_budget", f"{ctx} llm")
    return LLMConfig(
        provider=provider,
        model=model,
        lite_model=lite_model,
        temperature=temperature,
        daily_call_budget=daily_call_budget,
    )


def _validate_arxiv_categories_for_track(
    cats: list[str], spec: TrackSpec, ctx: str
) -> list[str]:
    prefixes = spec.allowed_arxiv_prefixes
    for cat in cats:
        if not any(cat.startswith(p) for p in prefixes):
            pref_display = ", ".join(repr(p) for p in prefixes)
            raise ConfigError(
                f"{ctx}: 'arxiv_categories' entry '{cat}' must start with {pref_display}"
            )
    return cats


def resolve_owner_username(
    raw_owner: str,
    env: Mapping[str, str] | None = None,
) -> str:
    """Resolve owner_github_username, handling AUTO via GitHub Actions env vars (S4, Q5B)."""
    if raw_owner != "AUTO":
        return raw_owner
    source = os.environ if env is None else env
    owner = source.get("GITHUB_REPOSITORY_OWNER", "").strip()
    if owner:
        return owner
    repo = source.get("GITHUB_REPOSITORY", "").strip()
    if "/" in repo:
        prefix = repo.split("/", 1)[0].strip()
        if prefix:
            return prefix
    raise ConfigError(
        "owner_github_username is AUTO but no repository owner could be determined"
    )


def _load_profile_v1(
    raw: dict[str, Any],
    ctx: str,
    schema_version: int,
    catalog: dict[str, TrackSpec],
    catalog_dir: str | None,
) -> ProfileConfig:
    _reject_unknown_keys(raw, _ALLOWED_V1_KEYS, ctx)
    for key in _REQUIRED_V1_KEYS:
        if key not in raw:
            raise ConfigError(f"{ctx}: missing required key '{key}'")

    owner = resolve_owner_username(
        _require_non_empty_str(raw, "owner_github_username", ctx)
    )
    tz_name = _require_non_empty_str(raw, "timezone", ctx)
    try:
        ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ConfigError(f"{ctx}: invalid IANA timezone '{tz_name}' for 'timezone'") from exc

    interests = _require_non_empty_str(raw, "interests", ctx)
    level = _require_non_empty_str(raw, "level", ctx)
    region_mix = _validate_weights(raw["region_mix"], _REGION_KEYS, f"{ctx} region_mix")

    topics = _require_str_list(raw, "topics", ctx)
    if len(set(topics)) != len(topics):
        raise ConfigError(f"{ctx}: 'topics' must not contain duplicates")

    tk_raw = raw["topic_keywords"]
    if not isinstance(tk_raw, dict):
        raise ConfigError(f"{ctx}: 'topic_keywords' must be a mapping")
    _reject_unknown_keys(tk_raw, set(topics), f"{ctx} topic_keywords")
    topic_keywords: dict[str, list[str]] = {}
    for topic in topics:
        if topic not in tk_raw:
            raise ConfigError(f"{ctx} topic_keywords: missing keyword list for '{topic}'")
        topic_keywords[topic] = _require_str_list(tk_raw, topic, f"{ctx} topic_keywords")

    daily = _validate_daily(raw["daily"], ctx)
    lanes = _validate_weights(raw["lanes"], _LANE_KEYS, f"{ctx} lanes")
    llm = _validate_llm(raw["llm"], ctx)

    allow_paywalled = raw["allow_paywalled"]
    if not isinstance(allow_paywalled, bool):
        raise ConfigError(f"{ctx}: 'allow_paywalled' must be a boolean")

    max_excerpt_chars = raw["max_excerpt_chars"]
    if (
        isinstance(max_excerpt_chars, bool)
        or not isinstance(max_excerpt_chars, int)
        or not (100 <= max_excerpt_chars <= 2000)
    ):
        raise ConfigError(f"{ctx}: 'max_excerpt_chars' must be an integer between 100 and 2000")

    blocked_domains = _require_str_list(raw, "blocked_domains", ctx, allow_empty=True)
    blocked_keywords = _require_str_list(raw, "blocked_keywords", ctx, allow_empty=True)
    arxiv_categories = _require_str_list(raw, "arxiv_categories", ctx)
    fin_spec = catalog["finance"]
    _validate_arxiv_categories_for_track(arxiv_categories, fin_spec, ctx)

    limits = _validate_limits(raw.get("limits"), ctx) if "limits" in raw else LimitsConfig()

    fin_track = TrackProfileConfig(
        id="finance",
        topics=topics,
        interests=interests,
        preset="custom",
        region_mix=region_mix,
        topic_keywords=topic_keywords,
        blocked_keywords=blocked_keywords,
        arxiv_categories=arxiv_categories,
        overrides={
            "topic_keywords": topic_keywords,
            "blocked_keywords": blocked_keywords,
            "arxiv_categories": arxiv_categories,
        },
    )

    return ProfileConfig(
        owner_github_username=owner,
        timezone=tz_name,
        interests=interests,
        level=level,
        region_mix=region_mix,
        topics=topics,
        topic_keywords=topic_keywords,
        daily=daily,
        lanes=lanes,
        llm=llm,
        allow_paywalled=allow_paywalled,
        max_excerpt_chars=max_excerpt_chars,
        blocked_domains=blocked_domains,
        blocked_keywords=blocked_keywords,
        arxiv_categories=arxiv_categories,
        limits=limits,
        schema_version=schema_version,
        track_mix={"finance": 1.0},
        tracks={"finance": fin_track},
        catalog_dir=catalog_dir,
    )


def _load_profile_v2(
    raw: dict[str, Any],
    ctx: str,
    catalog: dict[str, TrackSpec],
    catalog_dir: str | None,
) -> ProfileConfig:
    _reject_unknown_keys(raw, _ALLOWED_V2_KEYS, ctx)
    for key in _REQUIRED_V2_KEYS:
        if key not in raw:
            raise ConfigError(f"{ctx}: missing required key '{key}'")

    owner = resolve_owner_username(
        _require_non_empty_str(raw, "owner_github_username", ctx)
    )
    tz_name = _require_non_empty_str(raw, "timezone", ctx)
    try:
        ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ConfigError(f"{ctx}: invalid IANA timezone '{tz_name}' for 'timezone'") from exc

    level = _require_non_empty_str(raw, "level", ctx)

    tm_raw = raw["track_mix"]
    if not isinstance(tm_raw, dict) or not tm_raw:
        raise ConfigError(f"{ctx}: 'track_mix' must be a non-empty mapping")
    track_mix: dict[str, float] = {}
    for tid, _w_raw in tm_raw.items():
        if tid not in catalog:
            raise ConfigError(f"{ctx} track_mix: unknown track '{tid}'")
        val = _require_number(tm_raw, tid, f"{ctx} track_mix")
        if val < 0.0 or val > 1.0:
            raise ConfigError(f"{ctx} track_mix: '{tid}' must be between 0.0 and 1.0")
        track_mix[tid] = val
    total_w = sum(track_mix.values())
    if abs(total_w - 1.0) > 0.001:
        raise ConfigError(
            f"{ctx} track_mix: weights must sum to 1.0 within 0.001 (got {total_w:.4f})"
        )
    active_ids = [tid for tid, w in track_mix.items() if w > 0.0]
    if not active_ids:
        raise ConfigError(f"{ctx} track_mix: at least one track must have weight > 0")

    tracks_raw = raw["tracks"]
    if not isinstance(tracks_raw, dict) or not tracks_raw:
        raise ConfigError(f"{ctx}: 'tracks' must be a non-empty mapping")
    for tid in tracks_raw:
        if tid not in catalog:
            raise ConfigError(f"{ctx} tracks: unknown track '{tid}'")
    for tid in active_ids:
        if tid not in tracks_raw:
            raise ConfigError(f"{ctx} tracks: missing configuration for active track '{tid}'")

    tracks_parsed: dict[str, TrackProfileConfig] = {}
    for tid, tr_raw in tracks_raw.items():
        tctx = f"{ctx} tracks.{tid}"
        if not isinstance(tr_raw, dict):
            raise ConfigError(f"{tctx}: must be a mapping")
        _reject_unknown_keys(tr_raw, _TRACK_ENTRY_ALLOWED_KEYS, tctx)
        spec = catalog[tid]

        t_topics = _require_str_list(tr_raw, "topics", tctx)
        if len(set(t_topics)) != len(t_topics):
            raise ConfigError(f"{tctx}: 'topics' must not contain duplicates")
        t_interests = _require_non_empty_str(tr_raw, "interests", tctx)
        t_preset = _require_non_empty_str(tr_raw, "preset", tctx)
        if t_preset != "custom" and t_preset not in spec.presets:
            raise ConfigError(
                f"{tctx}: unknown preset '{t_preset}' (expected 'custom' or one of {spec.presets})"
            )

        if spec.region_enabled:
            if "region_mix" not in tr_raw or tr_raw["region_mix"] is None:
                raise ConfigError(f"{tctx}: missing required key 'region_mix'")
            t_region_mix: dict[str, float] | None = _validate_weights(
                tr_raw["region_mix"], _REGION_KEYS, f"{tctx} region_mix"
            )
        else:
            if "region_mix" in tr_raw and tr_raw["region_mix"] is not None:
                raise ConfigError(
                    f"{tctx}: 'region_mix' is not allowed for track '{tid}' (region_enabled=false)"
                )
            t_region_mix = None

        overrides_raw = tr_raw.get("overrides")
        overrides: dict[str, Any] = {}
        ov_tk: dict[str, list[str]] = {}
        ov_blocked: list[str] | None = None
        ov_arxiv: list[str] | None = None
        if overrides_raw is not None:
            octx = f"{tctx}.overrides"
            if not isinstance(overrides_raw, dict):
                raise ConfigError(f"{octx}: must be a mapping")
            _reject_unknown_keys(overrides_raw, _TRACK_OVERRIDES_ALLOWED_KEYS, octx)
            if "topic_keywords" in overrides_raw:
                tk_map = overrides_raw["topic_keywords"]
                if not isinstance(tk_map, dict):
                    raise ConfigError(f"{octx}: 'topic_keywords' must be a mapping")
                for k, _ in tk_map.items():
                    if not isinstance(k, str) or not k.strip():
                        raise ConfigError(f"{octx} topic_keywords: topic key must be non-empty")
                    ov_tk[k.strip()] = _require_str_list(tk_map, k, f"{octx} topic_keywords")
                overrides["topic_keywords"] = ov_tk
            if "blocked_keywords" in overrides_raw:
                ov_blocked = _require_str_list(
                    overrides_raw, "blocked_keywords", octx, allow_empty=True
                )
                overrides["blocked_keywords"] = ov_blocked
            if "arxiv_categories" in overrides_raw:
                ov_arxiv = _require_str_list(overrides_raw, "arxiv_categories", octx)
                _validate_arxiv_categories_for_track(ov_arxiv, spec, octx)
                overrides["arxiv_categories"] = ov_arxiv

        merged_tk: dict[str, list[str]] = {}
        for t in t_topics:
            if t in ov_tk:
                merged_tk[t] = list(ov_tk[t])
            elif t in spec.topics:
                merged_tk[t] = list(spec.topics[t])
            else:
                raise ConfigError(
                    f"{tctx}: unknown topic '{t}' not in track '{tid}' catalog or overrides"
                )

        merged_blocked = (
            list(ov_blocked) if ov_blocked is not None else list(spec.blocked_keywords)
        )
        merged_arxiv = (
            list(ov_arxiv) if ov_arxiv is not None else list(spec.arxiv_categories)
        )
        _validate_arxiv_categories_for_track(merged_arxiv, spec, tctx)

        tracks_parsed[tid] = TrackProfileConfig(
            id=tid,
            topics=t_topics,
            interests=t_interests,
            preset=t_preset,
            region_mix=t_region_mix,
            topic_keywords=merged_tk,
            blocked_keywords=merged_blocked,
            arxiv_categories=merged_arxiv,
            overrides=overrides,
        )

    daily = _validate_daily(raw["daily"], ctx)
    lanes = _validate_weights(raw["lanes"], _LANE_KEYS, f"{ctx} lanes")
    llm = _validate_llm(raw["llm"], ctx)

    allow_paywalled = raw.get("allow_paywalled", False)
    if not isinstance(allow_paywalled, bool):
        raise ConfigError(f"{ctx}: 'allow_paywalled' must be a boolean")

    max_excerpt_chars = raw.get("max_excerpt_chars", 600)
    if (
        isinstance(max_excerpt_chars, bool)
        or not isinstance(max_excerpt_chars, int)
        or not (100 <= max_excerpt_chars <= 2000)
    ):
        raise ConfigError(f"{ctx}: 'max_excerpt_chars' must be an integer between 100 and 2000")

    blocked_domains = (
        _require_str_list(raw, "blocked_domains", ctx, allow_empty=True)
        if "blocked_domains" in raw
        else []
    )
    global_blocked_kw = (
        _require_str_list(raw, "blocked_keywords", ctx, allow_empty=True)
        if "blocked_keywords" in raw
        else []
    )
    limits = _validate_limits(raw.get("limits"), ctx) if "limits" in raw else LimitsConfig()

    # Build merged convenience views across active tracks (preserving exact finance-only behavior)
    merged_topics: list[str] = []
    merged_tk_all: dict[str, list[str]] = {}
    merged_arxiv_all: list[str] = []
    merged_blocked_all: list[str] = list(global_blocked_kw)
    interests_parts: list[str] = []
    merged_region_mix: dict[str, float] = {"india": 0.8, "global": 0.2}

    for tid in active_ids:
        tr = tracks_parsed[tid]
        interests_parts.append(tr.interests)
        for t in tr.topics:
            if t not in merged_topics:
                merged_topics.append(t)
            merged_tk_all[t] = list(tr.topic_keywords[t])
        for cat in tr.arxiv_categories:
            if cat not in merged_arxiv_all:
                merged_arxiv_all.append(cat)
        for kw in tr.blocked_keywords:
            if kw not in merged_blocked_all:
                merged_blocked_all.append(kw)
        if tr.region_mix is not None:
            merged_region_mix = dict(tr.region_mix)

    combined_interests = (
        interests_parts[0]
        if len(interests_parts) == 1
        else "; ".join(
            f"{catalog[tid].display_name}: {tracks_parsed[tid].interests}" for tid in active_ids
        )
    )

    return ProfileConfig(
        owner_github_username=owner,
        timezone=tz_name,
        interests=combined_interests,
        level=level,
        region_mix=merged_region_mix,
        topics=merged_topics,
        topic_keywords=merged_tk_all,
        daily=daily,
        lanes=lanes,
        llm=llm,
        allow_paywalled=allow_paywalled,
        max_excerpt_chars=max_excerpt_chars,
        blocked_domains=blocked_domains,
        blocked_keywords=merged_blocked_all,
        arxiv_categories=merged_arxiv_all,
        limits=limits,
        schema_version=2,
        track_mix=track_mix,
        tracks=tracks_parsed,
        catalog_dir=catalog_dir,
    )


def load_profile(
    path: str | Path = "profile.yaml",
    *,
    catalog_dir: str | Path | None = None,
) -> ProfileConfig:
    """Load and strictly validate profile.yaml (schema 1 or 2), raising ConfigError on error."""
    profile_path = Path(path)
    ctx = str(profile_path)
    if not profile_path.exists():
        raise ConfigError(f"Config file not found: {profile_path}")

    try:
        raw = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {profile_path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError(f"{ctx}: top-level value must be a mapping")

    schema_version = 0
    if "schema_version" in raw:
        raw_sv = raw["schema_version"]
        if isinstance(raw_sv, bool) or not isinstance(raw_sv, int) or raw_sv < 0:
            raise ConfigError(f"{ctx}: 'schema_version' must be a non-negative integer")
        schema_version = raw_sv

    try:
        catalog = load_track_catalog(catalog_dir=catalog_dir)
    except TrackCatalogError as exc:
        raise ConfigError(f"Track catalog error: {exc}") from exc

    cat_dir_str = str(catalog_dir) if catalog_dir is not None else None

    if schema_version >= 2 or ("track_mix" in raw or "tracks" in raw):
        return _load_profile_v2(raw, ctx, catalog, cat_dir_str)
    return _load_profile_v1(raw, ctx, schema_version, catalog, cat_dir_str)


def _is_valid_source_id(val: str) -> bool:
    return bool(val) and all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in val)


@dataclass(frozen=True)
class ArchiveConfig:
    enabled: bool
    type: str
    url: str | None


@dataclass(frozen=True)
class SourceConfig:
    id: str
    name: str
    homepage: str
    feed_url: str | None
    region: str | None
    tier: str
    default_kind: str
    kind_mode: str
    access: str
    topic_hints: list[str]
    archive: ArchiveConfig
    enabled: bool
    track: str = "finance"


_SOURCE_BASE_KEYS = frozenset(
    (
        "id",
        "name",
        "homepage",
        "feed_url",
        "region",
        "tier",
        "default_kind",
        "kind_mode",
        "access",
        "topic_hints",
        "archive",
        "enabled",
    )
)
_SOURCE_ALLOWED_KEYS = frozenset((*_SOURCE_BASE_KEYS, "track"))
_ARCHIVE_KEYS = frozenset(("enabled", "type", "url"))
_VALID_REGIONS = frozenset(("india", "global"))
_VALID_TIERS = frozenset(("core", "trusted", "experimental"))
_VALID_KINDS = frozenset(("news", "analysis", "explainer", "research", "story"))
_VALID_KIND_MODES = frozenset(("fixed", "auto"))
_VALID_ACCESS = frozenset(("free", "metered", "paywalled", "unknown"))
_VALID_ARCHIVE_TYPES = frozenset(("sitemap", "archive_page", "none"))


def _require_https_url(val: Any, key: str, ctx: str, *, allow_null: bool = False) -> str | None:
    if val is None and allow_null:
        return None
    if not isinstance(val, str) or not val.startswith("https://") or len(val) <= len("https://"):
        raise ConfigError(f"{ctx}: '{key}' must be an https URL")
    return val.strip()


def load_sources(
    path: str | Path = "sources.yaml",
    allowed_topics: list[str] | None = None,
    *,
    catalog_dir: str | Path | None = None,
    require_track: bool = False,
) -> list[SourceConfig]:
    """Load and strictly validate sources.yaml per B6.2, B17 R5, and Tracks 3.2."""
    src_path = Path(path)
    ctx = str(src_path)
    if not src_path.exists():
        raise ConfigError(f"Sources file not found: {src_path}")

    try:
        raw = yaml.safe_load(src_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {src_path}: {exc}") from exc

    if not isinstance(raw, list):
        raise ConfigError(f"{ctx}: top-level value must be a list")

    try:
        catalog = load_track_catalog(catalog_dir=catalog_dir)
    except TrackCatalogError as exc:
        raise ConfigError(f"Track catalog error: {exc}") from exc

    seen_ids: set[str] = set()
    allowed_topic_set = set(allowed_topics) if allowed_topics is not None else None
    sources: list[SourceConfig] = []

    for idx, entry in enumerate(raw):
        ectx = f"{ctx}[{idx}]"
        if not isinstance(entry, dict):
            raise ConfigError(f"{ectx}: each source must be a mapping")
        _reject_unknown_keys(entry, _SOURCE_ALLOWED_KEYS, ectx)
        for key in _SOURCE_BASE_KEYS:
            if key not in entry:
                raise ConfigError(f"{ectx}: missing required key '{key}'")

        if "track" in entry:
            track = _require_non_empty_str(entry, "track", ectx)
            if track not in catalog:
                raise ConfigError(
                    f"{ectx}: unknown 'track' '{track}' (expected one of {sorted(catalog.keys())})"
                )
        elif require_track:
            raise ConfigError(f"{ectx}: missing required key 'track'")
        else:
            track = "finance"

        track_spec = catalog[track]

        sid = _require_non_empty_str(entry, "id", ectx)
        if not _is_valid_source_id(sid):
            raise ConfigError(
                f"{ectx}: 'id' must contain only lowercase letters, digits, and hyphens"
            )
        if sid in seen_ids:
            raise ConfigError(f"{ectx}: duplicate source 'id' '{sid}'")
        seen_ids.add(sid)

        name = _require_non_empty_str(entry, "name", ectx)
        homepage = _require_https_url(entry["homepage"], "homepage", ectx)
        assert homepage is not None
        feed_url = _require_https_url(entry["feed_url"], "feed_url", ectx, allow_null=True)

        raw_region = entry["region"]
        if track_spec.region_enabled:
            region = _require_non_empty_str(entry, "region", ectx)
            if region not in _VALID_REGIONS:
                raise ConfigError(f"{ectx}: invalid 'region' '{region}'")
        else:
            if raw_region is not None:
                raise ConfigError(
                    f"{ectx}: 'region' must be null for track '{track}' (got {raw_region!r})"
                )
            region = None

        tier = _require_non_empty_str(entry, "tier", ectx)
        if tier not in _VALID_TIERS:
            raise ConfigError(f"{ectx}: invalid 'tier' '{tier}'")

        default_kind = _require_non_empty_str(entry, "default_kind", ectx)
        if default_kind not in _VALID_KINDS:
            raise ConfigError(f"{ectx}: invalid 'default_kind' '{default_kind}'")

        kind_mode = _require_non_empty_str(entry, "kind_mode", ectx)
        if kind_mode not in _VALID_KIND_MODES:
            raise ConfigError(f"{ectx}: invalid 'kind_mode' '{kind_mode}'")

        access = _require_non_empty_str(entry, "access", ectx)
        if access not in _VALID_ACCESS:
            raise ConfigError(f"{ectx}: invalid 'access' '{access}'")

        topic_hints = _require_str_list(entry, "topic_hints", ectx, allow_empty=True)
        if allowed_topic_set is not None:
            for th in topic_hints:
                if th not in allowed_topic_set:
                    raise ConfigError(f"{ectx}: unknown topic '{th}' in 'topic_hints'")

        arch_raw = entry["archive"]
        actx = f"{ectx}.archive"
        if not isinstance(arch_raw, dict):
            raise ConfigError(f"{actx}: 'archive' must be a mapping")
        _reject_unknown_keys(arch_raw, _ARCHIVE_KEYS, actx)
        for key in _ARCHIVE_KEYS:
            if key not in arch_raw:
                raise ConfigError(f"{actx}: missing required key '{key}'")
        if not isinstance(arch_raw["enabled"], bool):
            raise ConfigError(f"{actx}: 'enabled' must be a boolean")
        arch_type = _require_non_empty_str(arch_raw, "type", actx)
        if arch_type not in _VALID_ARCHIVE_TYPES:
            raise ConfigError(f"{actx}: invalid 'type' '{arch_type}'")
        arch_url = _require_https_url(arch_raw["url"], "url", actx, allow_null=True)
        archive = ArchiveConfig(enabled=arch_raw["enabled"], type=arch_type, url=arch_url)

        enabled = entry["enabled"]
        if not isinstance(enabled, bool):
            raise ConfigError(f"{ectx}: 'enabled' must be a boolean")
        if feed_url is None and enabled:
            raise ConfigError(f"{ectx}: 'enabled' must be false when 'feed_url' is null")

        sources.append(
            SourceConfig(
                id=sid,
                name=name,
                homepage=homepage,
                feed_url=feed_url,
                region=region,
                tier=tier,
                default_kind=default_kind,
                kind_mode=kind_mode,
                access=access,
                topic_hints=topic_hints,
                archive=archive,
                enabled=enabled,
                track=track,
            )
        )

    return sources
