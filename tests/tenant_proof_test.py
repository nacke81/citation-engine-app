"""QA D1 + residual risk (t_4cf96083). Run: python tests/tenant_proof_test.py (CI). No network, no portal, no prod DB.

  D1  record_proof has NO default business: a caller that omits it, names the wrong one, or hands it another business's row id or queue file is refused
      BEFORE any database call or file write. (QA: with the old default of SCC an NM row id overwrote the real SCC status row.)
  R1  a live move (record_transition, record_proof, record_existing) needs proof_nap to carry the row's OWN business phone and no other business's phone.
      (QA: an NM row went live carrying SCC's proof text.)
Every case has a positive control, so a red here means the guard moved, not that the fixture is wrong.
"""
import os; os.environ["CE_DIRECTORIES_WRITE"] = "0"   # never the prod Directory DB
import tmp_scope  # noqa: F401
import json, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, ".."))
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")
os.environ["CE_ACTIVITIES_WRITE"] = "0"
sys.path.insert(0, os.path.join(ROOT, "job"))
import transitions as T

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ((" [%s]" % d) if d else ""), flush=True)
def refused(fn, *exc):
    try: fn()
    except exc or (Exception,) as e: return str(e) or True
    return False

NM_PHONE, SCC_PHONE = "(615) 555-0111", "(502) 555-0101"   # the test identity's two businesses
def proof(phone, name="Directory Test Co"):
    return {"proof_url": "https://dir.example/biz/1", "proof_nap": "%s | 1 Main St | %s" % (name, phone), "proof_at": "2026-11-30T12:00:00Z", "proof_nap_match": True, "build_action": "new"}

class FakeDB:
    owner = "owner-1"
    def __init__(self): self.calls = []
    def call(self, method, path, body=None, prefer=None):
        self.calls.append((method, path, body))
        if method == "GET" and path.startswith("ce_directory_status"): return []
        if method == "GET": return [{"domain": "dir.example"}]
        return None
    def posts(self): return [c[2][0] for c in self.calls if c[0] == "POST" and "ce_directory_status" in c[1]]

def mk(name, rows):
    d = tempfile.mkdtemp(); p = os.path.join(d, name)
    json.dump({"canonical": {"name": "Birch Media", "address": "Testville, TN 39999", "phone": NM_PHONE}, "fix_queue": rows}, open(p, "w")); return p
def row(rid, state="live", **kw):
    r = {"id": rid, "directory": "dir.example", "state": state, "kind": "fix", "cost": "free", "history": []}; r.update(kw); return r
def raw(p): return open(p, "rb").read()

# ---- D1 -------------------------------------------------------------------------------------------------------------------------------------
nmq = mk("nm-fix-queue.json", [row("nm-fix-shared")]); sccq = mk("scc-fix-create-queue.json", [row("fix-shared")])
before_nm, before_scc = raw(nmq), raw(sccq)

db = FakeDB()
m = refused(lambda: T.record_proof("nm-fix-shared", proof(SCC_PHONE), queue_path=nmq, today="2026-11-30", db=db, client="SCC"), T.TransitionRefused)
check("D1 an NM row id with the caller naming SCC is refused (tenant lock), 0 database calls, queue file untouched", bool(m) and db.calls == [] and raw(nmq) == before_nm, str(m))
db = FakeDB()
m = refused(lambda: T.record_proof("nm-fix-shared", proof(NM_PHONE), queue_path=sccq, today="2026-11-30", db=db, client="SCC"), T.TransitionRefused)
check("D1 the QA path: an NM row id handed to the SCC queue file as SCC never reaches the status table (0 database calls)", bool(m) and db.calls == [] and raw(sccq) == before_scc, str(m))
db = FakeDB()
m = refused(lambda: T.record_proof("fix-shared", proof(SCC_PHONE), queue_path=sccq, today="2026-11-30", db=db, client="NM"), T.TransitionRefused)
check("D1 an SCC row id with the caller naming NM is refused, 0 database calls, queue file untouched", bool(m) and db.calls == [] and raw(sccq) == before_scc, str(m))
m = refused(lambda: T.record_proof("fix-shared", proof(SCC_PHONE), queue_path=sccq, today="2026-11-30", db=FakeDB()), TypeError)
check("D1 there is no default business: omitting client is an error, not SCC", bool(m) and "client" in str(m), str(m))
check("D1 an empty client is refused too", bool(refused(lambda: T.record_proof("fix-shared", proof(SCC_PHONE), client="", queue_path=sccq, db=FakeDB()), T.TransitionRefused)))
# the row's own business decides, even when the id prefix and the file name both allow the caller's claim
mixed = mk("scc-fix-create-queue.json", [row("fix-looks-scc", state="live")])
import businesses as B
real_of_row = B.of_row; B.of_row = lambda r: "NM"   # a row whose intake prefix says another business, past the id/file lock
db = FakeDB()
m = refused(lambda: T.record_proof("fix-looks-scc", proof(SCC_PHONE), client="SCC", queue_path=mixed, today="2026-11-30", db=db), T.TransitionRefused)
B.of_row = real_of_row
check("D1 the row's own business is the only source: a caller/row mismatch raises before any write even when the lock lets the id through", bool(m) and "belongs to" in str(m) and db.calls == [], str(m))
db = FakeDB(); p = mk("nm-fix-queue.json", [row("nm-fix-shared")])
out = T.record_proof("nm-fix-shared", proof(NM_PHONE), client="NM", queue_path=p, today="2026-11-30", db=db)
st = db.posts()
check("D1 positive control: NM's own row, NM named, NM's own phone: ONE status row with biz NM and the row id", out["directories_written"] and len(st) == 1 and st[0]["biz"] == "NM" and st[0]["queue_row_id"] == "nm-fix-shared", str(st))
db = FakeDB(); p = mk("scc-fix-create-queue.json", [row("fix-shared")])
T.record_proof("fix-shared", proof(SCC_PHONE), client="SCC", queue_path=p, today="2026-11-30", db=db)
check("D1 positive control: SCC's own row writes biz SCC (and only SCC)", [s["biz"] for s in db.posts()] == ["SCC"])

