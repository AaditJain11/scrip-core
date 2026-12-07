"""S64 documentation drift & relative Markdown link tests for scrip-core."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from scrip.config import (
    _ALLOWED_V2_KEYS,
    _TRACK_ENTRY_ALLOWED_KEYS,
    _TRACK_OVERRIDES_ALLOWED_KEYS,
)
from scrip.issues import SYSTEM_LABELS
from scrip.notes import VALID_COMMANDS_REPLY

REPO_ROOT = Path(__file__).resolve().parent.parent
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def _extract_command_tokens(text: str) -> set[str]:
    """Extract canonical command tokens (shortcuts + /cmd or /source <subcmd>)."""
    tokens: set[str] = set()
    for m in re.finditer(r"`((?:/[a-z]+(?:\s+(?:add|drop|tier))?)|skip|later|no gaps)`", text):
        tokens.add(m.group(1))
    return tokens


class TestDocsDriftS64(unittest.TestCase):
    def test_commands_md_matches_valid_commands_reply(self) -> None:
        docs_cmd = (REPO_ROOT / "docs" / "COMMANDS.md").read_text(encoding="utf-8")
        # Extract expected command tokens from VALID_COMMANDS_REPLY
        code_cmds: set[str] = set()
        for m in re.finditer(
            r"`((?:/source\s+(?:add|drop|tier))|(?:/[a-z]+)|skip|later|no gaps)\b",
            VALID_COMMANDS_REPLY,
        ):
            code_cmds.add(m.group(1))

        # Extract documented command headings (### `...`) from docs/COMMANDS.md
        doc_cmds: set[str] = set()
        for m in re.finditer(r"^###\s+`([^`]+)`", docs_cmd, flags=re.MULTILINE):
            doc_cmds.add(m.group(1).strip())

        self.assertEqual(
            doc_cmds,
            code_cmds,
            f"docs/COMMANDS.md drifted from VALID_COMMANDS_REPLY: "
            f"missing={code_cmds - doc_cmds}, extra={doc_cmds - code_cmds}",
        )

    def test_all_system_labels_documented_in_glossary_or_troubleshooting(self) -> None:
        combined = (
            (REPO_ROOT / "docs" / "GLOSSARY.md").read_text(encoding="utf-8")
            + "\n"
            + (REPO_ROOT / "docs" / "TROUBLESHOOTING.md").read_text(encoding="utf-8")
        )
        for lbl in SYSTEM_LABELS:
            self.assertIn(
                f"`{lbl}`",
                combined,
                f"SYSTEM_LABELS entry '{lbl}' missing from GLOSSARY.md / TROUBLESHOOTING.md",
            )

    def test_all_schema2_profile_keys_documented_in_config_md(self) -> None:
        cfg_md = (REPO_ROOT / "docs" / "CONFIG.md").read_text(encoding="utf-8")
        all_keys = (
            set(_ALLOWED_V2_KEYS)
            | set(_TRACK_ENTRY_ALLOWED_KEYS)
            | set(_TRACK_OVERRIDES_ALLOWED_KEYS)
        )
        for key in sorted(all_keys):
            self.assertIn(f"`{key}`", cfg_md, f"profile.yaml key '{key}' missing from CONFIG.md")

    def test_all_relative_markdown_links_resolve(self) -> None:
        for md_path in sorted(REPO_ROOT.rglob("*.md")):
            if any(part.startswith(".") for part in md_path.relative_to(REPO_ROOT).parts):
                continue
            text = md_path.read_text(encoding="utf-8")
            for raw_target in MD_LINK_RE.findall(text):
                target = raw_target.strip().split("#", 1)[0]
                if not target or target.startswith(("http://", "https://", "mailto:")):
                    continue
                resolved = (md_path.parent / target).resolve()
                self.assertTrue(
                    resolved.exists(),
                    f"Broken relative link in {md_path.relative_to(REPO_ROOT)}: {raw_target}",
                )


if __name__ == "__main__":
    unittest.main()
