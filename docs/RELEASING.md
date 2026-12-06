# Releasing `scrip-core`

This guide covers tagging and publishing a new release of `AaditJain11/scrip-core` safely for self-hosted users.

## 1. Bump Version & Verify Locally

1. Update `version` in `pyproject.toml` and `__version__` in `scrip/__init__.py` to the new semantic version (e.g. `0.4.1` or `1.0.0`).
2. Run lint, full tests, and the privacy scan:
   ```powershell
   ruff check scrip tests scripts
   pytest -v
   $env:SCRIP_PRIVACY_DENYLIST = "D:\scrip-denylist.txt"
   python scripts\privacy_scan.py --root . --check-git-history
   Remove-Item Env:\SCRIP_PRIVACY_DENYLIST
   ```
3. Commit and push to `main`, and wait for **Scrip Core CI** to turn green.

## 2. Tag & Verify Clean Install

```powershell
git tag vX.Y.Z
git push origin vX.Y.Z
```

Confirm **Clean Install Check** turns green for `vX.Y.Z` (verifying a fresh virtual environment installs `scrip @ git+https://github.com/AaditJain11/scrip-core@vX.Y.Z` and prints `X.Y.Z`).

## 3. Publish the GitHub Release

Create a GitHub Release on `AaditJain11/scrip-core` for tag `vX.Y.Z` (not draft, not pre-release — `scrip.update_check` queries `/releases/latest` which ignores drafts and pre-releases). Include these two sections in the release notes:

```markdown
## What's new
- Plain-language summary of changes.

## Action needed
- None (or exact workflow/config steps if WORKFLOW_API bumped).
```

## 4. Enable Tag Protection (S3)

In `AaditJain11/scrip-core` → **Settings → Rules → Rulesets → New tag ruleset**:
- Target tags matching `v*`
- Enable **Restrict deletions** and **Block force pushes**
- Set enforcement status to **Active**

This guarantees that once a user pins `SCRIP_VERSION` to a tag, that tag can never be silently rewritten underneath them.
