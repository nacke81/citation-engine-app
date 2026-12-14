"""CE v3 slice 2 goldens (kanban t_3163e0df): category fit. No off-category Directory in any business queue. Run: python tests/category_fit_test.py (CI). No network, no browser, no portal, no prod DB.

  F1 the rule is a table over DATA (config/directory_fit.json shape): any / the business's category / another category / empty list / no entry / junk keys. Unknown is NOT a fit.
     The category is the business row's `category`, matched trimmed and case-folded. A business with no category fits nothing; no business named is refused (never the default business).
  F2 every writer of a queued row asks first, and a refusal writes nothing (queue bytes equal, 0 database calls): transitions.create_row, the rejected -> queued re-create, queue_list, buildrows, create_discovery.
  F3 positive control: the 8 agency Directories queued for SCC on 11/15 are refused for SCC and offered to NM.
  F4 the sweep parks existing queued / needs-human off-category rows with reason_code off-category, deletes nothing, never touches live / in-flight / rejected rows, and a second run changes 0 bytes.
  F5 the committed data is well formed and covers every Directory the engine already knows (both Catalog seeds, the queue lists, the weekly discovery set), and each registered business's category is named by at least one Directory.
Each rule has a check here that goes red when the rule is removed (see evidence/slice-2-mutations.md).
"""
import os; os.environ["CE_DIRECTORIES_WRITE"] = "0"   # t_be2150cd: never write the prod Directory DB (tests/no_prod_directory_sink_test.py)
import tmp_scope  # noqa: F401
import copy, contextlib, hashlib, io, json, shutil, sys, tempfile, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, ".."))
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")   # t_2ddc7067: fail closed, never the prod portal
os.environ["CE_ACTIVITIES_WRITE"] = "0"
os.environ.pop("CE_RECORD_TRANSITIONS", None)
os.environ.pop("CE_DIRECTORY_FIT_EXTRA", None)   # F1-F5 read the committed data only
TMP = tempfile.mkdtemp()
os.environ["CE_NM_QUEUE"] = os.path.join(TMP, "nm-fix-queue.json")
sys.path.insert(0, os.path.join(ROOT, "job"))
import businesses as B
import buildqueue as Q
import transitions as T
import buildrows as BR
import queue_list as QL
import create_discovery as CD
import directories as D
import fit as FIT

def _no_net(*a, **k): raise AssertionError("network call attempted")
urllib.request.urlopen = _no_net

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (("  [%s]" % d) if d else ""), flush=True)
def raises(fn, *exc):
    try: fn()
    except exc or (Exception,) as e: return str(e) or type(e).__name__
    return False
def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()

AGENCY = ["goodfirms.co", "upwork.com", "sortlist.com", "designrush.com", "agencyspotter.com", "agencyvista.com", "expertise.com", "techbehemoths.com"]
SCC_CAT, NM_CAT = B.get("SCC")["category"], B.get("NM")["category"]
DAY = "2026-12-05"

# ---- F1 the rule is a table over data ------------------------------------------------------------------------------------------------------
T1 = {
    "a.example": {"any": True, "basis": "t"},
    "b.example": {"categories": [SCC_CAT], "basis": "t"},
    "c.example": {"categories": ["  Marketing   AGENCY "], "basis": "t"},
    "d.example": {"categories": [], "basis": "t"},
    "e.example": {"basis": "t"},                                  # an entry with neither key: unknown
    "f.example": {"categories": SCC_CAT, "basis": "t"},           # a string, not a list: junk, unknown
    "g.example": {"any": "yes", "basis": "t"},                    # not the boolean true: unknown
    "h.example": "junk",
    "i.example": {"categories": [None, 7, ""], "basis": "t"},     # no usable category: fits nothing known, off-category
}
def code(d, biz, data=T1): return FIT.fit_verdict(d, biz, data)[1]
want = {"SCC": {"a.example": "fit", "b.example": "fit", "c.example": "off-category", "d.example": "off-category", "e.example": "fit-unknown", "f.example": "fit-unknown",
                "g.example": "fit-unknown", "h.example": "fit-unknown", "i.example": "off-category", "zz-not-in-table.example": "fit-unknown"},
        "NM": {"a.example": "fit", "b.example": "off-category", "c.example": "fit", "d.example": "off-category", "e.example": "fit-unknown", "f.example": "fit-unknown",
               "g.example": "fit-unknown", "h.example": "fit-unknown", "i.example": "off-category", "zz-not-in-table.example": "fit-unknown"}}
