"""S0 tests: owner_github_username AUTO resolution and code-level guards (S4, Q5B)."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from scrip.add_link import handle_add_link_event
from scrip.config import ConfigError, load_profile, resolve_owner_username
from scrip.notes import handle_issue_comment_event
from scrip.sources.arxiv import ArxivClient

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestOwnerAuto(unittest.TestCase):
    def _write_auto_profile(self, directory: Path) -> Path:
        raw = yaml.safe_load((FIXTURES / "profile.yaml").read_text(encoding="utf-8"))
        raw["owner_github_username"] = "AUTO"
        p = directory / "profile.yaml"
        p.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        return p

    def test_auto_owner_resolves_github_repository_owner(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = self._write_auto_profile(Path(td))
            with patch.dict(
                os.environ,
                {"GITHUB_REPOSITORY_OWNER": "alice", "GITHUB_REPOSITORY": "bob/scrip"},
                clear=True,
            ):
                cfg = load_profile(p)
            self.assertEqual(cfg.owner_github_username, "alice")

    def test_auto_owner_falls_back_to_github_repository_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = self._write_auto_profile(Path(td))
            with patch.dict(
                os.environ,
                {"GITHUB_REPOSITORY": "bob/my-private-scrip"},
                clear=True,
            ):
                cfg = load_profile(p)
            self.assertEqual(cfg.owner_github_username, "bob")

    def test_auto_owner_raises_exact_error_when_unresolved(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = self._write_auto_profile(Path(td))
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(ConfigError) as ctx:
                    load_profile(p)
            self.assertEqual(
                str(ctx.exception),
                "owner_github_username is AUTO but no repository owner could be determined",
            )
        self.assertEqual(resolve_owner_username("explicit-user", env={}), "explicit-user")

    def test_auto_owner_enforced_in_comment_and_add_link_guards_and_user_agent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            p = self._write_auto_profile(repo)
            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "real-owner"}, clear=True):
                cfg = load_profile(p)

            # Non-owner comment is ignored; owner comment is processed
            bad_comment = {
                "action": "created",
                "issue": {
                    "number": 1,
                    "state": "open",
                    "labels": [{"name": "scrip"}],
                    "body": "",
                },
                "comment": {
                    "user": {"login": "intruder", "type": "User"},
                    "body": "/more macro-economy",
                },
            }
            out_bad = handle_issue_comment_event(bad_comment, cfg, repo_root=repo)
            self.assertEqual(out_bad.action, "ignored")

            good_comment = {
                **bad_comment,
                "comment": {
                    "user": {"login": "real-owner", "type": "User"},
                    "body": "/more macro-economy",
                },
            }
            out_good = handle_issue_comment_event(good_comment, cfg, repo_root=repo)
            self.assertEqual(out_good.action, "slash_cmd")

            # Non-owner add-link issue is ignored
            bad_add_link = {
                "sender": {"login": "intruder", "type": "User"},
                "issue": {
                    "number": 2,
                    "state": "open",
                    "labels": [{"name": "scrip"}, {"name": "add-link"}],
                    "body": "### Article URL\n\nhttps://example.com/a",
                },
            }
            out_al = handle_add_link_event(bad_add_link, cfg, repo_root=repo)
            self.assertEqual(out_al.action, "ignored")

            # ArxivClient neutral fallback (no personal handle) and explicit resolved owner
            default_arxiv = ArxivClient()
            self.assertIn("scrip-user", default_arxiv.user_agent)
            custom_arxiv = ArxivClient(owner_github_username=cfg.owner_github_username)
            self.assertIn("real-owner", custom_arxiv.user_agent)


if __name__ == "__main__":
    unittest.main()
