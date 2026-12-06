"""M1 tests: track catalog, schema 2 config, migration 1->2, generic share, synthetic 3rd track."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

import yaml

from scrip.candidates import prefilter_candidates
from scrip.config import ConfigError, load_profile, load_sources
from scrip.issues import build_issue_labels, render_pick_issue_body
from scrip.migrations import MigrationError, run_migrations
from scrip.models import Item
from scrip.presets import load_preset
from scrip.prompts_pack import build_chat_prompt_pack
from scrip.ranker import Pick, build_classify_instruction, build_rank_instruction, select_picks
from scrip.topics import compute_region_share_7d, compute_share_7d, compute_topic_need
from scrip.tracks import TrackCatalogError, load_track_catalog, validate_track_catalog

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestTrackCatalogAndM1(unittest.TestCase):
    def test_bundled_track_catalog_validates(self) -> None:
        cat = validate_track_catalog()
        self.assertEqual(sorted(cat.keys()), ["ai-ml", "finance"])
        self.assertTrue(cat["finance"].region_enabled)
        self.assertFalse(cat["ai-ml"].region_enabled)
        self.assertEqual(len(cat["finance"].topics), 13)
        self.assertEqual(len(cat["ai-ml"].topics), 12)
        self.assertEqual(cat["ai-ml"].presets, ["default", "research-only"])

        # AI/ML default preset has the 8 live-verified feeds (T15); research-only stays arXiv-only
        p_def = load_preset("default", track="ai-ml")
        self.assertEqual(len(p_def["sources"]), 8)
        for src in p_def["sources"]:
            self.assertEqual(src["track"], "ai-ml")
            self.assertIsNone(src["region"])
            self.assertTrue(src["enabled"])
            self.assertTrue(str(src["feed_url"]).startswith("https://"))
        p_res = load_preset("research-only", track="ai-ml")
        self.assertEqual(p_res["sources"], [])

    def test_ai_ml_prompt_pack_has_no_finance_language(self) -> None:
        it = Item(
            item_id="arxiv:2612.99999",
            url="https://arxiv.org/abs/2612.99999",
            title="Sparse Autoencoders for Transformer Circuits",
            source_id="arxiv",
            source_name="arXiv",
            published="2026-12-06",
            excerpt="We train sparse autoencoders to recover monosemantic features in LLMs.",
            kind="research",
            region=None,
            tier="trusted",
            access="free",
            topics=["interpretability-safety"],
            reading_minutes=18,
            lane="research",
            track="ai-ml",
        )
        pick = Pick(
            item=it,
            role="deep",
            score=0.92,
            adj_score=0.92,
            reason="Clear mechanistic interpretability method.",
            why_picked="Recent research from arXiv in your ai-ml categories.",
        )
        pack = build_chat_prompt_pack(pick)
        lowered = pack.lower()
        for forbidden in ("investment advice", "buying or selling", "follows markets"):
            self.assertNotIn(forbidden, lowered)
        self.assertIn("Explain my gap", pack)
        self.assertIn("Challenge my understanding", pack)
        self.assertIn("Connect to my past notes", pack)

    def test_catalog_validator_rejects_inconsistent_prefixes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td)
            raw = yaml.safe_load(
                (
                    Path(__file__).resolve().parent.parent / "scrip" / "tracks" / "ai-ml.yaml"
                ).read_text(encoding="utf-8")
            )
            raw["arxiv_categories"] = ["q-fin.ST"]
            (cdir / "ai-ml.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
            with self.assertRaises(TrackCatalogError):
                load_track_catalog(catalog_dir=cdir)

    def test_schema2_profile_and_sources_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            prof_data = {
                "schema_version": 2,
                "owner_github_username": "test-owner",
                "timezone": "UTC",
                "level": "curious generalist",
                "track_mix": {"ai-ml": 0.7, "finance": 0.3},
                "tracks": {
                    "ai-ml": {
                        "topics": ["llm-foundations", "agents-tool-use", "reinforcement-learning"],
                        "interests": "LLMs and agents",
                        "preset": "default",
                    },
                    "finance": {
                        "topics": ["macro-economy", "central-banking-rates", "equity-markets"],
                        "interests": "Indian and global markets",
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
            p_path = root / "profile.yaml"
            p_path.write_text(yaml.safe_dump(prof_data, sort_keys=False), encoding="utf-8")
            prof = load_profile(p_path)
            self.assertEqual(prof.schema_version, 2)
            self.assertEqual(prof.active_tracks(), ["ai-ml", "finance"])
            self.assertEqual(prof.limits.track_bonus, 0.50)
            self.assertEqual(prof.limits.min_per_track_in_prefilter, 8)
            self.assertIn("cs.LG", prof.tracks["ai-ml"].arxiv_categories)
            self.assertIn("q-fin.ST", prof.tracks["finance"].arxiv_categories)

            # Reject region_mix on ai-ml
            bad = yaml.safe_load(p_path.read_text(encoding="utf-8"))
            bad["tracks"]["ai-ml"]["region_mix"] = {"india": 0.5, "global": 0.5}
            bad_p = root / "bad_profile.yaml"
            bad_p.write_text(yaml.safe_dump(bad, sort_keys=False), encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "region_mix"):
                load_profile(bad_p)

            # sources.yaml: ai-ml requires region=null; finance requires india/global
            s_path = root / "sources.yaml"
            s_path.write_text(
                yaml.safe_dump(
                    [
                        {
                            "id": "ml-blog",
                            "name": "ML Blog",
                            "homepage": "https://ml.example.com",
                            "feed_url": "https://ml.example.com/feed.xml",
                            "track": "ai-ml",
                            "region": None,
                            "tier": "core",
                            "default_kind": "analysis",
                            "kind_mode": "auto",
                            "access": "free",
                            "topic_hints": ["llm-foundations"],
                            "archive": {"enabled": False, "type": "none", "url": None},
                            "enabled": True,
                        }
                    ]
                ),
                encoding="utf-8",
            )
            loaded_s = load_sources(s_path, allowed_topics=prof.topics, require_track=True)
            self.assertEqual(loaded_s[0].track, "ai-ml")
            self.assertIsNone(loaded_s[0].region)

            # Reject non-null region for ai-ml
            bad_s = root / "bad_sources.yaml"
            bad_s.write_text(
                yaml.safe_dump(
                    [
                        {
                            "id": "ml-blog",
                            "name": "ML Blog",
                            "homepage": "https://ml.example.com",
                            "feed_url": "https://ml.example.com/feed.xml",
                            "track": "ai-ml",
                            "region": "global",
                            "tier": "core",
                            "default_kind": "analysis",
                            "kind_mode": "auto",
                            "access": "free",
                            "topic_hints": ["llm-foundations"],
                            "archive": {"enabled": False, "type": "none", "url": None},
                            "enabled": True,
                        }
                    ]
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ConfigError, "must be null"):
                load_sources(bad_s, require_track=True)

    def test_migration_1_to_2_realistic_and_abort_before_write(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            shutil.copy(FIXTURES / "profile.yaml", repo / "profile.yaml")
            shutil.copy(FIXTURES / "sources.yaml", repo / "sources.yaml")
            (repo / "stats.json").write_text(
                json.dumps(
                    {
                        "days": {
                            "2026-12-05": {
                                "picks": 3,
                                "by_region": {"india": 2, "global": 1},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            (repo / "queue.json").write_text(
                json.dumps([{"item_id": "q1", "url": "https://example.com/a", "region": "india"}]),
                encoding="utf-8",
            )

            v = run_migrations(repo)
            self.assertEqual(v, 2)

            prof_raw = yaml.safe_load((repo / "profile.yaml").read_text(encoding="utf-8"))
            self.assertEqual(prof_raw["schema_version"], 2)
            self.assertEqual(prof_raw["track_mix"], {"finance": 1.0})
            self.assertIn("overrides", prof_raw["tracks"]["finance"])
            self.assertIn("topic_keywords", prof_raw["tracks"]["finance"]["overrides"])
            self.assertIn("blocked_keywords", prof_raw["tracks"]["finance"]["overrides"])
            self.assertIn("arxiv_categories", prof_raw["tracks"]["finance"]["overrides"])

            srcs_raw = yaml.safe_load((repo / "sources.yaml").read_text(encoding="utf-8"))
            self.assertTrue(all(s["track"] == "finance" for s in srcs_raw))

            stats_raw = json.loads((repo / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats_raw["days"]["2026-12-05"]["by_track"], {"finance": 3})

            queue_raw = json.loads((repo / "queue.json").read_text(encoding="utf-8"))
            self.assertEqual(queue_raw[0]["track"], "finance")

            # Loads cleanly under schema 2 strict validator
            prof = load_profile(repo / "profile.yaml")
            srcs = load_sources(
                repo / "sources.yaml", allowed_topics=prof.topics, require_track=True
            )
            self.assertEqual(len(srcs), 11)

        # Abort-before-write when stats.json is corrupt
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            shutil.copy(FIXTURES / "profile.yaml", repo / "profile.yaml")
            shutil.copy(FIXTURES / "sources.yaml", repo / "sources.yaml")
            (repo / "stats.json").write_text("{corrupt json", encoding="utf-8")
            before_p = (repo / "profile.yaml").read_bytes()
            before_s = (repo / "sources.yaml").read_bytes()
            with self.assertRaises(MigrationError):
                run_migrations(repo, dry_run=True)
            self.assertEqual((repo / "profile.yaml").read_bytes(), before_p)
            self.assertEqual((repo / "sources.yaml").read_bytes(), before_s)

    def test_generic_share_and_finance_only_region_share(self) -> None:
        stats = {
            "days": {
                "2026-12-04": {
                    "picks": 3,
                    "by_region": {"india": 2, "global": 0},
                    "by_track": {"finance": 2, "ai-ml": 1},
                },
                "2026-12-05": {
                    "picks": 3,
                    "by_region": {"india": 2, "global": 1},
                    "by_track": {"finance": 3, "ai-ml": 0},
                },
                "2026-12-06": {
                    "picks": 3,
                    "by_region": {"india": 0, "global": 0},
                    "by_track": {"finance": 0, "ai-ml": 3},
                },
            }
        }
        # Finance region picks = 5 (4 india, 1 global) -> 0.20, ignoring the 4 ai-ml picks!
        self.assertAlmostEqual(compute_region_share_7d(stats, "2026-12-06", 7) or 0.0, 0.2)
        # Generic share over by_track: ai-ml is 4 / 9
        self.assertAlmostEqual(
            compute_share_7d(stats, "by_track", "ai-ml", "2026-12-06", 7) or 0.0,
            4 / 9,
        )

    def test_synthetic_third_track_zero_code_change(self) -> None:
        """Prove T2: adding a 3rd track YAML + preset works end-to-end with zero code change."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cat_dir = root / "tracks"
            pre_dir = root / "presets"
            cat_dir.mkdir()
            (pre_dir / "climate-tech").mkdir(parents=True)

            # Copy bundled tracks + add synthetic 3rd track 'climate-tech'
            pkg_tracks = Path(__file__).resolve().parent.parent / "scrip" / "tracks"
            for yf in pkg_tracks.glob("*.yaml"):
                shutil.copy(yf, cat_dir / yf.name)
            pkg_presets = Path(__file__).resolve().parent.parent / "scrip" / "presets"
            for sub in ("finance", "ai-ml"):
                shutil.copytree(pkg_presets / sub, pre_dir / sub)

            climate_spec = {
                "id": "climate-tech",
                "display_name": "Climate Tech and Energy",
                "domain_label": "climate tech and energy",
                "region_enabled": False,
                "arxiv_categories": ["physics.ao-ph", "eess.SY"],
                "allowed_arxiv_prefixes": ["physics.", "eess."],
                "arxiv_default_topic": "grid-storage",
                "topics": {
                    "grid-storage": ["battery", "lfp", "sodium-ion", "grid storage"],
                    "clean-hydrogen": ["electrolyzer", "green hydrogen", "ammonia"],
                    "carbon-removal": ["direct air capture", "dac", "biochar"],
                },
                "blocked_keywords": ["miracle fuel"],
                "presets": ["default"],
                "prompt_rules": {
                    "rank_penalty_rule": "Subtract up to 0.30 for greenwashing or press releases.",
                    "prompt_pack_footer": "Focus on physics, economics, and scale constraints.",
                    "prompt_pack_stances": [
                        {"label": "Explain my gap", "body": "Explain the engineering mechanism."},
                        {"label": "Challenge my understanding", "body": "Quiz me on scale limits."},
                        {
                            "label": "Connect to my past notes",
                            "body": "Connect to earlier energy notes.",
                        },
                    ],
                },
            }
            (cat_dir / "climate-tech.yaml").write_text(
                yaml.safe_dump(climate_spec, sort_keys=False), encoding="utf-8"
            )
            (pre_dir / "climate-tech" / "default.yaml").write_text(
                yaml.safe_dump(
                    {
                        "name": "Climate default",
                        "description": "Default climate tech preset",
                        "default_topics": ["grid-storage", "clean-hydrogen", "carbon-removal"],
                        "sources": [],
                    },
                    sort_keys=False,
                ),
                encoding="utf-8",
            )

            # Validate entire 3-track catalog
            cat = validate_track_catalog(catalog_dir=cat_dir, presets_dir=pre_dir)
            self.assertIn("climate-tech", cat)

            # Load schema 2 profile using ONLY the synthetic 3rd track
            prof_path = root / "profile.yaml"
            prof_path.write_text(
                yaml.safe_dump(
                    {
                        "schema_version": 2,
                        "owner_github_username": "test-owner",
                        "timezone": "UTC",
                        "level": "curious generalist",
                        "track_mix": {"climate-tech": 1.0},
                        "tracks": {
                            "climate-tech": {
                                "topics": ["grid-storage", "clean-hydrogen", "carbon-removal"],
                                "interests": "Batteries and grid decarbonization",
                                "preset": "default",
                            }
                        },
                        "daily": {
                            "deep_count": 1,
                            "skim_count": 1,
                            "deep_expiry_days": 2,
                            "skim_expiry_days": 1,
                        },
                        "lanes": {"fresh": 0.4, "thread": 0.2, "archive": 0.2, "research": 0.2},
                        "llm": {
                            "provider": "gemini",
                            "model": "gemini-3.8-flash",
                            "lite_model": "gemini-3.5-flash-lite",
                            "temperature": 0.2,
                            "daily_call_budget": 25,
                        },
                    },
                    sort_keys=False,
                ),
                encoding="utf-8",
            )
            prof = load_profile(prof_path, catalog_dir=cat_dir)
            self.assertEqual(prof.active_tracks(), ["climate-tech"])
            self.assertIn("climate tech and energy", build_classify_instruction(prof))
            self.assertIn("greenwashing", build_rank_instruction(prof))

            item = Item(
                item_id="clim-1",
                url="https://energy.example.com/sodium-ion",
                title="Sodium-ion batteries reach grid-scale parity",
                source_id="energy-blog",
                source_name="Energy Blog",
                published="2026-12-06",
                excerpt="Cost breakdown of sodium-ion vs LFP cells for 4-hour grid storage.",
                kind="analysis",
                region=None,
                tier="core",
                access="free",
                topics=["grid-storage"],
                reading_minutes=12,
                lane="fresh",
                track="climate-tech",
            )
            shortlist, _ = prefilter_candidates(
                {"fresh": [item], "thread": [], "archive": [], "research": []},
                prof,
                today_str="2026-12-06",
                topic_need=compute_topic_need({}, prof.topics, {}, "2026-12-06", 30),
            )
            sel = select_picks(
                shortlist,
                {"clim-1": (0.9, "Strong engineering cost analysis.")},
                prof,
                topic_need={"grid-storage": 1.0},
                region_share_7d=None,
                today_str="2026-12-06",
            )
            self.assertEqual(len(sel.picks), 1)
            labels = build_issue_labels(sel.picks[0])
            self.assertIn("track:climate-tech", labels)
            self.assertFalse(any(lb.startswith("region:") for lb in labels))
            body = render_pick_issue_body(sel.picks[0], date(2026, 12, 6), prof)
            self.assertTrue(body.startswith("**Track:** Climate Tech and Energy · "))
            self.assertNotIn("**Region:**", body)
            self.assertIn("Focus on physics, economics, and scale constraints.", body)


if __name__ == "__main__":
    unittest.main()
