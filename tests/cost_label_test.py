"""Unknown cost is not free + create rows route as creates (kanban t_c2310ea2). Run: python tests/cost_label_test.py (CI). No network, no Directory traffic.

  C1 label table: Catalog cost -> queue row label through buildrows.make_row (free / Free / FREE / paid / unknown / empty / None / missing / junk)
  C2 submit fence: only a row labelled free passes; unknown refused `cost_unknown`; paid refused; the row built from an unknown Catalog entry is refused (circular fence is gone)
  C3 negative control: Catalog free -> row free -> submit passes
  C4 relabel (job/relabel_cost.py): not-yet-built rows take the Catalog label, built rows keep label and state, only cost/build_action change, backup written first
  C5 create rows: transitions._kind_of follows the row's own kind, create_row stamps build_action create and a never-checked cost is unknown, no NM-only branch added
"""
import tmp_scope  # noqa: F401
import copy, json, os, re, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
TMP = tempfile.mkdtemp()
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_QUEUE"] = os.path.join(TMP, "queue.json")
os.environ["CE_RUNS"] = tempfile.mkdtemp()
os.environ["CE_ACTIVITIES_WRITE"] = "0"
os.environ["CE_DIRECTORIES_WRITE"] = "0"
os.environ["CE_DIRECTORY_FIT_EXTRA"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "directory_fit_test.json")   # CE v3 slice 2: the invented test domains need fit data (unknown is not a fit)
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")   # fail closed, never the prod portal
sys.path.insert(0, os.path.join(ROOT, "job"))
import buildrows as B
import buildqueue as Q
import relabel_cost as R
import transitions as T

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f"  [{d}]" if d else ""), flush=True)
def refused(f, text):
    try: f(); return False
    except Q.SubmitRefused as e: return text in str(e)

CANON = {"name": "Test Biz", "address": "1 Main St", "phone": "(000) 000-0000"}
def row_for(cost, key=True):
    d = dict(domain="example-dir.com", name="Example", priority=2, da=40, build_route="signup", signup_url=None, claim_url=None)
    if key: d["cost"] = cost
    action, why, url, diffs = B.decide(d, None, None)
    return B.make_row(d, action, why, url, diffs, "2026-11-30", CANON)
def approved(r):
    return dict(r, state="queued", mike_approval={"approved_by": "mike", "at": "2026-11-30T00:00:00", "row_id": r["id"]}, vaultwarden_item="x")
login = lambda item: {"user": "u", "pass": "p"}

TABLE = [("free", "free"), ("Free ", "free"), ("FREE", "free"), ("paid", "paid"), ("PAID ", "paid"), ("unknown", "unknown"), ("", "unknown"), (None, "unknown"),
         ("free (unverified)", "unknown"), ("freemium", "unknown"), ("$0", "unknown"), (0, "unknown"), ("tbd", "unknown")]
for val, want in TABLE:
    check("C1 Catalog cost %r -> row cost %s" % (val, want), row_for(val)["cost"] == want, row_for(val)["cost"])
check("C1 Catalog row without a cost key -> unknown", row_for(None, key=False)["cost"] == "unknown")
check("C1 paid (any case) is parked needs-human with the paid code", row_for("PAID")["state"] == "needs-human" and row_for("PAID")["history"][0]["reason_code"] == "paid")

for val, want in TABLE:
    r = approved(row_for(val))
    if r["cost"] == "free":
        check("C3 control: Catalog %r -> free row passes the fence" % (val,), Q.submit_row(r, login)["next_state"] == "submitted")
    elif r["cost"] == "paid":
        check("C2 Catalog %r -> paid row refused" % (val,), refused(lambda: Q.submit_row(r, login), "paid rows are out of scope"))
    else:
        check("C2 Catalog %r -> unknown row refused cost_unknown, before any login read" % (val,), refused(lambda: Q.submit_row(r, lambda i: 1 / 0), "cost_unknown"))
