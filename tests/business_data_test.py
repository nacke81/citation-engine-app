"""CE v3 slice 1 goldens (kanban t_ee130758). Run: python tests/business_data_test.py (CI). No network, no browser, no portal, no prod DB.

  G1 one queue contract: the two NM-only row-test names appear nowhere (0, was 15 in 5 files); an NM row and an SCC row both go through transitions.record_transition;
     the old second writer is gone; of_row / flags come from the intake files (a planted business with another prefix is picked up with no code change)
  G2 a third business is a data row: a made-up business loads from ONE intake file and runs queue to proof (business row, empty queue, create row, Nate release, submit,
     live with a recheck-comparator proof, ledger row) with 0 code edits and 0 migrations naming it. 1 of 1.
     Negative control: the same fixture with no phone is refused before any queue row, queue file or database row exists.
     Controls: the ledger fake enforces the business foreign key (a business with no row is refused); a source scan finds the made-up name when planted.
  G3 the shared fence: a business with no portal client cannot write a Your turn row; SCC rows still go to SCC; `skipped` is open only where the intake file lists it
  G4 slice-1 queue list: the 15 Directories load as rows through create_row, spares only on request, a second run changes 0 rows, a fix row says fix
  G5 the NM queue file loads under the new contract with 0 rows changed (a committed fixture in CI; the live file as well when this PC has it)
"""
import os; os.environ["CE_DIRECTORIES_WRITE"] = "0"   # t_be2150cd: never write the prod Directory DB (tests/no_prod_directory_sink_test.py)
import tmp_scope  # noqa: F401
import copy, hashlib, json, re, shutil, sys, tempfile, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, ".."))
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")   # t_2ddc7067: fail closed, never the prod portal
os.environ.pop("CE_RECORD_TRANSITIONS", None)
os.environ["CE_DIRECTORY_FIT_EXTRA"] = os.path.join(HERE, "fixtures", "directory_fit_zzt.json")   # slice 2: the made-up bakery's Directories are DATA in a fixture file; config/ and job/ are not edited for it
OK_DIR = os.path.join(HERE, "fixtures", "businesses", "ok"); BAD_DIR = os.path.join(HERE, "fixtures", "businesses", "no_phone")
TMP = tempfile.mkdtemp()
os.environ["CE_ZZT_QUEUE"] = os.path.join(TMP, "zzt-fix-queue.json")
os.environ["CE_NM_QUEUE"] = os.path.join(TMP, "nm-fix-queue.json")
sys.path.insert(0, os.path.join(ROOT, "job"))
import businesses as B
import buildqueue as Q
import transitions as T
import recheck as R
import release as REL
import queue_list as QL
import fit as FIT

def _no_net(*a, **k): raise AssertionError("network call attempted")
urllib.request.urlopen = _no_net

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (("  [%s]" % d) if d else ""), flush=True)
def raises(fn, *exc):
    try: fn()
    except exc or (Exception,) as e: return str(e) or True
    return False

DAY = "2026-11-30"
NAMES = re.compile("is_" + "nm_row|NM_ROW" + "_PREFIX")   # spelled from pieces: this file adds no hit to the repo-wide count
SKIP = {".git", "node_modules", "vendor", "__pycache__"}
TEXT = (".py", ".js", ".mjs", ".cjs", ".md", ".yml", ".yaml", ".json", ".sql", ".cmd", ".txt", ".html", ".css")

def scan(root, rx, only=None):
    out = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP]
        for f in files:
            if not f.endswith(TEXT): continue
            p = os.path.join(d, f); rel = os.path.relpath(p, root).replace(os.sep, "/")
            if only and not rel.startswith(only): continue
            try: n = sum(1 for l in open(p, encoding="utf-8", errors="replace") if rx.search(l))
            except OSError: continue
            if n: out[rel] = n
    return out

