"""Tests for Tracks PRD Section 15 (T34, T37, T38): public-repo guard, setup_check schema, crons."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from scrip.config import load_profile
from scrip.daily import run_daily
from scrip.notes import handle_issue_comment_event
from scrip.onboard import apply_setup_payload
from scrip.repo_guard import PUBLIC_REPO_REFUSAL_MSG, PublicRepoError, check_repo_private
from scrip.setup_check import BUSY_CRON_FIX, _next_run_from_cron, run_setup_check

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestV124Guards(unittest.TestCase):
    def _make_fresh_repo(self, tmp: Path) -> Path:
        repo = tmp / "repo"
        repo.mkdir(parents=True)
        shutil.copy(FIXTURES / "profile.yaml", repo / "profile.yaml")
        shutil.copy(FIXTURES / "sources.yaml", repo / "sources.yaml")
        (repo / "seen.json").write_text("{}", encoding="utf-8")
        (repo / "threads.json").write_text("[]", encoding="utf-8")
        (repo / "stats.json").write_text('{"days": {}}', encoding="utf-8")
        (repo / "queue.json").write_text("[]", encoding="utf-8")
        (repo / "notes").mkdir()
        (repo / "runs").mkdir()
        (repo / "SCRIP_VERSION").write_text("v1.2.7\n", encoding="utf-8")
        wf_dir = repo / ".github" / "workflows"
        wf_dir.mkdir(parents=True)
        (wf_dir / "daily.yml").write_text(
            "name: Scrip Daily Picks\non:\n  schedule:\n    - cron: '27 1 * * *'\n",
            encoding="utf-8",
        )
        return repo

    def test_t34_guard_caching_and_override(self) -> None:
        gh = MagicMock()
        gh.get_repo_info.return_value = {"private": True}
        with patch.dict(os.environ, {}, clear=True):
            self.assertTrue(check_repo_private(gh, fail_closed=True))
            self.assertTrue(check_repo_private(gh, fail_closed=True))
        # Cached on gh_client: exactly 1 repo API call per run
        gh.get_repo_info.assert_called_once()

        # Public repo refuses with exact T34 message
        gh_pub = MagicMock()
        gh_pub.get_repo_info.return_value = {"private": False}
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(PublicRepoError) as ctx:
                check_repo_private(gh_pub, fail_closed=False)
            self.assertEqual(str(ctx.exception), PUBLIC_REPO_REFUSAL_MSG)

        # SCRIP_ALLOW_PUBLIC=1 override bypasses check without calling API
        gh_ci = MagicMock()
        with patch.dict(os.environ, {"SCRIP_ALLOW_PUBLIC": "1"}, clear=True):
            self.assertTrue(check_repo_private(gh_ci, fail_closed=True))
        gh_ci.get_repo_info.assert_not_called()

    def test_t34_onboard_apply_matrix_public_private_api_error(self) -> None:
        valid_payload = {
            "v": 2,
            "track_mix": {"ai-ml": 1.0},
            "tracks": {
                "ai-ml": {
                    "preset": "research-only",
                    "topics": ["llm-foundations", "agents-tool-use", "ml-systems-efficiency"],
                    "interests": "LLMs",
                }
            },
            "level": "curious generalist",
            "timezone": "UTC",
            "extra_sources": [],
        }
        with tempfile.TemporaryDirectory() as td:
            # 1. Public -> refuses and writes nothing
            repo1 = self._make_fresh_repo(Path(td) / "r1")
            before = (repo1 / "profile.yaml").read_bytes()
            gh_pub = MagicMock()
            gh_pub.get_repo_info.return_value = {"private": False}
            with patch.dict(os.environ, {}, clear=True):
                ok, probs, _ = apply_setup_payload(valid_payload, repo_root=repo1, gh_client=gh_pub)
            self.assertFalse(ok)
            self.assertEqual(probs, [PUBLIC_REPO_REFUSAL_MSG])
            self.assertEqual((repo1 / "profile.yaml").read_bytes(), before)

            # 2. API error -> fail-closed for onboarding, writes nothing
            repo2 = self._make_fresh_repo(Path(td) / "r2")
            before2 = (repo2 / "profile.yaml").read_bytes()
            gh_err = MagicMock()
            gh_err.get_repo_info.side_effect = RuntimeError("HTTP 503")
            with patch.dict(os.environ, {}, clear=True):
                ok2, probs2, _ = apply_setup_payload(
                    valid_payload, repo_root=repo2, gh_client=gh_err
                )
            self.assertFalse(ok2)
            self.assertTrue(any("private" in p.lower() for p in probs2))
            self.assertEqual((repo2 / "profile.yaml").read_bytes(), before2)

            # 3. Private -> succeeds
            repo3 = self._make_fresh_repo(Path(td) / "r3")
            gh_priv = MagicMock()
            gh_priv.get_repo_info.return_value = {"private": True}
            with patch.dict(os.environ, {}, clear=True):
                ok3, probs3, _ = apply_setup_payload(
                    valid_payload, repo_root=repo3, gh_client=gh_priv
                )
            self.assertTrue(ok3, probs3)

    def test_t34_daily_and_notes_matrix_public_and_api_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._make_fresh_repo(Path(td))
            # Public repo: daily refuses with exact message and writes no run log
            gh_pub = MagicMock()
            gh_pub.get_repo_info.return_value = {"private": False}
            llm = MagicMock()
            llm.verify_models.return_value = None
            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "alice"}, clear=True):
                res, rc = run_daily(root=repo, dry_run=False, gh_client=gh_pub, llm_client=llm)
            self.assertEqual(rc, 1)
            self.assertEqual(res.get("error"), PUBLIC_REPO_REFUSAL_MSG)
            self.assertEqual(list((repo / "runs").glob("*.log.json")), [])

            # Public repo: notes refuses and writes no note file
            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "alice"}, clear=True):
                prof = load_profile(repo / "profile.yaml")
                ev = {
                    "action": "created",
                    "issue": {"number": 5, "labels": [{"name": "scrip"}, {"name": "pick"}]},
                    "comment": {"user": {"login": prof.owner_github_username}, "body": "no gaps"},
                }
                gh_pub2 = MagicMock()
                gh_pub2.get_repo_info.return_value = {"private": False}
                outcome = handle_issue_comment_event(ev, prof, repo_root=repo, gh_client=gh_pub2)
            self.assertEqual(outcome.action, "refused_public_repo")
            self.assertEqual(outcome.confirmation, PUBLIC_REPO_REFUSAL_MSG)
            self.assertEqual(list((repo / "notes").glob("*.md")), [])

            # API error: notes fails open (does not refuse)
            gh_err = MagicMock()
            gh_err.get_repo_info.side_effect = RuntimeError("timeout")
            warns: list[str] = []
            with patch.dict(os.environ, {}, clear=True):
                self.assertTrue(check_repo_private(gh_err, fail_closed=False, warnings=warns))
            self.assertEqual(len(warns), 1)

    def test_t37_setup_check_migrates_schema_0_and_reports_effective_version(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._make_fresh_repo(Path(td))
            raw = yaml.safe_load((repo / "profile.yaml").read_text(encoding="utf-8"))
            raw.pop("schema_version", None)
            (repo / "profile.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")

            gh = MagicMock()
            gh.get_repo_info.return_value = {"private": True, "owner": {"type": "User"}}
            gh.ensure_labels.return_value = None
            llm = MagicMock()
            llm.verify_models.return_value = None
            env = {
                "GEMINI_API_KEY": "fake",
                "WORKFLOW_API": "1",
                "GITHUB_REPOSITORY_OWNER": "alice",
            }
            res = run_setup_check(
                repo_root=repo,
                env=env,
                gh_client=gh,
                llm_client=llm,
                now_utc=datetime(2026, 12, 7, 0, 0, tzinfo=UTC),
            )
            cfg = next(c for c in res["checks"] if c["id"] == "config_valid")
            self.assertTrue(cfg["ok"], cfg["detail"])
            self.assertIn("schema_version=2", cfg["detail"])
            self.assertNotIn("schema_version=0", cfg["detail"])

    def test_t38_busy_minute_warning_0_30_and_quiet_minutes(self) -> None:
        now = datetime(2026, 12, 7, 0, 0, tzinfo=UTC)
        ok0, det0, fix0 = _next_run_from_cron("0 2 * * *", "UTC", now)
        self.assertFalse(ok0)
        self.assertEqual(fix0, BUSY_CRON_FIX)
        self.assertIn(":00", det0)

        ok30, det30, fix30 = _next_run_from_cron("30 1 * * *", "UTC", now)
        self.assertFalse(ok30)
        self.assertEqual(fix30, BUSY_CRON_FIX)
        self.assertIn(":30", det30)

        for expr in ("27 1 * * *", "57 2 * * *", "17 3 * * *"):
            okq, _, fixq = _next_run_from_cron(expr, "UTC", now)
            self.assertTrue(okq, expr)
            self.assertIsNone(fixq, expr)


if __name__ == "__main__":
    unittest.main()
