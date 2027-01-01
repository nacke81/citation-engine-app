# Plan 2027-01-01: the 403 keep-rule must keep the LIVE Localstar page (t_d9f01e00, round 2)

Latest lesson read: docs/lessons/2026-12-30-wait-on-every-error-that-means-busy.md (name every variant of the harmless case, not the one you saw; here: test against the live capture shape, not only the redacted fixture). Earlier plan: plans/2026-12-30-recheck-403-fail-closed.md.

## Why
Nate round 1: the live Chrome capture (403) carries a Turnstile api.js script inside the contact form and Google's hidden recaptcha/api2/aframe iframe. captcha_widget() says True, so the real listing reads unreadable. The fixture had neither, so the test passed on a shape that is not live.

## Fix (job/recheck.py, captcha_widget only), decisions fixed by Nate
- Inside a `<form>...</form>`: ignore Turnstile only: a `cf-turnstile` element tag and a script tag whose src is challenges.cloudflare.com/turnstile/v0/api.js. Outside a form both count. Any other challenges.cloudflare.com reference and /cdn-cgi/challenge-platform count everywhere.
- Ignore an iframe whose src is google.com/recaptcha/api2/aframe or /enterprise/aframe. Every other recaptcha marker counts.
- Fail closed on tricks: an ignored tag is removed only if the tag, with its ignored src removed, carries no other captcha marker. An unclosed form is not a form.

## Tests
- Fixture: add the script (inside the form, before the div) and the aframe iframe (end of body). captcha_widget(fixture) is False; Localstar 403 still `match via chrome`.
- Negatives, not kept: api.js script outside a form; recaptcha/api2/anchor iframe; aframe iframe plus g-recaptcha div; /cdn-cgi/challenge-platform inside a form.
- Probe on the live capture: False.
- Re-run attack 5, mutants M1 M2 M6 M8 M10 M13 M14, full regression. Merge origin/main first (done, no force push).