got = {b: {d: code(d, b) for d in w} for b, w in want.items()}
check("F1 the table: any / own category / other category / empty list / no key / string / junk any / junk entry / unusable list / not in the table, for both businesses", got == want, json.dumps({b: {d: (got[b][d], w[d]) for d in w if got[b][d] != w[d]} for b, w in want.items()}))
check("F1 UNKNOWN IS NOT A FIT: every unknown verdict is no-fit with the code fit-unknown (the default is the refusing value)", all(FIT.fit_verdict(d, b, T1)[:2] == ("no-fit", "fit-unknown") for b in want for d in ("e.example", "f.example", "g.example", "h.example", "zz-not-in-table.example")))
check("F1 an empty table fits nothing for anyone", all(FIT.fit_verdict("a.example", b, {})[0] == "no-fit" for b in ("SCC", "NM")))
check("F1 www. and case do not change the answer", FIT.fit_verdict("WWW.B.Example", "SCC", T1)[0] == "fit")
check("F1 the verdict carries the data that decided it (the Directory's own category list and basis)", "senior care consulting" in FIT.fit_verdict("b.example", "NM", T1)[2] and "marketing agency" in FIT.fit_verdict("b.example", "NM", T1)[2])

class _Biz:   # a business row with NO category key: the registry validates one, so this is a stub of the registry module
    def need(self, code, what=""): return code
    def get(self, code): return {"code": code}
_real_bz = FIT.BZ; FIT.BZ = _Biz()
try: nocat = [FIT.fit_verdict(d, "ZZ", T1)[:2] for d in ("a.example", "b.example")]
finally: FIT.BZ = _real_bz
check("F1 a business with no category fits NOTHING, not even an any-business Directory (a missing key is not 'everything fits')", nocat == [("no-fit", "fit-unknown")] * 2, str(nocat))
check("F1 no business named -> BusinessError, never the default business", raises(lambda: FIT.fit_verdict("a.example", None, T1), B.BusinessError) and raises(lambda: FIT.fit_verdict("a.example", "NOPE", T1), B.BusinessError) and raises(lambda: FIT.fit_verdict("a.example"), TypeError))
check("F1 require_fit returns the basis for a fit and raises FitRefused for anything else", "takes any business" in FIT.require_fit("a.example", "SCC", T1) and raises(lambda: FIT.require_fit("b.example", "NM", T1), FIT.FitRefused) and raises(lambda: FIT.require_fit("e.example", "NM", T1), FIT.FitRefused))
try: FIT.require_fit("b.example", "NM", T1); _e = None
except FIT.FitRefused as e: _e = e
check("F1 FitRefused names directory, business and code", _e is not None and (_e.directory, _e.biz, _e.code) == ("b.example", "NM", "off-category"))
check("F1 load_fit: a missing file is an EMPTY table (fail closed); the repo file loads; EXTRA files layer on top", FIT.load_fit(os.path.join(TMP, "nope.json")) == {} and len(FIT.load_fit()) > 100)
_x = os.path.join(TMP, "extra.json"); json.dump({"directories": {"x-extra.example": {"any": True, "basis": "t"}}}, open(_x, "w"))
os.environ["CE_DIRECTORY_FIT_EXTRA"] = _x
check("F1 CE_DIRECTORY_FIT_EXTRA adds a Directory without editing config/", FIT.fit_verdict("x-extra.example", "SCC")[0] == "fit" and FIT.fit_verdict("x-extra.example", "NM")[0] == "fit")
os.environ.pop("CE_DIRECTORY_FIT_EXTRA")
check("F1 and it is gone again when the variable is unset (the same Directory is unknown)", FIT.fit_verdict("x-extra.example", "SCC")[1] == "fit-unknown")
check("F1 fit_problems flags a bad shape (both keys, none, junk any, no basis)", len(FIT.fit_problems({"p": {"any": True, "categories": ["x"], "basis": "t"}, "q": {"basis": "t"}, "r": {"any": "yes", "basis": "t"}, "s": {"any": True}})) >= 4)

