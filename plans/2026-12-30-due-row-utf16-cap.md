# Plan: due-row argv cap in UTF-16 units + header field cap (t_1c9a32fa, QA t_905f27af F7)

Latest lesson read: docs/lessons/2026-12-30-one-bad-row-must-not-hide-the-good-ones.md (text that goes into one command line is cleaned, one line per field and capped, before it is built into the argument). Applied here: the cap is measured in the unit CreateProcess counts (UTF-16), and the remaining free-text header fields get the same cap the note has.

Base: origin/main 81d4cb7.

Build (job/due_rows.py only):
1. `fits` = `len(subprocess.list2cmdline(a).encode("utf-16-le")) // 2 <= ARGV_CAP`. ARGV_CAP stays 24000, now UTF-16 units. Comment updated.
2. `_cap(s, n)` shared by the note (1,500) and a new HEADER_CAP = 300 for id, directory, recheck_due, reason_code, evidence_url, in the full row line and the short line. Digest key keeps the raw id and date.

Tests (tests/due_rows_harden_test.py, already in CI):
- U1 11 emoji rows (1,600 x U+1F600): argv under 24,000 UTF-16 units and the body says rows were listed without notes (shrunk).
- U2 key set unchanged for a normal due set (keys equal main 81d4cb7, pinned literal captured on 81d4cb7).
- N1 1,500-char note whole, 1,501 cut.
- A3 `default`, `engineer`, `citation-engineer` refused at intake.
- H3 a 40,000-char directory is cut, row id still named.
- Real CreateProcess probe (probe script outside the repo): no-op python child via exe=, 11 and 40 emoji rows, exit 0.

Mutants (each shown red): (a) fits back to code points, (b) NOTE_CAP off by one, (c) allowlist widened with the three names, (d) header cap removed.
