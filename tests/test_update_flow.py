"""S4 tests: scrip.update_check, semver comparisons, and /update guards (S8, S36)."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from scrip.config import load_profile
from scrip.notes import VALID_COMMANDS_REPLY, handle_issue_comment_event
from scrip.update_check import (
    CORE_REPO,
    extract_update_version,
    is_newer_version,
    parse_semver,
    render_update_issue_body,
    run_update_check,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestUpdateFlow(unittest.TestCase):
    def test_semver_compare_edge_cases_and_prerelease_ignored(self) -> None:
        # Numeric comparison: v0.10.0 > v0.4.0 (string comparison would get this wrong)
        self.assertTrue(is_newer_version("v0.10.0", "v0.4.0"))
        self.assertFalse(is_newer_version("v0.4.0", "v0.10.0"))
        self.assertFalse(is_newer_version("v0.4.0", "v0.4.0"))
        self.assertTrue(is_newer_version("v1.0.0", "v0.99.99"))
        self.assertIsNone(parse_semver("v0.4.0-rc1"))
        self.assertIsNone(parse_semver("0.4.0"))
        self.assertFalse(is_newer_version("v0.5.0-beta.1", "v0.4.0"))

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "SCRIP_VERSION").write_text("v0.4.0\n", encoding="utf-8")
            gh = MagicMock()
            gh.list_scrip_issues.return_value = []
            gh.get_latest_release.return_value = {
                "tag_name": "v0.5.0",
                "prerelease": True,
                "draft": False,
                "body": "beta notes",
            }
            res = run_update_check(repo_root=repo, gh_client=gh)
            self.assertEqual(res["action"], "up_to_date")
            gh.create_issue.assert_not_called()

    def test_update_check_opens_edits_and_closes_when_up_to_date(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "SCRIP_VERSION").write_text("v0.4.0\n", encoding="utf-8")
            gh = MagicMock()
            gh.create_issue.return_value = {"number": 88}

            # 1. Newer release opens one scrip-update issue with fenced notes + hidden block
            gh.list_scrip_issues.return_value = []
            gh.get_latest_release.return_value = {
                "tag_name": "v0.4.1",
                "prerelease": False,
                "draft": False,
                "body": "## What's new\n- Fix ```code``` fence\n## Action needed\n- None",
            }
            res1 = run_update_check(repo_root=repo, gh_client=gh)
            self.assertEqual(res1["action"], "opened")
            gh.get_latest_release.assert_called_with(repo=CORE_REPO)
            gh.create_issue.assert_called_once()
            kw = gh.create_issue.call_args.kwargs
            self.assertEqual(kw["title"], "Scrip v0.4.1 is available")
            self.assertEqual(kw["labels"], ["scrip", "scrip-update"])
            self.assertIn("```text\n", kw["body"])
            self.assertIn("Reply `/update` to switch.", kw["body"])
            self.assertEqual(extract_update_version(kw["body"]), "v0.4.1")

            # 2. Even newer release edits existing open issue instead of creating a second
            gh.list_scrip_issues.return_value = [
                {"number": 88, "title": "Scrip v0.4.1 is available"}
            ]
            gh.get_latest_release.return_value = {
                "tag_name": "v0.10.0",
                "prerelease": False,
                "draft": False,
                "body": "Big update",
            }
            res2 = run_update_check(repo_root=repo, gh_client=gh)
            self.assertEqual(res2["action"], "edited")
            gh.update_issue.assert_called_once()
            self.assertEqual(
                gh.update_issue.call_args.kwargs["title"], "Scrip v0.10.0 is available"
            )

            # 3. Once current == latest, closes open issue with "Up to date."
            (repo / "SCRIP_VERSION").write_text("v0.10.0\n", encoding="utf-8")
            res3 = run_update_check(repo_root=repo, gh_client=gh)
            self.assertEqual(res3["action"], "up_to_date")
            gh.add_comment.assert_called_once_with(88, "Up to date.")
            gh.close_issue.assert_called_once_with(88)

    def test_update_command_happy_path_and_all_security_guards(self) -> None:
        self.assertIn("/update", VALID_COMMANDS_REPLY)

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            shutil.copy2(FIXTURES / "profile.yaml", repo / "profile.yaml")
            (repo / "SCRIP_VERSION").write_text("v0.4.0\n", encoding="utf-8")
            prof = load_profile(repo / "profile.yaml")
            valid_body = render_update_issue_body("v0.4.1", "Minor fix")

            def _ev(
                *,
                login: str = "test-owner",
                labels: list[str] | None = None,
                body: str = valid_body,
                comment: str = "/update",
            ) -> dict:
                return {
                    "action": "created",
                    "issue": {
                        "number": 90,
                        "state": "open",
                        "labels": [{"name": lbl} for lbl in (labels or ["scrip", "scrip-update"])],
                        "body": body,
                    },
                    "comment": {"user": {"login": login, "type": "User"}, "body": comment},
                }

            # 1. Non-owner ignored, SCRIP_VERSION untouched
            gh = MagicMock()
            out_non = handle_issue_comment_event(
                _ev(login="intruder"), prof, repo_root=repo, gh_client=gh
            )
            self.assertEqual(out_non.action, "ignored")
            self.assertEqual((repo / "SCRIP_VERSION").read_text(encoding="utf-8").strip(), "v0.4.0")

            # 2. Wrong label rejected, SCRIP_VERSION untouched
            gh = MagicMock()
            out_lbl = handle_issue_comment_event(
                _ev(labels=["scrip", "pick"]), prof, repo_root=repo, gh_client=gh
            )
            self.assertIn("scrip-update", out_lbl.confirmation or "")
            self.assertEqual((repo / "SCRIP_VERSION").read_text(encoding="utf-8").strip(), "v0.4.0")
            gh.close_issue.assert_not_called()

            # 3. Hostile version string in hidden block rejected
            hostile_body = '<!-- scrip:update {"version": "v0.4.1; rm -rf /"} -->'
            gh = MagicMock()
            out_bad = handle_issue_comment_event(
                _ev(body=hostile_body), prof, repo_root=repo, gh_client=gh
            )
            self.assertIn("Could not find a valid version tag", out_bad.confirmation or "")
            self.assertEqual((repo / "SCRIP_VERSION").read_text(encoding="utf-8").strip(), "v0.4.0")

            # 4. Missing tag in CORE_REPO rejected
            gh = MagicMock()
            gh.tag_exists.return_value = False
            out_miss = handle_issue_comment_event(_ev(), prof, repo_root=repo, gh_client=gh)
            self.assertIn("was not found", out_miss.confirmation or "")
            self.assertEqual((repo / "SCRIP_VERSION").read_text(encoding="utf-8").strip(), "v0.4.0")
            gh.close_issue.assert_not_called()

            # 5. Valid owner + scrip-update label + existing tag -> updates SCRIP_VERSION
            gh = MagicMock()
            gh.tag_exists.return_value = True
            out_ok = handle_issue_comment_event(_ev(), prof, repo_root=repo, gh_client=gh)
            self.assertEqual(
                out_ok.confirmation, "Updating to v0.4.1. Your next run will use it."
            )
            self.assertEqual((repo / "SCRIP_VERSION").read_text(encoding="utf-8").strip(), "v0.4.1")
            gh.tag_exists.assert_called_once_with("v0.4.1", repo=CORE_REPO)
            gh.add_comment.assert_called_once_with(
                90, "Updating to v0.4.1. Your next run will use it."
            )
            gh.close_issue.assert_called_once_with(90)


if __name__ == "__main__":
    unittest.main()
