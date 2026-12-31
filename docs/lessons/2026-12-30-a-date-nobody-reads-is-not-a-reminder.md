# A date nobody reads is not a reminder

What happened: parked rows carried `recheck_due`, and three readers existed (batch recheck, the submitter's workable list, the build queue's `not_due`), but none of them selected a `needs-human` row by that date. Seven rows sat past due on 2026-12-30 with no card, because the only reader was a person remembering to cut a dated card.

Rule: when a field holds a date that means "look at this again", name the one reader that acts on it, and test that reader on a fixture for every shape the field takes: due today, due earlier, in the future, missing, malformed, and a row in a state the other reader owns.

Two choices that held up:
- The card's idempotency key is a digest of the due set (`<row id>|<date>` lines, sorted), not the day. A key built on the day files a new card every day for a business whose rows are not worked (SCC under the pause). A key built on the set files one card per state of the queue, and a re-dated row changes the set.
- A malformed date is due and is named in the card. A reader that skips a date it cannot parse hides the very row that most needs a look (same rule as the 12/30 guard lesson: what the reader cannot place is reported, not skipped).

Also learned: the repo leak check hashes the review seat's profile name, so a config file cannot hold it. Config carries the alias `reviewer`; code assembles the literal. A test that drives a step through `postcard_step.main` must fence every path env var (queue, logs, portal env, Directory sink) before the first import, or the new step reads a live queue from a unit test.
