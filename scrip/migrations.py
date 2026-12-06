"""Schema version checking and ordered migrations for profile.yaml (Self-Host S10, Tracks 3.3)."""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from scrip.config import ConfigError
from scrip.issues import GitHubClient
from scrip.presets import load_preset

CURRENT_SCHEMA_VERSION = 2

MigrationFn = Callable[[dict[str, Any]], dict[str, Any]]
MigrationStep = tuple[int, int, MigrationFn]


class MigrationError(RuntimeError):
    """Raised when profile.yaml schema migration fails or encounters an invalid version."""


class NewerSchemaVersionError(MigrationError):
    """Raised when profile.yaml has a schema_version newer than this core supports."""


def _migrate_0_to_1(data: dict[str, Any]) -> dict[str, Any]:
    """Initial schema migration: stamp schema_version = 1 on pre-versioned profiles."""
    updated = copy.deepcopy(data)
    updated["schema_version"] = 1
    return updated


def _detect_finance_preset(sources_raw: Any) -> str:
    """Return 'india' if sources match the india preset IDs, otherwise 'custom' (Tracks 3.3)."""
    if not isinstance(sources_raw, list):
        return "custom"
    try:
        india_preset = load_preset("india", track="finance")
    except Exception:
        return "custom"
    india_ids = [s.get("id") for s in (india_preset.get("sources") or []) if isinstance(s, dict)]
    enabled_ids = [
        s.get("id")
        for s in sources_raw
        if isinstance(s, dict) and s.get("enabled", False)
    ]
    all_ids = [s.get("id") for s in sources_raw if isinstance(s, dict)]
    if all_ids == india_ids or (enabled_ids and enabled_ids == india_ids):
        return "india"
    return "custom"


def _migrate_1_to_2_profile(data: dict[str, Any], *, preset_name: str = "custom") -> dict[str, Any]:
    """Migrate profile.yaml dict from schema 1 to schema 2 (Tracks 3.3)."""
    src = copy.deepcopy(data)
    if "tracks" in src and "track_mix" in src:
        src["schema_version"] = 2
        return src

    for req in ("topics", "interests", "region_mix"):
        if req not in src:
            raise ValueError(f"schema 1 profile missing required key '{req}' for 1 -> 2 migration")

    fin_overrides: dict[str, Any] = {}
    if "topic_keywords" in src:
        fin_overrides["topic_keywords"] = copy.deepcopy(src.pop("topic_keywords"))
    if "blocked_keywords" in src:
        fin_overrides["blocked_keywords"] = copy.deepcopy(src.pop("blocked_keywords"))
    if "arxiv_categories" in src:
        fin_overrides["arxiv_categories"] = copy.deepcopy(src.pop("arxiv_categories"))

    fin_block: dict[str, Any] = {
        "topics": copy.deepcopy(src.pop("topics")),
        "interests": src.pop("interests"),
        "preset": preset_name,
        "region_mix": copy.deepcopy(src.pop("region_mix")),
    }
    if fin_overrides:
        fin_block["overrides"] = fin_overrides

    out: dict[str, Any] = {"schema_version": 2}
    for key in ("owner_github_username", "timezone", "level"):
        if key in src:
            out[key] = src.pop(key)
    out["track_mix"] = {"finance": 1.0}
    out["tracks"] = {"finance": fin_block}
    for key in ("daily", "lanes", "llm", "allow_paywalled", "max_excerpt_chars", "blocked_domains"):
        if key in src:
            out[key] = src.pop(key)
    out["blocked_keywords"] = []
    if "limits" in src:
        out["limits"] = src.pop("limits")
    src.pop("schema_version", None)
    for rem_k, rem_v in src.items():
        out[rem_k] = rem_v
    return out


def _migrate_1_to_2(data: dict[str, Any]) -> dict[str, Any]:
    return _migrate_1_to_2_profile(data, preset_name="custom")


DEFAULT_MIGRATIONS: list[MigrationStep] = [
    (0, 1, _migrate_0_to_1),
    (1, 2, _migrate_1_to_2),
]


def _write_text_atomic(path: Path, rendered: str, prefix: str = ".scrip_") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=prefix, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(rendered)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _write_yaml_atomic(path: Path, data: Any) -> None:
    rendered = yaml.safe_dump(
        data,
        sort_keys=False,
        default_flow_style=False,
        allow_unicode=True,
    )
    _write_text_atomic(path, rendered, prefix=".profile_")


