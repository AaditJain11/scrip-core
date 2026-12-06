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
from urllib.parse import urlsplit
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from scrip.config import load_profile, load_sources
from scrip.issues import GitHubClient
from scrip.migrations import CURRENT_SCHEMA_VERSION, MigrationError, run_migrations
from scrip.presets import PRESET_NAMES, load_preset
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
) -> tuple[dict[str, Any] | None, str | None]:
    prefix = f"extra_sources[{idx}]"
    if not isinstance(raw_src, dict):
        return (None, f"{prefix}: must be an object with url, region, and tier.")

    url = raw_src.get("url")
    region = raw_src.get("region")
    tier = raw_src.get("tier")

    if not isinstance(url, str) or not url.strip():
        return (None, f"{prefix}.url: must be a non-empty HTTPS URL.")
    url = url.strip()
    if region not in VALID_REGIONS:
        return (None, f"{prefix}.region: must be one of {sorted(VALID_REGIONS)}.")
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


def apply_setup_payload(
    payload: dict[str, Any],
    *,
    repo_root: str | Path = ".",
    http_client: PoliteHttpClient | None = None,
    resolver_fn: ResolverFn | None = None,
) -> tuple[bool, list[str], dict[str, Any]]:
    """Validate and apply a Section 7.1 setup payload atomically.

    Writes NOTHING unless the repo is fresh (S31) and EVERY field is valid.
    Returns ``(ok, problems, summary_info)``.
    """
    base = Path(repo_root)
    if not is_fresh_scrip_repo(base):
        return (False, [NON_FRESH_ERROR], {})

    profile_path = base / "profile.yaml"
    sources_path = base / "sources.yaml"
    base_profile_raw = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    if not isinstance(base_profile_raw, dict):
        return (False, ["Existing profile.yaml is not a YAML mapping."], {})

    if "tracks" in base_profile_raw:
        from scrip.tracks import load_track as _lt
        _fspec = _lt("finance")
        _ft = (base_profile_raw.get("tracks") or {}).get("finance") or {}
        _ov = (_ft.get("overrides") or {}).get("topic_keywords") or {}
        all_keywords = {**_fspec.topics, **_ov}
    else:
        all_keywords = base_profile_raw.get("topic_keywords") or {}
    valid_topic_ids = set(all_keywords.keys())

    problems: list[str] = []

    # v
    v = payload.get("v")
    if isinstance(v, bool) or v != 1:
        problems.append("v: must be integer 1.")

    # preset
    preset_name = payload.get("preset")
    preset_data: dict[str, Any] | None = None
    if not isinstance(preset_name, str) or preset_name not in PRESET_NAMES:
        problems.append(f"preset: must be one of {list(PRESET_NAMES)}.")
    else:
        preset_data = load_preset(preset_name)

    # topics (at least 3, subset of 13)
    topics = payload.get("topics")
    cleaned_topics: list[str] = []
    if not isinstance(topics, list) or not all(isinstance(t, str) for t in topics):
        problems.append("topics: must be a list of topic ID strings.")
    else:
        seen_t: set[str] = set()
        unknown_t: list[str] = []
        for t in topics:
            if t not in valid_topic_ids:
                unknown_t.append(t)
            elif t not in seen_t:
                cleaned_topics.append(t)
                seen_t.add(t)
        if unknown_t:
            problems.append(f"topics: unknown topic id(s): {', '.join(unknown_t)}.")
        if len(cleaned_topics) < MIN_TOPICS:
            problems.append(f"topics: select at least {MIN_TOPICS} valid topics.")

    # region_mix
    rm_key = payload.get("region_mix")
    if not isinstance(rm_key, str) or rm_key not in REGION_MIX_MAP:
        problems.append(f"region_mix: must be one of {list(REGION_MIX_MAP.keys())}.")

    # interests (<= 200 chars)
    interests = payload.get("interests", "")
    if not isinstance(interests, str):
        problems.append("interests: must be a string.")
    elif len(interests) > MAX_INTERESTS_CHARS:
        problems.append(
            f"interests: must be at most {MAX_INTERESTS_CHARS} characters (got {len(interests)})."
        )

    # level
    level = payload.get("level")
    if not isinstance(level, str) or level not in VALID_LEVELS:
        problems.append(f"level: must be one of {list(VALID_LEVELS)}.")

    # timezone
    tz_name = payload.get("timezone")
    if not isinstance(tz_name, str) or not tz_name.strip():
        problems.append("timezone: must be a valid IANA timezone string.")
    else:
        try:
            ZoneInfo(tz_name.strip())
        except Exception:
            problems.append(f"timezone: invalid IANA timezone '{tz_name}'.")

    # extra_sources (<= 5)
    raw_extras = payload.get("extra_sources", [])
    validated_extras: list[dict[str, Any]] = []
    if not isinstance(raw_extras, list):
        problems.append("extra_sources: must be a list.")
    elif len(raw_extras) > MAX_EXTRA_SOURCES:
        problems.append(
            f"extra_sources: at most {MAX_EXTRA_SOURCES} extra sources allowed "
            f"(got {len(raw_extras)})."
        )
    else:
        preset_sources = copy.deepcopy(preset_data["sources"]) if preset_data else []
        existing_ids = {str(s["id"]) for s in preset_sources}
        existing_urls = {str(s.get("feed_url") or "") for s in preset_sources if s.get("feed_url")}
        owner_hint = os.environ.get("GITHUB_REPOSITORY_OWNER", "scrip-user") or "scrip-user"
        timeout = int((base_profile_raw.get("limits") or {}).get("fetch_timeout_seconds", 15))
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

    # Build new profile.yaml and sources.yaml in memory, validate, then write atomically
    new_profile = copy.deepcopy(base_profile_raw)
    if "tracks" in new_profile:
        from scrip.tracks import load_track as _lt
        _fspec = _lt("finance")
        _ft = (new_profile.pop("tracks", {}) or {}).get("finance") or {}
        new_profile.pop("track_mix", None)
        _ov = _ft.get("overrides") or {}
        new_profile.setdefault("allow_paywalled", False)
        new_profile.setdefault("max_excerpt_chars", 600)
        new_profile.setdefault("blocked_domains", [])
        new_profile["blocked_keywords"] = _ov.get("blocked_keywords", list(_fspec.blocked_keywords))
        new_profile["arxiv_categories"] = _ov.get("arxiv_categories", list(_fspec.arxiv_categories))
    new_profile["schema_version"] = 1
    new_profile["timezone"] = tz_name.strip()  # type: ignore[union-attr]
    new_profile["interests"] = interests.strip() if interests.strip() else "Markets and finance"
    new_profile["level"] = level
    new_profile["region_mix"] = copy.deepcopy(REGION_MIX_MAP[rm_key])  # type: ignore[index]
    new_profile["topics"] = cleaned_topics
    new_profile["topic_keywords"] = {t: all_keywords[t] for t in cleaned_topics}

    chosen_set = set(cleaned_topics)
    preset_srcs = copy.deepcopy(preset_data["sources"])  # type: ignore[index]
    for src in preset_srcs:
        src["topic_hints"] = [th for th in (src.get("topic_hints") or []) if th in chosen_set]
    final_sources = preset_srcs + validated_extras

    # Validate candidate files in a temporary directory before touching the repo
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
        # Temporarily ensure AUTO resolves if env var is absent during local validation
        try:
            loaded_prof = load_profile(tmp_prof)
        except Exception:
            if new_profile.get("owner_github_username") == "AUTO":
                check_copy = copy.deepcopy(new_profile)
                check_copy["owner_github_username"] = "validation-owner"
                _write_yaml_atomic(tmp_prof, check_copy)
                loaded_prof = load_profile(tmp_prof)
            else:
                raise
        load_sources(tmp_src, allowed_topics=loaded_prof.topics)

    _write_yaml_atomic(profile_path, new_profile)
    save_sources_yaml_validated(sources_path, final_sources, allowed_topics=cleaned_topics)

    summary = {
        "preset": preset_name,
        "topics_count": len(cleaned_topics),
        "sources_count": len(final_sources),
        "extra_sources_added": [s["id"] for s in validated_extras],
        "region_mix": rm_key,
        "timezone": new_profile["timezone"],
    }
    return (True, [], summary)


