"""Generate deterministic contract samples from real scrip-core code paths.

Run with ``--write`` to regenerate ``contracts/``. Imported by
``tests/test_contracts_drift.py`` to guarantee committed samples never drift.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import yaml

import scrip
from scrip.config import load_profile
from scrip.daily import run_daily
from scrip.llm import LLMError
from scrip.models import Candidate
from scrip.notes import handle_issue_comment_event
from scrip.onboard import apply_setup_payload, finish_onboarding
from scrip.setup_check import main as setup_check_main
from scrip.setup_check import render_check_comment, run_setup_check
from scrip.sources.http import FetchError, FetchResult
from scrip.update_check import CORE_REPO, run_update_check

ACCOUNT = "example-user"
CONTRACT_VERSION = "0.4.1"
REPO = f"{ACCOUNT}/scrip"
FIXED_NOW_UTC = datetime(2026, 12, 5, 7, 0, 0, tzinfo=UTC)
FIXED_CHECK_UTC = datetime(2026, 12, 5, 0, 0, 0, tzinfo=UTC)


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _fixtures_dir() -> Path:
    return _repo_root() / "tests" / "fixtures"


def _make_base_user_repo(directory: Path) -> Path:
    """Create a clean fresh user repo with example-user / AUTO config."""
    directory.mkdir(parents=True, exist_ok=True)
    fixtures = _fixtures_dir()
    raw_p = yaml.safe_load((fixtures / "profile.yaml").read_text(encoding="utf-8"))
    raw_p["owner_github_username"] = "AUTO"
    raw_p["schema_version"] = 1
    (directory / "profile.yaml").write_text(
        yaml.safe_dump(raw_p, sort_keys=False, default_flow_style=False, allow_unicode=True),
        encoding="utf-8",
    )
    india_preset = yaml.safe_load(
        (_repo_root() / "scrip" / "presets" / "finance" / "india.yaml").read_text(encoding="utf-8")
    )
    (directory / "sources.yaml").write_text(
        yaml.safe_dump(
            india_preset["sources"],
            sort_keys=False,
            default_flow_style=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    (directory / "SCRIP_VERSION").write_text(f"v{scrip.__version__}\n", encoding="utf-8")
    for fn in (
        "seen.json",
        "queue.json",
        "threads.json",
        "stats.json",
        "topics.json",
        "steering.json",
        "source_state.json",
    ):
        shutil.copy2(fixtures / fn, directory / fn)
    for sub in ("notes", "runs", "index"):
        (directory / sub).mkdir(exist_ok=True)
        (directory / sub / ".gitkeep").write_text("", encoding="utf-8")
    wf_dir = directory / ".github" / "workflows"
    wf_dir.mkdir(parents=True, exist_ok=True)
    (wf_dir / "daily.yml").write_text(
        "name: Scrip Daily Picks\non:\n  schedule:\n    - cron: '27 1 * * *'\n",
        encoding="utf-8",
    )
    return directory


def _mock_http_rss() -> MagicMock:
    rss_bytes = (_fixtures_dir() / "rss2_sample.xml").read_bytes()
    http = MagicMock()
    http.get.return_value = FetchResult(
        url="https://aftermarketreport.zerodha.com/feed",
        status_code=200,
        content=rss_bytes,
        content_type="application/xml",
        etag=None,
        last_modified=None,
        not_modified=False,
    )
    return http


def _mock_gh(*, private: bool = True, owner_type: str = "User") -> MagicMock:
    gh = MagicMock()
    gh.get_repo_info.return_value = {
        "private": private,
        "owner": {"login": ACCOUNT, "type": owner_type},
    }
    gh.list_scrip_issues.return_value = []
    gh.create_issue.return_value = {"number": 10}
    return gh


def _json_pretty(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def generate_all_contracts() -> dict[str, str]:
    """Run real scrip-core code paths with mocked network and return filename -> content."""
    with patch.object(scrip, "__version__", CONTRACT_VERSION):
        return _generate_all_contracts_inner()


def _generate_all_contracts_inner() -> dict[str, str]:
    out: dict[str, str] = {}
    base_env = {
        "GITHUB_REPOSITORY_OWNER": ACCOUNT,
        "GITHUB_REPOSITORY": REPO,
        "GITHUB_TOKEN": "mock-token",
        "GEMINI_API_KEY": "mock-gemini-key",
        "WORKFLOW_API": "1",
        "GITHUB_ACTIONS": "true",
    }

    # --- 1. Setup Check comments (5 variants) ---
    with tempfile.TemporaryDirectory() as td:
        repo = _make_base_user_repo(Path(td))
        with patch.dict(os.environ, base_env, clear=True):
            # 1a. All pass
            res_pass = run_setup_check(
                repo_root=repo,
                env=base_env,
                gh_client=_mock_gh(private=True, owner_type="User"),
                llm_client=MagicMock(),
                http_client=_mock_http_rss(),
                now_utc=FIXED_CHECK_UTC,
            )
            out["setup_check_comment_pass.md"] = render_check_comment(res_pass)

            # 1b. Blocking failure: public repo
            res_pub = run_setup_check(
                repo_root=repo,
                env=base_env,
                gh_client=_mock_gh(private=False, owner_type="User"),
                llm_client=MagicMock(),
                http_client=_mock_http_rss(),
                now_utc=FIXED_CHECK_UTC,
            )
            out["setup_check_comment_public_repo.md"] = render_check_comment(res_pub)

            # 1c. Blocking failure: invalid Gemini key
            llm_bad = MagicMock()
            llm_bad.verify_models.side_effect = LLMError("HTTP 401 API_KEY_INVALID")
            res_key = run_setup_check(
                repo_root=repo,
                env=base_env,
                gh_client=_mock_gh(private=True, owner_type="User"),
                llm_client=llm_bad,
                http_client=_mock_http_rss(),
                now_utc=FIXED_CHECK_UTC,
            )
            out["setup_check_comment_invalid_gemini_key.md"] = render_check_comment(res_key)

            # 1d. Blocking failure: missing GEMINI_API_KEY secret
            env_no_secret = {k: v for k, v in base_env.items() if k != "GEMINI_API_KEY"}
            res_missing = run_setup_check(
                repo_root=repo,
                env=env_no_secret,
                gh_client=_mock_gh(private=True, owner_type="User"),
                llm_client=MagicMock(),
                http_client=_mock_http_rss(),
                now_utc=FIXED_CHECK_UTC,
            )
            out["setup_check_comment_missing_secret.md"] = render_check_comment(res_missing)

            # 1e. Blocking failure: organization-owned repo
            res_org = run_setup_check(
                repo_root=repo,
                env=base_env,
                gh_client=_mock_gh(private=True, owner_type="Organization"),
                llm_client=MagicMock(),
                http_client=_mock_http_rss(),
                now_utc=FIXED_CHECK_UTC,
            )
            out["setup_check_comment_org_repo.md"] = render_check_comment(res_org)

            # --- 2. Setup Check workflow_dispatch result issue ---
            gh_disp = _mock_gh(private=True, owner_type="User")
            disp_env = {**base_env, "GITHUB_EVENT_NAME": "workflow_dispatch"}
            with (
                patch.dict(os.environ, disp_env, clear=True),
                patch("scrip.setup_check.GitHubClient", return_value=gh_disp),
                patch("scrip.setup_check.GeminiClient", return_value=MagicMock()),
                patch("scrip.setup_check.PoliteHttpClient", return_value=_mock_http_rss()),
                patch("scrip.setup_check.datetime") as dt_mock,
            ):
                dt_mock.now.return_value = FIXED_CHECK_UTC
                setup_check_main(["--root", str(repo)])
            disp_kw = gh_disp.create_issue.call_args.kwargs
            out["setup_check_dispatch_issue.json"] = _json_pretty(
                {
                    "title": disp_kw["title"],
                    "labels": disp_kw["labels"],
                    "body": disp_kw["body"],
                    "closed": True,
                }
            )

    # --- 3. Exact setup issue created by the website ---
    valid_payload = json.loads(
        (_fixtures_dir() / "setup_payload_valid.json").read_text(encoding="utf-8")
    )
    compact_payload = json.dumps(valid_payload, ensure_ascii=False, separators=(",", ":"))
    out["setup_issue.json"] = _json_pretty(
        {
            "title": "[scrip-setup] Start my Scrip",
            "labels": ["scrip", "scrip-setup"],
            "body": f"<!-- scrip:setup {compact_payload} -->\n",
        }
    )

    # --- 4 & 6. Onboarding success/failure + Daily run log + Pick issue ---
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        repo = _make_base_user_repo(tmp / "repo")
        runner_tmp = tmp / "runner_tmp"
        runner_tmp.mkdir()
        run_env = {**base_env, "RUNNER_TEMP": str(runner_tmp), "GITHUB_EVENT_NAME": "schedule"}

        with patch.dict(os.environ, run_env, clear=True):
            # 4a. Failure comment with several problems (writes nothing)
            bad_payload = {
                "v": 2,
                "preset": "invalid-preset",
                "topics": ["macro-economy", "bogus-topic"],
                "region_mix": "mars_heavy",
                "interests": "x" * 205,
                "level": "grandmaster",
                "timezone": "Not/A_Zone",
                "extra_sources": [],
            }
            ok_bad, probs, _ = apply_setup_payload(bad_payload, repo_root=repo)
            assert not ok_bad
            (runner_tmp / "scrip-onboard-2.json").write_text(
                json.dumps({"ok": False, "problems": probs, "summary": {}}), encoding="utf-8"
            )
            gh_fail = _mock_gh()
            finish_onboarding(issue_number=2, repo_root=repo, gh_client=gh_fail)
            out["onboard_failure_outcome.json"] = _json_pretty(
                {
                    "labels_added": gh_fail.add_labels.call_args.args[1],
                    "comment": gh_fail.add_comment.call_args.args[1],
                    "closed": True,
                }
            )

            # 4b. Apply valid payload + run first daily run + finish
            ok_good, probs_good, summary = apply_setup_payload(valid_payload, repo_root=repo)
            assert ok_good and not probs_good
            (runner_tmp / "scrip-onboard-3.json").write_text(
                json.dumps({"ok": True, "problems": [], "summary": summary}), encoding="utf-8"
            )

            gh_daily = _mock_gh()
            gh_daily.create_issue.side_effect = [{"number": 101}, {"number": 102}, {"number": 103}]
            llm_daily = MagicMock()
            llm_daily.verify_models.return_value = None
            llm_daily.calls_used = 2
            llm_daily.degraded = False
            llm_daily.complete_json.side_effect = [
                [],
                [
                    {
                        "id": "arxiv:2612.00001",
                        "score": 0.92,
                        "why_picked": "Directly explains yield curve transmission mechanics.",
                    }
                ],
            ]
            arxiv_mock = MagicMock()
            arxiv_mock.fetch_recent.return_value = [
                Candidate(
                    paper_id="arxiv:2612.00001",
                    source="arxiv",
                    title="Bond Yield Curves and Monetary Policy Transmission",
                    authors=["A. Researcher"],
                    abstract="Empirical study of repo rate pass-through into sovereign yields.",
                    published="2026-12-05",
                    venue="arXiv",
                    citation_count=0,
                    url="https://arxiv.org/abs/2612.00001",
                    categories=["q-fin.RM"],
                    arxiv_id="2612.00001",
                )
            ]
            arxiv_mock.search_query.return_value = []

            class _FixedDatetime(datetime):
                @classmethod
                def now(cls, tz=None):  # type: ignore[override]
                    return FIXED_NOW_UTC if tz is None else FIXED_NOW_UTC.astimezone(tz)

            with patch("scrip.daily.datetime", _FixedDatetime):
                _, rc = run_daily(
                    root=repo,
                    dry_run=False,
                    now=FIXED_NOW_UTC,
                    llm_client=llm_daily,
                    http_client=_mock_http_rss(),
                    arxiv_client=arxiv_mock,
                    gh_client=gh_daily,
                )
            assert rc == 0

            # Capture run log and first pick issue
            log_path = repo / "runs" / "2026-12-05.log.json"
            out["daily_run_log.json"] = log_path.read_text(encoding="utf-8")

            first_pick_kw = gh_daily.create_issue.call_args_list[0].kwargs
            out["pick_issue.json"] = _json_pretty(
                {
                    "title": first_pick_kw["title"],
                    "labels": first_pick_kw["labels"],
                    "body": first_pick_kw["body"],
                }
            )

            gh_fin = _mock_gh()
            ok_fin, _ = finish_onboarding(issue_number=3, repo_root=repo, gh_client=gh_fin)
            assert ok_fin
            out["onboard_success_comment.md"] = gh_fin.add_comment.call_args.args[1] + "\n"

    # --- 5. Update issue + /update reply ---
    with tempfile.TemporaryDirectory() as td:
        repo = _make_base_user_repo(Path(td))
        with patch.dict(os.environ, base_env, clear=True):
            gh_upd = _mock_gh()
            gh_upd.create_issue.return_value = {"number": 40}
            gh_upd.get_latest_release.return_value = {
                "tag_name": "v0.9.0",
                "prerelease": False,
                "draft": False,
                "body": (
                    "## What's new\n- Improved onboarding diagnostics.\n\n"
                    "## Action needed\n- None."
                ),
            }
            upd_res = run_update_check(repo_root=repo, gh_client=gh_upd, core_repo=CORE_REPO)
            assert upd_res["action"] == "opened"
            upd_kw = gh_upd.create_issue.call_args.kwargs
            out["update_issue.json"] = _json_pretty(
                {
                    "title": upd_kw["title"],
                    "labels": upd_kw["labels"],
                    "body": upd_kw["body"],
                }
            )

            gh_upd.tag_exists.return_value = True
            prof = load_profile(repo / "profile.yaml")
            ev = {
                "action": "created",
                "issue": {
                    "number": 40,
                    "state": "open",
                    "labels": [{"name": lbl} for lbl in upd_kw["labels"]],
                    "body": upd_kw["body"],
                },
                "comment": {"user": {"login": ACCOUNT, "type": "User"}, "body": "/update"},
            }
            cmd_out = handle_issue_comment_event(ev, prof, repo_root=repo, gh_client=gh_upd)
            assert cmd_out.confirmation is not None
            out["update_reply_comment.md"] = cmd_out.confirmation + "\n"

    # --- 7. [scrip-error] issue for a failed daily run (all feeds failed + empty arXiv) ---
    with tempfile.TemporaryDirectory() as td:
        repo = _make_base_user_repo(Path(td))
        with patch.dict(os.environ, base_env, clear=True):
            bad_http = MagicMock()
            bad_http.get.side_effect = FetchError("network unreachable")
            empty_arxiv = MagicMock()
            empty_arxiv.fetch_recent.return_value = []
            empty_arxiv.search_query.return_value = []
            llm_ok = MagicMock()
            llm_ok.verify_models.return_value = None
            llm_ok.calls_used = 0
            llm_ok.degraded = False
            gh_err = _mock_gh()
            gh_err.create_issue.return_value = {"number": 50}

            _, rc_err = run_daily(
                root=repo,
                dry_run=False,
                now=FIXED_NOW_UTC,
                llm_client=llm_ok,
                http_client=bad_http,
                arxiv_client=empty_arxiv,
                gh_client=gh_err,
            )
            assert rc_err == 1
            err_kw = gh_err.create_issue.call_args.kwargs
            out["scrip_error_issue.json"] = _json_pretty(
                {
                    "title": err_kw["title"],
                    "labels": err_kw["labels"],
                    "body": err_kw["body"],
                }
            )


    # --- 8. Tracks v2 contracts: dual-track setup, AI/ML pick issue, /split reply, v2 outcomes ---
    dual_payload = {
        "v": 2,
        "track_mix": {"ai-ml": 0.7, "finance": 0.3},
        "tracks": {
            "ai-ml": {
                "preset": "default",
                "topics": ["llm-foundations", "agents-tool-use", "ml-systems-efficiency"],
                "interests": "LLMs, agents and efficient inference",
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
    dual_setup_body = (
        "Setup submitted from Scrip Web.\n\n"
        f"<!-- scrip:setup {json.dumps(dual_payload, separators=(',', ':'))} -->\n"
    )
    out["setup_issue_dual_track.json"] = _json_pretty(
        {
            "title": "Scrip setup",
            "labels": ["scrip", "scrip-setup"],
            "body": dual_setup_body,
        }
    )

    with tempfile.TemporaryDirectory() as td:
        repo = _make_base_user_repo(Path(td))
        with patch.dict(os.environ, base_env, clear=True):
            ok_v2, probs_v2, summary_v2 = apply_setup_payload(dual_payload, repo_root=repo)
            assert ok_v2 and not probs_v2, probs_v2
            out["onboard_v2_success_outcome.json"] = _json_pretty(
                {"ok": ok_v2, "problems": probs_v2, "summary": summary_v2}
            )

            prof_v2 = load_profile(repo / "profile.yaml")
            from datetime import date as _date

            from scrip.issues import (
                build_issue_labels,
                build_issue_title,
                render_pick_issue_body,
            )
            from scrip.models import Item as _Item
            from scrip.ranker import Pick as _Pick

            ai_item = _Item(
                item_id="arxiv:2612.01234",
                url="https://arxiv.org/abs/2612.01234",
                title="Speculative Decoding with Draft Tree Verification",
                source_id="arxiv",
                source_name="arXiv",
                published="2026-12-05",
                excerpt=(
                    "We analyze tree-structured speculative decoding for transformer inference."
                ),
                kind="research",
                region=None,
                tier="trusted",
                access="free",
                topics=["ml-systems-efficiency", "llm-foundations"],
                reading_minutes=18,
                lane="research",
                track="ai-ml",
            )
            ai_pick = _Pick(
                item=ai_item,
                role="deep",
                score=0.91,
                adj_score=0.91,
                reason="Strong systems analysis of speculative decoding throughput.",
                why_picked="Recent research from arXiv in your ai-ml categories.",
            )
            out["pick_issue_ai_ml.json"] = _json_pretty(
                {
                    "title": build_issue_title(ai_pick),
                    "labels": build_issue_labels(ai_pick),
                    "body": render_pick_issue_body(ai_pick, _date(2026, 12, 5), prof_v2),
                }
            )

            gh_sp = _mock_gh()
            ev_split = {
                "action": "created",
                "issue": {
                    "number": 12,
                    "state": "open",
                    "labels": [{"name": "scrip"}, {"name": "pick"}],
                    "body": "",
                },
                "comment": {"user": {"login": ACCOUNT, "type": "User"}, "body": "/split ai-ml 60"},
            }
            split_out = handle_issue_comment_event(
                ev_split, prof_v2, repo_root=repo, gh_client=gh_sp
            )
            assert split_out.confirmation is not None
            out["split_reply_comment.md"] = split_out.confirmation + "\n"

    with tempfile.TemporaryDirectory() as td:
        repo = _make_base_user_repo(Path(td))
        bad_v2 = {
            "v": 2,
            "track_mix": {"ai-ml": 0.65, "finance": 0.35},
            "tracks": {
                "ai-ml": {
                    "preset": "nonexistent",
                    "topics": ["llm-foundations"],
                    "interests": "x" * 201,
                    "region_mix": "india_heavy",
                },
            },
            "level": "grandmaster",
            "timezone": "Mars/Olympus",
            "extra_sources": [],
        }
        with patch.dict(os.environ, base_env, clear=True):
            ok_bad, probs_bad, _ = apply_setup_payload(bad_v2, repo_root=repo)
            assert not ok_bad
            out["onboard_v2_failure_outcome.json"] = _json_pretty(
                {"ok": ok_bad, "problems": probs_bad}
            )

        # T31: Onboarding nopicks outcome sample (settings saved, daily run failed/0 picks)
        with tempfile.TemporaryDirectory() as np_tmp:
            np_repo = Path(np_tmp) / "repo"
            np_repo.mkdir()
            (np_repo / "runs").mkdir()
            (np_repo / "runs" / "2026-12-06.log.json").write_text(
                json.dumps(
                    {
                        "date": "2026-12-06",
                        "picks": [],
                        "warnings": ["verify_models_degraded: Gemini HTTP 429 rate limit"],
                    }
                ),
                encoding="utf-8",
            )
            np_env = {**base_env, "RUNNER_TEMP": np_tmp}
            with patch.dict(os.environ, np_env, clear=True):
                from scrip.onboard import _write_status

                _write_status(
                    42,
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
                ok_np, comment_np = finish_onboarding(
                    issue_number=42,
                    repo_root=np_repo,
                    apply_outcome="success",
                    daily_outcome="failure",
                    commit_outcome="success",
                )
                assert ok_np is True
                out["onboard_nopicks_outcome.json"] = _json_pretty(
                    {
                        "ok": ok_np,
                        "label": "scrip-setup-nopicks",
                        "comment": comment_np,
                    }
                )

    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate scrip-core wire contract samples")
    parser.add_argument("--write", action="store_true", help="Write samples into contracts/")
    args = parser.parse_args(argv)

    samples = generate_all_contracts()
    contracts_dir = _repo_root() / "contracts"
    if args.write:
        contracts_dir.mkdir(parents=True, exist_ok=True)
        for name, content in sorted(samples.items()):
            (contracts_dir / name).write_text(content, encoding="utf-8")
        print(f"Wrote {len(samples)} contract sample(s) to {contracts_dir}")
    else:
        for name in sorted(samples):
            print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
