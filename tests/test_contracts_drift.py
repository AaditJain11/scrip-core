"""Drift test ensuring committed contracts/ samples match real code paths byte-for-byte."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACTS_DIR = REPO_ROOT / "contracts"
GENERATOR_PATH = REPO_ROOT / "scripts" / "generate_contracts.py"


def _load_generator():
    spec = importlib.util.spec_from_file_location("scrip_generate_contracts", GENERATOR_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestContractsDrift(unittest.TestCase):
    def test_committed_contracts_match_generated_output(self) -> None:
        if not GENERATOR_PATH.exists() or not CONTRACTS_DIR.exists():
            self.skipTest("contracts/ or scripts/generate_contracts.py not present")

        gen = _load_generator()
        expected: dict[str, str] = gen.generate_all_contracts()
        committed = sorted(p.name for p in CONTRACTS_DIR.iterdir() if p.is_file())
        self.assertEqual(
            committed,
            sorted(expected.keys()),
            "File list in contracts/ drifted from generate_contracts.py",
        )

        for name, expected_content in sorted(expected.items()):
            actual = (CONTRACTS_DIR / name).read_text(encoding="utf-8")
            self.assertEqual(
                actual,
                expected_content,
                f"contracts/{name} drifted from code output. "
                "Run `python scripts/generate_contracts.py --write` to update.",
            )


if __name__ == "__main__":
    unittest.main()
