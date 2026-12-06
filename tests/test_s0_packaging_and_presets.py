"""S0 tests: packaging metadata, pinned runtime deps, and bundled presets (S15, Q3)."""

from __future__ import annotations

import tempfile
import tomllib
import unittest
from pathlib import Path

import yaml

import scrip
from scrip.config import load_profile, load_sources
from scrip.presets import PRESET_NAMES, load_preset

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestS0PackagingAndPresets(unittest.TestCase):
    def test_package_version_and_pyproject_pins(self) -> None:
        self.assertRegex(scrip.__version__, r"^[0-9]+\.[0-9]+\.[0-9]+$")
        # Locate pyproject.toml in repo checkout; skip only if absent in isolated wheel
        candidate = Path(__file__).resolve().parent.parent / "pyproject.toml"
        if not candidate.exists():
            return
        data = tomllib.loads(candidate.read_text(encoding="utf-8"))
        self.assertEqual(data["build-system"]["build-backend"], "setuptools.build_meta")
        self.assertEqual(data["project"]["name"], "scrip")
        self.assertEqual(data["project"]["version"], scrip.__version__)

        deps = data["project"]["dependencies"]
        self.assertGreaterEqual(len(deps), 4)
        for dep in deps:
            self.assertIn("==", dep, f"Runtime dependency must be pinned with ==: {dep}")

        pkg_data = data["tool"]["setuptools"]["package-data"]["scrip"]
        self.assertIn("presets/*.yaml", pkg_data)
        pytest_opts = data.get("tool", {}).get("pytest", {}).get("ini_options", {})
        self.assertNotIn("pythonpath", pytest_opts)

    def test_bundled_presets_schema_and_sources(self) -> None:
        prof = load_profile(FIXTURES / "profile.yaml")
        expected_ids = {
            "india": [
                "aftermarket-report",
                "daily-brief",
                "varsity",
                "z-connect",
                "finshots",
                "damodaran",
                "bank-underground",
            ],
            "global": ["damodaran", "bank-underground"],
            "blank": [],
        }
        expected_mix = {
            "india": "india_heavy",
            "global": "global_heavy",
            "blank": "balanced",
        }

        for name in PRESET_NAMES:
            preset = load_preset(name)
            self.assertEqual(
                set(preset.keys()),
                {"name", "description", "sources", "default_topics", "default_region_mix"},
            )
            self.assertEqual(preset["default_region_mix"], expected_mix[name])
            self.assertEqual(preset["default_topics"], prof.topics)
            self.assertEqual(len(preset["default_topics"]), 13)

            src_ids = [s["id"] for s in preset["sources"]]
            self.assertEqual(src_ids, expected_ids[name])
            self.assertNotIn("marginalrevolution-com", src_ids)

            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "sources.yaml"
                p.write_text(
                    yaml.safe_dump(preset["sources"], sort_keys=False),
                    encoding="utf-8",
                )
                validated = load_sources(p, allowed_topics=prof.topics)
                self.assertEqual([s.id for s in validated], expected_ids[name])
                self.assertTrue(all(s.enabled for s in validated))

        with self.assertRaises(ValueError):
            load_preset("nonexistent")


if __name__ == "__main__":
    unittest.main()