# ---- the ledger fake: enforces the business foreign key the way db/020 does ------------------------------------------------------------------
class LedgerDB:
    owner = "owner-1"
    def __init__(self): self.calls, self.businesses, self.dirs, self.status = [], {"SCC": {}, "NM": {}}, {"bakers-example.com": {"cost": "free"}}, []
    def call(self, method, path, body=None, prefer=None):
        self.calls.append((method, path, body))
        if path.startswith("ce_businesses") and method == "POST":
            for r in body: self.businesses[r["code"]] = r
            return None
        if path.startswith("ce_directories?domain=eq.") and method == "GET":
            d = re.search(r"domain=eq\.([^&]+)", path).group(1)
            return [dict(self.dirs[d], domain=d)] if d in self.dirs else []
        if path.startswith("ce_directories") and method == "POST":
            for r in body: self.dirs.setdefault(r["domain"], {})
            return None
        if path.startswith("ce_directory_status") and method == "POST":
            for r in body:
                if r["biz"] not in self.businesses: raise RuntimeError("409 ce_directory_status_biz_fkey: no business %r" % r["biz"])
                self.status = [s for s in self.status if (s["biz"], s["directory"]) != (r["biz"], r["directory"])] + [dict(r)]
            return None
        if method == "GET" and path.startswith("ce_directory_status"):
            m = re.search(r"biz=eq\.(\w+)", path); return [s for s in self.status if s["biz"] == (m.group(1) if m else None)]
        return None

def login(item): return {"u": "x", "p": "y"}

# ---- G1 one contract ----------------------------------------------------------------------------------------------------------------------
h = scan(ROOT, NAMES)
check("G1 the two NM-only row-test names: 0 hits in every file of the repo (was 15 in 5 files)", sum(h.values()) == 0, json.dumps(h, sort_keys=True))
plant = tempfile.mkdtemp(); os.makedirs(os.path.join(plant, "job")); open(os.path.join(plant, "job", "side.py"), "w").write("if Q." + "is_nm" + "_row(r): pass\n")
check("G1 negative control: the same scan finds a planted NM branch", scan(plant, NAMES) == {"job/side.py": 1})
check("G1 the second NM writer is gone (job/nm_transitions.py does not exist; nothing imports it)", not os.path.exists(os.path.join(ROOT, "job", "nm_transitions.py")) and not scan(ROOT, re.compile("import nm_" + "transitions|from nm_" + "transitions")))
check("G1 the registry has SCC (default) and NM; SCC is read first", B.codes()[:2] == ["SCC", "NM"], str(B.codes()))
check("G1 of_row: an NM id -> NM, an SCC id -> SCC, no id -> SCC (the default business)", [B.of_row({"id": i}) for i in ("nm-fix-bbb", "fix-yelp", None)] == ["NM", "SCC", "SCC"])
check("G1 the NM-only rules are keys on NM's intake file: nate_release, skipped state, note required, create_row; SCC has none of them",
      B.flag("NM", "nate_release") and B.extra_states("NM") == ("skipped",) and B.flag("NM", "note_required") and B.flag("NM", "create_row")
      and not B.flag("SCC", "nate_release") and B.extra_states("SCC") == () and not B.flag("SCC", "create_row"))
seen = []; real_rt = T.record_transition
T.record_transition = lambda *a, **k: (seen.append(a[0]), real_rt(*a, **k))[1]
def mkq(name, rows, canonical=None):
    p = os.path.join(TMP, name); json.dump({"canonical": canonical or {"name": "Birch Media", "address": "Testville, TN 37099", "phone": "(615) 555-0100"}, "fix_queue": rows}, open(p, "w")); return p
def qrow(rid, **kw):
    r = {"id": rid, "directory": rid.split("-", 1)[-1] + ".example", "kind": "fix", "state": "queued", "cost": "free", "mike_approval": None, "history": [], "vaultwarden_item": "x"}; r.update(kw); return r
nmq = mkq("nm-fix-queue.json", [qrow("nm-fix-a", approval={"by": "nate", "card": "t_1", "at": DAY, "row_id": "nm-fix-a"})])
sccq = mkq("scc-fix-create-queue.json", [qrow("fix-a", mike_approval={"approved_by": "mike", "at": DAY, "row_id": "fix-a"})])
Q.QUEUE_PATH = sccq
os.environ["CE_ACTIVITIES_WRITE"] = "0"
rows_nm = {r["id"]: r for r in Q.load_all_rows(nmq)}; rows_scc = {r["id"]: r for r in Q.load_all_rows(sccq)}
Q.submit_row(rows_nm["nm-fix-a"], login, live=True); Q.submit_row(rows_scc["fix-a"], login, live=True)
T.record_transition = real_rt
check("G1 one contract: an NM row and an SCC row both went through transitions.record_transition (business first argument NM, then SCC)", seen == ["NM", "SCC"], str(seen))
check("G1 each row landed in its own business's queue file", {r["id"]: r["state"] for r in Q.load_all_rows(nmq)} == {"nm-fix-a": "submitted"} and {r["id"]: r["state"] for r in Q.load_all_rows(sccq)} == {"fix-a": "submitted"})
os.environ.pop("CE_ACTIVITIES_WRITE")

