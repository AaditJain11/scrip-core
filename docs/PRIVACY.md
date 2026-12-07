# Privacy & Data Flow

Scrip runs with **zero central server**. Every user owns their private repository (`example-user/scrip`) and their own Google Gemini API key.

## What Is Stored Where

| Data | Where It Lives | Never Stored In |
| --- | --- | --- |
| Reading notes (`notes/*.md`), curiosity threads (`threads.json`), config (`profile.yaml`, `sources.yaml`), stats (`stats.json`) | User's **private** GitHub repo | Any server owned by the Scrip author |
| Full article text | **Discarded in memory** after computing reading time | Repo, logs, or browser |
| `GEMINI_API_KEY` | User's GitHub Actions repository secret | `scrip-web` browser, git history, or issue comments |
| GitHub fine-grained access key (PAT) | Browser `localStorage` or `sessionStorage` (only when signed in) | Any server, git repo, or URL query string |
| Multi-device hand-off blob & 10-char code | Browser memory only (fragment stripped immediately via `history.replaceState`) | `localStorage`, `sessionStorage`, logs, or error messages |

## What Is Sent to Google Gemini
- **Daily classify & rank (`scrip.daily`):** Candidate titles, short excerpts (`<= 300` chars), topic lists, reader level/interests, and open curiosity thread concepts — wrapped in untrusted-text delimiters.
- **Note reflection & thread extraction (`scrip.notes`):** The user's reflection comment (`Understood` and `Gaps`) and open thread concepts.
- **Free tier vs. paid tier:** On Google's free Gemini tier, Google may use sent text to improve its products and human reviewers may inspect it. Enabling billing on the user's own Gemini project opts out per [Google's Gemini API terms](https://ai.google.dev/gemini-api/terms).

## Public Repo Protection
1. Wizard Step 3, Step 4, and Step 6 verify `repo.private === true` with `cache: no-store`.
2. Setup Check fails blocking check `private_repo` if the repo is public.
3. Core write entry points (`onboard apply`, `daily`, `notes`) enforce `scrip/repo_guard.py` (T34) and refuse to write if `private` is `false`.
4. `scripts/privacy_scan.py` (with `SCRIP_PRIVACY_DENYLIST` kept outside git) runs on every checkpoint to block secret patterns and personal strings.
