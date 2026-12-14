# Slice 2: each rule has a test that goes red when the rule is removed

Produced by applying ONE mutation at a time to the branch head, running tests/category_fit_test.py, tests/business_data_test.py, tests/buildrows_test.py and tests/reason_code_test.py, and restoring the file. "RED in" lists the test file and how many checks failed (crash = the test errored out, also red). Every mutation was caught.

```
M1 unknown fit counts as a fit (default grants permission) => RED in: {'category_fit': 10, 'business_data': 2}
       category_fit | FAIL F1 the table: any / own category / other category / empty list / no key / string / junk any / junk entry 
       category_fit | FAIL F1 UNKNOWN IS NOT A FIT: every unknown verdict is no-fit with the code fit-unknown (the default is the re
       category_fit | FAIL F1 an empty table fits nothing for anyone
       business_data | FAIL G2 category: a Directory outside the made-up business's category (bakery) is refused with off-category, b
       business_data | FAIL G2 category: a Directory with NO fit data is refused with fit-unknown (unknown is not a fit), before any 
M2 transitions.create_row stops asking => RED in: {'category_fit': 2, 'business_data': 2}
       category_fit | FAIL F2 create_row: a senior-care Directory is refused for the agency business with off-category, queue bytes 
       category_fit | FAIL F2 create_row: a Directory with no fit data is refused with fit-unknown, nothing written  [False]
       business_data | FAIL G2 category: a Directory outside the made-up business's category (bakery) is refused with off-category, b
       business_data | FAIL G2 category: a Directory with NO fit data is refused with fit-unknown (unknown is not a fit), before any 
M3 the rejected -> queued re-create stops asking => RED in: {'category_fit': 1}
       category_fit | FAIL F2 re-create (rejected -> queued): an off-category Directory cannot go back into the queue; the file is b
M4 queue_list stops asking => RED in: {'category_fit': 1}
       category_fit | FAIL F2 queue_list: the 8 agency Directories for SCC: 0 added, all 8 skipped with off-category  [[]]
M5 buildrows stops asking => RED in: {'category_fit': 2, 'buildrows': 7}
       category_fit | FAIL F2 buildrows (SCC): only the general Directory gets a row; the agency, the clinician and the unknown one 
       category_fit | FAIL F2 buildrows (agency business) control: the agency Directory gets a row too; clinician and unknown still 
       buildrows | FAIL B1 every build-eligible seed Directory has exactly one row, except found-correct  [(106, 106)]
       buildrows | FAIL B1 slice 2: exactly 11 eligible Catalog Directories are off-category for SCC (clinicians, home-service pr
       buildrows | FAIL B1 report adds up to 160 (86 v1 + 22 promoted hunt + 52 catalog-only + caring.com excluded (t_e20d28d9)) 
M6 create_discovery stops asking => RED in: {'category_fit': 1}
       category_fit | FAIL F2 create_discovery: with no fit data every Directory is skipped: 0 fetches, 0 create rows
M7 the sweep parks nothing => RED in: {'category_fit': 4}
       category_fit | FAIL F4 dry run: lists what it would park (5) and what it leaves (2), and writes nothing  [[('create-goodfirms
       category_fit | FAIL F4 write: the 4 queued rows and the needs-human row are parked (5), nothing failed  [[('create-goodfirms'
       category_fit | FAIL F4 each parked row is needs-human, its LAST history entry carries reason_code off-category and the data t
M8 the sweep also moves live and in-flight rows => RED in: {'category_fit': 5}
       category_fit | FAIL F4 dry run: lists what it would park (5) and what it leaves (2), and writes nothing  [[('create-goodfirms
       category_fit | FAIL F4 write: the 4 queued rows and the needs-human row are parked (5), nothing failed  [[('create-goodfirms'
       category_fit | FAIL F4 live, submitted, rejected and the fitting queued row are byte-identical (never touched)
M9 the category is read from the default business, not the named one => RED in: {'category_fit': 2, 'business_data': 'crash'}
       category_fit | FAIL F1 the table: any / own category / other category / empty list / no key / string / junk any / junk entry 
       category_fit | FAIL F1 the verdict carries the data that decided it (the Directory's own category list and basis)
       business_data | transitions.TransitionRefused: off-category: bakers-example.com is not a fit for ZZT (bakers-example.com takes
M10 a junk `any` value counts as any-business => RED in: {'category_fit': 2}
       category_fit | FAIL F1 the table: any / own category / other category / empty list / no key / string / junk any / junk entry 
       category_fit | FAIL F1 UNKNOWN IS NOT A FIT: every unknown verdict is no-fit with the code fit-unknown (the default is the re
M11 a business with no category fits everything => RED in: {'category_fit': 1}
       category_fit | FAIL F1 a business with no category fits NOTHING, not even an any-business Directory (a missing key is not 'ev
M12 the library takes no business (buildrows defaults to the first business) => RED in: {'category_fit': 1}
       category_fit | FAIL F2 buildrows: the business is REQUIRED (no default business in the library)
M13 off-category dropped from the reason vocabulary => RED in: {'category_fit': 5, 'reason_code': 2}
       category_fit | FAIL F4 dry run: lists what it would park (5) and what it leaves (2), and writes nothing  [[('create-goodfirms
       category_fit | FAIL F4 write: the 4 queued rows and the needs-human row are parked (5), nothing failed  [[('create-goodfirms'
       category_fit | FAIL F4 each parked row is needs-human, its LAST history entry carries reason_code off-category and the data t
       reason_code | FAIL R7 every page code is either stored or derived-only (the two lists cannot drift)  [{'off-category', 'no_r
       reason_code | FAILED (18/19)
M15 the data says goodfirms.co takes any business (data edit, no code) => RED in: {'category_fit': 7}
       category_fit | FAIL F2 queue_list: the 8 agency Directories for SCC: 0 added, all 8 skipped with off-category  [[]]
       category_fit | FAIL F2 buildrows (SCC): only the general Directory gets a row; the agency, the clinician and the unknown one 
       category_fit | FAIL F3 the 8 agency Directories queued for SCC on 11/15: refused for SCC (off-category), each by its own data
M14 a missing fit file counts as everything fits => RED in: {'category_fit': 1}
       category_fit | FAIL F1 load_fit: a missing file is an EMPTY table (fail closed); the repo file loads; EXTRA files layer on to
```