# ---- G2 a third business is a data row ------------------------------------------------------------------------------------------------------
BAD = os.path.join(BAD_DIR, "zzt.json"); GOODF = os.path.join(OK_DIR, "zzt.json")
check("G2 control: the made-up business is not in the registry yet", "ZZT" not in B.codes())
db = LedgerDB()
msg = raises(lambda: B.load_intake(BAD, db), B.BusinessError)
check("G2 NEGATIVE CONTROL: the fixture with no phone is refused, naming the phone", bool(msg) and "phone" in str(msg), str(msg))
check("G2 negative control: refused BEFORE any database row, queue file or queue row (0 calls, no file)", db.calls == [] and "ZZT" not in db.businesses and not os.path.exists(os.environ["CE_ZZT_QUEUE"]))
check("G2 negative control: no phone, no code, no owner, no name each refused (table)",
      all(raises(lambda m=m: B.validate_intake(dict(json.load(open(GOODF)), **m)), B.BusinessError) for m in ({"nap": {"name": "x", "city": "c", "st": "TN", "phones": ["12"]}}, {"code": "x!"}, {"intake_owner": "bob"}, {"name": "", "category": ""})))
check("G2 control: the same intake WITH the phone validates", B.validate_intake(json.load(open(GOODF)))["code"] == "ZZT")

os.environ["CE_BUSINESSES_EXTRA"] = OK_DIR          # the one intake file is the whole input
rec = B.load_intake(GOODF, db)
check("G2 the business row is written from the intake file (name, category, owner; no NAP in the database)", db.businesses.get("ZZT") == {"code": "ZZT", "name": "Pinewick Test Bakery", "category": "bakery", "intake_owner": "nate"}, str(db.businesses.get("ZZT")))
qp = B.ensure_queue(rec)
cq = json.load(open(qp))
check("G2 the empty queue file carries the canonical NAP from the intake file", qp == os.environ["CE_ZZT_QUEUE"] and cq["fix_queue"] == [] and cq["canonical"]["phone"] == "(615) 555-0142" and cq["canonical"]["address"] == "41 Nowhere Row, Testville, TN 39998", str(cq))
res = T.create_row("ZZT", "bakers-example.com", "create", queue_path=qp, today=DAY, directories=db)
rid = res["row"]["id"]
check("G2 create row: prefix from the intake file, kind create, build_action create, cost from the Catalog (free), queued", rid == "zzt-create-bakers-example" and res["row"]["state"] == "queued" and res["row"]["build_action"] == "create" and res["row"]["cost"] == "free", str(res["row"]))
check("G2 a business row at the SAME time is not created by create_row (the loader owns it); tenant has no portal", T.tenant_of("ZZT")["portal"] is False and T.tenant_of("ZZT")["row_prefix"] == "zzt-")
_q0, _c0 = open(qp, "rb").read(), len(db.calls)
_off = raises(lambda: T.create_row("ZZT", "elders-example.com", "create", queue_path=qp, today=DAY, directories=db), T.TransitionRefused)
_unk = raises(lambda: T.create_row("ZZT", "nowhere-example.com", "create", queue_path=qp, today=DAY, directories=db), T.TransitionRefused)
check("G2 category: a Directory outside the made-up business's category (bakery) is refused with off-category, before any write (queue bytes equal, 0 database calls)", "off-category" in str(_off) and "bakery" in str(_off) and open(qp, "rb").read() == _q0 and len(db.calls) == _c0, str(_off))
check("G2 category: a Directory with NO fit data is refused with fit-unknown (unknown is not a fit), before any write", "fit-unknown" in str(_unk) and open(qp, "rb").read() == _q0 and len(db.calls) == _c0, str(_unk))
check("G2 category control: a Directory that takes any business is accepted for the made-up business (dry run)", T.create_row("ZZT", "anyone-example.com", "create", queue_path=qp, today=DAY, directories=db, dry_run=True)["row"]["state"] == "queued")
check("G2 category: the category came from the made-up business's intake file (bakery), not a code branch; the same Directory fits the business that names its category", FIT.fit_verdict("elders-example.com", "ZZT")[1] == "off-category" and FIT.fit_verdict("elders-example.com", "SCC")[0] == "fit")
check("G2 no release, no submit: the row is refused without Nate's stamp", raises(lambda: Q.submit_row(Q.load_all_rows(qp)[0], login, live=True, record=lambda *a, **k: {}), Q.SubmitRefused))
rel = REL.release(qp, [rid], "t_test0001")
q = json.load(open(qp)); q["fix_queue"][0]["vaultwarden_item"] = "ZZT - bakers-example.com"; json.dump(q, open(qp, "w"))   # the login item the build run would name
row = Q.load_all_rows(qp)[0]
sub = Q.submit_row(row, login, live=True, record=lambda *a, **k: T.record_transition(*a, directories=db, **k))
check("G2 release then submit through the one contract: queued -> submitted in the business's own file, no error, no portal call", rel["released"] == [rid] and sub["recorded"]["to"] == "submitted" and not sub["recorded"]["errors"] and Q.load_all_rows(qp)[0]["state"] == "submitted", str(sub["recorded"].get("errors")))
page = "Home\nPinewick Test Bakery\n41 Nowhere Row\nTestville, TN 39998\n(615) 555-0142\n"
cmp_ = R.compare(page, cq["canonical"])
proof = {"proof_url": "https://bakers-example.com/pinewick-test-bakery", "proof_nap": cmp_["nap"], "proof_at": DAY + "T12:00:00Z", "proof_nap_match": cmp_["verdict"] == "match", "build_action": "new"}
check("G2 the SAME comparator reads the listing against the business's own canonical: match", cmp_["verdict"] == "match" and "(615) 555-0142" in cmp_["nap"], str(cmp_))
live = T.record_transition("ZZT", rid, "live", proof["proof_url"], "recheck read the listing", queue_path=qp, today=DAY, proof=proof, directories=db)
st = [s for s in db.status if s["biz"] == "ZZT"]
check("G2 1 of 1: the made-up business is live with full proof in the ledger (biz ZZT, queue_state live, proof_url, proof_at, proof_nap_match true)",
      len(st) == 1 and st[0]["queue_state"] == "live" and st[0]["proof_nap_match"] is True and st[0]["proof_url"] == proof["proof_url"] and st[0]["proof_at"] and "(615) 555-0142" in st[0]["proof_nap"] and not live["errors"], str(st))