check("C2 hand-written labels cannot slip past: 'free (unverified)', '', None, 'n/a', 'Unknown' refused",
      all(refused(lambda c=c: Q.submit_row(dict(approved(row_for("free")), cost=c), login), "cost_unknown") for c in ("free (unverified)", "", None, "n/a", "Unknown")))
check("C2 free_only=False still lets a caller opt out (no change to that switch)", Q.submit_row(dict(approved(row_for("free")), cost="unknown"), login, free_only=False)["next_state"] == "submitted")

# C4 relabel
Q0 = {"business": "T", "canonical": CANON, "fix_queue": [
        {"id": "a-queued", "directory": "u.com", "state": "queued", "cost": "free", "kind": "create"},
        {"id": "b-live", "directory": "u.com", "state": "live", "cost": "free", "kind": "fix"},
        {"id": "c-sub", "directory": "p.com", "state": "submitted", "cost": "free", "kind": "fix"},
        {"id": "d-hum", "directory": "p.com", "state": "needs-human", "cost": "free (decline ads)", "kind": "fix"},
        {"id": "e-ok", "directory": "f.com", "state": "queued", "cost": "free", "kind": "fix"},
        {"id": "f-gone", "directory": "nowhere.com", "state": "queued", "cost": "free", "kind": "fix"},
        {"id": "x-create-old", "directory": "f.com", "state": "live", "cost": "free"},
        {"id": "x-fix-old", "directory": "f.com", "state": "live", "cost": "free"}],
      "create_queue": {"rows": [{"id": "g-cq", "directory": "u.com", "state": "queued", "cost": "free", "kind": "create"}]}}
CAT = {"u.com": "unknown", "p.com": "paid", "f.com": "Free"}
new, ch, kept = R.relabel(Q0, CAT)
byid = {r["id"]: r for r in R._rows(new)}
check("C4 queued unknown-Catalog rows become unknown", byid["a-queued"]["cost"] == "unknown" and byid["g-cq"]["cost"] == "unknown")
check("C4 a row whose Directory is not in the Catalog becomes unknown", byid["f-gone"]["cost"] == "unknown")
check("C4 live and submitted rows keep label and state (never demoted)", byid["b-live"] == Q0["fix_queue"][1] and byid["c-sub"] == Q0["fix_queue"][2])
check("C4 not-built rows take the Catalog label (paid, free)", byid["d-hum"]["cost"] == "paid" and byid["e-ok"]["cost"] == "free")
check("C4 kept-built list names the live rows whose label differs from the Catalog", sorted(k["id"] for k in kept) == ["b-live", "c-sub"], kept)
check("C4 only cost and build_action change; states, ids and row counts equal", all(a["state"] == b["state"] and a["id"] == b["id"] for a, b in zip(R._rows(new), R._rows(Q0))) and len(R._rows(new)) == len(R._rows(Q0)))
check("C4 build_action create stamped on a create row in fix_queue only (not on the create_queue row, not on fix rows)",
      byid["a-queued"].get("build_action") == "create" and "build_action" not in byid["g-cq"] and "build_action" not in byid["b-live"])
check("C4 an older create row with no kind (id ...-create-...) is stamped build_action create; an older fix row is not; neither changes cost",
      byid["x-create-old"].get("build_action") == "create" and "build_action" not in byid["x-fix-old"] and byid["x-create-old"]["cost"] == "free")
check("C4 input not mutated; second run changes nothing", Q0["fix_queue"][0]["cost"] == "free" and R.relabel(new, CAT)[1] == [])
qp = os.path.join(TMP, "nm-fix-queue.json")
open(qp, "w", encoding="utf-8", newline="").write(json.dumps(Q0, indent=2).replace("\n", "\r\n") + "\r\n")
before = open(qp, "rb").read()
dry = R.run(qp, CAT, "t_test", write=False)
check("C4 dry run writes nothing and makes no backup", open(qp, "rb").read() == before and not os.path.exists(qp + ".bak-t_test") and dry["changes"])
wr = R.run(qp, CAT, "t_test", write=True)
check("C4 write: backup holds the old bytes, file keeps CRLF, reread equals the relabelled queue", open(qp + ".bak-t_test", "rb").read() == before and b"\r\n" in open(qp, "rb").read() and json.load(open(qp, encoding="utf-8")) == new)
try: R.run(qp, {"u.com": "free"}, "t_test", write=True); again = False
except Q.QueueError: again = True
check("C4 existing backup is never overwritten", again)

