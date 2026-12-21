"""t_6e5dda96: a queue row's `directory` is a bare domain. Run: python tests/bare_directory_test.py (CI). No network, no prod DB, no live queue.

  B1 the rule: bare domains pass (plain, subdomain, hyphen, upper case as ensure_directory folds it); `x (y)`, spaces, scheme, path, port, empty, None, non-strings are refused.
  B2 read side: parse_rows / load_rows / all_rows / fit.sweep refuse a queue holding one bad row and NAME its id; a clean queue passes.
  B3 write side: buildrows.make_row/build_rows and create_discovery.merge_create_queue refuse a non-bare directory and leave the queue unchanged.
  B4 directories.ensure_directory is still strict (refuses `x (y)`, does not normalise it, makes 0 db calls).
"""
import os; os.environ["CE_DIRECTORIES_WRITE"] = "0"
import tmp_scope  # noqa: F401
import copy, io, json, contextlib, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, ".."))
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")
os.environ["CE_ACTIVITIES_WRITE"] = "0"
os.environ.pop("CE_RECORD_TRANSITIONS", None)
os.environ.pop("CE_DIRECTORY_FIT_EXTRA", None)
TMP = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(ROOT, "job"))
import urllib.request
def _no_net(*a, **k): raise AssertionError("network call attempted")
urllib.request.urlopen = _no_net
import buildqueue as Q
import buildrows as BR
import create_discovery as CD
import directories as D
import fit as FIT

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ((("  [%s]" % d) if d else "")), flush=True)
def raises(fn, *exc):
    try: fn()
    except exc or (Exception,) as e: return str(e) or type(e).__name__
    return False

# ---- B1 the rule ---------------------------------------------------------------------------------------------------------------------------
GOOD = ["yahoo.com", "local.yahoo.com", "my-site.co.uk", "A1.example", "Yahoo.COM", "n49.com"]
BAD = ["yahoo.com (local.yahoo.com)", "yahoo.com local.yahoo.com", "https://yahoo.com", "yahoo.com/biz", "yahoo.com:8080", "yahoo", "", "  ", None, 7, ["yahoo.com"],
       "yahoo.com,bing.com", "-yahoo.com", "yahoo..com", ".yahoo.com", "yahoo.com.", "yahoo.com (x)"]
check("B1 every bare domain passes", all(Q.is_bare_directory(g) for g in GOOD), [g for g in GOOD if not Q.is_bare_directory(g)])
check("B1 every non-bare string is refused", not any(Q.is_bare_directory(b) for b in BAD), [b for b in BAD if Q.is_bare_directory(b)])
msg = raises(lambda: Q.require_bare_directory("yahoo.com (local.yahoo.com)", "nm-fix-yahoo"), Q.QueueError)
check("B1 require_bare_directory names the row id and the value", bool(msg) and "nm-fix-yahoo" in msg and "yahoo.com (local.yahoo.com)" in msg, msg)
check("B1 require_bare_directory passes a bare domain (returns None)", Q.require_bare_directory("yahoo.com", "nm-fix-yahoo") is None)

# ---- B2 read side --------------------------------------------------------------------------------------------------------------------------
def row(rid, dirn, state="needs-human"):
    return {"id": rid, "directory": dirn, "state": state, "kind": "fix", "history": []}
CLEAN = {"fix_queue": [row("nm-fix-a", "a.example"), row("nm-fix-yahoo", "yahoo.com", "queued")]}
DIRTY = {"fix_queue": [row("nm-fix-a", "a.example"), row("nm-fix-yahoo", "yahoo.com (local.yahoo.com)")]}
check("B2 parse_rows passes a clean queue (2 rows)", len(Q.parse_rows(copy.deepcopy(CLEAN))) == 2)
m = raises(lambda: Q.parse_rows(copy.deepcopy(DIRTY)), Q.QueueError)
check("B2 parse_rows refuses the dirty queue and names nm-fix-yahoo", bool(m) and "nm-fix-yahoo" in m and "nm-fix-a" not in m, m)
for lst, name in (("create_rows", "create_rows"),):
    q = {"fix_queue": [], lst: [row("c-bad", "x.example (y)")]}
    m = raises(lambda: Q.parse_rows(q), Q.QueueError)
    check("B2 parse_rows covers %s" % name, bool(m) and "c-bad" in m, m)