# ---- the shared fixtures for F2 / F4 ---------------------------------------------------------------------------------------------------------
class Rec:   # a Directory DB that records every call: a refused row must make none
    def __init__(self): self.calls = []
    def call(self, method, path, body=None, prefer=None): self.calls.append((method, path)); return []
def nm_queue(rows=()):
    p = os.path.join(TMP, "nm-%s" % hashlib.md5(repr(rows).encode()).hexdigest()[:6], "nm-fix-queue.json"); os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump({"business": "NM", "canonical": {"name": "Birch Media", "address": "Testville, TN 37099", "phone": "(615) 555-0100"}, "fix_queue": list(rows)}, open(p, "w")); return p
def qrow(rid, dom, state="queued", **kw):
    r = {"id": rid, "directory": dom, "kind": "create", "state": state, "cost": "free", "mike_approval": None, "history": [{"at": "2026-11-01", "from": None, "to": state, "evidence_url": None, "note": "t"}]}; r.update(kw); return r

# ---- F2 each writer asks first, and a refusal writes nothing -----------------------------------------------------------------------------------
# create_row (the NM-style tenant writer)
nq = nm_queue(); rec = Rec(); b0 = sha(nq)
m_off = raises(lambda: T.create_row("NM", "caring.com", "create", queue_path=nq, today=DAY, directories=rec), T.TransitionRefused)
m_unk = raises(lambda: T.create_row("NM", "zz-unlisted-directory.com", "create", queue_path=nq, today=DAY, directories=rec), T.TransitionRefused)
check("F2 create_row: a senior-care Directory is refused for the agency business with off-category, queue bytes equal, 0 database calls (not even the Directory row)", "off-category" in str(m_off) and sha(nq) == b0 and rec.calls == [], str(m_off))
check("F2 create_row: a Directory with no fit data is refused with fit-unknown, nothing written", "fit-unknown" in str(m_unk) and sha(nq) == b0 and rec.calls == [], str(m_unk))
dry = T.create_row("NM", "goodfirms.co", "create", queue_path=nq, today=DAY, directories=Rec(), dry_run=True)
check("F2 create_row control: an agency Directory still gets its row for the agency business (dry run: row queued)", dry["row"]["state"] == "queued" and dry["row"]["directory"] == "goodfirms.co")
real = T.create_row("NM", "goodfirms.co", "create", queue_path=nq, today=DAY, directories=Rec())
check("F2 create_row control: and the real write lands in the queue file", [r["directory"] for r in Q.load_all_rows(nq)] == ["goodfirms.co"] and real["backup"] is None or real["backup"])
# the re-create: a rejected row going back to queued
rq = nm_queue([qrow("nm-create-thumbtack", "thumbtack.com", "rejected"), qrow("nm-create-goodfirms", "goodfirms.co", "rejected")]); r0 = sha(rq)
m_rq = raises(lambda: T.record_transition("NM", "nm-create-thumbtack", "queued", None, "retry", reason="the form changed, worth a second try", queue_path=rq, today=DAY), T.TransitionRefused)
check("F2 re-create (rejected -> queued): an off-category Directory cannot go back into the queue; the file is byte-identical", "off-category" in str(m_rq) and sha(rq) == r0, str(m_rq))
ok_rq = T.record_transition("NM", "nm-create-goodfirms", "queued", None, "retry", reason="the form changed, worth a second try", queue_path=rq, today=DAY)
check("F2 re-create control: a fitting rejected row still goes back to queued", ok_rq["to"] == "queued" and not ok_rq["errors"], str(ok_rq["errors"]))
# queue_list
def lst(biz, doms): return {"business": biz, "rows": [{"wave": 1, "domain": d, "kind": "create"} for d in doms]}
sq = os.path.join(TMP, "scc-fix-create-queue.json"); json.dump({"business": "SCC", "canonical": {}, "fix_queue": []}, open(sq, "w"))
try: l_scc = QL.load(lst("SCC", AGENCY), queue_path=sq, write=False, today=DAY)
except Exception as e: l_scc = {"added": ["it reached create_row: %s" % e], "skipped": []}   # a red test, not a crash, when the queue_list gate is removed
check("F2 queue_list: the 8 agency Directories for SCC: 0 added, all 8 skipped with off-category", l_scc["added"] == [] and len(l_scc["skipped"]) == 8 and all("off-category" in why for _d, why in l_scc["skipped"]), str(l_scc["skipped"][:2]))
l_nm = QL.load(lst("NM", AGENCY), queue_path=nm_queue(), write=False, today=DAY, directories=Rec())
check("F2 queue_list control (same 8, the agency business): all 8 offered", sorted(l_nm["added"]) == sorted(AGENCY) and l_nm["skipped"] == [], str(l_nm["skipped"]))
l_unk = QL.load(lst("NM", ["zz-unlisted-directory.com", "hotfrog.com"]), queue_path=nm_queue(), write=False, today=DAY, directories=Rec())
check("F2 queue_list: an unknown Directory is skipped with fit-unknown, the known one is added", l_unk["added"] == ["hotfrog.com"] and l_unk["skipped"][0][0] == "zz-unlisted-directory.com" and "fit-unknown" in l_unk["skipped"][0][1], str(l_unk))
spec = json.load(open(os.path.join(ROOT, "config", "queue_lists", "nm-slice-1.json")))
l_s1 = QL.load(spec, queue_path=nm_queue(), write=False, spares=True, today=DAY, directories=Rec())
check("F2 queue_list: the slice-1 list (15 + spares) is all a fit for NM: nothing skipped for fit", all("off-category" not in w and "fit-unknown" not in w for _d, w in l_s1["skipped"]) and len(l_s1["added"]) == 19, str(l_s1["skipped"]))
# buildrows
def drow(dom): return dict(domain=dom, name=dom, priority=1, da=10, cost="free", build_route="agent", signup_url="https://%s/join" % dom, claim_url=None, build_eligible=True)
DIRSX = [drow(d) for d in ("hotfrog.com", "goodfirms.co", "doctor.com", "zz-unlisted-directory.com")]
base = {"business": "t", "canonical": {"name": "t", "address": "1 Main", "phone": "(000) 000-0000"}, "fix_queue": [], "create_queue": {"rows": []}}
n_scc, rep_scc = BR.build_rows(copy.deepcopy(base), DIRSX, [], [], DAY, biz="SCC")
n_nm, rep_nm = BR.build_rows(copy.deepcopy(base), DIRSX, [], [], DAY, biz="NM")
doms = lambda q: sorted(r["directory"] for r in BR.counts(q)[0])
check("F2 buildrows (SCC): only the general Directory gets a row; the agency, the clinician and the unknown one get none, and the report counts them by code", doms(n_scc) == ["hotfrog.com"] and rep_scc.get("off-category") == 2 and rep_scc.get("fit-unknown") == 1, str((doms(n_scc), rep_scc)))
check("F2 buildrows (agency business) control: the agency Directory gets a row too; clinician and unknown still none", doms(n_nm) == ["goodfirms.co", "hotfrog.com"] and rep_nm.get("off-category") == 1 and rep_nm.get("fit-unknown") == 1, str((doms(n_nm), rep_nm)))
check("F2 buildrows: the business is REQUIRED (no default business in the library)", raises(lambda: BR.build_rows(copy.deepcopy(base), DIRSX, [], [], DAY), TypeError) and raises(lambda: BR.build_rows(copy.deepcopy(base), DIRSX, [], [], DAY, biz=None), B.BusinessError))
# create_discovery
class Boom(Exception): pass
class Fetch:
    def __init__(self): self.n = 0
    def fetch(self, *a, **k): self.n += 1; raise Boom()
