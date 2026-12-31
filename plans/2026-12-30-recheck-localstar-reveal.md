# Plan: recheck reads a phone hidden behind Localstar's "Show phone" (t_60bc57bc)

Latest lesson read: docs/lessons/2026-12-30-one-bad-row-must-not-hide-the-good-ones.md (a reader names what it could not read and never turns it into a verdict). Applied here: a masked phone whose reveal fails stays a named gap (`nap-incomplete`, gaps `[phone]`), never a match and never a mismatch.

Scope: the Nate decisions on the card. The fix is the reveal wait, not the mask regex. A masked prefix with no trailing digits (`(270) 8` + bullets) never counts as a match.

Verify first (no assumptions):
1. Does `MASKED_NUM_RE` read `(270) 8` + bullets? Probe it. Expected: no match, so the phone is a gap, which is the wanted fail-safe.
2. The click: `REVEAL_JS` text filter matches "Show phone" (re) so the click fires; the wait after it is a flat 1,500 ms. Localstar's reveal is a POST, so a slower answer than 1,500 ms is read as still masked. Test with a route that answers after 2,500 ms.

Build (job/recheck.py only):
1. After a click, wait the old 1,500 ms, then, while the body text still holds a masked run (2+ stars or bullets) that it held before the click, poll 500 ms steps until it is gone or 6,000 ms total have passed. Bounded by a step count, so a fake page with a no-op wait ends at once.
2. Nothing else changes: us-info, getlistedusa bare Show, `+127****2550` match keep their paths.

Tests: `tests/recheck_reveal_test.py`, added to CI after recheck_phone_test.
- Fixtures `tests/fixtures/recheck/localstar.html` (static page, masked phone, Show phone button whose script POSTs `/reveal/312370` with `data-token`) and `localstar_reveal.json`.
- Real Playwright with `page.route` mocks (skips with a printed note when no Chromium; CI has none, so the same cases also run on a fake page with a simulated clock that answers after 2,500 ms).
- (a) reveal -> match, phone 2708412550. (b) reveal 403 -> nap-incomplete, gaps [phone]. (c) revealed wrong number -> mismatch. (d) masked prefix text alone is never a match.
- Red on d019a0f, green on head. Mutants: wait loop removed; masked-prefix-as-match variant of the regex.

Proof: one dry-run read of `create-localstar` against a COPY of the queue. No `--write`.