def _count_first_picks(repo_root: Path) -> int:
    runs_dir = repo_root / "runs"
    if not runs_dir.exists():
        return 0
    logs = sorted(runs_dir.glob("*.log.json"), reverse=True)
    if not logs:
        return 0
    try:
        data = json.loads(logs[0].read_text(encoding="utf-8"))
    except Exception:
        return 0
    picks = data.get("picks")
    if isinstance(picks, list):
        return len(picks)
    created = data.get("created_issues")
    if isinstance(created, list):
        return len(created)
    return 0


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
) -> tuple[bool, str]:
    """Post final summary or failure comment, label if failed, and close the setup issue."""
    base = Path(repo_root)
    status = _read_status(issue_number)

    if status and status.get("ok") is True:
        picks_count = _count_first_picks(base)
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

    problems = (status or {}).get("problems") or [
        "Onboarding did not complete. Check the Actions tab for details."
    ]
    bullets = "\n".join(f"- {p}" for p in problems)
    comment = f"Setup could not be applied. No files were changed:\n\n{bullets}"
    if gh_client is not None:
        gh_client.add_labels(issue_number, ["scrip-setup-failed"])
        gh_client.add_comment(issue_number, comment)
        gh_client.close_issue(issue_number)
    return (False, comment)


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

        ok, problems, summary = apply_setup_payload(payload, repo_root=args.root)
        _write_status(issue_number, {"ok": ok, "problems": problems, "summary": summary})
        if not ok:
            for prob in problems:
                print(f"Validation error: {prob}", file=sys.stderr)
            return 1
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    # subcommand == "finish"
    ok, msg = finish_onboarding(
        issue_number=issue_number, repo_root=args.root, gh_client=gh_client
    )
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