f0 = Fetch()
try: dec0, rows0 = CD.run_all(fetcher=f0, day=DAY, fit_data={})
except Boom: dec0, rows0 = {"reached the fetcher": 1}, []   # a red test, not a crash, when the discovery gate is removed
check("F2 create_discovery: with no fit data every Directory is skipped: 0 fetches, 0 create rows", f0.n == 0 and dec0 == {} and rows0 == [])
f1 = Fetch(); allany = {k: {"any": True, "basis": "t"} for k in CD.CREATE_DIRS}
check("F2 create_discovery control: with fit data the discovery runs (it reaches the fetcher)", bool(raises(lambda: CD.run_all(fetcher=f1, day=DAY, fit_data=allany), Boom)) and f1.n >= 1)
check("F2 create_discovery: all %d weekly discovery Directories fit the senior-care business in the committed data (the gate does not silently switch discovery off)" % len(CD.CREATE_DIRS), all(FIT.fit_verdict(k, "SCC")[0] == "fit" for k in CD.CREATE_DIRS), str([k for k in CD.CREATE_DIRS if FIT.fit_verdict(k, "SCC")[0] != "fit"]))

# ---- F3 positive control: the 8 agency Directories --------------------------------------------------------------------------------------------
check("F3 the 8 agency Directories queued for SCC on 11/15: refused for SCC (off-category), each by its own data", all(FIT.fit_verdict(d, "SCC")[1] == "off-category" for d in AGENCY), str([FIT.fit_verdict(d, "SCC")[1] for d in AGENCY]))
check("F3 ...and offered to NM (fit)", all(FIT.fit_verdict(d, "NM")[0] == "fit" for d in AGENCY), str([FIT.fit_verdict(d, "NM")[0] for d in AGENCY]))
check("F3 a senior-care Directory is the mirror: fit for SCC, off-category for NM", FIT.fit_verdict("caring.com", "SCC")[0] == "fit" and FIT.fit_verdict("caring.com", "NM")[1] == "off-category")
check("F3 a general Directory is a fit for both", all(FIT.fit_verdict("hotfrog.com", b)[0] == "fit" for b in ("SCC", "NM")))

