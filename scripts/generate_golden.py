"""Generate golden finance-only records ONLY from a pinned git ref (Step 0 / T12).

Usage:
    python3 scripts/generate_golden.py --ref v1.0.0
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GOLDEN_DIR = REPO_ROOT / "tests" / "golden"
GOLDEN_FILE = GOLDEN_DIR / "finance_only_v1_0_0.json"

_RUNNER_CODE = r'''
import json
import sys
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

from scrip.candidates import prefilter_candidates
from scrip.config import load_profile, load_sources
from scrip.daily import _increment_stats_for_picks
from scrip.issues import build_issue_labels, build_issue_title, render_pick_issue_body
from scrip.models import Item
from scrip.notes import split_unstructured_with_llm
from scrip.prompts_pack import build_chat_prompt_pack
from scrip.ranker import classify_shortlist, rank_shortlist, select_picks
from scrip.threads import check_thread_resolutions, extract_single_thread
from scrip.topics import compute_region_share_7d, compute_topic_need


def build_fixed_lanes() -> dict[str, list[Item]]:
    return {
        "fresh": [
            Item(
                item_id="fin-01",
                url="https://example.com/rbi-liquidity-framework",
                title="How RBI liquidity auctions steer overnight call rates",
                source_id="aftermarket-report",
                source_name="Aftermarket Report",
                published="2026-12-06",
                excerpt="A detailed walkthrough of VRR, VRRR, and LAF corridor mechanics in India.",
                kind="analysis",
                region="india",
                tier="core",
                access="free",
                topics=["central-banking-rates"],
                reading_minutes=14,
                lane="fresh",
            ),
            Item(
                item_id="fin-02",
                url="https://example.com/sebi-derivatives-margin",
                title="SEBI margin changes and index options liquidity",
                source_id="boring-money",
                source_name="Boring Money",
                published="2026-12-05",
                excerpt=(
                    "Why higher expiry margins change retail participation "
                    "and market-maker spreads."
                ),
                kind="explainer",
                region="india",
                tier="core",
                access="free",
                topics=["market-structure-regulation"],
                reading_minutes=6,
                lane="fresh",
            ),
            Item(
                item_id="fin-03",
                url="https://example.com/fed-balance-sheet-t-bills",
                title="Treasury bill issuance and global dollar funding",
                source_id="money-stuff",
                source_name="Money Stuff",
                published="2026-12-05",
                excerpt=(
                    "How front-end Treasury supply interacts with money "
                    "market funds and RRP balances."
                ),
                kind="analysis",
                region="global",
                tier="core",
                access="free",
                topics=["central-banking-rates", "macro-economy"],
                reading_minutes=12,
                lane="fresh",
            ),
            Item(
                item_id="fin-04",
                url="https://example.com/nifty-earnings-brief",
                title="Weekly Nifty earnings roundup and headline numbers",
                source_id="aftermarket-report",
                source_name="Aftermarket Report",
                published="2026-12-06",
                excerpt="Quick news wrap of quarterly results across banks and IT.",
                kind="news",
                region="india",
                tier="trusted",
                access="free",
                topics=["equity-markets"],
                reading_minutes=4,
                lane="fresh",
            ),
        ],
        "thread": [
            Item(
                item_id="fin-05",
                url="https://example.com/bond-convexity-primer",
                title="Duration and convexity in Indian government securities",
                source_id="capitalmind",
                source_name="Capitalmind",
                published="2026-12-02",
                excerpt="Explaining why long-dated G-Secs react asymmetrically to rate cuts.",
                kind="explainer",
                region="india",
                tier="core",
                access="free",
                topics=["fixed-income-credit"],
                reading_minutes=11,
                lane="thread",
                triggered_by="t_1",
            ),
        ],
        "archive": [
            Item(
                item_id="fin-06",
                url="https://example.com/credit-cycles-india",
                title="Anatomy of an Indian corporate credit cycle",
                source_id="capitalmind",
                source_name="Capitalmind",
                published="2025-06-15",
                excerpt=(
                    "Tracing NPA recognition, provisioning rules, "
                    "and bank balance sheet repair."
                ),
                kind="story",
                region="india",
                tier="core",
                access="free",
                topics=["banking-fintech", "fixed-income-credit"],
                reading_minutes=18,
                lane="archive",
            ),
        ],
        "research": [
            Item(
                item_id="arxiv:2612.00001",
                url="https://arxiv.org/abs/2612.00001",
                title="Order-flow toxicity and intraday volatility clustering",
                source_id="arxiv",
                source_name="arXiv",
                published="2026-12-04",
                excerpt=(
                    "An empirical study of microstructure noise and "
                    "liquidity shocks in limit order books."
                ),
                kind="research",
                region="global",
                tier="trusted",
                access="free",
                topics=["quant-risk-modeling"],
                reading_minutes=20,
                lane="research",
            ),
        ],
    }


def main() -> None:
    fixtures_dir = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    profile = load_profile(fixtures_dir / "profile.yaml")
    sources = load_sources(fixtures_dir / "sources.yaml", allowed_topics=profile.topics)
    today = date(2026, 12, 6)
    today_str = today.isoformat()

    lanes = build_fixed_lanes()
    stats = {
        "days": {
            "2026-12-04": {
                "picks": 3,
                "by_region": {"india": 2, "global": 1},
                "by_topic": {"macro-economy": 1, "equity-markets": 2},
                "by_lane": {"fresh": 2, "archive": 1},
            },
            "2026-12-05": {
                "picks": 3,
                "by_region": {"india": 3, "global": 0},
                "by_topic": {"central-banking-rates": 2, "banking-fintech": 1},
                "by_lane": {"fresh": 2, "thread": 1},
            },
        }
    }
    steering = {"more": [], "less": [], "muted": []}
    open_threads = [
        {
            "id": "t_1",
            "concept": "G-Sec bond convexity",
            "text": (
                "How convexity changes price sensitivity for "
                "long-dated Indian government bonds"
            ),
            "type": "prerequisite",
            "status": "open",
            "created": "2026-12-01",
            "source_note": "notes/2026-12-01-rbi-yield-curve.md",
        }
    ]
    recent_note_titles = [
        "How RBI yield curve operations work",
        "Indian bank NIM compression explained",
    ]

    topic_need = compute_topic_need(
        stats, profile.topics, steering, today_str, profile.limits.topic_window_days
    )
    region_share = compute_region_share_7d(stats, today_str, profile.limits.region_window_days)

    shortlist, pre_scores = prefilter_candidates(
        lanes,
        profile,
        today_str=today_str,
        topic_need=topic_need,
    )

    captured_prompts: dict[str, str] = {}

    class CapturingLLM:
        def __init__(self, key: str, response_fn):
            self.key = key
            self.response_fn = response_fn

        def complete_json(self, prompt: str, validator, use_lite: bool = False):
            captured_prompts[self.key] = prompt
            return validator(self.response_fn())

    classify_llm = CapturingLLM(
        "classify",
        lambda: {
            "items": [
                {"id": it.item_id, "kind": it.kind, "topics": list(it.topics)}
                for it in shortlist
            ]
        },
    )
    topics_cache, _ = classify_shortlist(
        shortlist,
        profile,
        sources,
        llm=classify_llm,
        topics_cache={},
        today_str=today_str,
    )

    fixed_scores = {
        "fin-01": (0.91, "Clear mechanism of RBI liquidity corridor and overnight rates."),
        "fin-02": (0.84, "Explains SEBI margin impact on options liquidity."),
        "fin-03": (0.88, "Connects Treasury bill supply to dollar funding."),
        "fin-04": (0.62, "Short weekly earnings news roundup."),
        "fin-05": (0.86, "Directly addresses open thread on G-Sec convexity."),
        "fin-06": (0.79, "Strong historical walkthrough of Indian credit cycles."),
        "arxiv:2612.00001": (0.75, "Empirical microstructure paper on order-flow toxicity."),
    }
    rank_llm = CapturingLLM(
        "rank",
        lambda: {
            "ranked": [
                {
                    "id": it.item_id,
                    "score": fixed_scores[it.item_id][0],
                    "reason": fixed_scores[it.item_id][1],
                }
                for it in shortlist
            ]
        },
    )
    rank_scores, llm_degraded, _ = rank_shortlist(
        shortlist,
        pre_scores,
        profile,
        llm=rank_llm,
        topic_need=topic_need,
        open_threads=open_threads,
        recent_note_titles=recent_note_titles,
    )

    sel = select_picks(
        shortlist,
        rank_scores,
        profile,
        topic_need=topic_need,
        region_share_7d=region_share,
        today_str=today_str,
        open_threads=open_threads,
        llm_degraded=llm_degraded,
    )

    # Capture thread extraction, resolution, and comment splitter prompts
    extract_llm = CapturingLLM(
        "thread_extraction",
        lambda: {
            "text": "How overnight VRRR auctions absorb excess banking liquidity",
            "concept": "VRRR liquidity absorption",
            "type": "curiosity",
            "queries": [
                "VRRR liquidity absorption",
                "VRRR auction explained",
                "RBI VRRR excess liquidity mechanism",
            ],
        },
    )
    extract_single_thread(
        "Curious how VRRR auctions actually drain excess liquidity from banks",
        "Title: How RBI liquidity auctions steer overnight call rates",
        extract_llm,
    )

    resolve_llm = CapturingLLM(
        "thread_resolution",
        lambda: [{"thread_id": "t_1", "confidence": "high"}],
    )
    check_thread_resolutions(
        open_threads,
        understood_text=(
            "I now understand how convexity makes long-dated G-Sec "
            "prices rise more when yields fall."
        ),
        note_path="notes/2026-12-06-bond-convexity-primer-fin-05.md",
        understood_empty=False,
        llm_client=resolve_llm,
    )

    split_llm = CapturingLLM(
        "comment_splitter",
        lambda: {
            "understood": "RBI uses VRR and VRRR to keep overnight rates inside the LAF corridor.",
            "gaps": ["How does the SDF interact with VRRR?"],
        },
    )
    split_unstructured_with_llm(
        "RBI uses VRR and VRRR to keep overnight rates inside the LAF corridor. "
        "Not sure how SDF interacts with VRRR.",
        split_llm,
    )

    # Prompt pack, issue bodies, run log, stats
    prompt_packs = [
        build_chat_prompt_pack(
            p,
            open_threads=open_threads,
            recent_note_titles=recent_note_titles,
        )
        for p in sel.picks
    ]
    issue_renders = [
        {
            "item_id": p.item.item_id,
            "title": build_issue_title(p),
            "labels": build_issue_labels(p),
            "body": render_pick_issue_body(
                p,
                today,
                profile,
                llm_degraded=sel.llm_degraded,
                open_threads=open_threads,
                recent_note_titles=recent_note_titles,
            ),
        }
        for p in sel.picks
    ]

    stats_after = json.loads(json.dumps(stats))
    _increment_stats_for_picks(stats_after, today_str, sel.picks)

    run_log = {
        "date": today_str,
        "region_share_7d": region_share,
        "picks": [
            {
                "role": p.role,
                "item_id": p.item.item_id,
                "title": p.item.title,
                "source_id": p.item.source_id,
                "region": p.item.region,
                "kind": p.item.kind,
                "lane": p.item.lane,
                "score": round(p.score, 4),
                "adj_score": round(p.adj_score, 4),
                "why_picked": p.why_picked,
            }
            for p in sel.picks
        ],
    }

    output = {
        "prefilter_shortlist": [
            {
                "item_id": it.item_id,
                "lane": it.lane,
                "pre_score": round(pre_scores[it.item_id], 6),
            }
            for it in shortlist
        ],
        "prompts": {
            "classify": captured_prompts["classify"],
            "rank": captured_prompts["rank"],
            "thread_extraction": captured_prompts["thread_extraction"],
            "thread_resolution": captured_prompts["thread_resolution"],
            "comment_splitter": captured_prompts["comment_splitter"],
            "prompt_pack": prompt_packs[0],
        },
        "selected_picks": [
            {
                "role": p.role,
                "item_id": p.item.item_id,
                "score": round(p.score, 6),
                "adj_score": round(p.adj_score, 6),
                "reason": p.reason,
                "why_picked": p.why_picked,
                "is_wildcard": p.is_wildcard,
                "is_promoted": p.is_promoted,
            }
            for p in sel.picks
        ],
        "issue_renders": issue_renders,
        "run_log": run_log,
        "stats_after": stats_after,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
'''


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Regenerate golden finance-only records strictly from a pinned git ref."
    )
    parser.add_argument(
        "--ref",
        default="v1.0.0",
        help="Pinned git tag or commit SHA to archive and run against (default: v1.0.0).",
    )
    parser.add_argument(
        "--output",
        default=str(GOLDEN_FILE),
        help="Destination JSON file path.",
    )
    args = parser.parse_args(argv)

    # Verify ref exists and resolve to commit SHA
    rev = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "--verify", f"{args.ref}^{{commit}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if rev.returncode != 0:
        print(f"ERROR: git ref '{args.ref}' not found: {rev.stderr.strip()}", file=sys.stderr)
        return 1
    commit_sha = rev.stdout.strip()

    with tempfile.TemporaryDirectory(prefix="scrip_golden_") as tmp:
        tmp_path = Path(tmp)
        export_dir = tmp_path / "repo"
        export_dir.mkdir()
        archive = subprocess.Popen(
            ["git", "-C", str(REPO_ROOT), "archive", "--format=tar", commit_sha],
            stdout=subprocess.PIPE,
        )
        untar = subprocess.Popen(
            ["tar", "-x", "-C", str(export_dir)],
            stdin=archive.stdout,
        )
        assert archive.stdout is not None
        archive.stdout.close()
        if untar.wait() != 0 or archive.wait() != 0:
            print("ERROR: failed to export git ref via git archive", file=sys.stderr)
            return 1

        runner_py = tmp_path / "run_capture.py"
        runner_py.write_text(_RUNNER_CODE, encoding="utf-8")

        env = os.environ.copy()
        extra_paths = [str(export_dir)]
        if Path("/tmp/offline_fp_shim").is_dir():
            extra_paths.append("/tmp/offline_fp_shim")
        env["PYTHONPATH"] = os.pathsep.join(extra_paths)

        proc = subprocess.run(
            [
                sys.executable,
                str(runner_py),
                str(export_dir / "tests" / "fixtures"),
                str(args.output),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            print("ERROR running golden capture:", proc.stderr, file=sys.stderr)
            return proc.returncode

    data = json.loads(Path(args.output).read_text(encoding="utf-8"))
    data["git_ref"] = args.ref
    data["git_commit"] = commit_sha
    Path(args.output).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Generated golden records from {args.ref} ({commit_sha[:7]}) -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