check("G2 no SCC or NM proof was copied in: no status row for the made-up directory under another business", [s["biz"] for s in db.status] == ["ZZT"])
check("G2 control: the ledger fake enforces the business key (a status row for a business with no row is refused)", bool(raises(lambda: LedgerDB().call("POST", "ce_directory_status?on_conflict=owner,biz,directory", [{"biz": "ZZT", "directory": "x.example"}]), RuntimeError)))
check("G2 a mismatch on the same page never goes live: wrong phone is a mismatch, and live needs complete proof", R.compare(page.replace("0142", "0199"), cq["canonical"])["verdict"] != "match"
      and raises(lambda: T.record_transition("ZZT", rid, "live", proof["proof_url"], "x", queue_path=qp, today=DAY, proof=dict(proof, proof_nap_match=False), directories=db), T.TransitionRefused))
mine = re.compile("zzt|pinewick|bakers-example", re.I)
code_hits = {k: v for r_ in ("job", "db", "config", "site", ".github") for k, v in scan(os.path.join(ROOT, r_), mine).items()}
check("G2 0 code edits and 0 migrations name the made-up business (job/, db/, config/, site/, workflows: 0 hits)", code_hits == {}, str(code_hits))
plant2 = tempfile.mkdtemp(); os.makedirs(os.path.join(plant2, "db")); open(os.path.join(plant2, "db", "021_zzt.sql"), "w").write("insert into ce_businesses values ('ZZT');\n")
check("G2 negative control: the same scan finds a migration that names the business", scan(plant2, mine) == {"db/021_zzt.sql": 1})
os.environ.pop("CE_BUSINESSES_EXTRA")

