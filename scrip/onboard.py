"""Self-host onboarding intake: `apply` and `finish` (PRD Section 7.1, S27, S31, S32)."""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import yaml

from scrip.config import load_profile, load_sources
from scrip.issues import GitHubClient
from scrip.migrations import CURRENT_SCHEMA_VERSION, MigrationError, run_migrations
from scrip.presets import load_preset
from scrip.repo_guard import PublicRepoError, check_repo_private
from scrip.sources.feeds import fetch_source_feed
from scrip.sources.http import FetchError, PoliteHttpClient
from scrip.sources_mgmt import (
    MAX_SOURCES,
    ResolverFn,
    SourceRejectedError,
    save_sources_yaml_validated,
    validate_public_https_url,
)
from scrip.store import read_json
from scrip.workflow_api import WorkflowApiError, check_workflow_api

_SETUP_BLOCK_RE = re.compile(r"<!--\s*scrip:setup\s+(\{.*?\})\s*-->", re.DOTALL)

REGION_MIX_MAP: dict[str, dict[str, float]] = {
    "india_heavy": {"india": 0.8, "global": 0.2},
    "balanced": {"india": 0.5, "global": 0.5},
    "global_heavy": {"india": 0.2, "global": 0.8},
}

VALID_REGIONS = frozenset({"india", "global"})
VALID_TIERS = frozenset({"core", "trusted", "experimental"})

def _build_source_id(host: str) -> str:
    return host.lower().replace(".", "-")[:30].rstrip("-")

def _origin_from_url(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"

VALID_LEVELS: tuple[str, ...] = (
    "learning the basics",
    "curious generalist",
    "experienced",
)

NON_FRESH_ERROR = (
    "Setup can only be applied to a brand-new Scrip. "
    "To change things later, use commands such as /more, /mute and /source."
)

MAX_INTERESTS_CHARS = 200
MIN_TOPICS = 3
MAX_EXTRA_SOURCES = 5


def _status_file_path(issue_number: int) -> Path:
    base = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir()))
    return base / f"scrip-onboard-{issue_number}.json"


def _write_status(issue_number: int, data: dict[str, Any]) -> None:
    p = _status_file_path(issue_number)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_status(issue_number: int) -> dict[str, Any] | None:
    p = _status_file_path(issue_number)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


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


def is_fresh_scrip_repo(repo_root: Path) -> bool:
    """S31: fresh iff notes/ has no .md files, seen.json == {}, and threads.json == []."""
    notes_dir = repo_root / "notes"
    if notes_dir.exists():
        note_files = [p for p in notes_dir.iterdir() if p.is_file() and p.name != ".gitkeep"]
        if note_files:
            return False

    seen = read_json(repo_root / "seen.json", default={})
    if seen != {}:
        return False

    threads = read_json(repo_root / "threads.json", default=[])
    if threads != []:
        return False

    return True


def extract_setup_payload(body: str) -> tuple[dict[str, Any] | None, str | None]:
    """Extract and parse JSON from <!-- scrip:setup {json} -->."""
    m = _SETUP_BLOCK_RE.search(body or "")
    if not m:
        return (None, "Missing `<!-- scrip:setup {json} -->` payload block in issue body.")
    try:
        data = json.loads(m.group(1))
    except json.JSONDecodeError as exc:
        return (None, f"Setup payload is not valid JSON: {exc.msg}.")
    if not isinstance(data, dict):
        return (None, "Setup payload must be a JSON object.")
    return (data, None)


