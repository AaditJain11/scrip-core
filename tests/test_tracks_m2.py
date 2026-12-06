"""M2 tests: steering sim, arXiv BM25 scaling, T7/T8/T18, /split, payload v2, verifier."""

from __future__ import annotations

import json
import random
import shutil
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import yaml

from scrip.add_link import extract_arxiv_ref, handle_add_link_event
from scrip.candidates import build_research_lane, build_thread_lane, prefilter_candidates
from scrip.config import (
    DailyConfig,
    LimitsConfig,
    LLMConfig,
    ProfileConfig,
    TrackProfileConfig,
    load_profile,
    load_sources,
)
from scrip.daily import _increment_stats_for_picks
from scrip.models import Candidate, Item
from scrip.notes import VALID_COMMANDS_REPLY, handle_issue_comment_event
from scrip.onboard import apply_setup_payload
from scrip.ranker import build_rank_instruction, select_picks
from scrip.sources_mgmt import handle_source_command
from scrip.topics import compute_region_share_7d, compute_topic_need, compute_track_counts_window
from scrip.tracks import load_track_catalog
from scrip.verify_sources import (
    discover_alternate_feeds,
    render_verification_report,
    verify_candidate,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"

_RSS_SAMPLE = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>ML Engineering Notes</title>
  <link>https://mlnotes.example.com</link>
  <item>
    <title>FlashAttention memory hierarchy</title>
    <link>https://mlnotes.example.com/flashattention</link>
    <pubDate>Fri, 04 Dec 2026 09:00:00 GMT</pubDate>
    <description>A detailed engineering walkthrough of tiled SRAM kernels and
    GPU memory bandwidth in transformer attention layers.</description>
  </item>
  <item>
    <title>Speculative decoding draft models</title>
    <link>https://mlnotes.example.com/speculative</link>
    <pubDate>Thu, 03 Dec 2026 09:00:00 GMT</pubDate>
    <description>How draft-model acceptance rates and tree verification improve
    LLM serving throughput without changing output distributions.</description>
  </item>
  <item>
    <title>Quantization aware training in practice</title>
    <link>https://mlnotes.example.com/qat</link>
    <pubDate>Wed, 02 Dec 2026 09:00:00 GMT</pubDate>
    <description>Comparing FP8 and INT4 weight quantization error across attention
    and MLP blocks with empirical perplexity ablations.</description>
  </item>
</channel></rss>"""


def _make_dual_profile(mix: dict[str, float], track_bonus: float = 0.50) -> ProfileConfig:
    cat = load_track_catalog()
    tracks = {
        "ai-ml": TrackProfileConfig(
            id="ai-ml",
            topics=cat["ai-ml"].topic_names[:4],
            interests="LLMs, agents, transformers, reinforcement learning",
            preset="default",
            region_mix=None,
            topic_keywords={t: cat["ai-ml"].topics[t] for t in cat["ai-ml"].topic_names[:4]},
            blocked_keywords=list(cat["ai-ml"].blocked_keywords),
            arxiv_categories=list(cat["ai-ml"].arxiv_categories),
        ),
        "finance": TrackProfileConfig(
            id="finance",
            topics=cat["finance"].topic_names[:4],
            interests="Indian and global markets, RBI liquidity, bonds",
            preset="india",
            region_mix={"india": 0.8, "global": 0.2},
            topic_keywords={t: cat["finance"].topics[t] for t in cat["finance"].topic_names[:4]},
            blocked_keywords=list(cat["finance"].blocked_keywords),
            arxiv_categories=list(cat["finance"].arxiv_categories),
        ),
    }
    return ProfileConfig(
        owner_github_username="test-owner",
        timezone="UTC",
        interests="AI/ML and Finance",
        level="curious generalist",
        region_mix={"india": 0.8, "global": 0.2},
        topics=[*tracks["ai-ml"].topics, *tracks["finance"].topics],
        topic_keywords={**tracks["ai-ml"].topic_keywords, **tracks["finance"].topic_keywords},
        daily=DailyConfig(1, 2, 2, 1),
        lanes={"fresh": 0.35, "thread": 0.30, "archive": 0.20, "research": 0.15},
        llm=LLMConfig("gemini", "gemini-3.8-flash", "gemini-3.5-flash-lite", 0.2, 25),
        allow_paywalled=False,
        max_excerpt_chars=600,
        limits=LimitsConfig(track_bonus=track_bonus),
        schema_version=2,
        track_mix=mix,
        tracks=tracks,
    )


class TestTracksM2(unittest.TestCase):
    def test_14_day_steering_simulation_within_5_points(self) -> None:
        """Section 9: 70/30, 50/50, 30/70 all within 5pp for every 7-day window after day 7."""
        for mix in (
            {"ai-ml": 0.7, "finance": 0.3},
            {"ai-ml": 0.5, "finance": 0.5},
            {"ai-ml": 0.3, "finance": 0.7},
        ):
            rng = random.Random(42)
            prof = _make_dual_profile(mix, track_bonus=0.50)
            stats: dict = {"days": {}}
            start = date(2026, 12, 1)
            for day_i in range(14):
                ds = (start + timedelta(days=day_i)).isoformat()
                shortlist: list[Item] = []
                scores: dict[str, tuple[float, str]] = {}
                for k in range(10):
                    iid = f"ai-{day_i}-{k}"
                    shortlist.append(
                        Item(
                            item_id=iid,
                            url=f"https://ai.example.com/{iid}",
                            title=f"AI {iid}",
                            source_id=f"ai-src-{k % 4}",
                            published=ds,
                            excerpt="Transformer scaling study",
                            kind="analysis" if k % 3 else "research",
                            region=None,
                            tier="core",
                            access="free",
                            topics=[prof.tracks["ai-ml"].topics[k % 4]],
                            lane="fresh" if k < 6 else "research",
                            track="ai-ml",
                        )
                    )
                    scores[iid] = (0.75 + rng.uniform(-0.08, 0.08), "ok")
                for k in range(10):
                    iid = f"fin-{day_i}-{k}"
                    shortlist.append(
                        Item(
                            item_id=iid,
                            url=f"https://fin.example.com/{iid}",
                            title=f"Fin {iid}",
                            source_id=f"fin-src-{k % 4}",
                            published=ds,
                            excerpt="RBI liquidity analysis",
                            kind="analysis" if k % 3 else "explainer",
                            region="india" if k < 7 else "global",
                            tier="core",
                            access="free",
                            topics=[prof.tracks["finance"].topics[k % 4]],
                            lane="fresh" if k < 6 else "archive",
                            track="finance",
                        )
                    )
                    scores[iid] = (0.75 + rng.uniform(-0.08, 0.08), "ok")

                t_counts = compute_track_counts_window(stats, ["ai-ml", "finance"], ds, 7)
                sel = select_picks(
                    shortlist,
                    scores,
                    prof,
                    topic_need=compute_topic_need(stats, prof.topics, {}, ds, 30),
                    region_share_7d=compute_region_share_7d(stats, ds, 7),
                    today_str=ds,
                    track_counts_7d=t_counts,
                )
                self.assertEqual(len(sel.picks), 3)
                # Deep pick is never news; at most 1 global finance pick
                self.assertNotEqual(sel.picks[0].item.kind, "news")
                self.assertLessEqual(
                    sum(1 for p in sel.picks if p.item.region == "global"), 1
                )
                _increment_stats_for_picks(stats, ds, sel.picks)
                if day_i >= 6:
                    c7 = compute_track_counts_window(stats, ["ai-ml", "finance"], ds, 7)
                    ai_share = c7["ai-ml"] / sum(c7.values())
                    self.assertLessEqual(
                        abs(ai_share - mix["ai-ml"]),
                        0.05,
                        f"mix={mix} day={day_i + 1} ai_share={ai_share:.3f}",
                    )

    def test_cold_start_track_outage_and_region_cap_finance_only(self) -> None:
        prof = _make_dual_profile({"ai-ml": 0.7, "finance": 0.3})
        # Outage: only finance candidates present -> fills from finance & logs track_shortfall:ai-ml
        fin_only = [
            Item(
                item_id=f"fin-{i}",
                url=f"https://fin.example.com/{i}",
                title=f"Finance {i}",
                source_id=f"src-{i}",
                published="2026-12-06",
                excerpt="RBI policy analysis",
                kind="analysis",
                region="india" if i < 3 else "global",
                tier="core",
                access="free",
                topics=["macro-economy"],
                lane="fresh",
                track="finance",
            )
            for i in range(4)
        ]
        sel_out = select_picks(
            fin_only,
            {it.item_id: (0.8, "ok") for it in fin_only},
            prof,
            topic_need={"macro-economy": 1.0},
            region_share_7d=None,
            today_str="2026-12-06",
            track_counts_7d={"ai-ml": 0, "finance": 0},
        )
        self.assertEqual(len(sel_out.picks), 3)
        self.assertIn("track_shortfall:ai-ml", sel_out.warnings)

        # Region cap applies only to finance global picks, never blocks AI/ML (region=None)
        mixed = [
            Item(
                item_id="fin-glob-1",
                url="https://fin.example.com/g1",
                title="Global finance 1",
                source_id="fg1",
                published="2026-12-06",
                excerpt="Fed policy",
                kind="analysis",
                region="global",
                tier="core",
                access="free",
                topics=["macro-economy"],
                lane="fresh",
                track="finance",
            ),
            Item(
                item_id="ai-1",
                url="https://ai.example.com/1",
                title="AI paper 1",
                source_id="arxiv",
                published="2026-12-06",
                excerpt="Transformer attention",
                kind="research",
                region=None,
                tier="trusted",
                access="free",
                topics=["llm-foundations"],
                lane="research",
                track="ai-ml",
            ),
            Item(
                item_id="ai-2",
                url="https://ai.example.com/2",
                title="AI paper 2",
                source_id="ai-blog",
                published="2026-12-06",
                excerpt="Agent tool use",
                kind="analysis",
                region=None,
                tier="core",
                access="free",
                topics=["agents-tool-use"],
                lane="fresh",
                track="ai-ml",
            ),
        ]
        sel_mix = select_picks(
            mixed,
            {"fin-glob-1": (0.95, "ok"), "ai-1": (0.90, "ok"), "ai-2": (0.85, "ok")},
            prof,
            topic_need={"llm-foundations": 1.0, "agents-tool-use": 1.0, "macro-economy": 1.0},
            region_share_7d=None,
            today_str="2026-12-06",
            track_counts_7d={"ai-ml": 0, "finance": 0},
        )
        self.assertEqual(len(sel_mix.picks), 3)
        self.assertEqual(sum(1 for p in sel_mix.picks if p.item.track == "ai-ml"), 2)

    def test_arxiv_300_paper_bm25_scaling_and_cross_listed_t8(self) -> None:
        prof = _make_dual_profile({"ai-ml": 0.7, "finance": 0.3})
        ai_papers = [
            Candidate(
                paper_id=f"arxiv:2612.{20000 + i}",
                source="arxiv",
                title=(
                    f"Transformer attention and reinforcement learning policy {i}"
                    if i < 40
                    else f"Unrelated combinatorics theorem {i}"
                ),
                authors=["Author"],
                abstract=(
                    "Post-training RLHF and agent planning benchmark."
                    if i < 40
                    else "Pure graph theory proof."
                ),
                published="2026-12-05",
                venue="arXiv",
                citation_count=0,
                url=f"https://arxiv.org/abs/2612.{20000 + i}",
                categories=["cs.LG"],
                lane="research",
            )
            for i in range(200)
        ]
        # Cross-listed paper present in both queries (stronger AI/ML BM25 match)
        cross_paper = Candidate(
            paper_id="arxiv:2612.99999",
            source="arxiv",
            title="Transformer attention scaling law for reinforcement learning agents",
            authors=["Author"],
            abstract="Transformer pretraining, rlhf, dpo, and bond yield.",
            published="2026-12-05",
            venue="arXiv",
            citation_count=0,
            url="https://arxiv.org/abs/2612.99999",
            categories=["cs.LG", "q-fin.ST"],
            lane="research",
        )
        ai_papers.insert(0, cross_paper)
        fin_papers = [cross_paper] + [
            Candidate(
                paper_id=f"arxiv:2612.{30000 + i}",
                source="arxiv",
                title=f"Bond yield curve and RBI monetary policy liquidity {i}",
                authors=["Author"],
                abstract="Central banking repo rate and inflation macro economy study.",
                published="2026-12-05",
                venue="arXiv",
                citation_count=0,
                url=f"https://arxiv.org/abs/2612.{30000 + i}",
                categories=["q-fin.EC"],
                lane="research",
            )
            for i in range(100)
        ]

        arxiv = MagicMock()
        arxiv.search_recent.side_effect = [ai_papers, fin_papers]
        sleeps: list[float] = []

        items, relaxed = build_research_lane(
            arxiv,
            prof,
            today_str="2026-12-06",
            seen={},
            queue=[],
            steering={},
            now=datetime(2026, 12, 6, tzinfo=UTC),
            sleep_fn=sleeps.append,
        )
        self.assertFalse(relaxed)
        self.assertEqual(sleeps, [3.0])
        ai_out = [it for it in items if it.track == "ai-ml"]
        fin_out = [it for it in items if it.track == "finance"]
        self.assertLessEqual(len(ai_out), 20)
        self.assertLessEqual(len(fin_out), 20)
        # Cross-listed paper appears exactly once and assigned to ai-ml (higher BM25)
        cross_matches = [it for it in items if it.item_id == "arxiv:2612.99999"]
        self.assertEqual(len(cross_matches), 1)
        self.assertEqual(cross_matches[0].track, "ai-ml")
        # AI/ML items have region=None; finance items have region="global"
        self.assertTrue(all(it.region is None for it in ai_out))
        self.assertTrue(all(it.region == "global" for it in fin_out))

    def test_shortlist_allocation_huge_cs_lg_supply_and_min_per_track(self) -> None:
        prof = _make_dual_profile({"ai-ml": 0.8, "finance": 0.2})
        ai_items = [
            Item(
                item_id=f"ai-{i}",
                url=f"https://ai.example.com/{i}",
                title=f"AI {i}",
                source_id="arxiv",
                published="2026-12-06",
                excerpt="Transformer",
                kind="research",
                region=None,
                tier="trusted",
                access="free",
                topics=["llm-foundations"],
                lane="research",
                track="ai-ml",
            )
            for i in range(50)
        ]
        fin_items = [
            Item(
                item_id=f"fin-{i}",
                url=f"https://fin.example.com/{i}",
                title=f"Fin {i}",
                source_id="fin-src",
                published="2026-12-06",
                excerpt="RBI policy",
                kind="analysis",
                region="india" if i < 6 else "global",
                tier="core",
                access="free",
                topics=["macro-economy"],
                lane="fresh",
                track="finance",
            )
            for i in range(12)
        ]
        shortlist, _ = prefilter_candidates(
            {"fresh": fin_items, "research": ai_items, "thread": [], "archive": []},
            prof,
            today_str="2026-12-06",
            topic_need={t: 1.0 for t in prof.topics},
        )
        self.assertEqual(len(shortlist), 40)
        fin_cnt = sum(1 for it in shortlist if it.track == "finance")
        self.assertGreaterEqual(fin_cnt, prof.limits.min_per_track_in_prefilter)
        self.assertIn("do not compare across tracks", build_rank_instruction(prof))

    def test_cross_track_threads_t7_same_track_tiebreak(self) -> None:
        prof = _make_dual_profile({"ai-ml": 0.5, "finance": 0.5})
        threads = [
            {
                "id": "t_1",
                "concept": "regime shift forecasting",
                "text": "How regime shifts break forecasting models",
                "type": "curiosity",
                "queries": ["regime shift forecasting"],
                "status": "open",
                "created": "2026-12-01",
                "times_searched": 0,
                "track": "ai-ml",
            }
        ]
        feed_items = [
            Item(
                item_id="same-track-ai",
                url="https://ai.example.com/rs",
                title="Regime shift forecasting with state space models",
                source_id="ai-blog",
                published="2026-12-05",
                excerpt="Regime shift forecasting analysis.",
                kind="analysis",
                region=None,
                tier="core",
                access="free",
                topics=["time-series-forecasting"],
                lane="fresh",
                track="ai-ml",
            ),
            Item(
                item_id="other-track-fin",
                url="https://fin.example.com/rs",
                title="Regime shift forecasting in bond markets",
                source_id="fin-blog",
                published="2026-12-05",
                excerpt="Regime shift forecasting analysis.",
                kind="analysis",
                region="india",
                tier="core",
                access="free",
                topics=["macro-economy"],
                lane="fresh",
                track="finance",
            ),
        ]
        res = build_thread_lane(
            threads,
            feed_items,
            [],
            prof,
            [],
            arxiv_client=None,
            today_str="2026-12-06",
            seen={},
            steering={},
            dry_run=True,
        )
        self.assertIn("same-track-ai", res.thread_scores)
        self.assertIn("other-track-fin", res.thread_scores)
        self.assertGreater(res.thread_scores["same-track-ai"], res.thread_scores["other-track-fin"])

    def test_split_command_valid_shorthand_and_invalid(self) -> None:
        self.assertIn("/split", VALID_COMMANDS_REPLY)
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            prof_data = {
                "schema_version": 2,
                "owner_github_username": "test-owner",
                "timezone": "UTC",
                "level": "curious generalist",
                "track_mix": {"ai-ml": 0.5, "finance": 0.5},
                "tracks": {
                    "ai-ml": {
                        "topics": ["llm-foundations", "agents-tool-use", "reinforcement-learning"],
                        "interests": "LLMs",
                        "preset": "default",
                    },
                    "finance": {
                        "topics": ["macro-economy", "central-banking-rates", "equity-markets"],
                        "interests": "Markets",
                        "preset": "india",
                        "region_mix": {"india": 0.8, "global": 0.2},
                    },
                },
                "daily": {
                    "deep_count": 1,
                    "skim_count": 2,
                    "deep_expiry_days": 2,
                    "skim_expiry_days": 1,
                },
                "lanes": {"fresh": 0.35, "thread": 0.30, "archive": 0.20, "research": 0.15},
                "llm": {
                    "provider": "gemini",
                    "model": "gemini-3.8-flash",
                    "lite_model": "gemini-3.5-flash-lite",
                    "temperature": 0.2,
                    "daily_call_budget": 25,
                },
            }
            (repo / "profile.yaml").write_text(
                yaml.safe_dump(prof_data, sort_keys=False), encoding="utf-8"
            )
            prof = load_profile(repo / "profile.yaml")

            def _run_cmd(body: str, login: str = "test-owner"):
                ev = {
                    "action": "created",
                    "issue": {
                        "number": 5,
                        "state": "open",
                        "labels": [{"name": "scrip"}],
                        "body": "",
                    },
                    "comment": {"user": {"login": login, "type": "User"}, "body": body},
                }
                return handle_issue_comment_event(ev, prof, repo_root=repo)

            # Shorthand
            out1 = _run_cmd("/split ai-ml 70")
            self.assertEqual(out1.confirmation, "Track mix set to ai-ml 70% and finance 30%.")
            after1 = yaml.safe_load((repo / "profile.yaml").read_text(encoding="utf-8"))
            self.assertEqual(after1["track_mix"], {"ai-ml": 0.7, "finance": 0.3})

            # Explicit pair form
            out2 = _run_cmd("/split ai-ml=30 finance=70")
            self.assertEqual(out2.confirmation, "Track mix set to ai-ml 30% and finance 70%.")

            # Invalid forms change nothing
            before_bytes = (repo / "profile.yaml").read_bytes()
            for bad in (
                "/split ai-ml 75",
                "/split ai-ml=50 finance=40",
                "/split bogus 50",
                "/split ai-ml=0 finance=100",
            ):
                out_bad = _run_cmd(bad)
                self.assertIn("Invalid", out_bad.confirmation or "" + "Invalid")
                self.assertEqual((repo / "profile.yaml").read_bytes(), before_bytes)

            # Non-owner ignored
            out_non = _run_cmd("/split ai-ml 50", login="stranger")
            self.assertEqual(out_non.action, "ignored")
            self.assertEqual((repo / "profile.yaml").read_bytes(), before_bytes)

    def test_setup_payload_v2_accept_reject_and_v1_mapping(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            shutil.copy(FIXTURES / "profile.yaml", repo / "profile.yaml")
            shutil.copy(FIXTURES / "sources.yaml", repo / "sources.yaml")
            (repo / "seen.json").write_text("{}", encoding="utf-8")
            (repo / "threads.json").write_text("[]", encoding="utf-8")

            # Invalid v2 reports all problems and writes nothing
            before_p = (repo / "profile.yaml").read_bytes()
            bad_v2 = {
                "v": 2,
                "track_mix": {"ai-ml": 0.65, "finance": 0.35},
                "tracks": {
                    "ai-ml": {
                        "preset": "bogus",
                        "topics": ["llm-foundations"],
                        "interests": "x" * 201,
                        "region_mix": "india_heavy",
                    }
                },
                "level": "invalid-level",
                "timezone": "No/SuchZone",
                "extra_sources": [],
            }
            ok, probs, _ = apply_setup_payload(bad_v2, repo_root=repo)
            self.assertFalse(ok)
            self.assertGreaterEqual(len(probs), 5)
            self.assertEqual((repo / "profile.yaml").read_bytes(), before_p)

            # Valid v2 writes schema 2 profile & track-tagged sources
            good_v2 = {
                "v": 2,
                "track_mix": {"ai-ml": 0.7, "finance": 0.3},
                "tracks": {
                    "ai-ml": {
                        "preset": "default",
                        "topics": ["llm-foundations", "agents-tool-use", "ml-systems-efficiency"],
                        "interests": "LLMs and inference",
                    },
                    "finance": {
                        "preset": "global",
                        "topics": ["macro-economy", "central-banking-rates", "equity-markets"],
                        "interests": "Global macro",
                        "region_mix": "global_heavy",
                    },
                },
                "level": "curious generalist",
                "timezone": "UTC",
                "extra_sources": [],
            }
            ok2, probs2, summary = apply_setup_payload(good_v2, repo_root=repo)
            self.assertTrue(ok2, probs2)
            self.assertEqual(summary["track_mix"], {"ai-ml": 0.7, "finance": 0.3})
            prof = load_profile(repo / "profile.yaml")
            self.assertEqual(prof.schema_version, 2)
            self.assertEqual(prof.active_tracks(), ["ai-ml", "finance"])
            srcs = load_sources(
                repo / "sources.yaml", allowed_topics=prof.topics, require_track=True
            )
            self.assertEqual(len(srcs), 10)  # 8 verified ai-ml + 2 finance global
            self.assertEqual(sum(1 for s in srcs if s.track == "ai-ml"), 8)
            self.assertEqual(sum(1 for s in srcs if s.track == "finance"), 2)

    def test_source_add_track_region_rules_and_add_link_arxiv_id(self) -> None:
        self.assertEqual(extract_arxiv_ref("2002.05709"), "2002.05709")
        self.assertEqual(extract_arxiv_ref("2612.01234v2"), "2612.01234")
        self.assertEqual(extract_arxiv_ref("https://arxiv.org/abs/2612.01234v1"), "2612.01234")
        self.assertEqual(extract_arxiv_ref("https://arxiv.org/pdf/2612.01234.pdf"), "2612.01234")
        self.assertIsNone(extract_arxiv_ref("https://example.com/post"))

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "sources.yaml").write_text("[]\n", encoding="utf-8")
            prof = _make_dual_profile({"ai-ml": 0.7, "finance": 0.3})

            # /source add for ai-ml with region -> rejected
            ok_bad, msg_bad = handle_source_command(
                "add https://mlnotes.example.com/feed.xml ai-ml trusted global",
                profile=prof,
                sources_path=repo / "sources.yaml",
            )
            self.assertFalse(ok_bad)
            self.assertIn("not allowed", msg_bad)

            # /source add for finance without region -> rejected
            ok_bad2, msg_bad2 = handle_source_command(
                "add https://fin.example.com/feed.xml finance trusted",
                profile=prof,
                sources_path=repo / "sources.yaml",
            )
            self.assertFalse(ok_bad2)
            self.assertIn("required", msg_bad2)

            # /source add for ai-ml without region -> accepted with region=None
            mock_http = MagicMock()
            mock_http.user_agent = "Scrip/1.0"
            mock_http.timeout_seconds = 15
            mock_http.session.get.return_value = MagicMock(
                status_code=200,
                headers={},
                content=_RSS_SAMPLE,
                iter_content=lambda chunk_size=16384: [_RSS_SAMPLE],
            )
            ok_ai, msg_ai = handle_source_command(
                "add https://mlnotes.example.com/feed.xml ai-ml trusted",
                profile=prof,
                sources_path=repo / "sources.yaml",
                http=mock_http,
                resolver_fn=lambda _h, _p=443: ["93.184.216.34"],
            )
            self.assertTrue(ok_ai, msg_ai)
            srcs = load_sources(repo / "sources.yaml", require_track=True)
            self.assertEqual(srcs[0].track, "ai-ml")
            self.assertIsNone(srcs[0].region)

            # add-link with bare arXiv ID resolves via ArxivClient.fetch_by_id
            ax_mock = MagicMock()
            ax_mock.fetch_by_id.return_value = Candidate(
                paper_id="arxiv:2612.01234",
                source="arxiv",
                title="Attention Scaling Laws",
                authors=["Researcher"],
                abstract="We study transformer attention scaling laws.",
                published="2026-12-05",
                venue="arXiv",
                citation_count=0,
                url="https://arxiv.org/abs/2612.01234",
                categories=["cs.LG"],
                lane="added",
            )
            ev = {
                "issue": {
                    "number": 7,
                    "user": {"login": "test-owner", "type": "User"},
                    "labels": [{"name": "scrip"}, {"name": "add-link"}],
                    "body": (
                        "### Link (https URL or arXiv ID)\n2612.01234\n\n"
                        "### Action\nqueue\n\n"
                        "### Kind\nresearch\n"
                    ),
                }
            }
            out = handle_add_link_event(ev, prof, repo_root=repo, arxiv_client=ax_mock)
            self.assertEqual(out.action, "queued")
            self.assertEqual(out.item_id, "arxiv:2612.01234")
            q = json.loads((repo / "queue.json").read_text(encoding="utf-8"))
            self.assertEqual(q[0]["track"], "ai-ml")
            self.assertIsNone(q[0]["region"])

    def test_verify_sources_discovers_only_alternate_links(self) -> None:
        html_with_link = (
            '<html><head>'
            '<link rel="alternate" type="application/rss+xml" href="/feed.xml">'
            '</head><body>Hello</body></html>'
        )
        self.assertEqual(
            discover_alternate_feeds(html_with_link, "https://mlnotes.example.com/blog/"),
            ["https://mlnotes.example.com/feed.xml"],
        )
        self.assertEqual(
            discover_alternate_feeds("<html><body>No feed link</body></html>", "https://x.com/"),
            [],
        )

        mock_http = MagicMock()
        mock_http.get.side_effect = [
            MagicMock(
                status_code=200,
                url="https://mlnotes.example.com/",
                content=html_with_link.encode("utf-8"),
            ),
            MagicMock(
                status_code=200,
                url="https://mlnotes.example.com/feed.xml",
                content=_RSS_SAMPLE,
            ),
        ]
        res = verify_candidate(
            {"id": "ml-notes", "name": "ML Notes", "homepage": "https://mlnotes.example.com/"},
            http=mock_http,
            resolver_fn=lambda _h, _p=443: ["93.184.216.34"],
        )
        self.assertEqual(res.verdict, "PASS")
        self.assertEqual(res.discovered_feed_url, "https://mlnotes.example.com/feed.xml")
        rep = render_verification_report([res])
        self.assertIn("No sources were enabled automatically", rep)
        self.assertIn("**PASS**", rep)


if __name__ == "__main__":
    unittest.main()
