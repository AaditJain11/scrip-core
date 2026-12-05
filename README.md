# scrip-core

The versioned Python package for **Scrip**, a personal curiosity-driven daily finance reading agent running on GitHub Actions.

## Installation

User repositories pin a release tag in `SCRIP_VERSION` and install directly from GitHub:

```bash
pip install "scrip @ git+https://github.com/AaditJain11/scrip-core@v0.1.0"
python -c "import scrip; print(scrip.__version__)"
```

## Design Notes

- **CWD-relative state:** Every config read and state write is relative to the current working directory (the user's private repository), never to the package install directory.
- **Bundled presets:** `scrip/presets/` ships `india.yaml`, `global.yaml`, and `blank.yaml` as package data.
- **Owner resolution:** `owner_github_username: AUTO` resolves from `GITHUB_REPOSITORY_OWNER` (or the owner prefix of `GITHUB_REPOSITORY`).
- **Compatibility guards:** `WORKFLOW_API=1` is verified in GitHub Actions; `profile.yaml` `schema_version` migrations run at the start of every entry point and abort before writing on failure.

## Privacy & Trust

Your notes stay in your private GitHub repository. This package runs inside your own GitHub Actions workflows with your own Gemini API key (`GEMINI_API_KEY`) and repository write access. To mitigate supply-chain risk, the codebase is public, small, pinned to exact runtime dependencies, and installed from a pinned release tag so nothing changes under you without an explicit update.