def _write_json_atomic(path: Path, data: Any) -> None:
    rendered = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    _write_text_atomic(path, rendered, prefix=".state_")


def _prepare_1_to_2_companion_writes(
    base: Path,
) -> tuple[str, list[tuple[Path, str, Any]]]:
    """Validate and prepare companion file updates (sources, stats, queue) in memory (3.3).

    Raises on any malformed file BEFORE any disk write happens.
    """
    pending: list[tuple[Path, str, Any]] = []
    preset_name = "custom"

    sources_path = base / "sources.yaml"
    if sources_path.exists():
        raw_sources = yaml.safe_load(sources_path.read_text(encoding="utf-8"))
        if not isinstance(raw_sources, list):
            raise ValueError(f"{sources_path}: expected a YAML list during 1 -> 2 migration")
        preset_name = _detect_finance_preset(raw_sources)
        updated_sources = copy.deepcopy(raw_sources)
        changed = False
        for idx, entry in enumerate(updated_sources):
            if not isinstance(entry, dict):
                raise ValueError(f"{sources_path}[{idx}]: expected a mapping")
            if "track" not in entry:
                entry["track"] = "finance"
                changed = True
        if changed:
            pending.append((sources_path, "yaml", updated_sources))

    stats_path = base / "stats.json"
    if stats_path.exists():
        raw_stats = json.loads(stats_path.read_text(encoding="utf-8"))
        if not isinstance(raw_stats, dict):
            raise ValueError(f"{stats_path}: expected a JSON object during 1 -> 2 migration")
        updated_stats = copy.deepcopy(raw_stats)
        days = updated_stats.get("days")
        changed = False
        if isinstance(days, dict):
            for _day_key, day_val in days.items():
                if isinstance(day_val, dict) and "by_track" not in day_val:
                    picks_cnt = int(day_val.get("picks", 0))
                    day_val["by_track"] = {"finance": picks_cnt}
                    changed = True
        if changed:
            pending.append((stats_path, "json", updated_stats))

    queue_path = base / "queue.json"
    if queue_path.exists():
        raw_queue = json.loads(queue_path.read_text(encoding="utf-8"))
        if not isinstance(raw_queue, list):
            raise ValueError(f"{queue_path}: expected a JSON list during 1 -> 2 migration")
        updated_queue = copy.deepcopy(raw_queue)
        changed = False
        for idx, entry in enumerate(updated_queue):
            if not isinstance(entry, dict):
                raise ValueError(f"{queue_path}[{idx}]: expected an object")
            if "track" not in entry:
                entry["track"] = "finance"
                changed = True
        if changed:
            pending.append((queue_path, "json", updated_queue))

    return preset_name, pending


def _resolve_today(data: dict[str, Any] | None, today_str: str | None) -> str:
    if today_str:
        return today_str
    tz_name = "UTC"
    if isinstance(data, dict) and isinstance(data.get("timezone"), str):
        tz_name = data["timezone"]
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = UTC
    return datetime.now(tz).date().isoformat()


def _report_migration_error(
    message: str,
    *,
    dry_run: bool,
    today_str: str,
    gh_client: GitHubClient | None = None,
) -> None:
    """Print migration failure; open at most one [scrip-error] issue per day when live."""
    print(f"Schema migration error: {message}", file=sys.stderr)
    if dry_run:
        return

    client = gh_client
    if client is None:
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
        if not token or not repo:
            return
        client = GitHubClient(token=token, repo=repo)

    title = f"[scrip-error] schema migration failed on {today_str}"
    try:
        existing = client.list_scrip_issues(state="all", per_page=50, label="scrip-error")
        for iss in existing:
            if iss.get("title") == title:
                return
        client.ensure_labels(["scrip", "scrip-error"])
        client.create_issue(
            title=title,
            body=(
                f"Scrip aborted before writing any files because `profile.yaml` schema migration "
                f"failed on {today_str}.\n\n"
                f"**Error:** {message}\n"
            ),
            labels=["scrip", "scrip-error"],
        )
    except Exception as exc:
        print(f"Warning: could not open [scrip-error] issue: {exc}", file=sys.stderr)