# ---- F4 the sweep -------------------------------------------------------------------------------------------------------------------------------
live = qrow("create-designrush", "designrush.com", "live", proof={"proof_url": "https://designrush.com/x", "proof_at": "2026-11-20", "proof_nap_match": True, "proof_nap": "t"})
subm = qrow("create-agencyvista", "agencyvista.com", "submitted")
rej = qrow("create-techbehemoths", "techbehemoths.com", "rejected")
nh = qrow("create-sortlist", "sortlist.com", "needs-human"); nh["history"].append({"at": "2026-11-20", "from": "queued", "to": "needs-human", "evidence_url": None, "note": "captcha", "reason_code": "captcha"})
keep = qrow("create-hotfrog", "hotfrog.com", "queued")
qd = [qrow("create-goodfirms", "goodfirms.co"), qrow("create-upwork", "upwork.com"), qrow("create-expertise", "expertise.com"), qrow("create-agencyspotter", "agencyspotter.com")]
SQ = {"business": "SCC", "canonical": {"name": "t", "address": "1 Main", "phone": "(000) 000-0000"}, "fix_queue": [keep], "create_queue": {"rows": qd + [nh, live, subm, rej]}}
sp = os.path.join(TMP, "sweep", "scc-fix-create-queue.json"); os.makedirs(os.path.dirname(sp)); json.dump(SQ, open(sp, "w"), indent=1)
class FPortal:   # portal fake: no network; the snapshot overlay a snapshot business's park makes lands here
    def __init__(self): self.snaps = []
    def latest_snapshot(self, cid): return {"payload": {"found": 1, "directories": []}}
    def upsert_snapshot(self, cid, day, payload): self.snaps.append(cid)
    def call(self, *a, **k): return None
