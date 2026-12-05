"""WORKFLOW_API compatibility guard (Self-Host S9, Q2 Option B)."""

from __future__ import annotations

import os
from collections.abc import Mapping

SUPPORTED_WORKFLOW_API = "1"


class WorkflowApiError(RuntimeError):
    """Raised when WORKFLOW_API does not match the core's supported version."""


def check_workflow_api(env: Mapping[str, str] | None = None) -> None:
    """Require WORKFLOW_API == '1' in GitHub Actions or whenever WORKFLOW_API is set.

    When running locally (GITHUB_ACTIONS != 'true') and WORKFLOW_API is unset,
    this check passes without error.
    """
    source = os.environ if env is None else env
    in_actions = source.get("GITHUB_ACTIONS", "").strip().lower() == "true"
    raw = source.get("WORKFLOW_API")

    if raw is None:
        if in_actions:
            raise WorkflowApiError(
                f"WORKFLOW_API is required in GitHub Actions (expected {SUPPORTED_WORKFLOW_API!r})."
            )
        return

    if raw.strip() != SUPPORTED_WORKFLOW_API:
        raise WorkflowApiError(
            f"Unsupported WORKFLOW_API={raw!r}; this scrip core requires "
            f"WORKFLOW_API={SUPPORTED_WORKFLOW_API!r}."
        )