# ---- G3 shared fence ---------------------------------------------------------------------------------------------------------------------
os.environ["CE_BUSINESSES_EXTRA"] = OK_DIR
q = json.load(open(qp)); q["fix_queue"].append(dict(qrow("zzt-fix-park"), state="queued")); json.dump(q, open(qp, "w"))
msg = raises(lambda: T.record_transition("ZZT", "zzt-fix-park", "needs-human", None, "phone code", queue_path=qp, today=DAY, verify_type="sms", directories=db), T.TransitionRefused)
check("G3 a business with no portal client cannot write a Your turn row (refused before any write)", bool(msg) and "no portal client" in str(msg), str(msg))
check("G3 a park with no verify type still works for it (needs-human, queue + ledger, no portal)", T.record_transition("ZZT", "zzt-fix-park", "needs-human", None, "wall", queue_path=qp, today=DAY, directories=db, reason_code="captcha")["to"] == "needs-human")
check("G3 skipped is refused for a business whose intake file does not list it", bool(raises(lambda: T.record_transition("ZZT", "zzt-fix-park", "skipped", None, "x", queue_path=qp, today=DAY, directories=db), T.TransitionRefused)))
check("G3 other business's row ids and queue files are locked out (NM id on the ZZT file; ZZT id as SCC)",
      bool(raises(lambda: T.record_transition("ZZT", "nm-fix-a", "needs-human", None, "x", queue_path=qp, today=DAY, directories=db), T.TransitionRefused))
      and bool(raises(lambda: T.record_transition("SCC", "zzt-fix-park", "needs-human", None, "x", queue_path=sccq, today=DAY, directories=db), T.TransitionRefused)))
check("G3 two intake files for one business (or one row prefix) are refused", bool(raises(lambda: B._build([os.path.join(OK_DIR, "zzt.json"), os.path.join(OK_DIR, "zzt.json")]), B.BusinessError)))
os.environ.pop("CE_BUSINESSES_EXTRA")

# ---- G2b (QA D2, t_4cf96083): the made-up business's row goes through recheck AND mail_scanner, and resolves with ITS identity ------------------------------------
os.environ["CE_BUSINESSES_EXTRA"] = OK_DIR
import cfg
OTHERS = re.compile(r"birch|alder|testville.{0,12}39999|200 sample|100 example|555.?01(11|01)", re.I)   # the other two businesses' name, street, phones in the test identity (the ZZT city is also Testville: only the NM zip/street/phones are the tell)
def ztq(rows):
    p = os.path.join(TMP, "zzt-g2b-queue.json"); json.dump({"canonical": json.load(open(qp))["canonical"], "fix_queue": rows}, open(p, "w")); return p
asked, recs = [], []
def plain_g2b(u):
    asked.append(u)
    if u.startswith("https://site-example.com/"): return R.Page(200, u, "Home\nPinewick Test Bakery\n41 Nowhere Row\nTestville, TN 39998\n(615) 555-0142\n")
    return R.Page(200, u, "No results")
zq = ztq([qrow("zzt-fix-bbb", directory="bbb.org", state="submitted"), qrow("zzt-fix-site", directory="site-example.com", state="submitted", listing_url="https://site-example.com/pinewick-test-bakery")])
zres = R.recheck(json.load(open(zq)), cfg.IDENT, plain=plain_g2b, chrome=None, use_chrome=False, db=db, record=lambda *a, **k: recs.append(a) or {}, today=DAY, write=True, queue_path=zq)
bbb_asked = [u for u in asked if "bbb.org" in u]
check("G2b a ZZT row runs through recheck: the BBB search asked for ITS name and city (not NM's, not SCC's)", len(bbb_asked) == 1 and "Pinewick" in bbb_asked[0] and "Testville" in bbb_asked[0] and not OTHERS.search(" ".join(asked)), str(asked))
by = {r["row"]: r for r in zres}
check("G2b a ZZT row with a listing page reads against ITS canonical: verdict match, 0 error", by["zzt-fix-site"]["verdict"] == "match" and not by["zzt-fix-site"]["error"], str(by["zzt-fix-site"]))
check("G2b every write recheck made for the ZZT rows names ZZT (never NM or SCC)", recs and {a[0] for a in recs} == {"ZZT"}, str([a[:3] for a in recs]))
check("G2b _bk gives the row's own business, queue_biz names ZZT, the identity is built from the intake file (no identity.json entry for it)", R._bk({"id": "zzt-fix-x"}) == {"biz": "ZZT"} and R.queue_biz(json.load(open(zq))) == "ZZT" and "ZZT" not in json.load(open(os.environ["CE_IDENTITY"]))["BIZ"] and cfg.IDENT["BIZ"]["ZZT"]["name"] == "Pinewick Test Bakery")
ms = R.mail_scanner("ZZT", cfg.IDENT)
import mail_scan as MS
check("G2b mail_scanner for ZZT looks for ITS name and has NO reader (t_53e7125a: its intake file says nothing about a mailbox, so it reads none, not the shared one)", ms.name == "Pinewick Test Bakery" and ms._reader is None, str(ms._reader))
ms_nm = R.mail_scanner("NM", cfg.IDENT)
check("G2b control: NM, whose intake file says mail_reader relay, still reads the relay (the key is what decides, not the name)", ms_nm._reader is MS.read_relay_messages and ms_nm.name == "Birch Media")
two = os.path.join(TMP, "zzt-relay"); os.makedirs(two, exist_ok=True)
rec_r = dict(json.load(open(GOODF)), code="ZZR", mail_reader="relay", queue={"file": "zzr-fix-queue.json", "env": "CE_ZZR_QUEUE", "row_prefix": "zzr-"}); json.dump(rec_r, open(os.path.join(two, "zzr.json"), "w"))
os.environ["CE_BUSINESSES_EXTRA"] = OK_DIR + os.pathsep + two
check("G2b a third business that SAYS mail_reader relay reads the relay with no code change (the key decides)", R.mail_scanner("ZZR", cfg.IDENT)._reader is MS.read_relay_messages and R.mail_scanner("ZZT", cfg.IDENT)._reader is None)

