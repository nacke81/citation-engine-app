# A flag about a phone line belongs to the business that owns the line (t_c64b8525)

`phone_verify_requires_mobile` was a Directory-wide `true`. It was written for NM (Twilio VoIP line) and applied to SCC, whose number is a mobile, so a re-park of SCC alignable was rewritten to a self-serve id-check ask. Two more NM-shaped assumptions rode along: the sign-in step always told the agent to fill from the vault (SCC Alignable has no site password, so the fill fails on a page that is already signed in and reads as "sign-in will not complete"), and the repo seed playbook still held NM's sign-in steps while prod was SCC's v10, so a manual `set --file` would have reverted prod.

Rules:
- A fact about a phone line, an account or a login is a fact about one business. Store it per business in the data file (a list of business ids) and read it with the business as an argument. Never a branch on an id in code. Keep the old global value readable as a control: restoring it must turn the second business's test red.
- A sign-in step that always acts is wrong for any account that may already be signed in. Check the session first and skip the action when it passes. Grade it on the rendered prompt for a request of the second business, not on the constant.
- A seed file in the repo that can overwrite prod must equal prod. After any prod playbook change, copy the prod version (`playbook.py show`) back into the seed and pin it with a test.
- `stage --name signed_in` closes the request as failed when the page reads signed out or shows a CAPTCHA (`_preflight`). Running it first is safe only when the browser is expected to be on a signed-in session. A non-closing probe would be the safer follow-up for businesses whose runs start signed out.
