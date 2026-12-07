# Command Reference (Single Source of Truth)

Every command is **owner-only** (non-owner and bot comments are ignored) and parsed in `scrip/notes.py`.

## Pick Issue Shortcuts (Open Pick Issues Only)

### `skip`
- **Where:** Any open `pick` issue.
- **Effect:** Marks the item skipped in `seen.json`, updates `stats.json`, and closes the issue without saving a note.

### `later`
- **Where:** Any open `pick` issue.
- **Effect:** Moves the item to `queue.json` so it can resurface on a later day and closes the issue.

### `no gaps`
- **Where:** Any open `pick` issue.
- **Effect:** Marks the item read, saves a note with `understood_empty: true`, and closes the issue.

## Slash Commands (Any `scrip` Issue)

### `/resolve`
- **Grammar:** `/resolve t_<n>`
- **Effect:** Marks curiosity thread `t_<n>` as `addressed`.
- **Example:** `/resolve t_3`

### `/drop`
- **Grammar:** `/drop t_<n>`
- **Effect:** Marks curiosity thread `t_<n>` as `dropped`.
- **Example:** `/drop t_2`

### `/boost`
- **Grammar:** `/boost t_<n>`
- **Effect:** Boosts curiosity thread `t_<n>` for higher priority in tomorrow's thread lane.
- **Example:** `/boost t_1`

### `/promote`
- **Grammar:** `/promote <item_id> [deep]`
- **Effect:** Promotes a queued item so it is selected on the next daily run (optionally forcing the `deep` slot).
- **Example:** `/promote arxiv:2612.01234 deep`

### `/unqueue`
- **Grammar:** `/unqueue <item_id>`
- **Effect:** Removes an item from `queue.json`.
- **Example:** `/unqueue arxiv:2612.01234`

### `/more`
- **Grammar:** `/more <topic>`
- **Effect:** Boosts `<topic>` in `steering.json` for 14 days (clears any active `/mute` on that topic).
- **Example:** `/more llm-foundations`

### `/mute`
- **Grammar:** `/mute <topic>`
- **Effect:** Mutes `<topic>` in `steering.json` for 14 days (clears any active `/more` on that topic).
- **Example:** `/mute commodities-energy`

### `/split`
- **Grammar:** `/split <track>=<pct> <track>=<pct>` (or shorthand `/split <track> <pct>` when two tracks are active).
- **Rules:** Percentages must be multiples of 10, each at least 10, summing to 100.
- **Reply:** `Track mix set to ai-ml 70% and finance 30%.`
- **Example:** `/split ai-ml 70`

### `/source add`
- **Grammar:** `/source add <https feed url> <track> <core|trusted|experimental> [india|global]`
- **Rules:** Runs SSRF checks and live RSS/Atom verification. Region is required for `finance` and forbidden for `ai-ml`. Cap 40 sources.
- **Example:** `/source add https://example.com/feed.xml ai-ml trusted`

### `/source drop`
- **Grammar:** `/source drop <source id>`
- **Effect:** Disables/removes the specified source in `sources.yaml`.
- **Example:** `/source drop bair-blog`

### `/source tier`
- **Grammar:** `/source tier <source id> <core|trusted|experimental>`
- **Effect:** Updates a source's trust tier in `sources.yaml`.
- **Example:** `/source tier the-gradient core`

### `/update`
- **Grammar:** `/update`
- **Where:** Valid **only** on an open issue labeled `scrip-update` containing a hidden `<!-- scrip:update {"version":"vX.Y.Z"} -->` block.
- **Effect:** Verifies the tag exists on `AaditJain11/scrip-core`, writes `SCRIP_VERSION` atomically, replies `Updating to <version>. Your next run will use it.`, and closes the issue.