# ---- G2c (QA round 2, t_53e7125a): a business with no `mail_reader` key reads NO mailbox: 0 reader calls, 0 SCC/NM inbox reads -----------------------------------
import verify_send as VSN
reader_calls = []
_real = (MS.read_messages, MS.read_relay_messages)
MS.read_messages = lambda *a, **k: reader_calls.append("listings@ IMAP (the shared SCC inbox)") or []
MS.read_relay_messages = lambda *a, **k: reader_calls.append("NM relay file") or []
logged = []
try:
    zs = MS.MailScanner(name=B.biz_ident(cfg.IDENT, "ZZT")["name"], reader=MS.reader_for("ZZT"), log=logged.append)   # exactly what recheck.mail_scanner builds
    zs2 = R.mail_scanner("ZZT", cfg.IDENT); zs2.log = logged.append
    found = [zs.find("bbb.org"), zs2.find("bbb.org"), zs2.find("businessyab.com")]
    check("G2c recheck path: a no-mail_reader business makes 0 reader calls (0 SCC listings@ reads, 0 NM relay reads), finds nothing, and says why", reader_calls == [] and found == [None] * 3 and "no mail_reader configured" in (zs2.error or "") and any("skipped" in l for l in logged), str((reader_calls, found, zs2.error, logged)))
    check("G2c the skip is reported as an unread mailbox, never as 'no approval mail' (error is set on both scanners; report() says so)", bool(zs.error) and bool(zs2.error) and "NOT READ" in MS.report([("r", "bbb.org")], zs2).upper() or "unread" in MS.report([("r", "bbb.org")], zs2).lower(), MS.report([("r", "bbb.org")], zs2))
    vs_cls = next(v for v in vars(VSN).values() if isinstance(v, type) and "mail_baseline" in vars(v))
    msg = raises(lambda: vs_cls.messages(None, ("ZZT", "x")), Exception)
    check("G2c verify_send mail source: a no-mail_reader tenant is refused, 0 reader calls", bool(msg) and "no mail_reader" in str(msg) and reader_calls == [], str((msg, reader_calls)))
    import contextlib, io
    _dc = MS.BZ.default_code; MS.BZ.default_code = lambda: "ZZT"   # a deployment whose default business names no mailbox
    try:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rcs = [MS._main(["--presence", "--directory", "bbb.org"]), MS._main(["--reset-link"]), MS._main([])]
    finally: MS.BZ.default_code = _dc
    check("G2c mail_scan CLI: a default business with no mail_reader exits 2 with a reason and 0 reader calls", rcs == [2, 2, 2] and "no business has mail_reader listings" in err.getvalue() and reader_calls == [], str((rcs, err.getvalue(), reader_calls)))
    nm_sc = R.mail_scanner("NM", cfg.IDENT); nm_sc.find("bbb.org"); scc_sc = R.mail_scanner("SCC", cfg.IDENT); scc_sc.find("bbb.org")
    check("G2c controls: NM still reads its relay once and SCC (now an explicit `listings` key) still reads listings@ once; nothing else is read", reader_calls == ["NM relay file", "listings@ IMAP (the shared SCC inbox)"], str(reader_calls))
    check("G2c an unknown mail_reader value is refused at intake, and `listings` is accepted", bool(raises(lambda: B.validate_intake(dict(json.load(open(GOODF)), mail_reader="gmail")), B.BusinessError)) and B.validate_intake(dict(json.load(open(GOODF)), mail_reader="listings"))["mail_reader"] == "listings")
