"""S0 tests: schema_version migration runner, abort-before-write, and entry points (S10, Q1A)."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from scrip import add_link, daily, dry_run, index, notes
from scrip.migrations import (
    CURRENT_SCHEMA_VERSION,
    DEFAULT_MIGRATIONS,
    MigrationError,
    NewerSchemaVersionError,
    run_migrations,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestMigrations(unittest.TestCase):
    def _write_profile(self, directory: Path, *, schema_version: object = "__OMIT__") -> Path:
        raw = yaml.safe_load((FIXTURES / "profile.yaml").read_text(encoding="utf-8"))
        if schema_version == "__OMIT__":
            raw.pop("schema_version", None)
        else:
            raw["schema_version"] = schema_version
        p = directory / "profile.yaml"
        p.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        return p

    def test_missing_schema_version_migrates_0_to_1_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            p = self._write_profile(repo, schema_version="__OMIT__")
            v = run_migrations(repo)
            self.assertEqual(v, CURRENT_SCHEMA_VERSION)
            after = yaml.safe_load(p.read_text(encoding="utf-8"))
            self.assertEqual(after["schema_version"], CURRENT_SCHEMA_VERSION)

            # Second run is a no-op
            self.assertEqual(run_migrations(repo), CURRENT_SCHEMA_VERSION)

    def test_custom_migration_step_1_to_2_and_chain_0_to_2(self) -> None:
        def _migrate_2_to_3(data: dict) -> dict:
            data["custom_marker"] = "migrated v3"
            return data

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            p = self._write_profile(repo, schema_version="__OMIT__")
            steps = [*DEFAULT_MIGRATIONS, (2, 3, _migrate_2_to_3)]
            v = run_migrations(repo, migrations=steps, current_version=3)
            self.assertEqual(v, 3)
            after = yaml.safe_load(p.read_text(encoding="utf-8"))
            self.assertEqual(after["schema_version"], 3)
            self.assertEqual(after["custom_marker"], "migrated v3")

    def test_newer_than_supported_aborts_without_write_and_opens_single_error_issue(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            p = self._write_profile(repo, schema_version=99)
            before_bytes = p.read_bytes()

            gh = MagicMock()
            gh.list_scrip_issues.return_value = []
            with self.assertRaises(NewerSchemaVersionError):
                run_migrations(repo, gh_client=gh, today_str="2026-12-05")
            self.assertEqual(p.read_bytes(), before_bytes)
            gh.create_issue.assert_called_once()
            title = gh.create_issue.call_args.kwargs["title"]
            self.assertEqual(title, "[scrip-error] schema migration failed on 2026-12-05")
            self.assertEqual(gh.create_issue.call_args.kwargs["labels"], ["scrip", "scrip-error"])

            # Second failure on same day does NOT open a duplicate issue
            gh.list_scrip_issues.return_value = [{"title": title, "number": 7}]
            with self.assertRaises(NewerSchemaVersionError):
                run_migrations(repo, gh_client=gh, today_str="2026-12-05")
            gh.create_issue.assert_called_once()

            # Dry run opens NO issue
            gh_dry = MagicMock()
            with self.assertRaises(NewerSchemaVersionError):
                run_migrations(repo, dry_run=True, gh_client=gh_dry, today_str="2026-12-05")
            gh_dry.create_issue.assert_not_called()

    def test_failed_migration_aborts_before_write_and_opens_error_issue(
        self,
    ) -> None:
        def _boom(_data: dict) -> dict:
            raise RuntimeError("corrupt field during 1->2")

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            p = self._write_profile(repo, schema_version=0)
            before_bytes = p.read_bytes()
            steps = [*DEFAULT_MIGRATIONS, (2, 3, _boom)]

            gh = MagicMock()
            gh.list_scrip_issues.return_value = []
            with self.assertRaises(MigrationError):
                run_migrations(
                    repo, migrations=steps, current_version=3, gh_client=gh, today_str="2026-12-05"
                )
            # File untouched even though 0->1->2 succeeded before 2->3 failed
            self.assertEqual(p.read_bytes(), before_bytes)
            gh.create_issue.assert_called_once()

            # Locally without GITHUB_TOKEN/GITHUB_REPOSITORY: no GitHubClient constructed
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(MigrationError):
                    run_migrations(repo, migrations=steps, current_version=3)
            self.assertEqual(p.read_bytes(), before_bytes)

    def test_all_cli_entry_points_invoke_migrations_before_running(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            self._write_profile(repo, schema_version=99)
            (repo / "sources.yaml").write_text("[]\n", encoding="utf-8")
            ev_path = repo / "event.json"
            ev_path.write_text("{}", encoding="utf-8")

            prev_cwd = os.getcwd()
            try:
                os.chdir(repo)
                with patch.dict(os.environ, {"GITHUB_EVENT_PATH": str(ev_path)}, clear=True):
                    self.assertEqual(daily.main(["--root", str(repo), "--dry-run"]), 1)
                    self.assertEqual(index.main(["--root", str(repo), "--dry-run"]), 1)
                    self.assertEqual(
                        dry_run.main(
                            [
                                "--profile",
                                str(repo / "profile.yaml"),
                                "--sources",
                                str(repo / "sources.yaml"),
                            ]
                        ),
                        1,
                    )
                    self.assertEqual(
                        add_link.main(["--root", str(repo), "--event-path", str(ev_path)]),
                        1,
                    )
                    self.assertEqual(notes.main(), 1)
            finally:
                os.chdir(prev_cwd)


if __name__ == "__main__":
    unittest.main()
