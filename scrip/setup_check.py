"""Self-host Setup Check runner (PRD Section 10, 7.2, S30, S32, S34)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

import scrip
from scrip.config import ConfigError, load_profile, load_sources
from scrip.issues import SYSTEM_LABELS, GitHubClient, GitHubError
from scrip.llm import GeminiClient, LLMError, LLMModelUnavailableError
from scrip.migrations import CURRENT_SCHEMA_VERSION, run_migrations
from scrip.sources.feeds import fetch_source_feed
from scrip.sources.http import FetchError, PoliteHttpClient
from scrip.workflow_api import WorkflowApiError, check_workflow_api

_CRON_SIMPLE_RE = re.compile(r"^\s*(\d{1,2})\s+(\d{1,2})\s+\*\s+\*\s+\*\s*$")
_VERSION_RE = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+$")


def _check_item(
    check_id: str,
    *,
    ok: bool,
    detail: str,
    fix: str | None = None,
) -> dict[str, Any]:
    return {
        "id": check_id,
        "ok": bool(ok),
        "detail": detail,
        "fix": fix,
    }


BUSY_CRON_FIX = (
    "GitHub is busy at these times and picks can arrive hours late. "
    "Choose a quieter minute such as 27 or 57."
)


def _next_run_from_cron(
    cron_expr: str, tz_name: str, now_utc: datetime
) -> tuple[bool, str, str | None]:
    """S34 + T38: parse 'M H * * *' and warn (non-blocking) when minute is 0 or 30."""
    m = _CRON_SIMPLE_RE.match(cron_expr)
    if not m:
        return (
            False,
            f"custom schedule ({cron_expr.strip()})",
            "Custom cron schedules are allowed; verify your timing.",
        )
    minute = int(m.group(1))
    hour = int(m.group(2))
    if not (0 <= minute <= 59 and 0 <= hour <= 23):
        return (
            False,
            f"custom schedule ({cron_expr.strip()})",
            "Custom cron schedules are allowed; verify your timing.",
        )

    candidate_utc = now_utc.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate_utc <= now_utc:
        candidate_utc += timedelta(days=1)
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = UTC
    local_dt = candidate_utc.astimezone(tz)
    detail = (
        f"Next scheduled run: {local_dt.strftime('%Y-%m-%d %H:%M %Z')} "
        f"(cron '{cron_expr.strip()}')"
    )
    if minute in (0, 30):
        return (False, f"{detail} — busy minute :{minute:02d}", BUSY_CRON_FIX)
    return (True, detail, None)


def _extract_daily_cron(repo_root: Path) -> str | None:
    wf_path = repo_root / ".github" / "workflows" / "daily.yml"
    if not wf_path.exists():
        return None
    try:
        wf = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        return None
    if not isinstance(wf, dict):
        return None
    triggers = wf.get("on") or wf.get(True)
    if not isinstance(triggers, dict):
        return None
    sched = triggers.get("schedule")
    if isinstance(sched, list):
        for entry in sched:
            if isinstance(entry, dict) and isinstance(entry.get("cron"), str):
                return entry["cron"]
    return None


def _classify_gemini_error(exc: Exception) -> tuple[str, str]:
    """Return distinct detail + fix for invalid key vs rate-limit vs model unavailable (8.4)."""
    msg = str(exc)
    low = msg.lower()
    if "429" in low or "rate limit" in low or "quota" in low:
        return (
            "Google is busy. Wait a minute and press Check again.",
            "Wait one minute and re-run Setup Check.",
        )
    if (
        "401" in low
        or "403" in low
        or "api key not valid" in low
        or "api_key_invalid" in low
        or "permission_denied" in low
        or "unauthenticated" in low
    ):
        return (
            "Your Gemini API key was rejected by Google AI Studio.",
            "Create a valid key in Google AI Studio and update the GEMINI_API_KEY repo secret.",
        )
    if isinstance(exc, LLMModelUnavailableError) or "404" in low or "not found" in low:
        return (
            "A configured Gemini model is unavailable for your key.",
            "Check the model names in profile.yaml or update Scrip to the latest release.",
        )
    return (
        f"Gemini model check failed: {msg[:180]}",
        "Verify GEMINI_API_KEY in Google AI Studio and re-run Setup Check.",
    )


def render_check_comment(result: dict[str, Any]) -> str:
    """Render readable checklist plus hidden <!-- scrip:check {json} --> block (Section 7.2)."""
    overall = "PASS" if result.get("ok") else "FAIL"
    lines = [
        f"### Scrip Setup Check: {overall}",
        "",
        f"Core version: `{result.get('core_version', '')}`",
        "",
    ]
    for chk in result.get("checks", []):
        icon = "[x]" if chk.get("ok") else "[ ]"
        lines.append(f"- {icon} **{chk['id']}**: {chk['detail']}")
        if not chk.get("ok") and chk.get("fix"):
            lines.append(f"  - Fix: {chk['fix']}")
    payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    lines.append("")
    lines.append(f"<!-- scrip:check {payload} -->")
    return "\n".join(lines) + "\n"


def run_setup_check(
    *,
    repo_root: str | Path = ".",
    env: dict[str, str] | None = None,
    gh_client: GitHubClient | None = None,
    llm_client: GeminiClient | None = None,
    http_client: PoliteHttpClient | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Run all 10 Section 10 checks and return the Section 7.2 result dict."""
    base = Path(repo_root)
    source_env = dict(os.environ if env is None else env)
    ref_now = now_utc or datetime.now(UTC)

    checks: list[dict[str, Any]] = []
    blocking_ids = {
        "private_repo",
        "user_account",
        "gemini_secret",
        "gemini_models",
        "config_valid",
        "workflow_api",
    }

    # Fetch repo metadata once for private_repo and user_account
    repo_info: dict[str, Any] | None = None
    repo_err: str | None = None
    if gh_client is not None:
        try:
            repo_info = gh_client.get_repo_info()
        except Exception as exc:
            repo_err = str(exc)

    # 1. private_repo (blocking)
    if repo_info is None:
        checks.append(
            _check_item(
                "private_repo",
                ok=False,
                detail=(
                    f"Could not verify repository visibility "
                    f"({repo_err or 'no GitHub client'})."
                ),
                fix="Run Setup Check in GitHub Actions with GITHUB_TOKEN and GITHUB_REPOSITORY.",
            )
        )
    elif repo_info.get("private") is True:
        checks.append(_check_item("private_repo", ok=True, detail="Repository is private."))
    else:
        checks.append(
            _check_item(
                "private_repo",
                ok=False,
                detail="Your repo is public, so anyone could read your notes.",
                fix=(
                    "On GitHub open Settings, then General, then Danger Zone, then Change "
                    "visibility, and choose Private. Then press Check again."
                ),
            )
        )

    # 2. user_account (blocking)
    if repo_info is None:
        checks.append(
            _check_item(
                "user_account",
                ok=False,
                detail=f"Could not verify account type ({repo_err or 'no GitHub client'}).",
                fix="Run Setup Check inside GitHub Actions on a personal GitHub account.",
            )
        )
    else:
        owner_type = str((repo_info.get("owner") or {}).get("type") or "")
        if owner_type == "User":
            checks.append(
                _check_item("user_account", ok=True, detail="Repository belongs to a user account.")
            )
        else:
            checks.append(
                _check_item(
                    "user_account",
                    ok=False,
                    detail=(
                        "Scrip works with personal accounts only. "
                        "Create the copy under your own username."
                    ),
                    fix="Create a private repo from scrip-template under your own account.",
                )
            )

    # 3. gemini_secret (blocking) — NEVER log or print the secret value
    api_key = source_env.get("GEMINI_API_KEY", "").strip()
    has_secret = bool(api_key)
    if has_secret:
        checks.append(_check_item("gemini_secret", ok=True, detail="GEMINI_API_KEY is set."))
    else:
        checks.append(
            _check_item(
                "gemini_secret",
                ok=False,
                detail="The secret `GEMINI_API_KEY` isn't set. Add it, then check again.",
                fix="Open Settings -> Secrets and variables -> Actions and add GEMINI_API_KEY.",
            )
        )

    # 5 (loaded early so gemini_models & schedule can use profile): config_valid (blocking)
    profile = None
    sources = []
    config_ok = False
    config_detail = ""
    config_fix: str | None = None
    try:
        raw_profile = yaml.safe_load((base / "profile.yaml").read_text(encoding="utf-8"))
        raw_sv = raw_profile.get("schema_version", 0) if isinstance(raw_profile, dict) else 0
        if isinstance(raw_sv, bool) or not isinstance(raw_sv, int) or raw_sv < 0:
            raise ConfigError("profile.yaml: 'schema_version' must be a non-negative integer")
        if raw_sv > CURRENT_SCHEMA_VERSION:
            raise ConfigError(
                f"profile.yaml schema_version {raw_sv} is newer than supported "
                f"({CURRENT_SCHEMA_VERSION})."
            )
        if raw_sv < CURRENT_SCHEMA_VERSION:
            run_migrations(repo_root=base, dry_run=False)
        profile = load_profile(base / "profile.yaml")
        sources = load_sources(base / "sources.yaml", allowed_topics=profile.topics)
        config_ok = True
        config_detail = (
            f"profile.yaml and sources.yaml are valid "
            f"(schema_version={profile.schema_version}, {len(sources)} source(s))."
        )
    except Exception as exc:
        config_ok = False
        config_detail = f"Config validation failed: {exc}"
        config_fix = "Fix profile.yaml or sources.yaml (see docs/CONFIG.md) and check again."

    # 4. gemini_models (blocking)
    if not has_secret:
        checks.append(
            _check_item(
                "gemini_models",
                ok=False,
                detail="Skipped model check because GEMINI_API_KEY is missing.",
                fix="Add the GEMINI_API_KEY repository secret, then check again.",
            )
        )
    elif profile is None:
        checks.append(
            _check_item(
                "gemini_models",
                ok=False,
                detail="Skipped model check because profile.yaml is invalid.",
                fix="Fix profile.yaml so Gemini model names can be verified.",
            )
        )
    else:
        try:
            client = llm_client or GeminiClient(api_key=api_key, config=profile.llm)
            client.verify_models()
            checks.append(
                _check_item(
                    "gemini_models",
                    ok=True,
                    detail=(
                        f"Both configured models responded "
                        f"({profile.llm.model}, {profile.llm.lite_model})."
                    ),
                )
            )
        except (LLMError, Exception) as exc:
            detail, fix = _classify_gemini_error(exc)
            checks.append(_check_item("gemini_models", ok=False, detail=detail, fix=fix))

    # Append check 5 (config_valid) in Section 10 order
    checks.append(
        _check_item("config_valid", ok=config_ok, detail=config_detail, fix=config_fix)
    )

    # 6. workflow_api (blocking)
    try:
        check_workflow_api(source_env)
        checks.append(_check_item("workflow_api", ok=True, detail="WORKFLOW_API matches core (1)."))
    except WorkflowApiError as exc:
        checks.append(
            _check_item(
                "workflow_api",
                ok=False,
                detail=str(exc),
                fix="Copy the newest workflow files from scrip-template.",
            )
        )

    # 7. core_version (non-blocking)
    installed_tag = f"v{scrip.__version__}"
    sv_path = base / "SCRIP_VERSION"
    if not sv_path.exists():
        checks.append(
            _check_item(
                "core_version",
                ok=False,
                detail=f"SCRIP_VERSION file not found (installed core is {installed_tag}).",
                fix=f"Create SCRIP_VERSION containing '{installed_tag}'.",
            )
        )
    else:
        pinned = sv_path.read_text(encoding="utf-8").strip()
        if not _VERSION_RE.match(pinned):
            checks.append(
                _check_item(
                    "core_version",
                    ok=False,
                    detail=f"SCRIP_VERSION has invalid format: {pinned!r}.",
                    fix=f"Set SCRIP_VERSION to a valid semantic tag like '{installed_tag}'.",
                )
            )
        elif pinned == installed_tag:
            checks.append(
                _check_item(
                    "core_version",
                    ok=True,
                    detail=f"Installed core matches SCRIP_VERSION ({installed_tag}).",
                )
            )
        else:
            checks.append(
                _check_item(
                    "core_version",
                    ok=False,
                    detail=f"Installed core is {installed_tag} but SCRIP_VERSION is {pinned}.",
                    fix="Ensure workflows install the exact tag listed in SCRIP_VERSION.",
                )
            )

    # 8. schedule (non-blocking, S34)
    cron_expr = _extract_daily_cron(base)
    tz_name = profile.timezone if profile is not None else "UTC"
    if not cron_expr:
        checks.append(
            _check_item(
                "schedule",
                ok=False,
                detail="No cron schedule found in .github/workflows/daily.yml.",
                fix="Add a schedule cron line (e.g. '27 1 * * *') to .github/workflows/daily.yml.",
            )
        )
    else:
        sched_ok, sched_detail, sched_fix = _next_run_from_cron(cron_expr, tz_name, ref_now)
        checks.append(
            _check_item(
                "schedule",
                ok=sched_ok,
                detail=sched_detail,
                fix=sched_fix,
            )
        )

    # 9. sample_feed (non-blocking)
    enabled_sources = [s for s in sources if s.enabled and s.feed_url]
    if not enabled_sources:
        checks.append(
            _check_item(
                "sample_feed",
                ok=True,
                detail="No enabled RSS/Atom feeds configured (arXiv research only).",
            )
        )
    else:
        sample = enabled_sources[0]
        owner = profile.owner_github_username if profile is not None else "scrip-user"
        timeout = profile.limits.fetch_timeout_seconds if profile is not None else 15
        http = http_client or PoliteHttpClient(owner_github_username=owner, timeout_seconds=timeout)
        try:
            outcome = fetch_source_feed(http, sample, max_items=5, max_excerpt_chars=300)
            if outcome.error is None and outcome.parse_result is not None:
                n_items = len(outcome.parse_result.items)
                checks.append(
                    _check_item(
                        "sample_feed",
                        ok=True,
                        detail=f"Sample feed '{sample.id}' answered ({n_items} item(s)).",
                    )
                )
            else:
                raise FetchError(outcome.error or "feed fetch failed")
        except (FetchError, Exception):
            checks.append(
                _check_item(
                    "sample_feed",
                    ok=False,
                    detail="One news source didn't answer. Scrip will retry daily.",
                    fix="Warning only — no action needed unless this persists.",
                )
            )

    # 10. labels (non-blocking)
    if gh_client is None:
        checks.append(
            _check_item(
                "labels",
                ok=False,
                detail="Skipped label check (no GitHub client).",
                fix="Run Setup Check inside GitHub Actions to create required labels.",
            )
        )
    else:
        try:
            gh_client.ensure_labels(list(SYSTEM_LABELS))
            checks.append(
                _check_item(
                    "labels",
                    ok=True,
                    detail=f"All {len(SYSTEM_LABELS)} required labels exist.",
                )
            )
        except (GitHubError, Exception) as exc:
            checks.append(
                _check_item(
                    "labels",
                    ok=False,
                    detail=f"Could not verify/create labels: {exc}",
                    fix="Ensure the workflow has 'issues: write' permission.",
                )
            )

    overall_ok = all(chk["ok"] for chk in checks if chk["id"] in blocking_ids)
    return {
        "v": 1,
        "ok": overall_ok,
        "core_version": installed_tag,
        "checks": checks,
    }