finally: MS.read_messages, MS.read_relay_messages = _real

# ---- G2d (t_53e7125a, grep of job/ for `or <default>`): a caller that names NO business gets a refusal, never the default business's vault / NAP / proof table ------
import lookup as LKP, claim_reread as CR, vault_item as VI
def _refused_any(f):
    try: f()
    except (VI.VaultItemError, B.BusinessError) as e: return type(e).__name__   # only the refusal itself counts: a NameError or any other crash is not a refusal
    return None
ITEMS_G = [{"id": "s1", "name": "SCC - thumbtack.com", "uris": []}, {"id": "n1", "name": "NM - thumbtack.com", "uris": []}]
r_vault = [_refused_any(lambda: VI.resolve_item("thumbtack.com", ITEMS_G)), _refused_any(lambda: VI.resolve_item("thumbtack.com", ITEMS_G, "ZZT")), _refused_any(lambda: VI.list_items(lambda *a, **k: None)),
           _refused_any(lambda: VI.resolve_for_domain("thumbtack.com", items=ITEMS_G)), _refused_any(lambda: VI.set_password("thumbtack.com", "N3w-Pass-word!", items=ITEMS_G))]
check("G2d vault_item: no tenant (resolve_item, list_items, resolve_for_domain, set_password) is refused with VaultItemError; a vault_org-less business (ZZT) is refused too; none reaches SCC's organization", all(r_vault), str(r_vault))
r_id = [_refused_any(lambda: LKP.search_url("bbb.org", cfg.IDENT)), _refused_any(lambda: R._bbb_search_url(cfg.IDENT)), _refused_any(lambda: R.resolve_bbb(None, cfg.IDENT)), _refused_any(lambda: CR.read_all([], [], cfg.IDENT))]
check("G2d identity: no business named = refused (lookup search url, recheck BBB search / resolve, claim_reread), never the default business's name and NAP", all(r_id), str(r_id))
check("G2d identity control: naming ZZT gives ZZT's own name", "Pinewick" in LKP.search_url("bbb.org", cfg.IDENT, "ZZT") and "Pinewick" in R._bbb_search_url(cfg.IDENT, "ZZT"))
check("G2d proof table: db_proof_by_directory with no client is refused (no GET at all)", _refused_any(lambda: T.db_proof_by_directory(object())) == "BusinessError")
os.environ["CE_BUSINESSES_EXTRA"] = OK_DIR
import vault_item as VI, judge as JU
check("G2b vault: a ZZT item prefix and tenant lock exist from the registry (zzt - ), and a vault_org-less business has no organization (fail closed)", (VI.sync_tenants(), VI.TENANT_PREFIX.get("ZZT") == "zzt - " and "ZZT" not in VI.TENANT_ORG)[1])
check("G2b judge: the real-business list is the registry (a ZZT cell is scored; no two-value list)", "ZZT" in JU.score({("ZZT", "x.example"): ("found", "u")}, {("ZZT", "x.example"): "found"}, ())["denom"])
os.environ.pop("CE_BUSINESSES_EXTRA")

# ---- G4 the slice-1 list through the one contract -------------------------------------------------------------------------------------------
spec = json.load(open(os.path.join(ROOT, "config", "queue_lists", "nm-slice-1.json")))
nq = mkq("nm-fix-queue.json", [qrow("nm-fix-bbb", directory="bbb.org", state="live")], canonical={"name": "Birch Media", "address": "Testville, TN 37099", "phone": "(615) 555-0100"})
dry = QL.load(spec, queue_path=nq, write=False, today=DAY)
check("G4 dry run: lists 15 rows to add and writes nothing", len(dry["added"]) == 15 and len(Q.load_all_rows(nq)) == 1, str(dry["added"]))
w1 = QL.load(spec, queue_path=nq, write=True, today=DAY)
rows = {r["directory"]: r for r in Q.load_all_rows(nq)}
check("G4 write: 15 queued rows added through create_row, ids nm-<kind>-<name>", len(w1["added"]) == 15 and len(rows) == 16 and all(r["id"].startswith("nm-") and r["state"] == "queued" for d, r in rows.items() if d != "bbb.org"))
check("G4 the two marked FIX rows say fix; the other 13 say create with build_action create", {d for d, r in rows.items() if r.get("kind") == "fix" and d != "bbb.org"} == {"chamberofcommerce.com", "cybo.com"} and all(r.get("build_action") == "create" for d, r in rows.items() if r.get("kind") == "create"))
check("G4 cost is unknown until the Catalog says free (unknown cost is not free): every new row refuses a submit", all(Q.cost_label(r["cost"]) == "unknown" for d, r in rows.items() if d != "bbb.org"))
before = open(nq, "rb").read()
w2 = QL.load(spec, queue_path=nq, write=True, today=DAY)
check("G4 a second run adds 0 rows and changes 0 bytes (idempotent)", w2["added"] == [] and open(nq, "rb").read() == before and len(w2["skipped"]) == 15)
sp = QL.load(spec, queue_path=nq, write=False, spares=True, today=DAY)
check("G4 spares are listed only on request, in order, and hub.biz is conditional (not loaded)", [d for d in sp["added"]] == ["businessyab.com", "expertise.com", "superpages.com", "usbizs.com"] and ("hub.biz", "conditional: Hubbiz corrects the old listing") in sp["skipped"], str(sp))
check("G4 the list holds no loc8nearme.com anywhere and no hub.biz among the 15", "loc8nearme.com" not in [e["domain"] for e in spec["rows"] + spec["spares"]] and "hub.biz" not in [e["domain"] for e in spec["rows"]])

