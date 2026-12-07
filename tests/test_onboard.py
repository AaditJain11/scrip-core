"""S2 tests: scrip.onboard apply & finish, validation, freshness (S31), SSRF, and idempotence."""

from __future__ import annotations

import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from scrip.config import load_profile, load_sources
from scrip.onboard import (
    NON_FRESH_ERROR,
    apply_setup_payload,
    extract_setup_payload,
    finish_onboarding,
)
from scrip.onboard import main as onboard_main
from scrip.sources.http import FetchError, FetchResult

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestOnboard(unittest.TestCase):
    def _fresh_repo(self, directory: Path) -> Path:
        raw_p = yaml.safe_load((FIXTURES / "profile.yaml").read_text(encoding="utf-8"))
        raw_p["owner_github_username"] = "AUTO"
        (directory / "profile.yaml").write_text(
            yaml.safe_dump(raw_p, sort_keys=False), encoding="utf-8"
        )
        shutil.copy2(FIXTURES / "sources.yaml", directory / "sources.yaml")
        for fn in ("seen.json", "threads.json", "queue.json", "stats.json"):
            shutil.copy2(FIXTURES / fn, directory / fn)
        (directory / "notes").mkdir(exist_ok=True)
        (directory / "notes" / ".gitkeep").write_text("", encoding="utf-8")
        return directory

    def _valid_payload(self) -> dict:
        return json.loads((FIXTURES / "setup_payload_valid.json").read_text(encoding="utf-8"))

    def _mock_http_rss(self) -> MagicMock:
        http = MagicMock()
        rss_bytes = (FIXTURES / "rss2_sample.xml").read_bytes()
        http.get.return_value = FetchResult(
            url="https://blog.example.com/feed",
            status_code=200,
            content=rss_bytes,
            content_type="application/xml",
            etag=None,
            last_modified=None,
            not_modified=False,
        )
        return http

    def test_valid_payload_for_each_preset(self) -> None:
        expected_counts = {"india": 7, "global": 2, "blank": 0}
        expected_mix = {
            "india": ("india_heavy", 0.8, 0.2),
            "global": ("global_heavy", 0.2, 0.8),
            "blank": ("balanced", 0.5, 0.5),
        }
        for preset_name, exp_src_count in expected_counts.items():
            mix_key, exp_in, exp_gl = expected_mix[preset_name]
            with tempfile.TemporaryDirectory() as td:
                repo = self._fresh_repo(Path(td))
                payload = self._valid_payload()
                payload["preset"] = preset_name
                payload["region_mix"] = mix_key

                ok, problems, summary = apply_setup_payload(payload, repo_root=repo)
                self.assertTrue(ok, problems)
                self.assertEqual(problems, [])
                self.assertEqual(summary["sources_count"], exp_src_count)

                with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "alice"}, clear=True):
                    prof = load_profile(repo / "profile.yaml")
                srcs = load_sources(repo / "sources.yaml", allowed_topics=prof.topics)
                self.assertEqual(prof.topics, payload["topics"])
                self.assertEqual(set(prof.topic_keywords.keys()), set(payload["topics"]))
                self.assertEqual(prof.region_mix["india"], exp_in)
                self.assertEqual(prof.region_mix["global"], exp_gl)
                self.assertEqual(len(srcs), exp_src_count)

    def test_invalid_fields_alone_and_all_together_write_nothing(self) -> None:
        base_payload = self._valid_payload()
        cases = [
            ("v", 3, "v:"),
            ("preset", "mars", "preset:"),
            ("topics", ["macro-economy", "equity-markets"], "at least 3"),
            ("topics", ["macro-economy", "equity-markets", "bogus-topic"], "unknown topic"),
            ("region_mix", "mars_heavy", "region_mix:"),
            ("interests", "x" * 201, "at most 200"),
            ("level", "grandmaster", "level:"),
            ("timezone", "Not/A_Real_Zone", "invalid IANA"),
            ("extra_sources", [{"url": "https://a.com/f"}] * 6, "at most 5"),
        ]
        for field, bad_val, expected_sub in cases:
            with tempfile.TemporaryDirectory() as td:
                repo = self._fresh_repo(Path(td))
                before_p = (repo / "profile.yaml").read_bytes()
                before_s = (repo / "sources.yaml").read_bytes()
                p = copy.deepcopy(base_payload)
                p[field] = bad_val
                ok, probs, _ = apply_setup_payload(p, repo_root=repo)
                self.assertFalse(ok, f"Expected failure for {field}={bad_val}")
                self.assertTrue(
                    any(expected_sub in msg for msg in probs),
                    f"Missing '{expected_sub}' in {probs}",
                )
                self.assertEqual((repo / "profile.yaml").read_bytes(), before_p)
                self.assertEqual((repo / "sources.yaml").read_bytes(), before_s)

        # All invalid together collects every problem and writes nothing
        with tempfile.TemporaryDirectory() as td:
            repo = self._fresh_repo(Path(td))
            before_p = (repo / "profile.yaml").read_bytes()
            bad_all = {
                "v": 9,
                "preset": "bad",
                "topics": ["only-one"],
                "region_mix": "bad",
                "interests": "a" * 250,
                "level": "bad",
                "timezone": "Bad/Zone",
                "extra_sources": "not-a-list",
            }
            ok, probs, _ = apply_setup_payload(bad_all, repo_root=repo)
            self.assertFalse(ok)
            self.assertGreaterEqual(len(probs), 8)
            self.assertEqual((repo / "profile.yaml").read_bytes(), before_p)

    def test_non_fresh_repo_refused_with_exact_s31_message(self) -> None:
        # 1. Existing note file
        with tempfile.TemporaryDirectory() as td:
            repo = self._fresh_repo(Path(td))
            (repo / "notes" / "2026-12-05-test.md").write_text("hi\n", encoding="utf-8")
            before_p = (repo / "profile.yaml").read_bytes()
            ok, probs, _ = apply_setup_payload(self._valid_payload(), repo_root=repo)
            self.assertFalse(ok)
            self.assertEqual(probs, [NON_FRESH_ERROR])
            self.assertEqual((repo / "profile.yaml").read_bytes(), before_p)

        # 2. Non-empty seen.json
        with tempfile.TemporaryDirectory() as td:
            repo = self._fresh_repo(Path(td))
            (repo / "seen.json").write_text('{"abc": {"status": "read"}}\n', encoding="utf-8")
            ok, probs, _ = apply_setup_payload(self._valid_payload(), repo_root=repo)
            self.assertFalse(ok)
            self.assertEqual(probs, [NON_FRESH_ERROR])

        # 3. Non-empty threads.json
        with tempfile.TemporaryDirectory() as td:
            repo = self._fresh_repo(Path(td))
            (repo / "threads.json").write_text('[{"id": "t_1"}]\n', encoding="utf-8")
            ok, probs, _ = apply_setup_payload(self._valid_payload(), repo_root=repo)
            self.assertFalse(ok)
            self.assertEqual(probs, [NON_FRESH_ERROR])

    def test_extra_sources_valid_duplicate_ssrf_and_unreachable(self) -> None:
        pub_dns = lambda _h, _p: ["93.184.216.34"]  # noqa: E731
        priv_dns = lambda _h, _p: ["169.254.169.254"]  # noqa: E731

        # Valid extra source added
        with tempfile.TemporaryDirectory() as td:
            repo = self._fresh_repo(Path(td))
            payload = self._valid_payload()
            payload["preset"] = "blank"
            payload["extra_sources"] = [
                {"url": "https://blog.example.com/feed", "region": "global", "tier": "trusted"}
            ]
            ok, probs, summary = apply_setup_payload(
                payload, repo_root=repo, http_client=self._mock_http_rss(), resolver_fn=pub_dns
            )
            self.assertTrue(ok, probs)
            self.assertEqual(summary["extra_sources_added"], ["blog-example-com"])

        # Duplicate extra source rejected
        with tempfile.TemporaryDirectory() as td:
            repo = self._fresh_repo(Path(td))
            payload = self._valid_payload()
            payload["preset"] = "blank"
            payload["extra_sources"] = [
                {"url": "https://blog.example.com/feed", "region": "global", "tier": "trusted"},
                {"url": "https://blog.example.com/feed", "region": "global", "tier": "trusted"},
            ]
            ok, probs, _ = apply_setup_payload(
                payload, repo_root=repo, http_client=self._mock_http_rss(), resolver_fn=pub_dns
            )
            self.assertFalse(ok)
            self.assertTrue(any("duplicate" in p for p in probs))

        # SSRF private/link-local IP rejected
        with tempfile.TemporaryDirectory() as td:
            repo = self._fresh_repo(Path(td))
            payload = self._valid_payload()
            payload["extra_sources"] = [
                {"url": "https://meta.internal/feed", "region": "global", "tier": "trusted"}
            ]
            ok, probs, _ = apply_setup_payload(
                payload, repo_root=repo, http_client=self._mock_http_rss(), resolver_fn=priv_dns
            )
            self.assertFalse(ok)
            self.assertTrue(any("rejected" in p for p in probs))

        # Unreachable feed rejected
        with tempfile.TemporaryDirectory() as td:
            repo = self._fresh_repo(Path(td))
            payload = self._valid_payload()
            payload["extra_sources"] = [
                {"url": "https://down.example.com/feed", "region": "global", "tier": "trusted"}
            ]
            bad_http = MagicMock()
            bad_http.get.side_effect = FetchError("connection refused")
            ok, probs, _ = apply_setup_payload(
                payload, repo_root=repo, http_client=bad_http, resolver_fn=pub_dns
            )
            self.assertFalse(ok)
            self.assertTrue(any("connection refused" in p for p in probs))

    def test_hostile_strings_and_cli_apply_finish_and_idempotence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._fresh_repo(Path(td))
            payload = self._valid_payload()
            payload["interests"] = "$(rm -rf /); `whoami` <script>alert(1)</script> 'quoted: true'"
            body = f"Starting setup\n<!-- scrip:setup {json.dumps(payload)} -->\n"

            parsed, err = extract_setup_payload(body)
            self.assertIsNone(err)
            self.assertEqual(parsed, payload)

            ev_path = repo / "event.json"
            ev_path.write_text(
                json.dumps(
                    {
                        "sender": {"login": "alice", "type": "User"},
                        "issue": {
                            "number": 21,
                            "title": "[scrip-setup] Start my Scrip",
                            "labels": [],
                            "body": body,
                        },
                    }
                ),
                encoding="utf-8",
            )
            runner_tmp = repo / "runner_tmp"
            runner_tmp.mkdir()
            env = {
                "GITHUB_EVENT_PATH": str(ev_path),
                "GITHUB_REPOSITORY": "alice/scrip",
                "GITHUB_REPOSITORY_OWNER": "alice",
                "GITHUB_TOKEN": "tok",
                "WORKFLOW_API": "1",
                "RUNNER_TEMP": str(runner_tmp),
            }
            gh = MagicMock()
            gh.get_repo_info.return_value = {"private": True}
            with (
                patch.dict(os.environ, env, clear=True),
                patch("scrip.onboard.GitHubClient", return_value=gh),
            ):
                rc_apply = onboard_main(["apply", "--root", str(repo)])
                self.assertEqual(rc_apply, 0)

                # Simulate first daily run log with 3 picks
                (repo / "runs").mkdir(exist_ok=True)
                (repo / "runs" / "2026-12-05.log.json").write_text(
                    json.dumps({"picks": ["p1", "p2", "p3"]}), encoding="utf-8"
                )
                rc_finish = onboard_main(["finish", "--root", str(repo)])
                self.assertEqual(rc_finish, 0)

            gh.add_comment.assert_called_once()
            self.assertIn("**3** pick(s)", gh.add_comment.call_args.args[1])
            gh.close_issue.assert_called_once_with(21)

            # Verify YAML round-trips hostile string safely
            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "alice"}, clear=True):
                prof = load_profile(repo / "profile.yaml")
            self.assertEqual(prof.interests, payload["interests"])

            # Failure path labels scrip-setup-failed and closes issue
            gh_fail = MagicMock()
            with patch.dict(os.environ, {"RUNNER_TEMP": str(runner_tmp)}, clear=True):
                ok_f, msg_f = finish_onboarding(
                    issue_number=999, repo_root=repo, gh_client=gh_fail
                )
            self.assertFalse(ok_f)
            self.assertIn("No files were changed", msg_f)
            gh_fail.add_labels.assert_called_once_with(999, ["scrip-setup-failed"])
            gh_fail.close_issue.assert_called_once_with(999)



    def test_finish_onboarding_outcome_matrix_t27_t28_t32(self) -> None:
        from scrip.onboard import NOPICKS_CLOSING_LINE, NOPICKS_MAX_CHARS, _write_status

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner_tmp = root / "runner_tmp"
            runner_tmp.mkdir()
            repo = root / "repo"
            repo.mkdir()
            (repo / "runs").mkdir()

            def _reset_repo(picks: list[str], warnings: list[str] | None = None) -> None:
                for p in (repo / "runs").glob("*.log.json"):
                    p.unlink()
                (repo / "runs" / "2026-12-06.log.json").write_text(
                    json.dumps({"picks": picks, "warnings": warnings or []}),
                    encoding="utf-8",
                )

            with patch.dict(os.environ, {"RUNNER_TEMP": str(runner_tmp)}, clear=True):
                # 1. apply rejected (status ok=False)
                _write_status(101, {"ok": False, "problems": ["Select at least 3 topics."]})
                gh = MagicMock()
                ok, msg = finish_onboarding(
                    issue_number=101,
                    repo_root=repo,
                    gh_client=gh,
                    apply_outcome="failure",
                    daily_outcome="skipped",
                    commit_outcome="skipped",
                )
                self.assertFalse(ok)
                self.assertIn("Select at least 3 topics.", msg)
                gh.add_labels.assert_called_once_with(101, ["scrip-setup-failed"])

                # 2. apply crashed (no status file, apply_outcome=failure)
                gh = MagicMock()
                ok, msg = finish_onboarding(
                    issue_number=102,
                    repo_root=repo,
                    gh_client=gh,
                    apply_outcome="failure",
                    daily_outcome="skipped",
                    commit_outcome="skipped",
                )
                self.assertFalse(ok)
                gh.add_labels.assert_called_once_with(102, ["scrip-setup-failed"])

                # Prepare valid apply status for remaining cases
                _write_status(
                    103,
                    {
                        "ok": True,
                        "problems": [],
                        "summary": {
                            "preset": "default",
                            "topics_count": 6,
                            "sources_count": 15,
                            "timezone": "UTC",
                        },
                    },
                )

                # 3. commit failed -> failed with exact "Could not save your settings."
                _reset_repo(["p1", "p2", "p3"])
                gh = MagicMock()
                ok, msg = finish_onboarding(
                    issue_number=103,
                    repo_root=repo,
                    gh_client=gh,
                    apply_outcome="success",
                    daily_outcome="success",
                    commit_outcome="failure",
                )
                self.assertFalse(ok)
                self.assertIn("Could not save your settings.", msg)
                gh.add_labels.assert_called_once_with(103, ["scrip-setup-failed"])

                # 4. daily crashed -> nopicks with secret redaction and <= 600 chars
                _reset_repo(
                    [],
                    warnings=[
                        "verify_models_degraded: key "
                        + "AI"
                        + "zaSyFAKEKEY1234567890 rejected "
                        + ("x" * 700),
                    ],
                )
                gh = MagicMock()
                ok, msg = finish_onboarding(
                    issue_number=103,
                    repo_root=repo,
                    gh_client=gh,
                    apply_outcome="success",
                    daily_outcome="failure",
                    commit_outcome="success",
                )
                self.assertTrue(ok)
                self.assertTrue(msg.startswith("Your settings are saved."))
                self.assertTrue(msg.endswith(NOPICKS_CLOSING_LINE))
                self.assertLessEqual(len(msg), NOPICKS_MAX_CHARS)
                self.assertNotIn("AI" + "zaSyFAKEKEY", msg)
                gh.add_labels.assert_called_once_with(103, ["scrip-setup-nopicks"])

                # 5. daily succeeded but opened 0 picks -> nopicks
                _reset_repo([])
                gh = MagicMock()
                ok, msg = finish_onboarding(
                    issue_number=103,
                    repo_root=repo,
                    gh_client=gh,
                    apply_outcome="success",
                    daily_outcome="success",
                    commit_outcome="success",
                )
                self.assertTrue(ok)
                self.assertTrue(msg.startswith("Your settings are saved."))
                gh.add_labels.assert_called_once_with(103, ["scrip-setup-nopicks"])

                # 6. success (apply ok, commit ok, daily ok, picks > 0)
                _reset_repo(["p1", "p2", "p3"])
                gh = MagicMock()
                ok, msg = finish_onboarding(
                    issue_number=103,
                    repo_root=repo,
                    gh_client=gh,
                    apply_outcome="success",
                    daily_outcome="success",
                    commit_outcome="success",
                )
                self.assertTrue(ok)
                self.assertIn("**3** pick(s)", msg)
                gh.add_labels.assert_not_called()

                # 7a. missing-variables fallback (older workflow) with 0 picks -> nopicks
                _reset_repo([])
                gh = MagicMock()
                ok, msg = finish_onboarding(issue_number=103, repo_root=repo, gh_client=gh)
                self.assertTrue(ok)
                self.assertTrue(msg.startswith("Your settings are saved."))
                gh.add_labels.assert_called_once_with(103, ["scrip-setup-nopicks"])

                # 7b. missing-variables fallback (older workflow) with >0 picks -> success
                _reset_repo(["p1", "p2"])
                gh = MagicMock()
                ok, msg = finish_onboarding(issue_number=103, repo_root=repo, gh_client=gh)
                self.assertTrue(ok)
                self.assertIn("**2** pick(s)", msg)
                gh.add_labels.assert_not_called()

if __name__ == "__main__":
    unittest.main()