# ---- R1 -------------------------------------------------------------------------------------------------------------------------------------
db = FakeDB(); p = mk("nm-fix-queue.json", [row("nm-fix-shared")]); b0 = raw(p)
m = refused(lambda: T.record_proof("nm-fix-shared", proof(SCC_PHONE), client="NM", queue_path=p, today="2026-11-30", db=db), T.TransitionRefused)
check("R1 an NM row given SCC's proof text (SCC's phone) is refused; 0 database calls; queue file untouched", bool(m) and "canonical" in str(m) and db.calls == [] and raw(p) == b0, str(m))
m2 = refused(lambda: T.record_proof("nm-fix-shared", proof(NM_PHONE + " / " + SCC_PHONE), client="NM", queue_path=p, today="2026-11-30", db=FakeDB()), T.TransitionRefused)
check("R1 a proof_nap that carries the right phone AND another business's phone is refused", bool(m2))
m3 = refused(lambda: T.record_proof("nm-fix-shared", dict(proof(NM_PHONE), proof_nap="Directory Test Co | 1 Main St"), client="NM", queue_path=p, today="2026-11-30", db=FakeDB()), T.TransitionRefused)
check("R1 a proof_nap with no phone at all is refused", bool(m3))
# the live move itself (record_transition), not only the backfill writer
def to_live(client, rid, name, ph):
    q = mk(name, [row(rid, state="submitted")]); db = FakeDB()
    return refused(lambda: T.record_transition(client, rid, "live", "https://dir.example/biz/1", "recheck read the listing", queue_path=q, today="2026-11-30", proof=proof(ph), directories=db), T.TransitionRefused), q, db
m, q, db = to_live("NM", "nm-fix-live", "nm-fix-queue.json", SCC_PHONE)
check("R1 the live move: an NM row cannot go live carrying SCC's phone (refused, row still submitted, 0 status writes)", bool(m) and json.load(open(q))["fix_queue"][0]["state"] == "submitted" and db.posts() == [], str(m))
m, q, db = to_live("NM", "nm-fix-live", "nm-fix-queue.json", NM_PHONE)
check("R1 positive control: the same row with NM's own phone goes live (the guard is the phone, nothing else)", m is False and json.load(open(q))["fix_queue"][0]["state"] == "live" and [s["biz"] for s in db.posts()] == ["NM"], str(m))
m, q, db = to_live("SCC", "fix-live", "scc-fix-create-queue.json", NM_PHONE)
check("R1 the other way round: an SCC row cannot go live carrying NM's phone", bool(m) and json.load(open(q))["fix_queue"][0]["state"] == "submitted", str(m))
m, q, db = to_live("SCC", "fix-live", "scc-fix-create-queue.json", SCC_PHONE)
check("R1 positive control: an SCC row with SCC's phone goes live", m is False and json.load(open(q))["fix_queue"][0]["state"] == "live")
# a made-up third business: its OWN phone (from its intake file) is the only one that passes
OK_DIR = os.path.join(HERE, "fixtures", "businesses", "ok"); os.environ["CE_BUSINESSES_EXTRA"] = OK_DIR
os.environ["CE_ZZT_QUEUE"] = os.path.join(tempfile.mkdtemp(), "zzt-fix-queue.json")
m, q, db = to_live("ZZT", "zzt-fix-live", "zzt-fix-queue.json", NM_PHONE)
check("R1 a third business (intake file only) cannot go live on NM's or SCC's phone", bool(m), str(m))
m, q, db = to_live("ZZT", "zzt-fix-live", "zzt-fix-queue.json", "(615) 555-0142")
check("R1 positive control: the third business goes live on the phone in ITS intake file", m is False and [s["biz"] for s in db.posts()] == ["ZZT"], str(m))
os.environ.pop("CE_BUSINESSES_EXTRA")
check("R1 proof_nap_problem is pure: own phone ok, other phone named, unreadable source refused", T.proof_nap_problem("x | (615) 555-0111", "NM") is None and "not NM" in (T.proof_nap_problem("x | (502) 555-0101", "NM") or "") and "no canonical phone" in (T.proof_nap_problem("x | (615) 555-0111", "NOSUCH") or ""))

check("R1 a directory that masks the phone: visible digits of the business's OWN phone pass, another business's masked phone is refused",
      T.proof_nap_problem("x | +150****0101", "SCC") is None and T.proof_nap_problem("x | +161****0111", "NM") is None
      and "masked phone" in (T.proof_nap_problem("x | +150****0101", "NM") or "") and T.proof_nap_problem("x | ** ** **", "NM") == "proof_nap has no phone")

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
