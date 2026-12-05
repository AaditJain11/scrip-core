"""Self-host release update checker and /update handler (PRD Section 7.3, S8, S36)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

import scrip
from scrip.issues import GitHubClient
from scrip.migrations import MigrationError, run_migrations
from scrip.workflow_api import WorkflowApiError, check_workflow_api

CORE_REPO = "AaditJain11/scrip-core"
VERSION_RE = re.compile(r"^v([0-9]+)\.([0-9]+)\.([0-9]+)$")
_UPDATE_BLOCK_RE = re.compile(r"<!--\s*scrip:update\s+(\{.*?\})\s*-->", re.DOTALL)
MAX_RELEASE_NOTES_CHARS = 3000


def parse_semver(tag: str) -> tuple[int, int, int] | None:
    """Parse strict 'vMAJOR.MINOR.PATCH' into an integer 3-tuple, else None."""
    m = VERSION_RE.match((tag or "").strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def is_newer_version(candidate: str, current: str) -> bool:
    """Return True iff both tags are valid semver and candidate > current."""
    c_ver = parse_semver(candidate)
    cur_ver = parse_semver(current)
    if c_ver is None or cur_ver is None:
        return False
    return c_ver > cur_ver


def read_pinned_version(repo_root: str | Path = ".") -> str:
    """Read SCRIP_VERSION from repo_root, falling back to installed scrip.__version__."""
    sv_path = Path(repo_root) / "SCRIP_VERSION"
    if sv_path.exists():
        raw = sv_path.read_text(encoding="utf-8").strip()
        if raw:
            return raw
    return f"v{scrip.__version__}"


def write_pinned_version_atomic(repo_root: str | Path, version: str) -> None:
    """Atomically write validated version tag to SCRIP_VERSION."""
    if parse_semver(version) is None:
        raise ValueError(f"Invalid version tag: {version!r}")
    target = Path(repo_root) / "SCRIP_VERSION"
    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".scrip_ver_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(f"{version}\n")
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def render_update_issue_body(version: str, release_notes: str) -> str:
    """Render Section 7.3 / S36 update issue body with fenced notes and hidden JSON block."""
    raw_notes = (release_notes or "").strip()
    if len(raw_notes) > MAX_RELEASE_NOTES_CHARS:
        raw_notes = raw_notes[:MAX_RELEASE_NOTES_CHARS].rstrip() + "\n..."
    # Neutralize embedded triple backticks inside the fenced untrusted-text block
    safe_notes = raw_notes.replace("```", "'''") or "No release notes provided."
    hidden = json.dumps({"version": version}, ensure_ascii=False, separators=(",", ":"))
    return (
        f"A new version of Scrip (`{version}`) is available from `{CORE_REPO}`.\n\n"
        f"```text\n{safe_notes}\n```\n\n"
        f"Reply `/update` to switch.\n\n"
        f"<!-- scrip:update {hidden} -->\n"
    )


def extract_update_version(issue_body: str) -> str | None:
    """S36: read the target version ONLY from the hidden <!-- scrip:update {...} --> block."""
    m = _UPDATE_BLOCK_RE.search(issue_body or "")
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    ver = data.get("version")
    if not isinstance(ver, str):
        return None
    ver = ver.strip()
    if parse_semver(ver) is None:
        return None
    return ver


def run_update_check(
    *,
    repo_root: str | Path = ".",
    gh_client: GitHubClient,
    core_repo: str = CORE_REPO,
) -> dict[str, Any]:
    """Check CORE_REPO latest release and open/edit/close the single scrip-update issue (S36)."""
    current = read_pinned_version(repo_root)
    release = gh_client.get_latest_release(repo=core_repo)
    open_updates = gh_client.list_scrip_issues(state="open", per_page=20, label="scrip-update")

    latest_tag = ""
    release_body = ""
    if isinstance(release, dict) and not release.get("draft") and not release.get("prerelease"):
        latest_tag = str(release.get("tag_name") or "").strip()
        release_body = str(release.get("body") or "")

    if not latest_tag or not is_newer_version(latest_tag, current):
        closed_nums: list[int] = []
        for iss in open_updates:
            num = int(iss["number"])
            gh_client.add_comment(num, "Up to date.")
            gh_client.close_issue(num)
            closed_nums.append(num)
        return {
            "action": "up_to_date",
            "current": current,
            "latest": latest_tag or None,
            "closed": closed_nums,
        }

    title = f"Scrip {latest_tag} is available"
    body = render_update_issue_body(latest_tag, release_body)

    if open_updates:
        target_num = int(open_updates[0]["number"])
        gh_client.update_issue(target_num, title=title, body=body)
        return {
            "action": "edited",
            "current": current,
            "latest": latest_tag,
            "issue_number": target_num,
        }

    created = gh_client.create_issue(title=title, body=body, labels=["scrip", "scrip-update"])
    return {
        "action": "opened",
        "current": current,
        "latest": latest_tag,
        "issue_number": int(created["number"]),
    }


def handle_update_command(
    *,
    issue_labels: set[str],
    issue_body: str,
    repo_root: str | Path = ".",
    gh_client: GitHubClient | None = None,
    core_repo: str = CORE_REPO,
) -> tuple[bool, str]:
    """S36: apply /update on a scrip-update issue, verifying tag existence before writing."""
    if "scrip-update" not in issue_labels:
        return (False, "`/update` is only valid on an issue labeled `scrip-update`.")

    version = extract_update_version(issue_body)
    if version is None:
        return (False, "Could not find a valid version tag in this update issue.")

    if gh_client is not None:
        if not gh_client.tag_exists(version, repo=core_repo):
            return (False, f"Tag `{version}` was not found in `{core_repo}`; nothing changed.")

    write_pinned_version_atomic(repo_root, version)
    return (True, f"Updating to {version}. Your next run will use it.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scrip self-host weekly update check")
    parser.add_argument("--root", default=".", help="Repository root directory")
    args = parser.parse_args(argv)

    try:
        check_workflow_api()
        run_migrations(repo_root=args.root)
    except (WorkflowApiError, MigrationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    gh_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not gh_token or not gh_repo:
        print("ERROR: GITHUB_TOKEN and GITHUB_REPOSITORY are required.", file=sys.stderr)
        return 1

    gh = GitHubClient(repo=gh_repo, token=gh_token)
    res = run_update_check(repo_root=args.root, gh_client=gh)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
