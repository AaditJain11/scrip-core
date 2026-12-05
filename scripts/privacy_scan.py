"""Privacy and secret scanner for scrip-core and scrip-template (Self-Host S17, Rule 4).

Scans every non-ignored file in the target directory (and optionally git history) for:
  1. Built-in secret prefixes (Google API keys, GitHub PATs).
  2. Every non-empty line in the private deny-list file pointed to by
     SCRIP_PRIVACY_DENYLIST (or --denylist).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

# Built via concatenation so this script does not trigger its own scan.
SECRET_PATTERNS: tuple[str, ...] = (
    "AI" + "za",
    "gh" + "p_",
    "github_" + "pat_",
)

SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        "build",
        "dist",
    }
)


def load_denylist(path: Path) -> list[str]:
    """Load non-empty lines from the owner's private deny-list file."""
    if not path.exists():
        raise FileNotFoundError(f"Deny-list file not found: {path}")
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        item = raw.strip()
        if item and not item.startswith("#"):
            lines.append(item)
    return lines


def _should_skip(path: Path, root: Path) -> bool:
    rel = path.relative_to(root)
    for part in rel.parts[:-1]:
        if part in SKIP_DIRS or part.endswith(".egg-info"):
            return True
    return False


def scan_directory(
    root: Path,
    *,
    denylist_terms: list[str] | None = None,
) -> list[str]:
    """Return a list of violation descriptions found across all files in root."""
    violations: list[str] = []
    lower_terms = [(term, term.lower()) for term in (denylist_terms or [])]

    for path in sorted(root.rglob("*")):
        if not path.is_file() or _should_skip(path, root):
            continue
        rel = path.relative_to(root).as_posix()
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            violations.append(f"{rel}: could not read file ({exc})")
            continue

        for line_no, line in enumerate(content.splitlines(), 1):
            for pat in SECRET_PATTERNS:
                if pat in line:
                    violations.append(f"{rel}:{line_no}: matched secret pattern '{pat}'")
            line_low = line.lower()
            for orig, low in lower_terms:
                if low in line_low:
                    violations.append(
                        f"{rel}:{line_no}: matched deny-list entry (len={len(orig)})"
                    )

    return violations


def scan_git_history(
    root: Path,
    *,
    denylist_terms: list[str] | None = None,
) -> list[str]:
    """Scan git log patch history for secret patterns and deny-list terms."""
    if not (root / ".git").exists():
        return []
    proc = subprocess.run(
        ["git", "-C", str(root), "log", "--all", "-p"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return []

    violations: list[str] = []
    lower_terms = [(term, term.lower()) for term in (denylist_terms or [])]
    for line_no, line in enumerate(proc.stdout.splitlines(), 1):
        for pat in SECRET_PATTERNS:
            if pat in line:
                violations.append(f"git-history:{line_no}: matched secret pattern '{pat}'")
        line_low = line.lower()
        for orig, low in lower_terms:
            if low in line_low:
                violations.append(
                    f"git-history:{line_no}: matched deny-list entry (len={len(orig)})"
                )
    return violations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan repository for secrets and deny-list terms")
    parser.add_argument(
        "--root", default=".", help="Directory to scan (default: current directory)"
    )
    parser.add_argument(
        "--denylist",
        default=os.environ.get("SCRIP_PRIVACY_DENYLIST", ""),
        help="Path to private deny-list file (defaults to SCRIP_PRIVACY_DENYLIST env var)",
    )
    parser.add_argument(
        "--check-git-history",
        action="store_true",
        help="Also scan git commit history if .git exists",
    )
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    terms: list[str] = []
    if args.denylist:
        try:
            terms = load_denylist(Path(args.denylist))
        except FileNotFoundError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    violations = scan_directory(root, denylist_terms=terms)
    if args.check_git_history:
        violations.extend(scan_git_history(root, denylist_terms=terms))

    if violations:
        print(f"PRIVACY SCAN FAILED ({len(violations)} match(es)):", file=sys.stderr)
        for v in violations:
            print(f"  - {v}", file=sys.stderr)
        return 1

    print(
        f"PRIVACY SCAN PASSED (root={root}, secret_patterns={len(SECRET_PATTERNS)}, "
        f"denylist_terms={len(terms)})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
