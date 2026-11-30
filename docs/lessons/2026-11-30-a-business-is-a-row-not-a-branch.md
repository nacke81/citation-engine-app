# Lesson: a business is a row, not a branch (t_ee130758, CE v3 slice 1)

NM ran on its own writer (`nm_transitions.py`) because a row id started `nm-`. That one prefix test was copied to 15 places in 5 files, and the DB hard-coded the pair `('SCC','NM')` in three CHECKs and a view. The second writer skipped the Directory database, so NM rows were live in the queue file and absent from the ledger (the Spike found 0 proven NM rows). A third business would have needed code, a migration and a second writer.

Rules:
- One writer per kind of move. A second writer for one business copies the first writer's rules and then drifts (lesson 2026-10-28). Remove it; give the one writer the difference as data.
- Every per-business rule is a key on the business's intake file (`config/businesses/<code>.json`): queue file, row prefix, Nate release, extra state, note required, portal client. Code reads the key; it never names a business. The row's business comes from its declared prefix, with one default business.
- A list of businesses in the database is a table with a foreign key, never a CHECK. The migration seeds only the businesses that already have rows, so the old rows keep a parent; every other business arrives as a row from its intake file. The test for "0 migrations name it" scans the migration files for the made-up name and has a planted control that must be caught.
- Replay the real migrations on a real Postgres in CI (a service container), starting from the shape prod has today, with rows already in the tables. Check: existing rows byte-equal by hash, the made-up business refused before its row and accepted after it, the view keeps its columns in order, a second apply is a no-op, the rollback refuses while another business has rows. A fake that returns what the code expects cannot show a constraint.
- A fake database in a unit test must enforce the same key the real one will. Otherwise "business is data" passes in the test and fails with a 409 in prod.
- A negative control for a data row is refused BEFORE any write: no database call, no queue file, no queue row. Assert all three, not only the exception.
- A repo-wide count of banned names counts every file, including plans, lessons and tests. Spell the names from pieces in any new file, and tighten the gate to the new target (0), with a planted-hit control.
- The migration reaches prod only after the PR is merged and accepted. The Spike wrote prod rows first; this slice does not. Rollback is a file in the same PR, tested.
- When a tenant has no portal client, a path that needs one (a Your turn row) is refused up front with a clear message. A missing client id is not an error to find at write time.
- Moving a business onto the shared writer makes the shared rules apply to it: a live move now needs complete Proof for NM too. Tests that moved NM rows live without Proof were testing the old gap; they now pass a Proof.
