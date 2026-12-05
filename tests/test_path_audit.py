"""S0 tests: prove core reads/writes strictly relative to CWD, never package location (5.2)."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import scrip
from scrip.config import load_profile, load_sources
from scrip.daily import run_daily
from scrip.migrations import run_migrations
from scrip.models import Candidate

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestPathAudit(unittest.TestCase):
    def test_cwd_relative_execution_from_isolated_temp_dir(self) -> None:
        pkg_dir = Path(scrip.__file__).resolve().parent
        pkg_before = sorted(
            p.relative_to(pkg_dir).as_posix() for p in pkg_dir.rglob("*") if p.is_file()
        )

        with tempfile.TemporaryDirectory() as td:
            workdir = Path(td)
            shutil.copy2(FIXTURES / "profile.yaml", workdir / "profile.yaml")
            shutil.copy2(FIXTURES / "sources.yaml", workdir / "sources.yaml")

            # Remove schema_version to also verify CWD-relative migration write
            text = (workdir / "profile.yaml").read_text(encoding="utf-8")
            (workdir / "profile.yaml").write_text(
                "\n".join(
                    ln for ln in text.splitlines() if not ln.startswith("schema_version:")
                )
                + "\n",
                encoding="utf-8",
            )

            prev_cwd = os.getcwd()
            try:
                os.chdir(workdir)
                self.assertEqual(run_migrations(), 1)
                prof = load_profile()
                srcs = load_sources(allowed_topics=prof.topics)
                self.assertEqual(prof.owner_github_username, "test-owner")
                self.assertEqual(len(srcs), 11)

                http_mock = MagicMock()
                http_mock.fetch.side_effect = RuntimeError("offline")
                arxiv_mock = MagicMock()
                arxiv_mock.fetch_recent.return_value = [
                    Candidate(
                        paper_id="arxiv:2612.00001",
                        source="arxiv",
                        title="CWD Isolation Test Paper",
                        authors=["Test Author"],
                        abstract="Testing that daily runs use CWD only.",
                        published="2026-12-05",
                        venue="arXiv",
                        citation_count=0,
                        url="https://arxiv.org/abs/2612.00001",
                        categories=["q-fin.RM"],
                        arxiv_id="2612.00001",
                    )
                ]
                arxiv_mock.search_query.return_value = []
                llm_mock = MagicMock()
                llm_mock.verify_models.return_value = None
                llm_mock.complete_json.return_value = {
                    "rankings": [
                        {
                            "item_id": "arxiv:2612.00001",
                            "score": 0.9,
                            "why_picked": "Relevant quant research.",
                        }
                    ]
                }

                result, code = run_daily(
                    root=".",
                    dry_run=True,
                    http_client=http_mock,
                    arxiv_client=arxiv_mock,
                    llm_client=llm_mock,
                )
                self.assertEqual(code, 0)
                self.assertIn("picks", result)
            finally:
                os.chdir(prev_cwd)

        pkg_after = sorted(
            p.relative_to(pkg_dir).as_posix() for p in pkg_dir.rglob("*") if p.is_file()
        )
        self.assertEqual(pkg_before, pkg_after)


if __name__ == "__main__":
    unittest.main()
