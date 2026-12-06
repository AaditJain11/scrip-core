"""WORKFLOW_API compatibility guard (Self-Host S9, S22)."""

from __future__ import annotations

import os
from collections.abc import Mapping

SUPPORTED_WORKFLOW_API = "1"
OUTDATED_WORKFLOW_MSG = (
    "Your workflow files are out of date. Copy the newest workflows from the template."
)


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
            raise WorkflowApiError(OUTDATED_WORKFLOW_MSG)
        return

    if raw.strip() != SUPPORTED_WORKFLOW_API:
        raise WorkflowApiError(OUTDATED_WORKFLOW_MSG)
