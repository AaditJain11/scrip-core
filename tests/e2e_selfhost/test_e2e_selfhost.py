"""Offline end-to-end self-host harness (Self-Host S40).

Assembles a temporary user repo from the template directory (SCRIP_TEMPLATE_DIR),
runs setup_check, onboard apply + first daily run + finish, and verifies every
`python -m scrip.<module>` in the template workflows resolves to an importable module.
"""

from __future__ import annotations

import importlib.util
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

from scrip.config import load_profile
from scrip.daily import run_daily
from scrip.models import Candidate
from scrip.notes import handle_issue_comment_event
from scrip.onboard import apply_setup_payload, finish_onboarding
from scrip.setup_check import render_check_comment, run_setup_check
from scrip.sources.http import FetchResult
from scrip.update_check import run_update_check

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
_PY_MOD_RE = re.compile(r"python\s+-m\s+(scrip\.[a-zA-Z0-9_.]+)")


def _resolve_template_dir() -> Path | None:
    env_dir = os.environ.get("SCRIP_TEMPLATE_DIR", "").strip()
    if env_dir and Path(env_dir).is_dir():
        return Path(env_dir)
    sibling = Path(__file__).resolve().parent.parent.parent.parent / "scrip_template_batch"
    if sibling.is_dir():
        return sibling
    return None


