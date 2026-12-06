"""S1 tests: scrip.setup_check covering all 10 checks, output paths, and S30/S32/S34 rules."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

import scrip

from scrip.llm import LLMError, LLMModelUnavailableError
from scrip.setup_check import main as setup_check_main
from scrip.setup_check import render_check_comment, run_setup_check
from scrip.sources.http import FetchError, FetchResult

FIXTURES = Path(__file__).resolve().parent / "fixtures"
_CHECK_BLOCK_RE = re.compile(r"<!--\s*scrip:check\s+(\{.*?\})\s*-->", re.DOTALL)


class TestSetupCheck(unittest.TestCase):
    def _build_repo(self, directory: Path, *, cron: str = "30 1 * * *") -> Path:
        shutil.copy2(FIXTURES / "profile.yaml", directory / "profile.yaml")
        shutil.copy2(FIXTURES / "sources.yaml", directory / "sources.yaml")
        (directory / "SCRIP_VERSION").write_text(f"v{scrip.__version__}\n", encoding="utf-8")
        wf_dir = directory / ".github" / "workflows"
        wf_dir.mkdir(parents=True, exist_ok=True)
        (wf_dir / "daily.yml").write_text(
            f"name: Scrip Daily Picks\non:\n  schedule:\n    - cron: '{cron}'\n",
            encoding="utf-8",
        )
        return directory

    def _mock_gh(self, *, private: bool = True, owner_type: str = "User") -> MagicMock:
        gh = MagicMock()
        gh.get_repo_info.return_value = {
            "private": private,
            "owner": {"login": "test-owner", "type": owner_type},
        }
        gh.create_issue.return_value = {"number": 55}
        return gh

    def _mock_http_rss(self) -> MagicMock:
        http = MagicMock()
        rss_bytes = (FIXTURES / "rss2_sample.xml").read_bytes()
        http.get.return_value = FetchResult(
            url="https://example.com/feed",
            status_code=200,
            content=rss_bytes,
            content_type="application/xml",
            etag=None,
            last_modified=None,
        )
        return http

    def test_all_ten_checks_pass_and_comment_format_matches_7_2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._build_repo(Path(td))
            gh = self._mock_gh(private=True, owner_type="User")
            llm = MagicMock()
            http = self._mock_http_rss()
            env = {
                "GEMINI_API_KEY": "fake-not-a-real-key-value",
                "WORKFLOW_API": "1",
                "GITHUB_ACTIONS": "true",
            }
            res = run_setup_check(
                repo_root=repo,
                env=env,
                gh_client=gh,
                llm_client=llm,
                http_client=http,
                now_utc=datetime(2026, 12, 5, 0, 0, tzinfo=UTC),
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["v"], 1)
            self.assertEqual(res["core_version"], f"v{scrip.__version__}")
            ids = [c["id"] for c in res["checks"]]
            self.assertEqual(
                ids,
                [
                    "private_repo",
                    "user_account",
                    "gemini_secret",
                    "gemini_models",
                    "config_valid",
                    "workflow_api",
                    "core_version",
                    "schedule",
                    "sample_feed",
                    "labels",
                ],
            )
            self.assertTrue(all(c["ok"] for c in res["checks"]))
            rendered = render_check_comment(res)
            self.assertNotIn("fake-not-a-real-key-value", rendered)
            m = _CHECK_BLOCK_RE.search(rendered)
            self.assertIsNotNone(m)
            parsed = json.loads(m.group(1))
            self.assertEqual(parsed, res)

    def test_public_repo_org_owned_missing_secret_and_bad_workflow_api_fail_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._build_repo(Path(td))
            gh = self._mock_gh(private=False, owner_type="Organization")
            env = {"GITHUB_ACTIONS": "true", "WORKFLOW_API": "2"}
            res = run_setup_check(
                repo_root=repo, env=env, gh_client=gh, http_client=self._mock_http_rss()
            )
            self.assertFalse(res["ok"])
            by_id = {c["id"]: c for c in res["checks"]}
            self.assertFalse(by_id["private_repo"]["ok"])
            self.assertIn("Your repo is public", by_id["private_repo"]["detail"])
            self.assertFalse(by_id["user_account"]["ok"])
            self.assertIn("personal accounts only", by_id["user_account"]["detail"])
            self.assertFalse(by_id["gemini_secret"]["ok"])
            self.assertIn("GEMINI_API_KEY", by_id["gemini_secret"]["detail"])
            self.assertFalse(by_id["gemini_models"]["ok"])
            self.assertFalse(by_id["workflow_api"]["ok"])

    def test_invalid_gemini_key_vs_model_unavailable_vs_rate_limit_distinct_messages(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._build_repo(Path(td))
            gh = self._mock_gh()
            http = self._mock_http_rss()
            env = {"GEMINI_API_KEY": "secret-val", "WORKFLOW_API": "1"}

            llm_401 = MagicMock()
            llm_401.verify_models.side_effect = LLMError("HTTP 401 API_KEY_INVALID")
            r1 = run_setup_check(
                repo_root=repo, env=env, gh_client=gh, llm_client=llm_401, http_client=http
            )
            c1 = next(c for c in r1["checks"] if c["id"] == "gemini_models")
            self.assertFalse(c1["ok"])
            self.assertIn("rejected", c1["detail"])

            llm_404 = MagicMock()
            llm_404.verify_models.side_effect = LLMModelUnavailableError("HTTP 404 not found")
            r2 = run_setup_check(
                repo_root=repo, env=env, gh_client=gh, llm_client=llm_404, http_client=http
            )
            c2 = next(c for c in r2["checks"] if c["id"] == "gemini_models")
            self.assertFalse(c2["ok"])
            self.assertIn("model is unavailable", c2["detail"])

            llm_429 = MagicMock()
            llm_429.verify_models.side_effect = LLMError("HTTP 429 rate limit")
            r3 = run_setup_check(
                repo_root=repo, env=env, gh_client=gh, llm_client=llm_429, http_client=http
            )
            c3 = next(c for c in r3["checks"] if c["id"] == "gemini_models")
            self.assertFalse(c3["ok"])
            self.assertIn("Google is busy", c3["detail"])

    def test_custom_cron_and_sample_feed_failure_are_non_blocking_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._build_repo(Path(td), cron="0 2 * * 1-5")
            gh = self._mock_gh()
            llm = MagicMock()
            http = MagicMock()
            http.get.side_effect = FetchError("timeout")
            env = {"GEMINI_API_KEY": "valid-key", "WORKFLOW_API": "1"}
            res = run_setup_check(
                repo_root=repo, env=env, gh_client=gh, llm_client=llm, http_client=http
            )
            # Non-blocking warnings do NOT fail overall ok
            self.assertTrue(res["ok"])
            by_id = {c["id"]: c for c in res["checks"]}
            self.assertFalse(by_id["schedule"]["ok"])
            self.assertIn("custom schedule", by_id["schedule"]["detail"])
            self.assertFalse(by_id["sample_feed"]["ok"])
            self.assertIn("didn't answer", by_id["sample_feed"]["detail"])

    def test_both_output_paths_issue_triggered_and_workflow_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._build_repo(Path(td))
            ev_path = repo / "event.json"
            summary_path = repo / "summary.md"

            # 1) Issue-triggered with [scrip-check] title prefix (S32)
            ev_path.write_text(
                json.dumps(
                    {
                        "sender": {"login": "test-owner", "type": "User"},
                        "issue": {
                            "number": 12,
                            "title": "[scrip-check] test",
                            "labels": [],
                        },
                    }
                ),
                encoding="utf-8",
            )
            gh_issue = self._mock_gh()
            with (
                patch.dict(
                    os.environ,
                    {
                        "GITHUB_EVENT_NAME": "issues",
                        "GITHUB_EVENT_PATH": str(ev_path),
                        "GITHUB_TOKEN": "tok",
                        "GITHUB_REPOSITORY": "test-owner/scrip",
                        "GITHUB_REPOSITORY_OWNER": "test-owner",
                        "GEMINI_API_KEY": "secret",
                        "WORKFLOW_API": "1",
                        "GITHUB_STEP_SUMMARY": str(summary_path),
                    },
                    clear=True,
                ),
                patch("scrip.setup_check.GitHubClient", return_value=gh_issue),
                patch("scrip.setup_check.GeminiClient", return_value=MagicMock()),
                patch("scrip.setup_check.PoliteHttpClient", return_value=self._mock_http_rss()),
            ):
                rc = setup_check_main(["--root", str(repo)])
            self.assertEqual(rc, 0)
            gh_issue.add_comment.assert_called_once()
            self.assertEqual(gh_issue.add_comment.call_args.args[0], 12)
            gh_issue.close_issue.assert_called_once_with(12)
            gh_issue.create_issue.assert_not_called()

            # 2) workflow_dispatch creates scrip-check-result issue (NEVER scrip-check) and closes
            gh_disp = self._mock_gh()
            with (
                patch.dict(
                    os.environ,
                    {
                        "GITHUB_EVENT_NAME": "workflow_dispatch",
                        "GITHUB_TOKEN": "tok",
                        "GITHUB_REPOSITORY": "test-owner/scrip",
                        "GITHUB_REPOSITORY_OWNER": "test-owner",
                        "GEMINI_API_KEY": "secret",
                        "WORKFLOW_API": "1",
                        "GITHUB_STEP_SUMMARY": str(summary_path),
                    },
                    clear=True,
                ),
                patch("scrip.setup_check.GitHubClient", return_value=gh_disp),
                patch("scrip.setup_check.GeminiClient", return_value=MagicMock()),
                patch("scrip.setup_check.PoliteHttpClient", return_value=self._mock_http_rss()),
            ):
                rc2 = setup_check_main(["--root", str(repo)])
            self.assertEqual(rc2, 0)
            gh_disp.create_issue.assert_called_once()
            self.assertEqual(
                gh_disp.create_issue.call_args.kwargs["labels"], ["scrip-check-result"]
            )
            gh_disp.close_issue.assert_called_once_with(55)
            self.assertTrue(summary_path.exists())

            # 3) Non-owner issue event is ignored
            ev_path.write_text(
                json.dumps(
                    {
                        "sender": {"login": "intruder", "type": "User"},
                        "issue": {
                            "number": 13,
                            "title": "[scrip-check] rogue",
                            "labels": [{"name": "scrip-check"}],
                        },
                    }
                ),
                encoding="utf-8",
            )
            gh_bad = self._mock_gh()
            with (
                patch.dict(
                    os.environ,
                    {
                        "GITHUB_EVENT_NAME": "issues",
                        "GITHUB_EVENT_PATH": str(ev_path),
                        "GITHUB_TOKEN": "tok",
                        "GITHUB_REPOSITORY": "test-owner/scrip",
                        "GITHUB_REPOSITORY_OWNER": "test-owner",
                    },
                    clear=True,
                ),
                patch("scrip.setup_check.GitHubClient", return_value=gh_bad),
            ):
                rc3 = setup_check_main(["--root", str(repo)])
            self.assertEqual(rc3, 0)
            gh_bad.add_comment.assert_not_called()
            gh_bad.create_issue.assert_not_called()

    def test_newer_schema_version_fails_config_valid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._build_repo(Path(td))
            raw = yaml.safe_load((repo / "profile.yaml").read_text(encoding="utf-8"))
            raw["schema_version"] = 99
            (repo / "profile.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
            res = run_setup_check(
                repo_root=repo,
                env={"GEMINI_API_KEY": "k", "WORKFLOW_API": "1"},
                gh_client=self._mock_gh(),
                llm_client=MagicMock(),
                http_client=self._mock_http_rss(),
            )
            self.assertFalse(res["ok"])
            cfg = next(c for c in res["checks"] if c["id"] == "config_valid")
            self.assertFalse(cfg["ok"])
            self.assertIn("newer than supported", cfg["detail"])


if __name__ == "__main__":
    unittest.main()
