# Glossary & Labels

## Core Concepts
- **Track:** A self-contained interest domain (`ai-ml` or `finance`) defined as data in `scrip/tracks/<id>.yaml`.
- **Track mix (`track_mix`):** Target share per active track (10% steps summing to `1.0`), steered over a rolling 7-day window.
- **Deep / Skim pick:** Daily picks consist of 1 `deep` read (2-day expiry, never `news`) and 2 `skim` reads (1-day expiry).
- **Curiosity thread:** An open question extracted from your `## Gaps` notes (`t_1`, `t_2`, ...) that boosts matching future candidates.
- **Lane:** Candidate source bucket (`fresh`, `thread`, `archive`, `research`, plus `queue` and `added` for user-submitted links).
- **Shortlist:** Up to 40 prefiltered candidates allocated across active tracks and lanes before the 1 classify + 1 rank Gemini calls.
- **`WORKFLOW_API`:** Compatibility guard (`"1"`) ensuring template workflows match the installed `scrip-core`.

## System Labels (`SYSTEM_LABELS` — 15 Labels Created at Runtime)

| Label | Meaning |
| --- | --- |
| `scrip` | Marks every issue managed by Scrip |
| `pick` | A daily reading pick issue |
| `deep` | Deep read slot (2-day expiry) |
| `skim` | Skim read slot (1-day expiry) |
| `queued` | User-submitted or deferred (`later`) queued item |
| `expired` | Unread pick closed automatically after its expiry date |
| `scrip-error` | Fatal error notice (at most one open per day, e.g. failed migration or all feeds failed) |
| `source-health` | Opened once when a source is auto-disabled after 5 consecutive failures |
| `add-link` | Triggers `on-add-link.yml` to ingest a URL or bare arXiv ID |
| `scrip-check` | Triggers `setup-check.yml` 10-point diagnostic |
| `scrip-check-result` | Diagnostic report issue created by `workflow_dispatch` |
| `scrip-setup` | Triggers `on-setup.yml` fresh-repo onboarding |
| `scrip-setup-failed` | Applied when onboarding payload validation or settings commit fails |
| `scrip-setup-nopicks` | Applied when onboarding saved settings but the first daily run failed or opened 0 picks |
| `scrip-update` | Single open update notification issue managed by `update-check.yml` |

## Dynamic Labels
`track:<id>` (`track:ai-ml`, `track:finance`), `region:<r>` (`region:india`, `region:global` — finance only), `lane:<name>`, `kind:<name>`, and `topic:<slug>`.