FP = FPortal()
def rows_by_id(p): return {r["id"]: r for r in Q.load_all_rows(p)}
before = rows_by_id(sp); b_bytes = sha(sp)
open_before = FIT.open_off_category(json.load(open(sp)), "SCC")
check("F4 before: 6 open off-category rows (4 queued, 1 needs-human, + live and submitted are listed as held)", len(open_before) == 7 and {r["id"] for r, _c, _b in open_before} == {"create-goodfirms", "create-upwork", "create-expertise", "create-agencyspotter", "create-sortlist", "create-designrush", "create-agencyvista"}, str(sorted(r["id"] for r, _c, _b in open_before)))
dry_s = FIT.sweep(sp, "SCC", write=False, today=DAY)
check("F4 dry run: lists what it would park (5) and what it leaves (2), and writes nothing", sum(1 for x in dry_s if x["action"] == "would park") == 5 and sum(1 for x in dry_s if x["action"].startswith("left")) == 2 and sha(sp) == b_bytes, str([(x["id"], x["action"]) for x in dry_s]))
res = FIT.sweep(sp, "SCC", write=True, today=DAY, portal=FP)
after = rows_by_id(sp)
parked = [x for x in res if x["action"] == "parked"]
check("F4 write: the 4 queued rows and the needs-human row are parked (5), nothing failed", len(parked) == 5 and not [x for x in res if x["action"].startswith("FAILED")], str([(x["id"], x["action"]) for x in res]))
check("F4 each parked row is needs-human, its LAST history entry carries reason_code off-category and the data that decided it, and the old history is kept",
      all(after[i]["state"] == "needs-human" and after[i]["history"][-1].get("reason_code") == "off-category" and "takes marketing agency" in after[i]["history"][-1]["note"] and after[i]["history"][:len(before[i]["history"])] == before[i]["history"] for i in ("create-goodfirms", "create-upwork", "create-expertise", "create-agencyspotter", "create-sortlist")))
check("F4 NOTHING IS DELETED: same row count, same ids, in the same file", sorted(after) == sorted(before) and len(Q.load_all_rows(sp)) == len(before))
check("F4 live, submitted, rejected and the fitting queued row are byte-identical (never touched)", all(after[i] == before[i] for i in ("create-designrush", "create-agencyvista", "create-techbehemoths", "create-hotfrog")))
check("F4 the live row is reported as held, not moved", {x["id"]: x["action"] for x in res}["create-designrush"].startswith("left") and {x["id"]: x["action"] for x in res}["create-agencyvista"].startswith("left"))
open_after = FIT.open_off_category(json.load(open(sp)), "SCC")
check("F4 after: no queued or needs-human row is left that the business does not fit (only the live and in-flight rows, which are never moved)", {r["id"] for r, _c, _b in open_after} == {"create-designrush", "create-agencyvista"} and all(r["state"] in ("live", "submitted") for r, _c, _b in open_after))
a_bytes = sha(sp); res2 = FIT.sweep(sp, "SCC", write=True, today=DAY, portal=FP)
check("F4 a second sweep parks nothing and changes 0 bytes (idempotent)", not [x for x in res2 if x["action"] == "parked"] and sha(sp) == a_bytes, str([(x["id"], x["action"]) for x in res2]))
check("F4 the business is the one it is told: the same rows asked as the agency business hold NO off-category row (all 8 agency rows and the general one fit NM)", FIT.open_off_category(SQ, "NM") == [])
check("F4 the sweep refuses to run with no business", raises(lambda: FIT.sweep(sp, None, write=False), B.BusinessError))
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = FIT.main(["--sweep", "--business", "SCC", "--queue", sp])
check("F4 CLI: --sweep is a dry run by default and needs --business and --queue", rc == 0 and "dry run" in buf.getvalue() and FIT.main(["--sweep"]) == 2)

