# Plan: the 403 keep-rule fails closed (t_d9f01e00)

Latest lesson read first: docs/lessons/2026-12-30-wait-on-every-error-that-means-busy.md (a retry list must cover the cases it did not name; same shape here: a block list that only names known walls lets unknown walls through).

## Defect
PR 187 `rendered_listing_403()` keeps a Chrome 403 page when it has 200+ chars, no WALL_RE / CF_WALL_RE text in the first 4000 chars, and our read_block. Unknown wall wording ("Pardon our interruption", "Forbidden", a bare captcha widget) over our full NAP reads `match`. QA t_9628b4b6 attack 5: 22 of 26 match at fa353dc, 0 of 26 on base.

## Fix (job/recheck.py only)
- `WALL_403_RE`: broader wall list, used ONLY by `rendered_listing_403`. All phrases in the card, case-insensitive, scanned over the WHOLE text (no 4000 window). Existing WALL_RE and CF_WALL_RE are still checked, also over the whole text.
- `CAPTCHA_HTML_RE`: hcaptcha, challenges.cloudflare.com, cf-turnstile, recaptcha, g-recaptcha, px-captcha, /cdn-cgi/challenge-platform, searched in page.html (case-insensitive).
- Allow-rule order: canonical, status 403, no err, 200+ chars, no wall text, no captcha widget, read_block on VISIBLE text.
- Not touched: WALL_RE, CF_WALL_RE, walled(), wall_reason(), non-403 statuses, mask rules.
- The Localstar fixture must still read match through the 403 path. If a marker hits it, narrow the marker.

## Tests (tests/recheck_403_closed_test.py, added to CI)
- Every phrase, served 403 in real Chromium with our full placeholder NAP, plain = 200 shell: not match. Three captcha widgets the same.
- Same pages served 200: verdict pinned to what main gives (recorded by running the same case on main, written in the test as the expected value).
- Floor 199 not kept / 200 kept; page.err; hidden-only NAP (display:none, script JSON, input value); wall phrase after char 4000.
- Reveal wait with nothing masked: no extra waits (fake page counts waits).
- Mutants M1, M2 (scan window), M6, M8, M10 reloaded from source, must go red by behaviour.
- Localstar fixture through the 403 path still match.
- Regression: all recheck_*, recheck_test, batch14, walls_test, leak_check.
