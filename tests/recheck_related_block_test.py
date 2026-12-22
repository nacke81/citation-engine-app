"""The listing's own block stops at a "More Agencies Like <name>" section (t_e4c64ce2). Run: python tests/recheck_related_block_test.py (CI). Offline, pure."""
import os, sys
os.environ["CE_DIRECTORIES_WRITE"] = "0"
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
sys.path.insert(0, os.path.join(HERE, "..", "job"))
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")
import recheck as R
import fixlist as F
ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f"  [{d}]" if d else ""), flush=True)

NM = {"name": "Birch Media", "address": "Testville, TN 39999", "phone": "(615) 555-0111", "street_if_required": "200 Sample Road"}   # street-optional (NM R1)
SCC = {"name": "Alder Care Consulting & Solutions", "address": "100 Example Drive, Exampleton, KY 40000", "phone": "(502) 555-0101"}
def rel(name): return ["More Agencies Like " + name, "Rival Agency", "Memphis, Tennessee", "Another Co", "Nashville, TN 37203"]
def page(*lines): return "\n".join(["Home", "Agencies"] + list(lines))

t = page("Birch Media", "Testville, Tennessee 39999", *rel("Birch Media"))
c = R.compare(t, NM)
check("R1 related block with another city is not a mismatch (street-optional canonical)", c["verdict"] != "mismatch" and not c["wrong"], c)
check("R1b the block ends before the heading", not any("Memphis" in l or "Rival" in l for l in R.read_block(t, NM)), R.read_block(t, NM))
c = R.compare(page("Birch Media", "200 Sample Road, Testville, Tennessee 39999", *rel("Birch Media")), NM)
check("R2 own inline street + city, then related block: no city mismatch", not [w for w in c["wrong"] if w[0] == "city"], c)
c = R.compare(page("Birch Media", "Testville, Tennessee 39999", *(rel("Birch Media")[:2] + ["1 Other Street", "Memphis, Tennessee 38103"])), NM)
check("R3 related block with its own street + zip: not a mismatch", c["verdict"] != "mismatch" and not c["wrong"], c)
c = R.compare(page("Birch Media", "Nashville, Tennessee 37203", *rel("Birch Media")), NM)
check("R4 control: the listing's OWN wrong city is still a mismatch", c["verdict"] == "mismatch" and any(w[0] == "city" for w in c["wrong"]), c)
c = R.compare(page("Birch Media", "About text", *rel("Birch Media")), NM)
check("R5 control: own city absent, related city present -> never match, never mismatch", c["verdict"] not in ("match", "mismatch"), c)
a = R.compare(page("Alder Care Consulting & Solutions", "100 Example Drive", "Exampleton, Kentucky 40000"), SCC)
b = R.compare(page("Alder Care Consulting & Solutions", "100 Example Drive", "Exampleton, Kentucky 40000", *rel("Alder Care Consulting & Solutions")), SCC)
check("R6 street-required canonical: verdict unchanged by a related block", (a["verdict"], a["wrong"], a["gaps"]) == (b["verdict"], b["wrong"], b["gaps"]), (a, b))
for heading in ("More Companies Similar to Birch Media", "More Agencies like Birch Media", "More Agencies Like Birch Media"):
    check("R7 heading stops the block: " + heading, bool(F.STOP_RE.match(heading)))
for line in ("More information", "Moreland Drive", "Moreno Valley, CA", "More reviews", "More Street, Testville, TN 39999"):
    check("R8 not a stop line: " + line, not F.STOP_RE.match(line))
print("%d/%d passed" % (sum(ok), len(ok))); sys.exit(0 if all(ok) else 1)