# ---- F5 the committed data ----------------------------------------------------------------------------------------------------------------------
data = FIT.load_fit()
check("F5 the committed table has no shape problem (every entry: any true XOR a categories list, and a basis)", FIT.fit_problems(data) == [], str(FIT.fit_problems(data)[:3]))
known = set()
for f in ("directories_seed.json", "directories_hunt_seed.json"): known |= {r["domain"] for r in json.load(open(os.path.join(ROOT, "db", f), encoding="utf-8"))}
for f in os.listdir(os.path.join(ROOT, "config", "queue_lists")):
    s = json.load(open(os.path.join(ROOT, "config", "queue_lists", f), encoding="utf-8")); known |= {e["domain"] for e in s.get("rows", []) + s.get("spares", [])}
known |= set(AGENCY) | set(CD.CREATE_DIRS)
check("F5 every Directory the engine already knows (both Catalog seeds, the queue lists, the weekly discovery set, the 8 agency Directories) has an entry: %d" % len(known), not (known - set(data)), str(sorted(known - set(data))[:10]))
cats = {c for e in data.values() for c in (e.get("categories") or [])}
check("F5 each registered business's category is named by at least one Directory (a business no Directory takes could never queue)", all(FIT._norm_cat(B.get(c)["category"]) in {FIT._norm_cat(x) for x in cats} for c in B.codes()), str(B.codes()))
check("F5 every categories string is stored trimmed and lower-case (the matcher normalizes, but the data should read the same as the business rows)", all(c == FIT._norm_cat(c) for c in cats), str([c for c in cats if c != FIT._norm_cat(c)]))
check("F5 no entry is `any` for a Directory the Catalog marks niche (niche-other and the clinician / home-service / legal / restaurant classes are NOT any-business)",
      not [d for d, e in data.items() if e.get("any") is True and d in {r["domain"] for f in ("directories_seed.json", "directories_hunt_seed.json") for r in json.load(open(os.path.join(ROOT, "db", f), encoding="utf-8")) if r["category"] in ("niche-other", "niche-senior", "health-senior-care", "home-services", "legal", "restaurant")} - {"hopkinschamber.com"}])
check("F5 reason codes: off-category and fit-unknown are in the stored vocabulary", {"off-category", "fit-unknown"} <= set(D.REASON_CODES))

# ---- F6 the two paths QA t_67de5981 attack 2 found without a fit gate: record_existing and merge_create_queue (t_b8e3f0f1) -------------------
PROOF = lambda d: dict(proof_url="https://%s/biz/123/senior-care-consulting" % d, proof_nap="Senior Care Consulting | 1 Main St | 502-555-0101", proof_at="2026-12-07T12:00:00Z")
def ex_queue(name):
    p = os.path.join(TMP, "f6-" + name, "scc-fix-create-queue.json"); os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump({"business": "SCC", "fix_queue": [], "create_queue": {"rows": []}}, open(p, "w")); return p
