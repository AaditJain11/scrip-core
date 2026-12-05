"""Schema version checking and ordered migrations for profile.yaml (Self-Host S10, Q1 Option A)."""

from __future__ import annotations

import copy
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

CURRENT_SCHEMA_VERSION = 1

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


DEFAULT_MIGRATIONS: list[MigrationStep] = [
    (0, 1, _migrate_0_to_1),
]


def _write_yaml_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = yaml.safe_dump(
        data,
        sort_keys=False,
        default_flow_style=False,
        allow_unicode=True,
    )
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".profile_", suffix=".tmp")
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
    """Run ordered schema_version migrations on profile.yaml.

    - Missing ``schema_version`` is treated as 0 and migrated along ``migrations``.
    - If ``schema_version > current_version`` or any step fails, nothing is written;
      one ``[scrip-error]`` issue per day is opened only when ``not dry_run`` and
      GitHub credentials (or ``gh_client``) are present, then ``MigrationError`` is raised.
    - When ``dry_run=True``, validates and simulates in memory without modifying ``profile.yaml``.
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

    steps = list(DEFAULT_MIGRATIONS if migrations is None else migrations)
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
        _write_yaml_atomic(target, working)
    return cur
