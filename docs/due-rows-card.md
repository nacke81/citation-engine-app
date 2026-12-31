# Due-rows card

A parked (`needs-human`) queue row can carry `recheck_due`. Before this page's code, nothing read that date for a parked row: batch recheck never selects `needs-human`, and `workable.py` only prints the column. `job/due_rows.py` reads it.

## What opens the card

- Where: the existing 11:00 and 23:00 postcards run (`job/postcard_step.py main`) and the weekly run (`job/run.py`). No new scheduled task, no new cron.
- What: for each business with a `due_rows_card` key in `config/businesses/<biz>.json`, the `needs-human` rows whose `recheck_due` is today or earlier. One card per business, on board `citations`, assignee and title prefix from that key.
- Not listed: a row in any other state (batch recheck owns it), a hard-block STOPPED row, a row dated in the future.
- A `recheck_due` that is not a real `YYYY-MM-DD` date counts as due and the card says MALFORMED.
- The idempotency key is `due-rows:<biz>:<digest>`. The digest is the first 12 hex characters of the sha256 of the sorted `<row id>|<recheck_due>` lines of the due rows. The same set of due rows is the same key on any day and any run, so the second run of a day, and every run while nobody has worked the rows, files nothing new. A new card appears only when the set changes: another row comes due, or a worked row got a new date and that date has passed.
- Title: `<prefix><BIZ> due rows <today>: <n> parked rows are due for a recheck`.
- Body: per row its id, Directory, due date, reason code, evidence URL and the full text of its last history note (that note is the rule for the date). Email addresses in a note are replaced by `[email removed]`. Then the rules block below.
- `CE_NO_CARDS=1` files nothing. A failure to file logs one line and never fails the host run. A missing or unreadable queue file files nothing and logs one line.
- Reads the queue file only. It never reads a Directory, a mailbox or the portal and never writes the queue.

## Config

```
"due_rows_card": {"assignee": "<hermes profile>", "title_prefix": "<text or empty>", "initial_status": "blocked"}
```

NM and SCC: assignee `citation-submitter`, empty prefix, no `initial_status` (SCC citation rows are live work again since the pause was lifted on 2026-12-30). A business with no key files no card and logs one line.

## The pause switch

To pause a business's due-row cards, set `"initial_status": "blocked"` in its `due_rows_card` (and, if wanted, a different assignee and a title prefix such as `PAUSED (<BIZ> pause): `). The card is then created blocked (`--initial-status blocked`), its body starts with `Created blocked: <BIZ> delivery is paused. Nate rules on each row; no worker runs this card until then.`, and no worker spawns on it. The only allowed values are `"blocked"` or no key at all; `businesses.validate_intake` refuses anything else. Remove the key when the pause ends.

## Rules block (every due-rows card carries these lines, numbered)

RULES-BEGIN
Backup the queue file first (a dated copy next to it).
Write only through transitions.py and recheck.py, with an explicit --row and a dry run first.
Every row leaves with a new recheck_due date and a rule for that date, or a state change with its reason.
A read that found nothing needs a positive control (the same read on a page that must show a hit) before it counts.
No paid step, no CapSolver solve, no vendor contact, no client contact.
End in review: kanban_request_review, reviewer {REVIEWER}.
RULES-END

`tests/due_rows_test.py` keeps this block equal to `due_rows.RULES`.

## The undated list is a report, not an order

Parked rows with no `recheck_due` are printed in the weekly run's output (`DUE ROWS <biz>: N parked rows have no recheck_due`) and written to `due-rows-undated.json` under the logs directory (`CE_LOGS`, default `%LOCALAPPDATA%/citation-engine/logs`). No card is filed for them. Many are parked on purpose (paid tier, a client step, a captcha wall); the list tells a person which parked rows have no date, and nothing more. Dry read by hand: `python job/due_rows.py` (files no card; add `--cards` to file).