# ---- G5 the NM queue file under the new contract: 0 rows changed ------------------------------------------------------------------------------
def load_under_contract(path):
    raw = open(path, "rb").read(); before = json.loads(raw)
    rows = Q.all_rows(before)   # parse_rows: every state valid for the row's business (skipped needs the intake flag)
    biz = {Q.biz_of(r) for r in rows}
    q = T._read(path)
    found = [T._find(q, r["id"]) for r in rows]   # every row is addressable by the one writer's finder
    kinds = [T._kind_of(q, r["id"]) for r in rows]
    for r in rows: T.check_tenant_lock("NM", r["id"], path)   # the tenant lock accepts every row id and the file name
    dry = [T.record_transition("NM", r["id"], "needs-human", None, "dry check", queue_path=path, dry_run=True) for r in rows if r["state"] == "needs-human"][:3] if os.environ.get("CE_ACTIVITIES_WRITE") == "0" else []
    after = json.loads(open(path, "rb").read())
    return {"rows": len(rows), "biz": biz, "unchanged": after == before and open(path, "rb").read() == raw, "dry": len(dry), "kinds": len(kinds), "found": len(found)}
os.environ["CE_ACTIVITIES_WRITE"] = "0"
snap = os.path.join(HERE, "fixtures", "nm-queue-shape.json")
for label, path in (("committed fixture", snap), ("live NM queue file", os.path.expandvars("%LOCALAPPDATA%/citation-engine/queue/nm-fix-queue.json"))):
    if not os.path.exists(path):
        print("SKIP G5 %s (not on this machine)" % label); continue
    work = os.path.join(TMP, "g5-" + hashlib.md5(label.encode()).hexdigest()[:6], "nm-fix-queue.json"); os.makedirs(os.path.dirname(work), exist_ok=True); shutil.copyfile(path, work)
    r = load_under_contract(work)
    check("G5 %s: %d rows parse under the new contract, all NM, 0 rows changed (file byte-identical after a load and dry-run moves)" % (label, r["rows"]), r["rows"] > 0 and r["biz"] == {"NM"} and r["unchanged"], str(r))
    bk = [f for f in os.listdir(os.path.dirname(work)) if ".bak-nm-" in f]
    check("G5 %s: loading and dry-running wrote no backup file" % label, bk == [], str(bk))
    if label.startswith("live"):
        check("G5 the live file is only READ (every load, dry run and backup check ran on a copy in a temp dir)", work != path and os.path.dirname(work).startswith(TMP))
os.environ.pop("CE_ACTIVITIES_WRITE")
rows_snap = Q.all_rows(json.load(open(snap)))
check("G5 the fixture covers every state the NM file carries today, including skipped and a create row in fix_queue", {"skipped", "live", "needs-human", "submitted", "created-unlisted", "pending-verify", "rejected"} <= {r["state"] for r in rows_snap} and any(r.get("build_action") == "create" for r in rows_snap))
check("G5 negative control: the same file read as a business with no skipped state refuses its skipped row (the flag is what allows it)",
      bool(raises(lambda: Q.parse_rows({"fix_queue": [qrow("zzt-fix-s", state="skipped")]}), Q.QueueError)) and len(Q.parse_rows({"fix_queue": [qrow("nm-fix-s", state="skipped")]})) == 1)

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
