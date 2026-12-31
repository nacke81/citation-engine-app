# Plan: recheck Localstar reveal, round 2 (t_60bc57bc)

Latest lesson read first: docs/lessons/2026-12-30-a-timing-check-must-measure-from-the-start-it-had.md and my own docs/lessons/2026-12-30-a-reveal-click-is-not-a-reveal-read.md (round 1, which guessed the wait was the cause).

## Read A (diagnostic, signed out, dry run, queue copy, --save-pages outside the repo)
- Route that read the page: plain 200 first (masked phone), then the rendered Chrome route.
- REVEAL_JS clicked 2 elements (the span and its button). Two POSTs to /reveal/312370, both HTTP 200, each with the page `_token` (multipart), no cookie header, body `{"phone":{"text":...}}`. The rendered text then held the revealed phone (masks 7 -> 5, the rest are other listings' masks).
- So the click, token and cookie are fine; lead (a) double click is harmless here (both 200); the 1.5 s wait was not the cause either.
- Cause: the Chrome document status is HTTP 403 (full listing, no wall text). `get_page()` calls `walled()`, which treats any 403 as a wall, drops the rendered page and keeps the plain page with the mask. Replaying the saved Chrome page through compare() gives `match`.

## Fix
`rendered_listing_403(page, canonical)` in job/recheck.py: a rendered page with status 403 is usable when it has no wall text (WALL_RE, CF_WALL_RE), at least 200 characters of text, and carries the canonical business's own block (`read_block`). Only 403. 401, 429, 5xx and any wall text stay walls. `get_page()` uses it.
Kept: 6 s bounded reveal poll, masked prefix stays a gap, us-info, getlistedusa bare Show, +127****2550.

## Tests (tests/recheck_localstar_page_test.py, in CI)
Fixture tests/fixtures/recheck/localstar_saved.html = the saved real HTML, redacted to Alder Care Consulting, (270) 555-0142, fake token.
a match with phone read, b reveal fails -> nap-incomplete [phone], c wrong number -> mismatch, negatives (wall text, no block, 401/429/5xx, no canonical), mutants (403 page dropped again, any status usable, wall text ignored, wait cut to 1.5 s). Real Chromium layer serves the saved page as HTTP 403.
Red on 6c6ee01, green on the head.

## Read B
One final signed-out dry run on a queue copy with the fixed head. No --write.