def _validate_extra_source(
    idx: int,
    raw_src: Any,
    *,
    existing_ids: set[str],
    existing_urls: set[str],
    owner: str,
    timeout: int,
    http_client: PoliteHttpClient | None,
    resolver_fn: ResolverFn | None,
    active_tracks: set[str],
    catalog: dict[str, Any],
    default_track: str | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    prefix = f"extra_sources[{idx}]"
    if not isinstance(raw_src, dict):
        return (None, f"{prefix}: must be an object with url, track, tier, and optional region.")

    url = raw_src.get("url")
    track = raw_src.get("track", default_track)
    region = raw_src.get("region")
    tier = raw_src.get("tier")

    if not isinstance(url, str) or not url.strip():
        return (None, f"{prefix}.url: must be a non-empty HTTPS URL.")
    url = url.strip()

    if not isinstance(track, str) or track not in catalog:
        return (None, f"{prefix}.track: unknown track {track!r}.")
    if track not in active_tracks:
        return (None, f"{prefix}.track: track '{track}' is not active in track_mix.")

    spec = catalog[track]
    if spec.region_enabled:
        if region not in VALID_REGIONS:
            return (None, f"{prefix}.region: must be one of {sorted(VALID_REGIONS)}.")
    else:
        if region is not None:
            return (None, f"{prefix}.region: must be null for track '{track}'.")

    if tier not in VALID_TIERS:
        return (None, f"{prefix}.tier: must be one of {sorted(VALID_TIERS)}.")

    try:
        url, host = validate_public_https_url(url, resolver_fn=resolver_fn)
    except SourceRejectedError as exc:
        return (None, f"{prefix}.url: rejected ({exc}).")

    sid = _build_source_id(host)
    if sid in existing_ids:
        return (None, f"{prefix}: duplicate source id '{sid}'.")
    if url in existing_urls:
        return (None, f"{prefix}: duplicate feed URL '{url}'.")

    http = http_client or PoliteHttpClient(owner_github_username=owner, timeout_seconds=timeout)

    def _check_hop(hop_url: str) -> None:
        try:
            validate_public_https_url(hop_url, resolver_fn=resolver_fn)
        except SourceRejectedError as exc:
            raise FetchError(str(exc)) from exc

    from scrip.config import ArchiveConfig, SourceConfig

    probe = SourceConfig(
        id=sid,
        name=host,
        homepage=_origin_from_url(url),
        feed_url=url,
        region=region,
        tier=tier,
        default_kind="analysis",
        kind_mode="auto",
        access="unknown",
        topic_hints=[],
        archive=ArchiveConfig(enabled=False, type="none", url=None),
        enabled=True,
        track=track,
    )
    try:
        _check_hop(url)
        outcome = fetch_source_feed(http, probe, max_items=10)
    except Exception as exc:
        return (None, f"{prefix}.url: feed fetch failed ({exc}).")

    if outcome.error or outcome.parse_result is None or len(outcome.parse_result.items) < 1:
        err = outcome.error or "feed parsed 0 entries"
        return (None, f"{prefix}.url: {err}.")

    pr = outcome.parse_result
    name = (pr.feed_title or "").strip()[:60] or host
    homepage = (pr.feed_link or "").strip() or _origin_from_url(url)
    entry = {
        "id": sid,
        "name": name,
        "homepage": homepage,
        "feed_url": url,
        "track": track,
        "region": region,
        "tier": tier,
        "default_kind": "analysis",
        "kind_mode": "auto",
        "access": "unknown",
        "topic_hints": [],
        "archive": {"enabled": False, "type": "none", "url": None},
        "enabled": True,
    }
    return (entry, None)


def _is_multiple_of_tenth(val: float) -> bool:
    return abs(val * 10.0 - round(val * 10.0)) < 1e-6


def apply_setup_payload(
    payload: dict[str, Any],
    *,
    repo_root: str | Path = ".",
    http_client: PoliteHttpClient | None = None,
    resolver_fn: ResolverFn | None = None,
    catalog_dir: str | Path | None = None,
    gh_client: GitHubClient | None = None,
) -> tuple[bool, list[str], dict[str, Any]]:
    """Validate and apply a setup payload (v2 or v1 mapped to finance-only v2) atomically.

    Writes NOTHING unless the repo is fresh (S31) and EVERY field is valid.
    Always writes schema_version: 2 profile.yaml and track-tagged sources.yaml.
    Returns ``(ok, problems, summary_info)``.
    """
    from scrip.tracks import load_track_catalog

    if gh_client is not None:
        try:
            check_repo_private(gh_client, fail_closed=True)
        except PublicRepoError as exc:
            return (False, [str(exc)], {})
    base = Path(repo_root)
    if not is_fresh_scrip_repo(base):
        return (False, [NON_FRESH_ERROR], {})

    profile_path = base / "profile.yaml"
    sources_path = base / "sources.yaml"
    base_profile_raw = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    if not isinstance(base_profile_raw, dict):
        return (False, ["Existing profile.yaml is not a YAML mapping."], {})

    catalog = load_track_catalog(catalog_dir=catalog_dir)
    problems: list[str] = []

    raw_v = payload.get("v")
    if isinstance(raw_v, bool) or raw_v not in (1, 2):
        problems.append("v: must be integer 1 or 2.")
        v_mode = 2 if ("track_mix" in payload or "tracks" in payload) else 1
    else:
        v_mode = int(raw_v)

    if v_mode == 1:
        track_mix_raw: Any = {"finance": 1.0}
        tracks_raw: Any = {
            "finance": {
                "preset": payload.get("preset"),
                "topics": payload.get("topics"),
                "interests": payload.get("interests", ""),
                "region_mix": payload.get("region_mix"),
            }
        }
        default_extra_track: str | None = "finance"
    else:
        track_mix_raw = payload.get("track_mix")
        tracks_raw = payload.get("tracks")
        default_extra_track = None

    validated_track_mix: dict[str, float] = {}
    if not isinstance(track_mix_raw, dict) or not track_mix_raw:
        problems.append("track_mix: must be a non-empty object mapping track IDs to weights.")
    else:
        for tid, w in track_mix_raw.items():
            if not isinstance(tid, str) or tid not in catalog:
                problems.append(f"track_mix: unknown track '{tid}'.")
                continue
            if isinstance(w, bool) or not isinstance(w, (int, float)):
                problems.append(f"track_mix.{tid}: weight must be a number.")
                continue
            wf = float(w)
            if wf < 0.1 - 1e-9 or wf > 1.0 + 1e-9 or not _is_multiple_of_tenth(wf):
                problems.append(
                    f"track_mix.{tid}: weight must be a multiple of 0.1 and at least 0.1 (got {w})."
                )
                continue
            validated_track_mix[tid] = round(wf, 2)
        if validated_track_mix and abs(sum(validated_track_mix.values()) - 1.0) > 0.001:
            problems.append(
                f"track_mix: weights must sum to 1.0 within 0.001 "
                f"(got {sum(validated_track_mix.values()):.4f})."
            )

    validated_tracks: dict[str, dict[str, Any]] = {}
    loaded_presets: dict[str, dict[str, Any]] = {}
    if not isinstance(tracks_raw, dict) or not tracks_raw:
        problems.append("tracks: must be a non-empty object.")
    else:
        if validated_track_mix and set(tracks_raw.keys()) != set(validated_track_mix.keys()):
            problems.append(
                "tracks: keys must equal track_mix keys "
                f"(expected {sorted(validated_track_mix.keys())}, got {sorted(tracks_raw.keys())})."
            )
        for tid, tr_val in tracks_raw.items():
            pfx = "" if v_mode == 1 else f"tracks.{tid}."
            if tid not in catalog:
                problems.append(f"tracks: unknown track '{tid}'.")
                continue
            if not isinstance(tr_val, dict):
                problems.append(f"tracks.{tid}: must be an object.")
                continue
            spec = catalog[tid]

            pname = tr_val.get("preset")
            if not isinstance(pname, str) or pname not in spec.presets:
                problems.append(f"{pfx}preset: must be one of {list(spec.presets)}.")
            else:
                loaded_presets[tid] = load_preset(pname, track=tid)

            t_list = tr_val.get("topics")
            cleaned_t: list[str] = []
            if not isinstance(t_list, list) or not all(isinstance(t, str) for t in t_list):
                problems.append(f"{pfx}topics: must be a list of topic ID strings.")
            else:
                seen_t: set[str] = set()
                unknown_t: list[str] = []
                for t in t_list:
                    if t not in spec.topics:
                        unknown_t.append(t)
                    elif t not in seen_t:
                        cleaned_t.append(t)
                        seen_t.add(t)
                if unknown_t:
                    problems.append(f"{pfx}topics: unknown topic id(s): {', '.join(unknown_t)}.")
                if len(cleaned_t) < MIN_TOPICS:
                    problems.append(f"{pfx}topics: select at least {MIN_TOPICS} valid topics.")

            t_int = tr_val.get("interests", "")
            if not isinstance(t_int, str):
                problems.append(f"{pfx}interests: must be a string.")
            elif len(t_int) > MAX_INTERESTS_CHARS:
                problems.append(
                    f"{pfx}interests: must be at most {MAX_INTERESTS_CHARS} characters "
                    f"(got {len(t_int)})."
                )

            t_rm = tr_val.get("region_mix")
            rm_weights: dict[str, float] | None = None
            if spec.region_enabled:
                if not isinstance(t_rm, str) or t_rm not in REGION_MIX_MAP:
                    problems.append(
                        f"{pfx}region_mix: must be one of {list(REGION_MIX_MAP.keys())}."
                    )
                else:
                    rm_weights = copy.deepcopy(REGION_MIX_MAP[t_rm])
            else:
                if t_rm is not None:
                    problems.append(
                        f"{pfx}region_mix: not allowed for track '{tid}' (region_enabled=false)."
                    )

            validated_tracks[tid] = {
                "preset": pname,
                "topics": cleaned_t,
                "interests": (
                    t_int.strip()
                    if isinstance(t_int, str) and t_int.strip()
                    else spec.display_name
                ),
                "region_mix": rm_weights,
                "region_mix_key": t_rm if isinstance(t_rm, str) else None,
            }

    level = payload.get("level")
    if not isinstance(level, str) or level not in VALID_LEVELS:
        problems.append(f"level: must be one of {list(VALID_LEVELS)}.")

    tz_name = payload.get("timezone")
    if not isinstance(tz_name, str) or not tz_name.strip():
        problems.append("timezone: must be a valid IANA timezone string.")
    else:
        try:
            ZoneInfo(tz_name.strip())
        except Exception:
            problems.append(f"timezone: invalid IANA timezone '{tz_name}'.")

    raw_extras = payload.get("extra_sources", [])
    validated_extras: list[dict[str, Any]] = []
    preset_sources: list[dict[str, Any]] = []
    for tid in validated_track_mix:
        pdata = loaded_presets.get(tid)
        if pdata:
            chosen_set = set(validated_tracks.get(tid, {}).get("topics") or [])
            for src in copy.deepcopy(pdata.get("sources") or []):
                src["track"] = tid
                src["topic_hints"] = [
                    th for th in (src.get("topic_hints") or []) if th in chosen_set
                ]
                preset_sources.append(src)

    if not isinstance(raw_extras, list):
        problems.append("extra_sources: must be a list.")
    elif len(raw_extras) > MAX_EXTRA_SOURCES:
        problems.append(
            f"extra_sources: at most {MAX_EXTRA_SOURCES} extra sources allowed "
            f"(got {len(raw_extras)})."
        )
    else:
        existing_ids = {str(s["id"]) for s in preset_sources}
        existing_urls = {str(s.get("feed_url") or "") for s in preset_sources if s.get("feed_url")}
        owner_hint = os.environ.get("GITHUB_REPOSITORY_OWNER", "scrip-user") or "scrip-user"
        timeout = int((base_profile_raw.get("limits") or {}).get("fetch_timeout_seconds", 15))
        active_set = set(validated_track_mix.keys())
        for idx, raw_src in enumerate(raw_extras):
            entry, err = _validate_extra_source(
                idx,
                raw_src,
                existing_ids=existing_ids,
                existing_urls=existing_urls,
                owner=owner_hint,
                timeout=timeout,
                http_client=http_client,
                resolver_fn=resolver_fn,
                active_tracks=active_set,
                catalog=catalog,
                default_track=default_extra_track,
            )
            if err:
                problems.append(err)
            elif entry is not None:
                validated_extras.append(entry)
                existing_ids.add(entry["id"])
                existing_urls.add(entry["feed_url"])

        if len(preset_sources) + len(validated_extras) > MAX_SOURCES:
            problems.append(f"sources: total sources would exceed cap of {MAX_SOURCES}.")

    if problems:
        return (False, problems, {})

    tracks_yaml: dict[str, dict[str, Any]] = {}
    all_chosen_topics: list[str] = []
    for tid in validated_track_mix:
        vt = validated_tracks[tid]
        entry_t: dict[str, Any] = {
            "topics": vt["topics"],
            "interests": vt["interests"],
            "preset": vt["preset"],
        }
        if vt["region_mix"] is not None:
            entry_t["region_mix"] = vt["region_mix"]
        tracks_yaml[tid] = entry_t
        for t in vt["topics"]:
            if t not in all_chosen_topics:
                all_chosen_topics.append(t)

    new_profile: dict[str, Any] = {
        "schema_version": CURRENT_SCHEMA_VERSION,
        "owner_github_username": base_profile_raw.get("owner_github_username", "AUTO"),
        "timezone": tz_name.strip(),  # type: ignore[union-attr]
        "level": level,
        "track_mix": validated_track_mix,
        "tracks": tracks_yaml,
        "daily": copy.deepcopy(base_profile_raw["daily"]),
        "lanes": copy.deepcopy(base_profile_raw["lanes"]),
        "llm": copy.deepcopy(base_profile_raw["llm"]),
        "allow_paywalled": bool(base_profile_raw.get("allow_paywalled", False)),
        "max_excerpt_chars": int(base_profile_raw.get("max_excerpt_chars", 600)),
        "blocked_domains": copy.deepcopy(base_profile_raw.get("blocked_domains", [])),
        "blocked_keywords": [],
    }
    if "limits" in base_profile_raw:
        new_profile["limits"] = copy.deepcopy(base_profile_raw["limits"])

    final_sources = preset_sources + validated_extras

    with tempfile.TemporaryDirectory() as td:
        tmp_prof = Path(td) / "profile.yaml"
        tmp_src = Path(td) / "sources.yaml"
        _write_yaml_atomic(tmp_prof, new_profile)
        tmp_src.write_text(
            yaml.safe_dump(
                final_sources,
                sort_keys=False,
                default_flow_style=False,
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
        try:
            loaded_prof = load_profile(tmp_prof, catalog_dir=catalog_dir)
        except Exception:
            if new_profile.get("owner_github_username") == "AUTO":
                check_copy = copy.deepcopy(new_profile)
                check_copy["owner_github_username"] = "validation-owner"
                _write_yaml_atomic(tmp_prof, check_copy)
                loaded_prof = load_profile(tmp_prof, catalog_dir=catalog_dir)
            else:
                raise
        load_sources(
            tmp_src,
            allowed_topics=loaded_prof.topics,
            catalog_dir=catalog_dir,
            require_track=True,
        )

    _write_yaml_atomic(profile_path, new_profile)
    save_sources_yaml_validated(sources_path, final_sources, allowed_topics=all_chosen_topics)

    first_tid = next(iter(validated_track_mix))
    summary = {
        "track_mix": validated_track_mix,
        "tracks": list(validated_track_mix.keys()),
        "preset": validated_tracks[first_tid]["preset"],
        "topics_count": len(all_chosen_topics),
        "sources_count": len(final_sources),
        "extra_sources_added": [s["id"] for s in validated_extras],
        "region_mix": validated_tracks.get("finance", {}).get("region_mix_key"),
        "timezone": new_profile["timezone"],
    }
    return (True, [], summary)


NOPICKS_LABEL = "scrip-setup-nopicks"
NOPICKS_MAX_CHARS = 600
NOPICKS_CLOSING_LINE = (
    "Your daily run will try again tomorrow, or you can trigger Scrip Daily Picks "
    "from the Actions tab."
)
_SECRET_TOKEN_RE = re.compile(
    "(?:"
    + "AI" + "za[0-9A-Za-z_\-]{10,}|"
    + "gh[pousr]_[0-9A-Za-z_]{10,}|"
    + "github_" + "pat_[0-9A-Za-z_]{10,}|"
    + "Bearer\s+[0-9A-Za-z._\-]{8,})"
)


def _read_latest_run_log(repo_root: Path) -> dict[str, Any] | None:
    runs_dir = repo_root / "runs"
    if not runs_dir.exists():
        return None
    logs = sorted(runs_dir.glob("*.log.json"), reverse=True)
    if not logs:
        return None
    try:
        data = json.loads(logs[0].read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _count_picks_from_run_log(run_log: dict[str, Any] | None) -> int:
    if not isinstance(run_log, dict):
        return 0
    picks = run_log.get("picks")
    if isinstance(picks, list):
        return len(picks)
    created = run_log.get("created_issues")
    if isinstance(created, list):
        return len(created)
    return 0


def _count_first_picks(repo_root: Path) -> int:
    return _count_picks_from_run_log(_read_latest_run_log(repo_root))


def _sanitize_plain_text(raw: str) -> str:
    cleaned = _SECRET_TOKEN_RE.sub("[redacted]", str(raw or ""))
    cleaned = re.sub(r"[`*_#<>]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _build_nopicks_comment(
    *,
    daily_outcome: str | None,
    run_log: dict[str, Any] | None,
) -> str:
    prefix = "Your settings are saved."
    closing = NOPICKS_CLOSING_LINE

    if daily_outcome is not None and daily_outcome != "success":
        clean_daily = _sanitize_plain_text(daily_outcome)
        reason_parts = [f"The first daily run did not finish ({clean_daily})."]
    else:
        reason_parts = ["The first daily run opened 0 picks."]

    warnings = run_log.get("warnings") if isinstance(run_log, dict) else None
    if isinstance(warnings, list):
        clean_warns = [_sanitize_plain_text(str(w)) for w in warnings if str(w).strip()]
        if clean_warns:
            reason_parts.append("Details: " + "; ".join(clean_warns[:3]) + ".")

    reason = " ".join(reason_parts).strip()
    overhead = len(prefix) + 1 + 1 + len(closing)
    budget = max(0, NOPICKS_MAX_CHARS - overhead)
    if len(reason) > budget:
        reason = reason[: max(0, budget - 3)].rstrip() + "..."
    comment = f"{prefix} {reason} {closing}" if reason else f"{prefix} {closing}"
    return comment[:NOPICKS_MAX_CHARS]


def _normalize_outcome(val: str | None) -> str | None:
    if val is None:
        return None
    clean = str(val).strip().lower()
    return clean or None


def _is_owner_setup_event(event: dict[str, Any], repo_owner: str) -> tuple[bool, int | None, str]:
    issue = event.get("issue") or {}
    sender = event.get("sender") or issue.get("user") or {}
    if sender.get("type") == "Bot" or sender.get("login") != repo_owner:
        return (False, None, "")
    title = str(issue.get("title") or "").strip()
    labels = {
        str(lbl.get("name", ""))
        for lbl in (issue.get("labels") or [])
        if isinstance(lbl, dict)
    }
    if not (title.startswith("[scrip-setup]") or "scrip-setup" in labels):
        return (False, None, "")
    num = issue.get("number")
    return (True, int(num) if num is not None else None, str(issue.get("body") or ""))


def finish_onboarding(
    *,
    issue_number: int,
    repo_root: str | Path = ".",
    gh_client: GitHubClient | None = None,
    apply_outcome: str | None = None,
    daily_outcome: str | None = None,
    commit_outcome: str | None = None,
) -> tuple[bool, str]:
    """Post final summary, nopicks notice, or failure comment and close setup issue (T27, T28)."""
    base = Path(repo_root)
    status = _read_status(issue_number)
    apply_oc = _normalize_outcome(apply_outcome)
    daily_oc = _normalize_outcome(daily_outcome)
    commit_oc = _normalize_outcome(commit_outcome)

    # Outcome: failed (apply rejected, apply crashed, or missing status file)
    if (
        not status
        or status.get("ok") is not True
        or (apply_oc is not None and apply_oc != "success")
    ):
        problems = (status or {}).get("problems") or [
            "Onboarding did not complete. Check the Actions tab for details."
        ]
        bullets = "\n".join(f"- {p}" for p in problems)
        comment = f"Setup could not be applied. No files were changed:\n\n{bullets}"
        if gh_client is not None:
            gh_client.ensure_labels(["scrip-setup-failed"])
            gh_client.add_labels(issue_number, ["scrip-setup-failed"])
            gh_client.add_comment(issue_number, comment)
            gh_client.close_issue(issue_number)
        return (False, comment)

    # Outcome: failed (commit step failed)
    if commit_oc is not None and commit_oc != "success":
        comment = "Could not save your settings. Check the Actions tab for details."
        if gh_client is not None:
            gh_client.ensure_labels(["scrip-setup-failed"])
            gh_client.add_labels(issue_number, ["scrip-setup-failed"])
            gh_client.add_comment(issue_number, comment)
            gh_client.close_issue(issue_number)
        return (False, comment)

    # Inspect run log (used both when outcomes are provided and in legacy fallback when missing)
    run_log = _read_latest_run_log(base)
    picks_count = _count_picks_from_run_log(run_log)
    daily_failed = daily_oc is not None and daily_oc != "success"

    # Outcome: nopicks (settings saved, but daily crashed or opened 0 picks)
    if daily_failed or picks_count <= 0:
        comment = _build_nopicks_comment(daily_outcome=daily_oc, run_log=run_log)
        if gh_client is not None:
            gh_client.ensure_labels([NOPICKS_LABEL])
            gh_client.add_labels(issue_number, [NOPICKS_LABEL])
            gh_client.add_comment(issue_number, comment)
            gh_client.close_issue(issue_number)
        return (True, comment)

    # Outcome: success (apply ok, commit ok, daily ok, picks_count > 0)
    s = status.get("summary") or {}
    comment = (
        f"Setup complete! Applied preset `{s.get('preset', '')}` "
        f"({s.get('topics_count', 0)} topics, {s.get('sources_count', 0)} sources, "
        f"timezone `{s.get('timezone', '')}`).\n\n"
        f"First daily run opened **{picks_count}** pick(s). "
        f"Check your Issues tab (or Scrip Web) to start reading."
    )
    if gh_client is not None:
        gh_client.add_comment(issue_number, comment)
        gh_client.close_issue(issue_number)
    return (True, comment)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scrip self-host onboarding")
    parser.add_argument("subcommand", choices=["apply", "finish"])
    parser.add_argument("--root", default=".", help="Repository root directory")
    parser.add_argument(
        "--event-path",
        default=os.environ.get("GITHUB_EVENT_PATH", ""),
        help="Path to GitHub Actions event JSON",
    )
    args = parser.parse_args(argv)

    try:
        check_workflow_api()
    except WorkflowApiError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not args.event_path or not Path(args.event_path).exists():
        print("ERROR: GITHUB_EVENT_PATH is missing or unreadable.", file=sys.stderr)
        return 1

    gh_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    gh_owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "").strip()
    if not gh_owner and "/" in gh_repo:
        gh_owner = gh_repo.split("/", 1)[0]

    event = json.loads(Path(args.event_path).read_text(encoding="utf-8"))
    allowed, issue_number, body = _is_owner_setup_event(event, gh_owner)
    if not allowed or issue_number is None:
        print("Ignoring non-owner or non-scrip-setup issue event.")
        return 0

    gh_client = GitHubClient(repo=gh_repo, token=gh_token) if (gh_token and gh_repo) else None

    if args.subcommand == "apply":
        try:
            run_migrations(repo_root=args.root, gh_client=gh_client)
        except MigrationError as exc:
            _write_status(issue_number, {"ok": False, "problems": [str(exc)]})
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

        payload, parse_err = extract_setup_payload(body)
        if parse_err or payload is None:
            _write_status(issue_number, {"ok": False, "problems": [parse_err or "Invalid payload"]})
            print(f"ERROR: {parse_err}", file=sys.stderr)
            return 1

        ok, problems, summary = apply_setup_payload(
            payload, repo_root=args.root, gh_client=gh_client
        )
        _write_status(issue_number, {"ok": ok, "problems": problems, "summary": summary})
        if not ok:
            for prob in problems:
                print(f"Validation error: {prob}", file=sys.stderr)
            return 1
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    # subcommand == "finish"
    ok, msg = finish_onboarding(
        issue_number=issue_number,
        repo_root=args.root,
        gh_client=gh_client,
        apply_outcome=os.environ.get("APPLY_OUTCOME"),
        daily_outcome=os.environ.get("DAILY_OUTCOME"),
        commit_outcome=os.environ.get("COMMIT_OUTCOME"),
    )
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
