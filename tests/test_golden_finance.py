"""Golden byte-for-byte regression tests for finance-only runs (Step 0 / Tracks T12).

Compares current M1/M2 code (both directly on v1 profile and after 1 -> 2 migration)
against tests/golden/finance_only_v1_0_0.json captured from pinned git ref v1.0.0.

Explicitly permitted M1 additions (per Tracks PRD sections 4.5, 5 and M1 spec):
  1. comment_splitter prompt generalized ("finance reading reflection" -> "reading reflection")
  2. issue labels gain "track:finance" at index 3 (right after role)
  3. pick issue header line 1 gains "**Track:** Finance and Markets · " prefix
  4. stats.json day entry gains "by_track": {"finance": <picks>}
  5. run_log picks gain "track": "finance" and top-level "track_share_7d"
Everything else (shortlist, classify/rank/thread-extraction/resolution/prompt-pack prompts,
selected picks, issue titles, and the rest of the issue body) MUST match v1.0.0 byte-for-byte.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

from scrip.candidates import prefilter_candidates
from scrip.config import load_profile, load_sources
from scrip.daily import _increment_stats_for_picks
from scrip.issues import build_issue_labels, build_issue_title, render_pick_issue_body
from scrip.migrations import run_migrations
from scrip.models import Item
from scrip.notes import split_unstructured_with_llm
from scrip.prompts_pack import build_chat_prompt_pack
from scrip.ranker import classify_shortlist, rank_shortlist, select_picks
from scrip.threads import check_thread_resolutions, extract_single_thread
from scrip.topics import compute_region_share_7d, compute_topic_need, compute_track_share_7d

FIXTURES = Path(__file__).resolve().parent / "fixtures"
GOLDEN_PATH = Path(__file__).resolve().parent / "golden" / "finance_only_v1_0_0.json"


def _build_fixed_lanes() -> dict[str, list[Item]]:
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
                track="finance",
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
                track="finance",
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
                track="finance",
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
                track="finance",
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
                track="finance",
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
                track="finance",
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
                track="finance",
            ),
        ],
    }


class TestGoldenFinanceOnly(unittest.TestCase):
    def _run_finance_pipeline(
        self, profile_path: Path, sources_path: Path, require_track: bool
    ) -> dict:
        profile = load_profile(profile_path)
        sources = load_sources(
            sources_path, allowed_topics=profile.topics, require_track=require_track
        )
        today = date(2026, 12, 6)
        today_str = today.isoformat()

        lanes = _build_fixed_lanes()
        stats = {
            "days": {
                "2026-12-04": {
                    "picks": 3,
                    "by_region": {"india": 2, "global": 1},
                    "by_track": {"finance": 3},
                    "by_topic": {"macro-economy": 1, "equity-markets": 2},
                    "by_lane": {"fresh": 2, "archive": 1},
                },
                "2026-12-05": {
                    "picks": 3,
                    "by_region": {"india": 3, "global": 0},
                    "by_track": {"finance": 3},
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

        classify_shortlist(
            shortlist,
            profile,
            sources,
            llm=CapturingLLM(
                "classify",
                lambda: {
                    "items": [
                        {"id": it.item_id, "kind": it.kind, "topics": list(it.topics)}
                        for it in shortlist
                    ]
                },
            ),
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
        rank_scores, llm_degraded, _ = rank_shortlist(
            shortlist,
            pre_scores,
            profile,
            llm=CapturingLLM(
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
            ),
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

        extract_single_thread(
            "Curious how VRRR auctions actually drain excess liquidity from banks",
            "Title: How RBI liquidity auctions steer overnight call rates",
            CapturingLLM(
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
            ),
            domain_label=profile.get_track_spec("finance").domain_label,
        )

        check_thread_resolutions(
            open_threads,
            understood_text=(
                "I now understand how convexity makes long-dated G-Sec prices rise more "
                "when yields fall."
            ),
            note_path="notes/2026-12-06-bond-convexity-primer-fin-05.md",
            understood_empty=False,
            llm_client=CapturingLLM(
                "thread_resolution",
                lambda: [{"thread_id": "t_1", "confidence": "high"}],
            ),
        )

        split_unstructured_with_llm(
            "RBI uses VRR and VRRR to keep overnight rates inside the LAF corridor. "
            "Not sure how SDF interacts with VRRR.",
            CapturingLLM(
                "comment_splitter",
                lambda: {
                    "understood": (
                        "RBI uses VRR and VRRR to keep overnight rates "
                        "inside the LAF corridor."
                    ),
                    "gaps": ["How does the SDF interact with VRRR?"],
                },
            ),
        )

        prompt_packs = [
            build_chat_prompt_pack(
                p,
                open_threads=open_threads,
                recent_note_titles=recent_note_titles,
                profile=profile,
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
        track_share = compute_track_share_7d(
            stats_after, profile.active_tracks(), today_str, profile.limits.track_window_days
        )

        return {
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
            "stats_after": stats_after,
            "track_share_7d": track_share,
        }

    def _assert_matches_golden(self, actual: dict) -> None:
        golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))

        # 1. Exact byte-for-byte matches
        self.assertEqual(actual["prefilter_shortlist"], golden["prefilter_shortlist"])
        for pkey in ("classify", "rank", "thread_extraction", "thread_resolution", "prompt_pack"):
            self.assertEqual(
                actual["prompts"][pkey],
                golden["prompts"][pkey],
                f"Prompt '{pkey}' drifted from v1.0.0 golden",
            )
        self.assertEqual(actual["selected_picks"], golden["selected_picks"])

        # 2. Intended M1 addition: genericized comment_splitter prompt
        expected_splitter = golden["prompts"]["comment_splitter"].replace(
            "Split the following finance reading reflection into two fields:",
            "Split the following reading reflection into two fields:",
            1,
        )
        self.assertEqual(actual["prompts"]["comment_splitter"], expected_splitter)

        # 3. Intended M1 additions: track:finance label & **Track:** prefix on header line 1
        self.assertEqual(len(actual["issue_renders"]), len(golden["issue_renders"]))
        for act_r, gld_r in zip(actual["issue_renders"], golden["issue_renders"], strict=True):
            self.assertEqual(act_r["item_id"], gld_r["item_id"])
            self.assertEqual(act_r["title"], gld_r["title"])
            exp_labels = list(gld_r["labels"])
            exp_labels.insert(3, "track:finance")
            self.assertEqual(act_r["labels"], exp_labels)
            exp_body = "**Track:** Finance and Markets · " + gld_r["body"]
            self.assertEqual(act_r["body"], exp_body)

        # 4. Intended M1 addition: by_track in stats.json
        act_day = dict(actual["stats_after"]["days"]["2026-12-06"])
        self.assertEqual(act_day.pop("by_track"), {"finance": 3})
        self.assertEqual(act_day, golden["stats_after"]["days"]["2026-12-06"])
        self.assertEqual(actual["track_share_7d"], {"finance": 1.0})

    def test_finance_only_v1_matches_golden_byte_for_byte(self) -> None:
        actual = self._run_finance_pipeline(
            FIXTURES / "profile.yaml",
            FIXTURES / "sources.yaml",
            require_track=False,
        )
        self._assert_matches_golden(actual)

    def test_finance_only_migrated_v2_matches_golden_byte_for_byte(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            shutil.copy(FIXTURES / "profile.yaml", repo / "profile.yaml")
            shutil.copy(FIXTURES / "sources.yaml", repo / "sources.yaml")
            ver = run_migrations(repo)
            self.assertEqual(ver, 2)
            actual = self._run_finance_pipeline(
                repo / "profile.yaml",
                repo / "sources.yaml",
                require_track=True,
            )
            self._assert_matches_golden(actual)


if __name__ == "__main__":
    unittest.main()
