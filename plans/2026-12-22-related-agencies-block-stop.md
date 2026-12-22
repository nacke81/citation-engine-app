# Plan: the listing block stops at a "More Agencies Like <name>" section (t_e4c64ce2)

Cites lesson `docs/lessons/2026-12-11-a-test-that-makes-temp-dirs-must-own-their-removal.md`: the new test is offline, pure (`compare` on text), makes no temp dirs, no prod DB, no live queue, no live Directory read.

## Problem
Evidence: `Projects/citation-engine-v3/build/evidence/2027-01-nm-supply-wave.md` row designrush.com: verdict `mismatch city Memphis`, but "Memphis, Tennessee" appears only in the "More Agencies Like Nacke Media" block (another agency). The page's own address is correct.

Reproduced offline (scratch, before any edit). NM canonical = `address: "Testville, TN 39999"` + `street_if_required` (street-optional R1 record). Page text `Birch Media / Testville, Tennessee 39999 / More Agencies Like Birch Media / Rival Agency / Memphis, Tennessee` -> `mismatch [('city','Memphis, Tennessee')]`.

Cause: `recheck.read_block` ends the listing's own lines at `fixlist.STOP_RE`. STOP_RE knows `similar `, `related`, `more from`, `you might also like`, but not "More <things> Like <name>". The block therefore runs into the related-agencies block, and `street_optional_locality` reads any short "City, State" line in the block that is not the canonical city as a wrong city.

## Change
1. `job/fixlist.py` `STOP_RE`: add one alternative `more\s+(?:[\w&-]+\s+){0,3}?(?:like|similar)\b`, a neighbour-section heading ("More Agencies Like X", "More Companies Similar to X"). No Directory or biz branch; same code for SCC and NM. "more from" stays as is.
2. No change to `street_optional_locality`, `compare`, or canonical data.

## Tests (tests/recheck_related_block_test.py, new CI step)
Offline, `R.compare` / `R.read_block`:
- R1 NM street-optional canonical, own city line then related block carrying Memphis -> not mismatch; block excludes the related lines.
- R2 same with own inline street + city.
- R3 related block carrying another city AND its own street -> not mismatch.
- R4 control: the listing's OWN wrong city (before the heading) is still `mismatch` (the fix must not hide real mismatches).
- R5 control: related heading with a wrong city but own city absent -> no match is claimed (verdict nap-incomplete, never match).
- R6 SCC-shaped canonical (street required) with related block -> unchanged verdict.
- R7 STOP_RE does not stop on lines such as "More information", "Moreland Drive", "Moreno Valley, CA".
Run first to see R1-R3 fail without the change (mutant check), then pass.

## Verify
New test, plus `recheck_test`, `spike_nm_test`, `listing_test`, `recheck_signedout_test`, `golden.py`, fixlist-related tests; py_compile.

## Out of scope
designrush shows no phone at all, so the row still cannot reach `proof_nap_match` (nap-never ruling 11/24). This fixes the false city read only.
