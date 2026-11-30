# Plan: Verify Now per tenant: flag per business, signed-in sign-in step, Alignable seed = prod v10 (t_c64b8525)

Cites lesson `docs/lessons/2026-11-25-a-form-url-is-not-a-listing-a-blind-read-is-not-a-verdict.md` (latest at start): a verdict is only valid when the read could have shown the fact. Here: an NM-only fact (Twilio VoIP line) was applied to a business whose line is a mobile, and a sign-in step was graded as failed on a page that was already signed in. Also applies `2026-11-24-a-second-business-must-not-borrow-the-first-ones-proof.md`: the per-business difference lives in data, never in a branch on the business id, and the test needs a control.

## Items
a. `config/directory_flags.json`: `phone_verify_requires_mobile` becomes a list of business ids for that Directory (`["NM"]` on alignable.com). `AL.requires_mobile(directory, client, path=None)` takes the business; a list flags only members; legacy `true` still means every business (that is the negative control: restoring it turns the SCC test red). No literal business id in job code. `transitions.record_transition` passes its `client`.
b. `verify_send.SIGN_IN_STEP` (sign-in path only; the signup path is unchanged): step 1 first runs `stage --name signed_in`; exit 0 means already signed in, SKIP the vault fill; only on exit 5 does the fill run. Graded on the rendered prompt (SCC / alignable.com shape), not the constant.
c. `config/playbooks/alignable.com.verify.json` replaced with prod v10 (read-only `playbook.py show`). A test pins the seed to validate and to carry exactly one send step, SCC placeholders only.

## Tests (tests/verify_now_engine_test.py, tests/verify_agent_test.py, tests/playbook_test.py)
- NM alignable sms/phone-call park -> id-check; SCC alignable same park -> stays sms, Verify Now row, allowlist add; control: unflagged directory unchanged; legacy `true` flags both.
- Rendered prompt contains `stage ... --name signed_in` before the vault fill and the skip wording.
- Seed file == v10 steps, one send step, validate_steps passes.
- Negative control run: restore `true` in the data file, SCC test red; restore fix, green.

## Not
No Directory traffic, no SMS/code request, no prod playbook write (read only), no client contact.

## Round 2 (review changes requested)
(b) fix: add read-only `verify_step.py probe --name session` (0 signed in only; 7 signed out; 8 unreadable; CAPTCHA closes as in preflight). SIGN_IN_STEP step 1 runs the probe; vault fill on non-zero. Tests: verify_evidence 13a-f, playbook 12b (SCC + NM cylex prompts, mutation). (a) and (c) unchanged.
