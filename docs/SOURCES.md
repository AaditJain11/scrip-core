# Sources & Live Verification

Every bundled RSS/Atom source in `scrip/presets/` is verified live before being enabled (T15). Feed URLs are discovered strictly from HTML `<link rel="alternate">` tags — never guessed.

## AI & Machine Learning Preset Sources (`ai-ml/default`)
Verified live via `.github/workflows/verify-ai-ml-sources.yml` (`python -m scrip.verify_sources`):

**Enabled (8 PASS):**
- `bair-blog` — BAIR Blog (`https://bair.berkeley.edu/blog/feed.xml`)
- `the-gradient` — The Gradient (`https://thegradient.pub/rss/`)
- `lil-log` — Lil'Log (`https://lilianweng.github.io/index.xml`)
- `ahead-of-ai` — Ahead of AI (`https://magazine.sebastianraschka.com/feed`)
- `jay-alammar` — Jay Alammar (`https://jalammar.github.io/feed.xml`)
- `chip-huyen` — Chip Huyen (`https://huyenchip.com/feed.xml`)
- `eugene-yan` — Eugene Yan (`https://eugeneyan.com/rss/`)
- `simon-willison` — Simon Willison (`https://simonwillison.net/atom/everything/`)

*Note:* Most of these blogs publish infrequently, so the AI/ML track leans on arXiv (`cs.LG`, `stat.ML`, `cs.AI`, `cs.CL`, `cs.CV`, `cs.NE`), scored locally with BM25 top-20 per track (zero extra LLM calls).

**Excluded (4 FAIL — remain `enabled: false` in `candidates.yaml`):**
- `huggingface-blog`: thin excerpts (median 0 chars < 80)
- `google-research-blog`: no RSS/Atom `<link rel="alternate">` declared
- `google-deepmind-blog`: no RSS/Atom `<link rel="alternate">` declared
- `import-ai`: homepage returned HTTP 403

## Auto-Disable & Recovery
`scrip/source_health.py` tracks consecutive failures in `source_state.json`. After 5 consecutive daily failures, a source is auto-disabled and a single `source-health` issue is opened; weekly `scrip.index` probes auto-disabled sources and re-enables them when they recover.
