"""S0 tests: WORKFLOW_API exact-match check across all branches and entry points (S9, Q2B)."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from scrip import add_link, daily, dry_run, index, notes
from scrip.workflow_api import SUPPORTED_WORKFLOW_API, WorkflowApiError, check_workflow_api


class TestWorkflowApi(unittest.TestCase):
    def test_workflow_api_all_branches(self) -> None:
        self.assertEqual(SUPPORTED_WORKFLOW_API, "1")

        # 1. Local + unset -> allowed
        check_workflow_api({})
        check_workflow_api({"GITHUB_ACTIONS": "false"})

        # 2. Local + exact match -> allowed
        check_workflow_api({"WORKFLOW_API": "1"})

        # 3. Local + mismatch -> rejected
        for bad in ("", "0", "2", "v1", "1.0"):
            with self.assertRaises(WorkflowApiError):
                check_workflow_api({"WORKFLOW_API": bad})

        # 4. GitHub Actions + unset -> rejected
        with self.assertRaises(WorkflowApiError):
            check_workflow_api({"GITHUB_ACTIONS": "true"})

        # 5. GitHub Actions + exact match -> allowed
        check_workflow_api({"GITHUB_ACTIONS": "true", "WORKFLOW_API": "1"})

        # 6. GitHub Actions + mismatch -> rejected
        with self.assertRaises(WorkflowApiError):
            check_workflow_api({"GITHUB_ACTIONS": "true", "WORKFLOW_API": "2"})

    def test_all_cli_entry_points_reject_bad_workflow_api(self) -> None:
        with patch.dict(os.environ, {"WORKFLOW_API": "99"}, clear=True):
            self.assertEqual(daily.main(["--dry-run"]), 1)
            self.assertEqual(notes.main(), 1)
            self.assertEqual(add_link.main([]), 1)
            self.assertEqual(index.main(["--dry-run"]), 1)
            self.assertEqual(dry_run.main([]), 1)


if __name__ == "__main__":
    unittest.main()
