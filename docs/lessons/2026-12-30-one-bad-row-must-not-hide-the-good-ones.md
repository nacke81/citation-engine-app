# One bad row must not hide the good ones

What happened: the due-rows reader (PR 185) read every row inside one loop with no guard. QA found that one row with a junk history, a 5,000 char note, a lone surrogate, an invisible character or a pasted newline made the whole card fail or file wrong. Nothing was due yet, so nothing was lost, but the first due row would have been the test.

Rule: a reader of many rows isolates each row. A row it cannot read is named in the output (`unreadable row`), never dropped and never allowed to stop its neighbours. Text that goes into one command line is cleaned, one line per field and capped, before it is built into the argument.

How to test it: feed the real reader a row built to raise (a dict subclass whose `get` raises) and assert the good rows beside it still file a card. Use the real launcher shape for pipes (a child that leaves a grandchild holding stdout) and assert the step returns inside timeout + 5 s. Mutants: drop the row try, drop the note cap, put capture_output back, drop the id dedupe; each goes red.

Also learned: an id and a date joined with `|` can collide with another pair. Hash a JSON list, not a joined string.
