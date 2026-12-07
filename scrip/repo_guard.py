"""Public-repo safety net for Scrip write entry points (Tracks PRD Section 15, T34)."""

from __future__ import annotations

import os
import sys
from typing import Any

PUBLIC_REPO_REFUSAL_MSG = (
    "This repo is public, so Scrip will not save anything. On GitHub open Settings, "
    "then General, then Danger Zone, then Change visibility, and choose Private."
)


class PublicRepoError(RuntimeError):
    """Raised when a write entry point refuses to run in a public repository."""


def check_repo_private(
    gh_client: Any | None,
    *,
    fail_closed: bool,
    warnings: list[str] | None = None,
) -> bool:
    """Verify via GitHub API (once per run, cached on gh_client) that the repo is private (T34).

    - SCRIP_ALLOW_PUBLIC=1 bypasses the check (intended ONLY for scrip-core's own CI).
    - If private is False: raises PublicRepoError with the exact T34 refusal message.
    - If the API call fails or private is missing:
        * fail_closed=True  (onboard apply): raises PublicRepoError.
        * fail_closed=False (daily, notes):  logs a warning and returns True (fail open).
    """
    if os.environ.get("SCRIP_ALLOW_PUBLIC", "").strip() == "1":
        return True

    if gh_client is None:
        return True

    repo_info = getattr(gh_client, "_scrip_cached_repo_info", None)
    if not isinstance(repo_info, dict):
        try:
            repo_info = gh_client.get_repo_info()
            if isinstance(repo_info, dict):
                try:
                    gh_client._scrip_cached_repo_info = repo_info
                except Exception:
                    pass
        except Exception as exc:
            msg = f"public_repo_check_warning: could not verify repo visibility ({exc})"
            if fail_closed:
                raise PublicRepoError(
                    "Could not verify that this repository is private. "
                    "Check GitHub API access and try again."
                ) from exc
            print(f"WARNING: {msg}", file=sys.stderr)
            if warnings is not None:
                warnings.append(msg)
            return True

    if isinstance(repo_info, dict) and repo_info.get("private") is False:
        raise PublicRepoError(PUBLIC_REPO_REFUSAL_MSG)

    if isinstance(repo_info, dict) and repo_info.get("private") is True:
        return True

    msg = "public_repo_check_warning: repo API response missing boolean 'private' field"
    if fail_closed:
        raise PublicRepoError(
            "Could not verify that this repository is private. "
            "Check GitHub API access and try again."
        )
    print(f"WARNING: {msg}", file=sys.stderr)
    if warnings is not None:
        warnings.append(msg)
    return True