def rex(p, dom, db, **kw): return T.record_existing("SCC", dom, queue_path=p, today=DAY, db=db, **dict(PROOF(dom), **kw))
p6 = ex_queue("neg"); b6 = sha(p6); db6 = Rec(); db6.owner = "owner-1"   # an owner id so an UNGATED path reaches the DB and the check fails by name, not by crash
m6 = raises(lambda: rex(p6, "goodfirms.co", db6), T.TransitionRefused)
check("F6 record_existing: goodfirms.co for SCC (NAP proof attached) is REFUSED as off-category, a clear error", m6 and "off-category" in m6 and "goodfirms.co" in m6, str(m6))
check("F6 record_existing refusal wrote nothing: queue bytes equal, 0 database calls", sha(p6) == b6 and db6.calls == [], str(db6.calls))
m6d = raises(lambda: rex(p6, "goodfirms.co", Rec(), dry_run=True), T.TransitionRefused)
check("F6 record_existing --dry-run refuses too (no row is built to show)", bool(m6d) and "off-category" in m6d, str(m6d))
m6u = raises(lambda: rex(p6, "not-in-the-fit-table.example", Rec()), T.TransitionRefused)
check("F6 record_existing: a Directory nobody has recorded is refused as fit-unknown (unknown is not a fit)", bool(m6u) and "fit-unknown" in m6u, str(m6u))
check("F6 record_existing: a business that is not SCC is still refused by its own gate (no row)", bool(raises(lambda: T.record_existing("NM", "goodfirms.co", queue_path=p6, today=DAY, db=Rec(), **PROOF("goodfirms.co")), T.TransitionRefused)))
r6 = rex(p6, "caring.com", Rec(), dry_run=True)
check("F6 control: record_existing dry run for an in-category SCC Directory (caring.com) still builds its live row", r6["row"]["directory"] == "caring.com" and r6["row"]["state"] == "live")
rex(p6, "caring.com", None)   # CE_DIRECTORIES_WRITE=0: queue write only, no DB
check("F6 control: record_existing for caring.com still writes its one live row to the queue", [r["directory"] for r in json.load(open(p6))["fix_queue"]] == ["caring.com"])

class _Dec: pass
GF = lambda: dict(id="create-goodfirms", directory="goodfirms.co", kind="create", state="queued", mike_approval=None)
CA = lambda: dict(id="create-caring", directory="caring.com", kind="create", state="queued", mike_approval=None)
DEC = {"goodfirms.co": dict(state="absent", why="t"), "caring.com": dict(state="absent", why="t")}
base = {"create_queue": {"rows": []}, "fix_queue": []}
buf6 = io.StringIO()
with contextlib.redirect_stdout(buf6): q6 = CD.merge_create_queue(copy.deepcopy(base), DEC, [GF()], DAY, biz="SCC")
check("F6 merge_create_queue: a goodfirms.co row for SCC is NOT appended (library callers too), and the refusal is printed with its code", q6["create_queue"]["rows"] == [] and "off-category" in buf6.getvalue(), buf6.getvalue()[:120])
with contextlib.redirect_stdout(io.StringIO()): q6u = CD.merge_create_queue(copy.deepcopy(base), {}, [dict(GF(), id="create-nokey", directory="unlisted-dir.example")], DAY, biz="SCC")
check("F6 merge_create_queue: an unlisted Directory row is not appended (fit-unknown)", q6u["create_queue"]["rows"] == [])
with contextlib.redirect_stdout(io.StringIO()): q6m = CD.merge_create_queue(copy.deepcopy(base), DEC, [GF(), CA()], DAY, biz="SCC")
check("F6 control: merge_create_queue for SCC with an off-category and an in-category row appends only the in-category one (caring.com)", [r["directory"] for r in q6m["create_queue"]["rows"]] == ["caring.com"])
q6n = CD.merge_create_queue(copy.deepcopy(base), DEC, [GF()], DAY, biz="NM")
check("F6 control: merge_create_queue for NM still appends goodfirms.co (the same Directory fits the agency)", [r["directory"] for r in q6n["create_queue"]["rows"]] == ["goodfirms.co"])
check("F6 merge_create_queue: no business named is an error, never the default business", bool(raises(lambda: CD.merge_create_queue(copy.deepcopy(base), DEC, [GF()], DAY), TypeError)) and bool(raises(lambda: CD.merge_create_queue(copy.deepcopy(base), DEC, [GF()], DAY, biz=None), B.BusinessError)))

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