class TestE2ESelfHost(unittest.TestCase):
    def _assemble_user_repo(self, target: Path, tpl_dir: Path) -> Path:
        shutil.copytree(
            tpl_dir,
            target,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"),
        )
        return target

    def test_template_workflow_modules_all_resolve_in_installed_core(self) -> None:
        tpl_dir = _resolve_template_dir()
        if tpl_dir is None:
            self.skipTest("SCRIP_TEMPLATE_DIR not set and sibling template dir not found")

        wf_dir = tpl_dir / ".github" / "workflows"
        found_modules: set[str] = set()
        for wf in sorted(wf_dir.glob("*.yml")):
            text = wf.read_text(encoding="utf-8")
            for m in _PY_MOD_RE.finditer(text):
                found_modules.add(m.group(1))

        self.assertGreaterEqual(len(found_modules), 5)
        for mod_name in sorted(found_modules):
            spec = importlib.util.find_spec(mod_name)
            self.assertIsNotNone(spec, f"Template workflow references missing module: {mod_name}")

    def test_e2e_setup_check_onboard_and_first_daily_run(self) -> None:
        tpl_dir = _resolve_template_dir()
        if tpl_dir is None:
            self.skipTest("SCRIP_TEMPLATE_DIR not set and sibling template dir not found")

        with tempfile.TemporaryDirectory() as td:
            user_repo = self._assemble_user_repo(Path(td) / "user-scrip", tpl_dir)
            # Align SCRIP_VERSION with current installed core version for setup_check
            import scrip

            (user_repo / "SCRIP_VERSION").write_text(f"v{scrip.__version__}\n", encoding="utf-8")

            rss_bytes = (FIXTURES / "rss2_sample.xml").read_bytes()
            http_mock = MagicMock()
            http_mock.get.return_value = FetchResult(
                url="https://example.com/feed",
                status_code=200,
                content=rss_bytes,
                content_type="application/xml",
                etag=None,
                last_modified=None,
                not_modified=False,
            )
            gh_mock = MagicMock()
            gh_mock.get_repo_info.return_value = {
                "private": True,
                "owner": {"login": "second-user", "type": "User"},
            }
            gh_mock.list_scrip_issues.return_value = []
            gh_mock.create_issue.side_effect = [
                {"number": 101},
                {"number": 102},
                {"number": 103},
            ]
            llm_mock = MagicMock()
            llm_mock.verify_models.return_value = None
            llm_mock.calls_used = 2
            llm_mock.degraded = False
            llm_mock.complete_json.side_effect = [
                [],
                [
                    {
                        "id": "arxiv:2612.00001",
                        "score": 0.9,
                        "why_picked": "Relevant finance research.",
                    }
                ],
            ]
            arxiv_mock = MagicMock()
            arxiv_mock.fetch_recent.return_value = [
                Candidate(
                    paper_id="arxiv:2612.00001",
                    source="arxiv",
                    title="E2E Self-Host Quantitative Finance Paper",
                    authors=["A. Researcher"],
                    abstract="Bond yield curve and monetary transmission analysis.",
                    published="2026-12-05",
                    venue="arXiv",
                    citation_count=0,
                    url="https://arxiv.org/abs/2612.00001",
                    categories=["q-fin.RM"],
                    arxiv_id="2612.00001",
                )
            ]
            arxiv_mock.search_query.return_value = []

            env = {
                "GITHUB_REPOSITORY_OWNER": "second-user",
                "GITHUB_REPOSITORY": "second-user/scrip",
                "GITHUB_TOKEN": "tok",
                "GEMINI_API_KEY": "fake-key",
                "WORKFLOW_API": "1",
                "GITHUB_ACTIONS": "true",
                "RUNNER_TEMP": td,
            }

            with patch.dict(os.environ, env, clear=True):
                # 1. Setup Check
                chk = run_setup_check(
                    repo_root=user_repo,
                    env=env,
                    gh_client=gh_mock,
                    llm_client=llm_mock,
                    http_client=http_mock,
                    now_utc=datetime(2026, 12, 5, 0, 0, tzinfo=UTC),
                )
                self.assertTrue(chk["ok"], chk)
                self.assertIn("<!-- scrip:check ", render_check_comment(chk))

                # 2. Onboard apply
                payload = json.loads(
                    (FIXTURES / "setup_payload_valid.json").read_text(encoding="utf-8")
                )
                ok, probs, summary = apply_setup_payload(payload, repo_root=user_repo)
                self.assertTrue(ok, probs)
                self.assertEqual(summary["topics_count"], 5)

                # Write runner status for finish
                (Path(td) / "scrip-onboard-1.json").write_text(
                    json.dumps({"ok": True, "problems": [], "summary": summary}),
                    encoding="utf-8",
                )

                # 3. First live daily run
                daily_res, rc = run_daily(
                    root=user_repo,
                    dry_run=False,
                    now=datetime(2026, 12, 5, 7, 0, tzinfo=UTC),
                    llm_client=llm_mock,
                    http_client=http_mock,
                    arxiv_client=arxiv_mock,
                    gh_client=gh_mock,
                )
                self.assertEqual(rc, 0, daily_res)
                self.assertGreaterEqual(gh_mock.create_issue.call_count, 1)

                # 4. Onboard finish
                ok_fin, msg_fin = finish_onboarding(
                    issue_number=1, repo_root=user_repo, gh_client=gh_mock
                )
                self.assertTrue(ok_fin)
                self.assertIn("Setup complete!", msg_fin)
                gh_mock.close_issue.assert_called_with(1)

                # Verify profile.yaml & sources.yaml updated cleanly
                prof = yaml.safe_load((user_repo / "profile.yaml").read_text(encoding="utf-8"))
                self.assertEqual(prof["tracks"]["finance"]["topics"], payload["topics"])
                self.assertEqual(prof["schema_version"], 2)

                # 5. Update flow: newer release opens update issue; /update sets SCRIP_VERSION
                gh_upd = MagicMock()
                gh_upd.list_scrip_issues.return_value = []
                gh_upd.get_latest_release.return_value = {
                    "tag_name": "v9.9.9",
                    "prerelease": False,
                    "draft": False,
                    "body": "## What's new\n- Patch\n## Action needed\n- None",
                }
                gh_upd.create_issue.return_value = {"number": 200}
                upd_res = run_update_check(repo_root=user_repo, gh_client=gh_upd)
                self.assertEqual(upd_res["action"], "opened")
                upd_body = gh_upd.create_issue.call_args.kwargs["body"]

                gh_upd.tag_exists.return_value = True
                loaded_prof = load_profile(user_repo / "profile.yaml")
                ev = {
                    "action": "created",
                    "issue": {
                        "number": 200,
                        "state": "open",
                        "labels": [{"name": "scrip"}, {"name": "scrip-update"}],
                        "body": upd_body,
                    },
                    "comment": {
                        "user": {"login": "second-user", "type": "User"},
                        "body": "/update",
                    },
                }
                cmd_out = handle_issue_comment_event(
                    ev, loaded_prof, repo_root=user_repo, gh_client=gh_upd
                )
                self.assertEqual(
                    cmd_out.confirmation, "Updating to v9.9.9. Your next run will use it."
                )
                self.assertEqual(
                    (user_repo / "SCRIP_VERSION").read_text(encoding="utf-8").strip(), "v9.9.9"
                )
                gh_upd.close_issue.assert_called_with(200)


    def test_e2e_two_track_setup_first_run_split_and_update(self) -> None:
        """M2.10 E2E: two-track setup v2 -> first daily run -> /split -> /update."""
        tpl_dir = _resolve_template_dir()
        if tpl_dir is None:
            self.skipTest("scrip-template sibling checkout not found")
        with tempfile.TemporaryDirectory() as td:
            user_repo = self._assemble_user_repo(Path(td) / "user-scrip", tpl_dir)
            payload_v2 = {
                "v": 2,
                "track_mix": {"ai-ml": 0.7, "finance": 0.3},
                "tracks": {
                    "ai-ml": {
                        "preset": "default",
                        "topics": ["llm-foundations", "agents-tool-use", "ml-systems-efficiency"],
                        "interests": "LLMs and inference systems",
                    },
                    "finance": {
                        "preset": "india",
                        "topics": ["macro-economy", "central-banking-rates", "equity-markets"],
                        "interests": "Indian and global markets",
                        "region_mix": "india_heavy",
                    },
                },
                "level": "curious generalist",
                "timezone": "Asia/Kolkata",
                "extra_sources": [],
            }
            env = {
                "GITHUB_REPOSITORY": "second-user/scrip",
                "GITHUB_REPOSITORY_OWNER": "second-user",
                "GITHUB_TOKEN": "tok-test",
                "GEMINI_API_KEY": "gem-test",
                "WORKFLOW_API": "1",
            }
            with patch.dict(os.environ, env, clear=True):
                ok, probs, summary = apply_setup_payload(payload_v2, repo_root=user_repo)
                self.assertTrue(ok, probs)
                self.assertEqual(summary["track_mix"], {"ai-ml": 0.7, "finance": 0.3})

                prof = load_profile(user_repo / "profile.yaml")
                self.assertEqual(prof.schema_version, 2)
                self.assertEqual(prof.active_tracks(), ["ai-ml", "finance"])

                # First daily run with mocked feed + mocked arXiv (both tracks) + mocked LLM
                mock_http = MagicMock()
                mock_http.get.return_value = MagicMock(
                    status_code=200,
                    url="https://aftermarketreport.zerodha.com/feed",
                    content=(
                        b'<?xml version="1.0"?><rss version="2.0"><channel>'
                        b'<title>Aftermarket</title>'
                        b'<link>https://aftermarketreport.zerodha.com</link>'
                        b'<item><title>RBI liquidity</title>'
                        b'<link>https://aftermarketreport.zerodha.com/rbi</link>'
                        b'<pubDate>Fri, 04 Dec 2026 09:00:00 GMT</pubDate>'
                        b'<description>RBI liquidity corridor and repo rate '
                        b'mechanics explained.</description></item>'
                        b'</channel></rss>'
                    ),
                    headers={},
                    etag=None,
                    last_modified=None,
                )
                from scrip.models import Candidate as _Cand

                mock_arxiv = MagicMock()
                mock_arxiv.search_recent.side_effect = [
                    [
                        _Cand(
                            paper_id="arxiv:2612.11111",
                            source="arxiv",
                            title="Transformer attention and agent planning",
                            authors=["A"],
                            abstract="Transformer attention scaling law and agent tool use.",
                            published="2026-12-05",
                            venue="arXiv",
                            citation_count=0,
                            url="https://arxiv.org/abs/2612.11111",
                            categories=["cs.LG"],
                            lane="research",
                        )
                    ],
                    [],
                ]
                mock_llm = MagicMock()
                mock_llm.calls_used = 2
                mock_llm.complete_json.side_effect = [
                    [
                        {
                            "id": "arxiv:2612.11111",
                            "kind": "research",
                            "topics": ["llm-foundations"],
                        },
                    ],
                    [
                        {"id": "arxiv:2612.11111", "score": 0.9, "reason": "Great ML paper."},
                    ],
                ]
                gh = MagicMock()
                gh.list_scrip_issues.return_value = []
                gh.create_issue.side_effect = [{"number": 10}, {"number": 11}, {"number": 12}]

                _, rc = run_daily(
                    root=user_repo,
                    dry_run=False,
                    now=datetime(2026, 12, 5, 1, 30, tzinfo=UTC),
                    llm_client=mock_llm,
                    http_client=mock_http,
                    arxiv_client=mock_arxiv,
                    gh_client=gh,
                )
                self.assertEqual(rc, 0)
                self.assertGreaterEqual(gh.create_issue.call_count, 1)

                # /split command updates track_mix
                ev_split = {
                    "action": "created",
                    "issue": {
                        "number": 10,
                        "state": "open",
                        "labels": [{"name": "scrip"}, {"name": "pick"}],
                        "body": "",
                    },
                    "comment": {
                        "user": {"login": "second-user", "type": "User"},
                        "body": "/split ai-ml 50",
                    },
                }
                sp_out = handle_issue_comment_event(
                    ev_split, prof, repo_root=user_repo, gh_client=gh
                )
                self.assertEqual(sp_out.confirmation, "Track mix set to ai-ml 50% and finance 50%.")
                prof_after = load_profile(user_repo / "profile.yaml")
                self.assertEqual(prof_after.track_mix, {"ai-ml": 0.5, "finance": 0.5})

                # /update command bumps SCRIP_VERSION
                gh_u = MagicMock()
                gh_u.list_scrip_issues.return_value = []
                gh_u.get_latest_release.return_value = {
                    "tag_name": "v9.9.9",
                    "prerelease": False,
                    "draft": False,
                    "body": "## What's new\n- Tracks\n## Action needed\n- None",
                }
                gh_u.create_issue.return_value = {"number": 201}
                upd = run_update_check(repo_root=user_repo, gh_client=gh_u)
                self.assertEqual(upd["action"], "opened")
                gh_u.tag_exists.return_value = True
                ev_u = {
                    "action": "created",
                    "issue": {
                        "number": 201,
                        "state": "open",
                        "labels": [{"name": "scrip"}, {"name": "scrip-update"}],
                        "body": gh_u.create_issue.call_args.kwargs["body"],
                    },
                    "comment": {
                        "user": {"login": "second-user", "type": "User"},
                        "body": "/update",
                    },
                }
                u_out = handle_issue_comment_event(
                    ev_u, prof_after, repo_root=user_repo, gh_client=gh_u
                )
                self.assertEqual(
                    u_out.confirmation, "Updating to v9.9.9. Your next run will use it."
                )
                self.assertEqual(
                    (user_repo / "SCRIP_VERSION").read_text(encoding="utf-8").strip(), "v9.9.9"
                )


if __name__ == "__main__":
    unittest.main()
