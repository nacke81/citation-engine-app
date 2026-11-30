# Lesson: unknown cost is not free (t_c2310ea2)

The Spike QA (t_97a1ff06) showed a fence that checked the label the builder had just written. `buildrows.make_row` wrote `free` for every Directory the Catalog did not mark paid, and `submit_row` passed any cost starting with `free`. A Directory with no price anywhere (localsolution.com, pages24.com) was labelled free, then passed as free. The fence could never refuse what the builder had already approved.

Rules:
- A guard must read a different source than the thing it guards. The fence reads the label; the label may only be `free` when the Catalog says `free`. Everything else (unknown, empty, null, a note, odd casing) is `unknown`, and `unknown` is refused with `cost_unknown`.
- A default that grants permission is a bug. The default for a missing fact is the refusing value.
- One helper maps a Catalog value to a label (`buildqueue.cost_label`). The builder, the row writer and the fence all use it, so a new caller cannot invent its own default.
- Test the table, not one case: free / Free / FREE / paid / unknown / empty / null / missing / junk through the real builder into the real fence, with a free control, then restore the old default and watch the test go red.
- When a label changes, relabel only rows not yet built. Live and submitted rows keep their label and state; list every row that would change before writing, back the file up under the card id, and keep the file's own format so the diff shows only the changed fields.
- A row that is a create must say so itself. `_kind_of` answered from the list a row sat in, so NM create rows in `fix_queue` were written to the ledger as `fix`. When a row carries its own `kind`, that beats the list it sits in. No branch on the business: the rule is in the row's data (lesson 2026-11-24, second business).
- The ledger vocabulary is not the queue vocabulary: `queue_kind` is fix|create, but `build_action` is new|claim|fix|existing. A create is `new` there. Read the check constraint before writing the card's word into a column.
- The Catalog holds `unknown` for most Directories (115 of 170 on 2026-11-30), so the relabel is large. That is the true state, not a regression.