qcq = {"fix_queue": [], "create_queue": {"rows": [row("cq-bad", "x.example (y)")]}}
m = raises(lambda: Q.all_rows(qcq), Q.QueueError)
check("B2 all_rows covers create_queue.rows", bool(m) and "cq-bad" in m, m)
P = os.path.join(TMP, "q.json"); json.dump(DIRTY, open(P, "w"))
m = raises(lambda: Q.load_rows(P), Q.QueueError)
check("B2 load_rows (file) refuses and names the row", bool(m) and "nm-fix-yahoo" in m, m)
before = open(P, "rb").read()
m = raises(lambda: FIT.sweep(P, "NM", data={"a.example": {"any": True, "basis": "t"}}, write=False), Q.QueueError)
check("B2 fit.sweep refuses the dirty queue naming the row, writes nothing", bool(m) and "nm-fix-yahoo" in m and open(P, "rb").read() == before, m)
P2 = os.path.join(TMP, "q2.json"); json.dump(CLEAN, open(P2, "w"))
res = FIT.sweep(P2, "NM", data={"a.example": {"any": True, "basis": "t"}, "yahoo.com": {"any": True, "basis": "t"}}, write=False)
check("B2 fit.sweep on the clean queue with fit data: 0 would-park", [r for r in res if r["action"].startswith("would park")] == [], res)

# ---- B3 write side -------------------------------------------------------------------------------------------------------------------------
dirrow = {"domain": "yahoo.com (local.yahoo.com)", "priority": 1, "da": 90, "cost": "free", "build_eligible": True}
m = raises(lambda: BR.make_row(dirrow, "create", "why", None, [], "2026-12-21", {}), Q.QueueError)
check("B3 buildrows.make_row refuses a non-bare domain", bool(m) and "yahoo.com (local.yahoo.com)" in m, m)
g = BR.make_row(dict(dirrow, domain="yahoo.com"), "create", "why", None, [], "2026-12-21", {})
check("B3 buildrows.make_row control: a bare domain builds a row", g["directory"] == "yahoo.com" and g["id"].endswith("yahoo"), g.get("id"))
base = {"create_queue": {"rows": []}, "fix_queue": []}
FD = {"x.example (y)": {"any": True, "basis": "t"}, "x.example": {"any": True, "basis": "t"}}
badrow = {"id": "create-x", "directory": "x.example (y)", "kind": "create", "state": "queued"}
snap = json.dumps(base, sort_keys=True)
b2 = copy.deepcopy(base)
with contextlib.redirect_stdout(io.StringIO()):
    m = raises(lambda: CD.merge_create_queue(b2, {}, [badrow], "2026-12-21", biz="NM", fit_data=FD), Q.QueueError)
check("B3 create_discovery.merge_create_queue refuses a non-bare row naming its id, nothing appended", bool(m) and "create-x" in m and b2["create_queue"]["rows"] == [], m)
with contextlib.redirect_stdout(io.StringIO()):
    q3 = CD.merge_create_queue(copy.deepcopy(base), {}, [dict(badrow, directory="x.example")], "2026-12-21", biz="NM", fit_data=FD)
check("B3 merge_create_queue control: a bare directory is appended", [r["directory"] for r in q3["create_queue"]["rows"]] == ["x.example"])
check("B3 the input queue was not mutated by the refusal", json.dumps(base, sort_keys=True) == snap)

# ---- B4 ensure_directory stays strict ------------------------------------------------------------------------------------------------------
class NoDB:
    calls = 0
    def call(self, *a, **k): NoDB.calls += 1; raise AssertionError("db call")
m = raises(lambda: D.ensure_directory(NoDB(), "yahoo.com (local.yahoo.com)"), D.DirectoriesError)
check("B4 ensure_directory refuses `x (y)` (not normalised) with 0 db calls", bool(m) and "not a bare domain" in m and NoDB.calls == 0, m)

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