def _is_owner_issue_event(event: dict[str, Any], repo_owner: str) -> tuple[bool, int | None]:
    """S32: verify sender is repo owner and title starts with [scrip-check] or label matches."""
    issue = event.get("issue") or {}
    sender = event.get("sender") or issue.get("user") or {}
    if sender.get("type") == "Bot" or sender.get("login") != repo_owner:
        return (False, None)
    title = str(issue.get("title") or "").strip()
    labels = {
        str(lbl.get("name", ""))
        for lbl in (issue.get("labels") or [])
        if isinstance(lbl, dict)
    }
    if not (title.startswith("[scrip-check]") or "scrip-check" in labels):
        return (False, None)
    num = issue.get("number")
    return (True, int(num) if num is not None else None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scrip self-host Setup Check")
    parser.add_argument("--root", default=".", help="Repository root directory")
    parser.add_argument(
        "--event-path",
        default=os.environ.get("GITHUB_EVENT_PATH", ""),
        help="Path to GitHub Actions event JSON",
    )
    args = parser.parse_args(argv)

    event_name = os.environ.get("GITHUB_EVENT_NAME", "").strip()
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    gh_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    gh_owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "").strip()
    if not gh_owner and "/" in gh_repo:
        gh_owner = gh_repo.split("/", 1)[0]

    gh_client = GitHubClient(repo=gh_repo, token=gh_token) if (gh_token and gh_repo) else None

    triggering_issue: int | None = None
    if event_name == "issues" and args.event_path and Path(args.event_path).exists():
        event = json.loads(Path(args.event_path).read_text(encoding="utf-8"))
        allowed, triggering_issue = _is_owner_issue_event(event, gh_owner)
        if not allowed:
            print("Ignoring non-owner or non-scrip-check issue event.")
            return 0

    result = run_setup_check(repo_root=args.root, gh_client=gh_client)
    markdown = render_check_comment(result)
    print(markdown)

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        try:
            with open(summary_path, "a", encoding="utf-8") as fh:
                fh.write(markdown + "\n")
        except OSError as exc:
            print(f"Warning: could not write GITHUB_STEP_SUMMARY: {exc}", file=sys.stderr)

    if gh_client is not None:
        if triggering_issue is not None:
            gh_client.add_comment(triggering_issue, markdown)
            gh_client.close_issue(triggering_issue)
        else:
            status = "PASS" if result["ok"] else "FAIL"
            created = gh_client.create_issue(
                title=f"[scrip-check-result] Setup Check {status}",
                body=markdown,
                labels=["scrip-check-result"],
            )
            gh_client.close_issue(int(created["number"]))

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
