"""QA D2 wider grep (t_4cf96083): no literal business-code branch in job/. Run: python tests/biz_branch_grep_test.py (CI). No network.

The first slice-1 grep counted only the two row-test names. QA t_9bfea9a1 found the same mistake in other spellings: `{} if SCC else {"biz": "NM"}`,
`biz == "NM"`, `("SCC", "NM")` lists. This test counts EVERY quoted business code of the two original businesses in job/**/*.py (fixtures excluded: they hold test data).
Every hit must be on the ALLOWED list below, with its reason, at its exact line count. A new hit anywhere else fails; so does a reason that has gone stale (count too high).

A business is read from the row and its intake file (config/businesses/<code>.json), never from a branch on its code.
"""
import tmp_scope  # noqa: F401
import os, re, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, ".."))
CODE = re.compile("['\"](" + "N" + "M|S" + "CC)['\"]")   # spelled from pieces: this file adds no hit of its own
ALLOWED = {   # file -> (lines with a hit, reason)
    "job/portal.py": (2, "the portal client allow-list: the two external client ids are a security fence in code on purpose (any portal write is a Mike gate); adding a portal business is a reviewed code change by design"),
    "job/recheck.py": (1, "false positive: the US state table; the two letters are the state abbreviation for New Mexico, not a business"),
    "job/vault_item.py": (1, "real client organization names, banned from repo config files by tests/leak_check.py; spelled from pieces here for the two businesses that predate the `vault_org` intake key. Any other business MUST set `vault_org`; with none it has no organization and fails closed"),
    "job/verify_send.py": (2, "same as vault_item.py: the real organization and login of the two original businesses, banned from config by the leak check; any other business sets `vault_org` / `vault_login`, with neither it is not a tenant"),
}
SKIP = {"__pycache__", "fixtures"}
ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ((" [%s]" % d) if d else ""), flush=True)

def scan(root):
    out = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP]
        for f in files:
            if not f.endswith(".py"): continue
            p = os.path.join(d, f); rel = os.path.relpath(p, os.path.dirname(root)).replace(os.sep, "/")
            n = sum(1 for l in open(p, encoding="utf-8", errors="replace") if CODE.search(l))
            if n: out[rel] = n
    return out

hits = scan(os.path.join(ROOT, "job"))
extra = {f: n for f, n in hits.items() if f not in ALLOWED}
check("D2 grep: no literal business-code branch in job/ outside the allowed list (0 unlisted hits; %d files carry a listed exception)" % len(hits), extra == {}, str(extra))
check("D2 grep: every allowed exception is still there at the stated count (a stale reason fails)", all(hits.get(f) == n for f, (n, _r) in ALLOWED.items()), str({f: (hits.get(f), n) for f, (n, _r) in ALLOWED.items() if hits.get(f) != n}))
check("D2 grep: every exception carries a reason", all(len(r) > 40 for _n, r in ALLOWED.values()))
for f, (n, r) in sorted(ALLOWED.items()): print("  allowed %s x%d: %s" % (f, n, r))

# negative control: a planted branch in a copy of job/ is found
plant = tempfile.mkdtemp(); os.makedirs(os.path.join(plant, "job"))
open(os.path.join(plant, "job", "side.py"), "w").write("def f(biz):\n    return {} if biz == '" + "S" + "CC' else {'biz': '" + "N" + "M'}\n")
check("D2 grep negative control: the same scan finds a planted two-value branch", scan(os.path.join(plant, "job")) == {"job/side.py": 1}, str(scan(os.path.join(plant, "job"))))
print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
