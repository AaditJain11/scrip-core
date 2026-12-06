# Part 3 Report — M4 Preparation (Docs, Usability Protocol & Owner Checklist)

## Summary
Updated READMEs across `scrip-core`, `scrip-template`, and `scrip-web` for multi-track Scrip, added `docs/USABILITY.md` to `scrip-web` (T25), and added `docs/OWNER-CHECKLIST.md` to `scrip-core` (T26). Did **not** tag `v1.3.0` (T24).

## README Corrections Verified Against Code
- **`scrip-core/README.md`:** Replaced finance-only framing and `@v1.0.0` install snippet with `@v1.2.3`, added `scrip/tracks/{finance,ai-ml}.yaml`, `scrip/presets/ai-ml/{default,research-only}.yaml`, the 8 live-verified AI/ML feeds (noting low blog frequency and arXiv BM25 reliance), `/split`, `scrip.verify_sources`, 15 required labels (`scrip-setup-nopicks`), 20 contracts, and the 3 onboarding outcomes (`success`, `nopicks`, `failed`). Preserved verbatim privacy copy.
- **`scrip-template/README.md`:** Replaced "5-step setup wizard", "Wait 2–3 minutes", and `v: 1`-only manual snippet with the 6-step wizard, "about 3 to 5 minutes", `v: 2` manual payload (noting `v: 1` compatibility), `/split`, track-aware `/source add`, the 8 verified AI/ML feeds + arXiv note, and the 3 onboarding outcomes. Preserved verbatim privacy copy.
- **`scrip-web/README.md`:** Removed hardcoded personal repo reference (`AaditJain11/Scrip`) in favor of `yourname/scrip`, replaced 5-step wizard checklist with 6-step multi-track wizard + `v: 2` payload + 3 onboarding outcomes + Track UI, updated test count to 60 tests against 20 contracts, and linked `docs/USABILITY.md`. Preserved verbatim privacy copy.

## Files Added / Changed
- `scrip-core`: `README.md`, `docs/OWNER-CHECKLIST.md`, `reports/M4-part3-report.md`
- `scrip-template`: `README.md` (single-commit repo pinned to `v1.2.3`)
- `scrip-web`: `README.md`, `docs/USABILITY.md`

## Verification
- `scrip-core` tests (`SCRIP_RUN_E2E=1`): **178 passed, 0 failed**; privacy scan **PASS**.
- `scrip-template` tests: **9 passed, 0 failed**.
- `scrip-web` tests: **60 passed, 0 failed**; `fixtures-privacy.test.js` & `security.test.js` **PASS**.
- Zero occurrences of the rejected alternate name across all three repos.
- Tag `v1.3.0` NOT created (per T24).