# C5 create rows
qc = {"fix_queue": [{"id": "nm-create-x", "kind": "create", "directory": "x.com", "state": "live"}, {"id": "nm-fix-y", "kind": "fix", "directory": "y.com", "state": "live"}, {"id": "legacy", "directory": "z.com", "state": "live"}],
      "create_rows": [{"id": "c1", "directory": "c.com", "state": "live"}]}
check("C5 _kind_of: a create row in fix_queue is create, a fix row is fix, a row without kind follows its list", [T._kind_of(qc, i) for i in ("nm-create-x", "nm-fix-y", "legacy", "c1", "nope")] == ["create", "fix", "fix", "create", "fix"])
qc["fix_queue"].append({"id": "nm-create-old", "directory": "o.com", "state": "live", "build_action": "create"})
check("C5 _kind_of: a row with no kind but build_action create (backfilled older row) is create", T._kind_of(qc, "nm-create-old") == "create")
import proof as PR
check("C5 proof build_action for a create row in fix_queue is new (the create path), not fix", PR.build_action(T._kind_of(qc, "nm-create-x"), qc["fix_queue"][0], None) == "new")
class FakeDB:
    def __init__(self, cost): self.cost = cost; self.calls = []
    def call(self, method, path, body=None, prefer=""):
        self.calls.append((method, path))
        if method == "GET" and "select=domain" in path: return [{"domain": "n.com"}]
        if method == "GET" and "select=cost" in path: return [{"cost": self.cost}] if self.cost != "MISSING" else []
        return None
nq = os.path.join(TMP, "nm-fix-queue.json")
for cost, want in (("free", "free"), ("unknown", "unknown"), (None, "unknown"), ("MISSING", "unknown"), ("paid", "paid")):
    json.dump({"business": "Test Biz", "canonical": CANON, "fix_queue": []}, open(nq, "w"))
    fdb = FakeDB(cost)
    out = T.create_row("NM", "n.com", "create", queue_path=nq, today="2026-11-30", directories=fdb)
    check("C5 create_row NM create with Catalog cost %r -> row cost %s, build_action create, kind create, Catalog reads are GETs" % (cost, want),
          out["row"]["cost"] == want and out["row"]["build_action"] == "create" and out["row"]["kind"] == "create" and all(m == "GET" for m, _p in fdb.calls), fdb.calls)
json.dump({"business": "Test Biz", "canonical": CANON, "fix_queue": []}, open(nq, "w"))
out = T.create_row("NM", "n.com", "create", queue_path=nq, today="2026-11-30", dry_run=True, directories=FakeDB(None))
check("C5 create_row with no Catalog read (unknown) is never free", out["row"]["cost"] == "unknown")
json.dump({"business": "Test Biz", "canonical": CANON, "fix_queue": []}, open(nq, "w"))
out = T.create_row("NM", "f.com", "fix", queue_path=nq, today="2026-11-30", directories=FakeDB("free"))
check("C5 a fix row gets no build_action", "build_action" not in out["row"])

# C6 no NM-only branch added: the NM row-test names appear on at most the 15 lines recorded on main. Names spelled from pieces so this file is not counted.
pat = "is_" + "nm_row|NM_ROW_" + "PREFIX"
g = subprocess.run(["git", "grep", "-c", "-E", pat], cwd=ROOT, capture_output=True, text=True)
total = sum(int(l.rsplit(":", 1)[1]) for l in g.stdout.split("\n") if ":" in l)
check("C6 NM row-test name count over every tracked file is at most 15 (no NM-only branch)", total <= 15, str(total))
shutil.rmtree(TMP, ignore_errors=True)
print("\nALL PASS" if all(ok) else "\nFAILED", f"({sum(ok)}/{len(ok)})"); sys.exit(0 if all(ok) else 1)
