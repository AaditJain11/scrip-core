# scrip-core

The versioned, pip-installable Python package powering **Scrip** — a private, curiosity-driven daily reading agent for **AI & Machine Learning**, **Finance & Markets**, or **Both**, running on GitHub Actions.

- **Template repository (for users):** [`AaditJain11/scrip-template`](https://github.com/AaditJain11/scrip-template)
- **Web interface & guided setup:** [`AaditJain11/scrip-web`](https://github.com/AaditJain11/scrip-web) · [Live App](https://AaditJain11.github.io/scrip-web/)

## Installation

User repositories pin a release tag in `SCRIP_VERSION` and install directly from GitHub:

```bash
pip install "scrip @ git+https://github.com/AaditJain11/scrip-core@v1.2.7"
python -c "import scrip; print(scrip.__version__)"
```

All runtime dependencies (`pyyaml`, `requests`, `feedparser`, `defusedxml`) are pinned with `==` in `pyproject.toml`. Requires **Python 3.11+**.

## Documentation Map (Developers)

- [Architecture & Flows](docs/ARCHITECTURE.md) — module map, Daily/Comment/Setup/Update text diagrams, and state file schemas
- [Configuration Reference](docs/CONFIG.md) — complete schema 2 reference for `profile.yaml` and `sources.yaml`
- [Command Reference](docs/COMMANDS.md) — single source of truth for every shortcut and slash command
- [Tracks Guide](docs/TRACKS.md) — data-driven track catalog, 7-day rolling steering, adding a third track
- [Sources & Verification](docs/SOURCES.md) — live `<link rel="alternate">` verification, the 8 verified AI/ML feeds, auto-disable & recovery
- [Privacy & Data Flow](docs/PRIVACY.md) — what is sent to Gemini, what is stored where, public-repo guard (`T34`)
- [Glossary & Labels](docs/GLOSSARY.md) — concepts and all 15 `SYSTEM_LABELS`
- [Troubleshooting](docs/TROUBLESHOOTING.md) — every error/warning message with cause and fix
- [Wire Contracts](docs/CONTRACTS.md) — 20 machine-generated wire samples in [`contracts/`](contracts/)
- [Releasing](docs/RELEASING.md) & [Owner Checklist](docs/OWNER-CHECKLIST.md)

## Core Guarantees & Safety

- **CWD-relative paths:** All state reads and writes target the user's repository root, never the package install path.
- **Public-repo safety net (T34):** `onboard apply` (fail-closed), `daily`, and `notes` (fail-open on API error) check `repo.private` once per run and refuse to write in public repos. (`SCRIP_ALLOW_PUBLIC=1` is for core CI only and never set in the template.)
- **Thin-workflow contract (`WORKFLOW_API=1`) & atomic migrations (`0 -> 1 -> 2`):** Enforced across every CLI entry point, including `setup_check` (T37).
- **LLM budget (T18):** Strictly 1 classify + 1 rank call per daily run regardless of track count (`daily_call_budget: 25`).

## Development, Drift Tests & Privacy Scan

```bash
ruff check scrip tests scripts
pytest
SCRIP_PRIVACY_DENYLIST=path/to/denylist.txt python scripts/privacy_scan.py
```

CI enforces wire-contract drift (`tests/test_contracts_drift.py`) and documentation/link drift (`tests/test_docs_drift.py`).

## Privacy Notice

> Your notes stay in your private GitHub repo. This website does not store them. To find topics in your notes, Scrip sends them to Google's Gemini. On Google's free tier, Google may use that text to improve its products, and people may review it. If that is not OK, turn on billing for your Gemini key; paid use is not used that way. [Read Google's terms](https://ai.google.dev/gemini-api/terms)
>
> The access key you give this website can read your private notes and post to your issues. Keep it private and let it expire.