def run_migrations(
    repo_root: str | Path = ".",
    *,
    profile_path: str | Path | None = None,
    migrations: Sequence[MigrationStep] | None = None,
    current_version: int = CURRENT_SCHEMA_VERSION,
    dry_run: bool = False,
    gh_client: GitHubClient | None = None,
    today_str: str | None = None,
) -> int:
    """Run ordered schema_version migrations on profile.yaml and companion state files.

    - Missing ``schema_version`` is treated as 0 and migrated along ``migrations``.
    - If ``schema_version > current_version`` or any step fails, nothing is written;
      one ``[scrip-error]`` issue per day is opened only when ``not dry_run`` and
      GitHub credentials (or ``gh_client``) are present, then ``MigrationError`` is raised.
    - When ``dry_run=True``, validates and simulates in memory without modifying files.
    """
    base = Path(repo_root)
    target = Path(profile_path) if profile_path is not None else (base / "profile.yaml")
    if not target.exists():
        raise ConfigError(f"Profile file not found: {target}")

    try:
        raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        err = f"Invalid YAML in {target}: {exc}"
        _report_migration_error(
            err, dry_run=dry_run, today_str=_resolve_today(None, today_str), gh_client=gh_client
        )
        raise MigrationError(err) from exc

    if not isinstance(raw, dict):
        err = f"{target}: top-level value must be a YAML mapping"
        _report_migration_error(
            err, dry_run=dry_run, today_str=_resolve_today(None, today_str), gh_client=gh_client
        )
        raise MigrationError(err)

    resolved_today = _resolve_today(raw, today_str)

    if "schema_version" not in raw:
        version = 0
    else:
        raw_ver = raw["schema_version"]
        if isinstance(raw_ver, bool) or not isinstance(raw_ver, int) or raw_ver < 0:
            err = f"{target}: 'schema_version' must be a non-negative integer"
            _report_migration_error(
                err, dry_run=dry_run, today_str=resolved_today, gh_client=gh_client
            )
            raise MigrationError(err)
        version = raw_ver

    if version > current_version:
        err = (
            f"{target}: schema_version {version} is newer than this scrip core supports "
            f"(max supported: {current_version}). Update SCRIP_VERSION to a newer release."
        )
        _report_migration_error(
            err, dry_run=dry_run, today_str=resolved_today, gh_client=gh_client
        )
        raise NewerSchemaVersionError(err)

    if version == current_version:
        return version

    use_default = migrations is None
    steps = list(DEFAULT_MIGRATIONS if use_default else migrations)
    step_map: dict[int, tuple[int, MigrationFn]] = {}
    for from_v, to_v, fn in steps:
        if from_v in step_map:
            err = f"Duplicate migration step starting from version {from_v}"
            _report_migration_error(
                err, dry_run=dry_run, today_str=resolved_today, gh_client=gh_client
            )
            raise MigrationError(err)
        step_map[from_v] = (to_v, fn)

    working = copy.deepcopy(raw)
    pending_companions: list[tuple[Path, str, Any]] = []
    cur = version
    while cur < current_version:
        if cur not in step_map:
            err = f"No migration step registered from schema_version {cur} toward {current_version}"
            _report_migration_error(
                err, dry_run=dry_run, today_str=resolved_today, gh_client=gh_client
            )
            raise MigrationError(err)
        next_v, fn = step_map[cur]
        if next_v <= cur or next_v > current_version:
            err = f"Invalid migration step target {cur} -> {next_v} (max {current_version})"
            _report_migration_error(
                err, dry_run=dry_run, today_str=resolved_today, gh_client=gh_client
            )
            raise MigrationError(err)
        try:
            if use_default and cur == 1 and next_v == 2:
                preset_name, companions = _prepare_1_to_2_companion_writes(base)
                result = _migrate_1_to_2_profile(
                    copy.deepcopy(working), preset_name=preset_name
                )
                pending_companions.extend(companions)
            else:
                result = fn(copy.deepcopy(working))
        except Exception as exc:
            err = f"Migration {cur} -> {next_v} failed: {exc}"
            _report_migration_error(
                err, dry_run=dry_run, today_str=resolved_today, gh_client=gh_client
            )
            raise MigrationError(err) from exc
        if not isinstance(result, dict):
            err = f"Migration {cur} -> {next_v} did not return a dict"
            _report_migration_error(
                err, dry_run=dry_run, today_str=resolved_today, gh_client=gh_client
            )
            raise MigrationError(err)
        result["schema_version"] = next_v
        working = result
        cur = next_v

    if not dry_run:
        for comp_path, fmt, comp_data in pending_companions:
            if fmt == "yaml":
                _write_yaml_atomic(comp_path, comp_data)
            else:
                _write_json_atomic(comp_path, comp_data)
        _write_yaml_atomic(target, working)
    return cur
