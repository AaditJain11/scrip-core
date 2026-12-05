"""S0 tests: privacy deny-list and secret-pattern scanner (S17, Rule 4)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCANNER = Path(__file__).resolve().parent.parent / "scripts" / "privacy_scan.py"


class TestPrivacyScan(unittest.TestCase):
    def _run_scanner(
        self, target: Path, env_extra: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        env.pop("SCRIP_PRIVACY_DENYLIST", None)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, str(SCANNER), "--root", str(target)],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_privacy_scan_detects_secret_patterns_and_denylist_env_var(self) -> None:
        if not SCANNER.exists():
            self.skipTest("scripts/privacy_scan.py not present alongside tests")

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            clean_dir = base / "repo"
            clean_dir.mkdir()
            (clean_dir / "ok.txt").write_text("hello finance reading\n", encoding="utf-8")

            denylist = base / "denylist.txt"
            denylist.write_text("# comment\nmy-secret-note-phrase\n", encoding="utf-8")

            # Clean repo passes
            res_ok = self._run_scanner(clean_dir, {"SCRIP_PRIVACY_DENYLIST": str(denylist)})
            self.assertEqual(res_ok.returncode, 0, res_ok.stderr)

            # Deny-list term fails (case-insensitive)
            (clean_dir / "leak.md").write_text(
                "Contains MY-SECRET-NOTE-PHRASE here\n", encoding="utf-8"
            )
            res_deny = self._run_scanner(clean_dir, {"SCRIP_PRIVACY_DENYLIST": str(denylist)})
            self.assertEqual(res_deny.returncode, 1)
            self.assertIn("leak.md:1", res_deny.stderr)
            (clean_dir / "leak.md").unlink()

            # Each secret prefix fails (built dynamically to avoid triggering self-scan)
            for prefix in ("AI" + "za", "gh" + "p_", "github_" + "pat_"):
                (clean_dir / "key.txt").write_text(f"token={prefix}1234567890\n", encoding="utf-8")
                res_sec = self._run_scanner(clean_dir)
                self.assertEqual(res_sec.returncode, 1, f"Failed to flag {prefix}")
                (clean_dir / "key.txt").unlink()

    def test_core_repo_has_no_secret_patterns(self) -> None:
        if not SCANNER.exists():
            self.skipTest("scripts/privacy_scan.py not present alongside tests")
        repo_root = SCANNER.parent.parent
        res = self._run_scanner(repo_root)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
