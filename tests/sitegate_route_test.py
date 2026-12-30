"""Site guard cools the plain route and the Chrome route separately (t_1e47883f). No network, no browser: fetchers are fakes, urlopen is poisoned,
the ledger and logs are temp files. Run: python tests/sitegate_route_test.py"""
import os; os.environ["CE_DIRECTORIES_WRITE"] = "0"   # never write the prod Directory DB
import tmp_scope  # noqa: F401
import sys, json, tempfile, datetime, types, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="ce-sitegate-route-")
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_RUNS"] = os.path.join(TMP, "runs")
os.environ["CE_SITE_GUARD"] = os.path.join(TMP, "guard", "site-guard.json")
os.environ["CE_LOGS"] = os.path.join(TMP, "logs")
os.environ["CE_BUILD_LEASE"] = os.path.join(TMP, "build-chrome.lease")
os.environ["CE_ROWS"] = os.path.join(TMP, "rows.jsonl")
os.environ["CE_SHOTS"] = os.path.join(TMP, "shots")
os.environ["CE_SITE_GAP"] = "0"
os.environ.pop("CE_ACTIVITIES_WRITE", None)
sys.path.insert(0, os.path.join(HERE, "..", "job"))
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")   # fail closed, never the prod portal
import recheck as R
import sitegate as SG
import transitions as T
import proof as PR
import judge

def _no_net(*a, **k): raise AssertionError("network call attempted")
urllib.request.urlopen = _no_net

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f"  [{d}]" if d else ""), flush=True)

DAY = "2026-11-05"
CANON = {"name": "Alder Care Consulting & Solutions", "address": "100 Example, Exampleton KY 40000", "phone": "(502) 555-0101"}
IDENT = json.load(open(os.path.join(HERE, "test_identity.json"), encoding="utf-8"))
PAD = " Lorem ipsum dolor sit amet." * 12
GOOD = "Home\nAlder Care Consulting & Solutions\n100 Example\nExampleton, KY 40000\n(502) 555-0101\n" + PAD
CFP = "Just a moment...\nChecking your browser before accessing the site.\n"
QUOTA = "Bizapedia Pro\nYou've run out of free searches for today. Subscribe to continue." + PAD

def lines(path):
    try: return [json.loads(l) for l in open(path, encoding="utf-8")]
    except OSError: return []

def fresh_guard(**kw):
    d = tempfile.mkdtemp(dir=TMP)
    kw.setdefault("gap", 0)
    return SG.SiteGuard(path=os.path.join(d, "g.json"), logs=os.path.join(d, "logs"), **kw), os.path.join(d, "logs")

DOM = "walled.example"

# ---- A1 plain wall cools the plain route only ------------------------------------------------------------------------------
g, lg = fresh_guard()
check("A1 first plain reserve is granted", g.reserve(DOM, key="u0", route="plain")["ok"])
check("A1 plain wall is recorded", g.wall(DOM, "Cloudflare wall", url="https://walled.example/x", route="plain") is True)
p = g.reserve(DOM, key="u1", route="plain"); c = g.reserve(DOM, key="u2", route="chrome"); n = g.reserve(DOM, key="u3")
check("A1 later plain reserve refused, scope plain, says plain route", not p["ok"] and p.get("scope") == "plain" and "plain route" in p["why"], str(p))
check("A1 Chrome reserve of the same domain granted", c["ok"], str(c))
check("A1 a caller that passes no route is refused (never looser than today)", not n["ok"] and n.get("scope") == "plain", str(n))
w = lines(os.path.join(lg, "site-walls.jsonl"))
check("A1 one wall line with route plain and scope plain", len(w) == 1 and w[0]["route"] == "plain" and w[0]["scope"] == "plain" and w[0]["domain"] == DOM, str(w))
led = json.load(open(g.path))[DOM]
check("A1 ledger: cooldown_plain_until set, cooldown_until not", led.get("cooldown_plain_until", 0) > 0 and "cooldown_until" not in led, str(led))
check("A1 a second plain wall while the plain cooldown stands writes no new line", g.wall(DOM, "Cloudflare wall", route="plain") is False and len(lines(os.path.join(lg, "site-walls.jsonl"))) == 1)

# ---- A2 Chrome wall cools every route ------------------------------------------------------------------------------------------
g, lg = fresh_guard()
g.wall(DOM, "Cloudflare wall", url="https://walled.example/x", route="chrome")
p = g.reserve(DOM, key="u1", route="plain"); c = g.reserve(DOM, key="u2", route="chrome")
check("A2 Chrome wall: plain and Chrome both refused", not p["ok"] and not c["ok"] and p.get("scope") == "all" and c.get("scope") == "all", str((p, c)))
w = lines(os.path.join(lg, "site-walls.jsonl"))
check("A2 line says route chrome, scope all", len(w) == 1 and w[0]["route"] == "chrome" and w[0]["scope"] == "all", str(w))
g2, lg2 = fresh_guard(); g2.wall(DOM, "Cloudflare wall")
w2 = lines(os.path.join(lg2, "site-walls.jsonl"))
check("A2 a wall with no route is scope all and refuses both routes", w2[0]["scope"] == "all" and w2[0]["route"] is None and not g2.reserve(DOM, key="a", route="plain")["ok"] and not g2.reserve(DOM, key="b", route="chrome")["ok"], str(w2))

# ---- A3 quota page and 429 on the plain route cool every route ---------------------------------------------------------
for why in ("quota page: out of free searches", "HTTP 429 rate limit"):
    g, lg = fresh_guard(); g.wall(DOM, why, route="plain")
    p = g.reserve(DOM, key="u1", route="plain"); c = g.reserve(DOM, key="u2", route="chrome"); w = lines(os.path.join(lg, "site-walls.jsonl"))
    check("A3 plain route sees '%s': both routes refused" % why, not p["ok"] and not c["ok"], str((p, c)))
    check("A3 ... scope all, route plain on the line", w[0]["scope"] == "all" and w[0]["route"] == "plain", str(w))
check("A3 wall_scope table", [SG.wall_scope(*a) for a in (("plain", "Cloudflare wall"), ("chrome", "Cloudflare wall"), (None, "Cloudflare wall"), ("plain", "quota page: x"), ("plain", "HTTP 429 rate limit"), ("chrome", "HTTP 429 rate limit"))] == ["plain", "all", "all", "all", "all", "all"])

# ---- A3b an all-routes wall arriving under a plain cooldown ----------------------------------------------------------------
g, lg = fresh_guard(); g.wall(DOM, "Cloudflare wall", route="plain"); first = g.reserve(DOM, key="x", route="chrome")["ok"]
second = g.wall(DOM, "Cloudflare wall", route="chrome")
c = g.reserve(DOM, key="y", route="chrome"); w = lines(os.path.join(lg, "site-walls.jsonl")); led = json.load(open(g.path))[DOM]
check("A3b a Chrome wall under a standing plain cooldown sets cooldown_until, writes its line, closes Chrome", first and second is True and not c["ok"] and len(w) == 2 and [x["scope"] for x in w] == ["plain", "all"] and led.get("cooldown_until", 0) > 0, str((w, led)))
check("A3b a plain wall under an all-routes cooldown is a no-op", g.wall(DOM, "Cloudflare wall", route="plain") is False and len(lines(os.path.join(lg, "site-walls.jsonl"))) == 2)

# ---- A4 both cooldowns end at the next local 00:05 ---------------------------------------------------------------------------
def local(y, mo, d, h, mi): return datetime.datetime(y, mo, d, h, mi).timestamp()
for label, t0 in (("23:59", local(2027, 1, 5, 23, 59)), ("00:02", local(2027, 1, 6, 0, 2))):
    for route, key in (("plain", "cooldown_plain_until"), ("chrome", "cooldown_until")):
        g, lg = fresh_guard(now=lambda t0=t0: t0); g.wall(DOM, "Cloudflare wall", route=route)
        end = datetime.datetime.fromtimestamp(json.load(open(g.path))[DOM][key]); start = datetime.datetime.fromtimestamp(t0)
        check("A4 wall at %s on %s: ends at next local 00:05" % (label, route), end.time() == datetime.time(0, 5) and end.date() == start.date() + datetime.timedelta(days=1), str(end))

# ---- A5 gap and daily cap are per domain across routes -------------------------------------------------------------------
clock = [1_800_000_000.0]; slept = []
g, lg = fresh_guard(gap=60, now=lambda: clock[0], sleep=lambda s: (slept.append(s), clock.__setitem__(0, clock[0] + s)))
a = g.reserve("gap.example", key="https://gap.example/1", route="plain"); b = g.reserve("gap.example", key="https://gap.example/2", route="chrome")
check("A5 plain read then Chrome read of two URLs on one domain: the 60 s gap holds", a["ok"] and a["waited"] == 0 and b["ok"] and abs(b["waited"] - 60) < 0.01 and slept == [60.0], str((a, b, slept)))
gb, _ = fresh_guard(gap=0, caps={"bizapedia.com": 3}, now=lambda: clock[0], sleep=lambda s: None)
r = [gb.reserve("bizapedia.com", key="k%d" % i, route=("plain", "chrome")[i % 2]) for i in range(4)]
check("A5 bizapedia cap of 3 counts both routes", [x["ok"] for x in r] == [True, True, True, False] and "daily cap" in r[3]["why"], str(r))

# ---- A6 a ledger written by today's code ----------------------------------------------------------------------------------------
d6 = tempfile.mkdtemp(dir=TMP); p6 = os.path.join(d6, "old.json"); t6 = clock[0]
json.dump({DOM: {"cooldown_until": t6 + 3600, "last": t6 - 10, "last_key": "k", "day": "2027-01-05", "count": 4}}, open(p6, "w"), sort_keys=True)
g6 = SG.SiteGuard(path=p6, gap=0, now=lambda: t6, logs=os.path.join(d6, "logs"))
p = g6.reserve(DOM, key="a", route="plain"); c = g6.reserve(DOM, key="b", route="chrome"); n = g6.reserve(DOM, key="c")
check("A6 old ledger with a live cooldown_until refuses plain, Chrome and no route", not p["ok"] and not c["ok"] and not n["ok"], str((p, c, n)))
g6b = SG.SiteGuard(path=p6, gap=0, now=lambda: t6 + 7200, logs=os.path.join(d6, "logs"))
check("A6 ... and grants both once it has ended", g6b.reserve(DOM, key="a", route="plain")["ok"] and g6b.reserve(DOM, key="b", route="chrome")["ok"])

# ---- A7 two guard objects, one ledger file ---------------------------------------------------------------------------------------
d7 = tempfile.mkdtemp(dir=TMP); path7 = os.path.join(d7, "g.json")
ga = SG.SiteGuard(path=path7, gap=0, logs=os.path.join(d7, "logs")); gbb = SG.SiteGuard(path=path7, gap=0, logs=os.path.join(d7, "logs"))
ga.wall(DOM, "Cloudflare wall", route="plain")
cb = gbb.reserve(DOM, key="c", route="chrome"); pb = gbb.reserve(DOM, key="p", route="plain")
check("A7 B grants Chrome and refuses plain after A walled plain", cb["ok"] and not pb["ok"] and pb.get("scope") == "plain", str((cb, pb)))

# ---- A8 / A9 the weekly shape through guard_fetchers and the real discover_all -------------------------------------------
for _m in ("playwright", "playwright.sync_api", "owned_chrome"):
    sys.modules.setdefault(_m, types.ModuleType(_m))
sys.modules["playwright.sync_api"].sync_playwright = lambda: None
for _n in ("OwnedChrome", "window_count", "chrome_windows"): setattr(sys.modules["owned_chrome"], _n, lambda *a, **k: None)
import core, discover as D

YP, SP = "yellowpages.com", "superpages.com"
HARDNEG = ["https://www.yellowpages.com/louisville-ky/mip/alder-solutions-consulting-000001", "https://www.superpages.com/louisville-ky/bpp/alder-solutions-consulting-000001"]
HN_TEXT = "Alder Solutions Consulting\n900 Old Rd\nLouisville, KY 40202\n(502) 555-0000\n" + "directory filler text " * 60

class Seen:
    reqs = []   # (domain, route)
    urls = []   # (url, route)

def weekly(chrome_cf):
    """One weekly discovery over yellowpages.com + superpages.com for SCC with fake transports behind guard_fetchers. -> (rows, requests, guard, walls)"""
    Seen.reqs = []; Seen.urls = []
    class FakeHttp:
        name = "http"; block = None
        def fetch(self, url, label=""):
            Seen.reqs.append((SG.domain_of(url), "plain")); Seen.urls.append((url, "plain"))
            return core.Result(200, url, CFP, [])
    class FakeChrome:
        name = "chrome"; block = None; caption = ""
        def __init__(self, ctx=None, human=True, rec=None): pass
        def fetch(self, url, label=""):
            Seen.reqs.append((SG.domain_of(url), "chrome")); Seen.urls.append((url, "chrome"))
            if chrome_cf: return core.Result(200, url, CFP, [])
            return core.Result(200, url, HN_TEXT if "000001" in url else GOOD, [])
    class Ctx:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        cdp_url = "fixture"
        contexts = [None]
        def connect_over_cdp(self, u): return self
        @property
        def chromium(self): return self
    fcore = types.SimpleNamespace(Result=core.Result, HttpFetcher=FakeHttp, ChromeFetcher=FakeChrome)
    guard, logs = fresh_guard(gap=0)
    undo = SG.guard_fetchers(fcore, guard)
    out = os.path.join(tempfile.mkdtemp(dir=TMP), "rows.jsonl")
    saved = (D.DIRS, D.BIZS, D.OUT, D.HttpFetcher, D.ChromeFetcher, D.OwnedChrome, D.sync_playwright, D.IDENT, D.mapnap.lookup, D.own_search_box, D.GUARD)
    D.DIRS = [YP, SP]; D.BIZS = ["SCC"]; D.OUT = out; D.HttpFetcher = fcore.HttpFetcher; D.ChromeFetcher = fcore.ChromeFetcher
    D.OwnedChrome = Ctx; D.sync_playwright = Ctx; D.IDENT = dict(core.IDENT, HARDNEG=HARDNEG); D.GUARD = guard
    D.mapnap.lookup = lambda *a, **k: {"text": "", "url": "", "shot": "", "note": "stub", "verified": False, "results": 0, "links": []}
    D.own_search_box = lambda *a, **k: (core.Result(None, "", "", [], "stub"), "", "stub")
    D.KNOWN.clear(); D.SETTLED.clear(); D.TRIED.clear()
    try: D.discover_all()
    finally:
        (D.DIRS, D.BIZS, D.OUT, D.HttpFetcher, D.ChromeFetcher, D.OwnedChrome, D.sync_playwright, D.IDENT, D.mapnap.lookup, D.own_search_box, D.GUARD) = saved
        undo(); D.KNOWN.clear(); D.SETTLED.clear(); D.TRIED.clear()
    rows = [json.loads(l) for l in open(out, encoding="utf-8")]
    globals()["LAST_URLS"] = list(Seen.urls)
    return rows, list(Seen.reqs), guard, lines(os.path.join(logs, "site-walls.jsonl"))

def count(reqs, dom, route): return sum(1 for r in reqs if r == (dom, route))

rows8, reqs8, g8, walls8 = weekly(chrome_cf=False)
hn8 = [r for r in rows8 if r["kind"] == "hardneg"]
HN_REQ = [u for u, rt in LAST_URLS if rt == "chrome" and u in HARDNEG]; HN_PLAIN = [u for u, rt in LAST_URLS if rt == "plain"]
check("A8 plain route: Cloudflare text on yellowpages.com and superpages.com, Chrome reads the pages", len(hn8) == 2, str([(r["dir"], r["status"]) for r in hn8]))
check("A8 both hard negatives are `rejected`", [r["status"] for r in hn8] == ["rejected", "rejected"], str([(r["dir"], r["status"], r.get("err")) for r in hn8]))
check("A8 judge.hard_negative_ok is true", judge.hard_negative_ok(rows8, "000001") is True)
check("A8 the hardneg rows carry err (null when the read worked)", all("err" in r and r["err"] is None for r in hn8), str(hn8))
check("A8 exactly 1 plain request per domain (the wall refuses the other plain reads)", count(reqs8, YP, "plain") == 1 and count(reqs8, SP, "plain") == 1, str(reqs8))
hn_chrome = {d: sum(1 for r in reqs8 if r == (d, "chrome")) for d in (YP, SP)}
check("A8 Chrome reads each domain exactly 4 times (ladder 3 + 1 hard negative)", all(hn_chrome[d] == 4 for d in hn_chrome), str(hn_chrome))
check("A8 each hard-negative URL requested exactly once, on Chrome, never on plain", all(HN_REQ.count(u) == 1 for u in HARDNEG) and all(u not in HN_PLAIN for u in HARDNEG), str((HN_REQ, HN_PLAIN)))
check("A8 walls: two plain-scope lines, no all-scope line", sorted((w["domain"], w["scope"], w["route"]) for w in walls8) == [(SP, "plain", "plain"), (YP, "plain", "plain")], str(walls8))
print("A8 COUNTS plain: yellowpages.com=%d superpages.com=%d | chrome: yellowpages.com=%d superpages.com=%d (ladder %d + 1 hardneg each) | total=%d" % (
    count(reqs8, YP, "plain"), count(reqs8, SP, "plain"), hn_chrome[YP], hn_chrome[SP], hn_chrome[YP] - 1, len(reqs8)), flush=True)

rows9, reqs9, g9, walls9 = weekly(chrome_cf=True)
hn9 = [r for r in rows9 if r["kind"] == "hardneg"]
check("A9 Chrome also sees Cloudflare: the hard negatives are `couldnt`", len(hn9) == 2 and all(r["status"] == "couldnt" for r in hn9), str([(r["dir"], r["status"]) for r in hn9]))
check("A9 ... they carry the refusal in err", all((r.get("err") or "").startswith("site-guard:") for r in hn9), str([r.get("err") for r in hn9]))
check("A9 judge.hard_negative_ok is false", judge.hard_negative_ok(rows9, "000001") is False)
check("A9 one plain and one Chrome request per domain, every later read refused", all(count(reqs9, d, "plain") == 1 and count(reqs9, d, "chrome") == 1 for d in (YP, SP)), str(reqs9))
check("A9 the Chrome wall is scope all", {(w["domain"], w["scope"]) for w in walls9 if w["route"] == "chrome"} == {(YP, "all"), (SP, "all")}, str(walls9))
print("A9 COUNTS plain: yellowpages.com=%d superpages.com=%d | chrome: yellowpages.com=%d superpages.com=%d | total=%d" % (
    count(reqs9, YP, "plain"), count(reqs9, SP, "plain"), count(reqs9, YP, "chrome"), count(reqs9, SP, "chrome"), len(reqs9)), flush=True)

# ---- A10 recheck and Proof ------------------------------------------------------------------------------------------------------
class FakeDB:
    owner = "o"
    def __init__(self): self.calls = []
    def call(self, method, path, body=None, prefer=None): self.calls.append((method, path, body))

def row(rid, d, state, url, **kw):
    r = {"id": rid, "directory": d, "state": state, "mike_approval": None, "evidence_url": url, "listing_url": url, "history": []}
    r.update(kw); return r

def run(rows, plain, chrome, guard, use_chrome=True):
    p = os.path.join(tempfile.mkdtemp(dir=TMP), "q.json")
    json.dump({"canonical": CANON, "fix_queue": rows}, open(p, "w")); db = FakeDB()
    rec = lambda *a, **k: T.record_transition(*a, portal=db, activities=db, verification=db, directories=db, **k)
    res = R.recheck(json.load(open(p)), IDENT, plain=plain, chrome=chrome, record=rec, db=db, queue_path=p, today=DAY, guard=guard, include_live=True, use_chrome=use_chrome)
    return res, p, db

U = "https://a.example/biz/1"
def readers(plain_page=None, chrome_page=None):
    calls = []
    def plain(u, *a, **k): calls.append("plain"); return plain_page or R.Page(200, u, GOOD)
    def chrome(u, *a, **k): calls.append("chrome"); return chrome_page or R.Page(200, u, GOOD)
    return calls, plain, chrome

# plain route cooled (scope plain): recheck reads Chrome, returns its verdict
g, lg = fresh_guard(); g.wall("a.example", "Cloudflare wall", route="plain")
calls, plain, chrome = readers()
res, p, db = run([row("r1", "a.example", "live", U)], plain, chrome, g)
check("A10 recheck, plain cooled: plain NOT read, Chrome read once, verdict from Chrome", calls == ["chrome"] and res[0]["verdict"] == "match" and res[0].get("via") == "chrome", str((calls, res[0]["verdict"], res[0].get("via"))))
# scope all: no read, rate-limited, row untouched
g, lg = fresh_guard(); g.wall("a.example", "quota page: out of free searches", route="plain")
calls, plain, chrome = readers()
before = json.load(open(run([row("r1", "a.example", "live", U)], plain, chrome, g)[1]))
calls.clear(); g, lg = fresh_guard(); g.wall("a.example", "Cloudflare wall")   # no route = scope all
res, p, db = run([row("r1", "a.example", "live", U)], plain, chrome, g)
after = json.load(open(p))
check("A10 recheck, scope all: no read on either route, verdict rate-limited, row untouched, no DB write", calls == [] and res[0]["verdict"] == "rate-limited" and after["fix_queue"][0] == before["fix_queue"][0] and db.calls == [], str((calls, res[0]["verdict"])))
# Chrome wall: rate-limited, all routes cooled, never a mismatch
g, lg = fresh_guard()
calls, plain, chrome = readers(plain_page=R.Page(403, U, "", err="HTTP 403"), chrome_page=R.Page(200, U, CFP))
res, p, db = run([row("r1", "a.example", "live", U)], plain, chrome, g)
w = lines(os.path.join(lg, "site-walls.jsonl")); led = json.load(open(g.path))["a.example"]
check("A10 recheck, Chrome wall: rate-limited, never a mismatch, row untouched", res[0]["verdict"] == "rate-limited" and res[0]["after"] == res[0]["before"] and db.calls == [], str(res[0]["verdict"]))
check("A10 ... cools ALL routes (cooldown_until, scope all, route chrome)", led.get("cooldown_until", 0) > 0 and len(w) == 1 and w[0]["scope"] == "all" and w[0]["route"] == "chrome" and not g.reserve("a.example", key="z", route="plain")["ok"] and not g.reserve("a.example", key="z2", route="chrome")["ok"], str((w, led)))
# the plain route's own Cloudflare page, Chrome passes: a plain wall is never written by recheck, the verdict comes from Chrome
g, lg = fresh_guard()
calls, plain, chrome = readers(plain_page=R.Page(200, U, CFP))
res, p, db = run([row("r1", "a.example", "live", U)], plain, chrome, g)
check("A10 recheck, plain page is Cloudflare, Chrome passes: Chrome verdict, no wall line", calls == ["plain", "chrome"] and res[0]["verdict"] == "match" and lines(os.path.join(lg, "site-walls.jsonl")) == [], str((calls, res[0]["verdict"])))
# plain wall with no Chrome reader: the plain-route wall is scope plain
g, lg = fresh_guard()
calls, plain, _c = readers(plain_page=R.Page(200, U, CFP))
res, p, db = run([row("r1", "a.example", "live", U)], plain, None, g, use_chrome=False)
w = lines(os.path.join(lg, "site-walls.jsonl"))
check("A10 recheck, no Chrome reader, plain page is Cloudflare: rate-limited, wall on route plain / scope plain", res[0]["verdict"] == "rate-limited" and len(w) == 1 and w[0]["route"] == "plain" and w[0]["scope"] == "plain", str(w))
# get_page and the limited Page carry the scope
g, lg = fresh_guard(); g.wall("a.example", "Cloudflare wall", route="plain")
pg = R.guarded(lambda u: R.Page(200, u, GOOD), g, "plain")(U); pc = R.guarded(lambda u: R.Page(200, u, GOOD), g, "chrome")(U)
check("A10 a plain refusal is a limited Page with limited_scope plain; the Chrome read is granted", pg.limited and pg.limited_scope == "plain" and not pc.limited and pc.status == 200, str((pg.limited_scope, pc.limited)))
g, lg = fresh_guard(); g.wall("a.example", "Cloudflare wall")
pg = R.guarded(lambda u: R.Page(200, u, GOOD), g, "plain")(U)
check("A10 a scope-all refusal is limited_scope all and final in get_page", pg.limited_scope == "all" and R.get_page(U, plain=lambda u: pg, chrome=lambda u: (_ for _ in ()).throw(AssertionError("Chrome read after a scope-all refusal")))[1] == "plain")
g, lg = fresh_guard(); g.wall("a.example", "Cloudflare wall", route="plain")
pg = R.guarded(lambda u: R.Page(200, u, GOOD), g, "plain")(U)
check("A10 a scope-plain refusal is NOT final in get_page: Chrome is tried", R.get_page(U, plain=lambda u: pg, chrome=lambda u: R.Page(200, u, GOOD))[1] == "chrome")
g, lg = fresh_guard(); g.reserve("a.example", key="q", route="plain"); qpage = R.Page(200, "https://a.example/q", QUOTA)
pq = R.guarded(lambda u: qpage, g, "plain")(U)
check("A10 a quota page on the plain route is final (scope all), no Chrome read", pq.limited_scope == "all" and R.get_page(U, plain=lambda u: pq, chrome=lambda u: (_ for _ in ()).throw(AssertionError("Chrome read after a quota page")))[1] == "plain" and not g.reserve("a.example", key="n", route="chrome")["ok"])

# Proof (recheck_verdict)
g, lg = fresh_guard(); g.wall("a.example", "Cloudflare wall", route="plain")
calls, plain, chrome = readers()
v = PR.recheck_verdict(U, CANON, guard=g, plain=plain, chrome=chrome)
check("A10 Proof, plain cooled: Chrome is read, its verdict is returned", calls == ["chrome"] and v["verdict"] == "match", str((calls, v["verdict"])))
g, lg = fresh_guard(); g.wall("a.example", "Cloudflare wall")
calls, plain, chrome = readers()
v = PR.recheck_verdict(U, CANON, guard=g, plain=plain, chrome=chrome)
check("A10 Proof, scope all: no read, rate-limited", calls == [] and v["verdict"] == "rate-limited", str((calls, v["verdict"])))
g, lg = fresh_guard()
calls, plain, chrome = readers(plain_page=R.Page(403, U, "", err="HTTP 403"), chrome_page=R.Page(200, U, CFP))
v = PR.recheck_verdict(U, CANON, guard=g, plain=plain, chrome=chrome)
w = lines(os.path.join(lg, "site-walls.jsonl"))
check("A10 Proof, Chrome wall: rate-limited (never a mismatch), cools all routes", v["verdict"] == "rate-limited" and len(w) == 1 and w[0]["scope"] == "all" and w[0]["route"] == "chrome" and not g.reserve("a.example", key="z", route="plain")["ok"], str((v["verdict"], w)))

# other call sites name the route they really use
g, lg = fresh_guard(); seen = []
real_wall, real_reserve = g.wall, g.reserve
g.reserve = lambda d, key=None, route=None: (seen.append(("reserve", route)), real_reserve(d, key=key, route=route))[1]
g.wall = lambda d, why, url=None, row=None, route=None: (seen.append(("wall", route)), real_wall(d, why, url=url, row=row, route=route))[1]
lk = SG.guard_mapnap(lambda *a, **k: {"text": "Just a moment", "url": "", "verified": True, "results": 1, "links": []}, g)
lk(None, None, "google.com", "SCC", "search", "q", "c", "tag")
check("A10 map boxes pass route chrome to reserve and wall", seen == [("reserve", "chrome"), ("wall", "chrome")], str(seen))
import build_proof as BP
seen.clear(); BP.guarded_goto(types.SimpleNamespace(goto=lambda *a, **k: types.SimpleNamespace(status=200)), g, "yelp.com", "https://www.yelp.com/")
check("A10 build_proof passes route chrome to reserve", seen == [("reserve", "chrome")], str(seen))
vs = open(os.path.join(HERE, "..", "job", "verify_send.py"), encoding="utf-8").read()
vr = [l for l in vs.splitlines() if "guard().reserve(" in l]
check("A10 verify_send names no route (transport unknown at the call): never looser than today", len(vr) == 2 and all("route=" not in l for l in vr), str(vr))

# ==== round 2 (review comment 979) =========================================================================================

# ---- R1 --replay keeps the scope: same verdict and same via as the live run ----------------------------------------------
def run_store(plain, chrome, guard, store, rows=None):
    p = os.path.join(tempfile.mkdtemp(dir=TMP), "q.json")
    json.dump({"canonical": CANON, "fix_queue": rows or [row("r1", "a.example", "live", U)]}, open(p, "w")); db = FakeDB()
    rec = lambda *a, **k: T.record_transition(*a, portal=db, activities=db, verification=db, directories=db, **k)
    return R.recheck(json.load(open(p)), IDENT, plain=plain, chrome=chrome, record=rec, db=db, queue_path=p, today=DAY, guard=guard, include_live=True, use_chrome=True, store=store)

pages = os.path.join(TMP, "pages-r1")
g, lg = fresh_guard(); g.wall("a.example", "Cloudflare wall", route="plain")
calls, plain, chrome = readers()
live = run_store(plain, chrome, g, R.PageStore(pages))
saved = {f: json.load(open(os.path.join(pages, f), encoding="utf-8")) for f in sorted(os.listdir(pages))}
check("R1 live run, plain cooled: Chrome read only, verdict match via chrome", calls == ["chrome"] and live[0]["verdict"] == "match" and live[0].get("via") == "chrome", str((calls, live[0]["verdict"], live[0].get("via"))))
check("R1 the saved plain page carries limited_scope plain", any(f.startswith("plain-") and j.get("limited_scope") == "plain" for f, j in saved.items()), str({f: j.get("limited_scope") for f, j in saved.items()}))
rs = R.PageStore(pages, replay=True)
rep = run_store(rs.replaying("plain"), rs.replaying("chrome"), None, None)
check("R1 replay of that folder: same verdict and same via as the live run", rep[0]["verdict"] == live[0]["verdict"] and rep[0].get("via") == live[0].get("via"), str((rep[0]["verdict"], rep[0].get("via"), live[0]["verdict"], live[0].get("via"))))
# a page saved before the scope existed (no limited_scope key): a limited page is final, the Chrome file is never read
old = os.path.join(TMP, "pages-r1-legacy"); os.makedirs(old)
pth = R.PageStore(old, replay=True)._path("plain", U)
json.dump({"url": U, "status": 0, "final": U, "text": "", "links": [], "err": "site guard: cooldown", "html": None, "limited": "cooldown until tomorrow", "unstable": None}, open(pth, "w", encoding="utf-8"))
json.dump({"url": U, "status": 200, "final": U, "text": GOOD, "links": [], "err": None, "html": None, "limited": None, "unstable": None}, open(pth.replace("plain-", "chrome-"), "w", encoding="utf-8"))
rs2 = R.PageStore(old, replay=True); chrome_reads = []
rd = rs2.replaying("chrome")
rep2 = run_store(rs2.replaying("plain"), lambda u, *a, **k: (chrome_reads.append(u), rd(u, *a, **k))[1], None, None)
check("R1 legacy saved page (limited, no limited_scope) replays rate-limited and the Chrome file is not read", rep2[0]["verdict"] == "rate-limited" and chrome_reads == [], str((rep2[0]["verdict"], chrome_reads)))

# ---- R2 a walled SEARCH page: the wall is the route that produced the page (Chrome) -> scope all -----------------------------
for label, dom in (("bbb.org search", "bbb.org"), ("search_url_for search", "us-business.info")):
    g, lg = fresh_guard()
    calls = []
    def plain(u, *a, **k): calls.append(("plain", u)); return R.Page(403, u, "", err="HTTP 403")
    def chrome(u, *a, **k): calls.append(("chrome", u)); return R.Page(200, u, CFP)
    r_ = row("s1", dom, "live", None, listing_url=None, evidence_url=None)
    res, pq, db = run([r_], plain, chrome, g)
    w = lines(os.path.join(lg, "site-walls.jsonl"))
    check("R2 %s: Chrome search page is Cloudflare text -> rate-limited" % label, res[0]["verdict"] == "rate-limited" and [c[0] for c in calls] == ["plain", "chrome"], str((res[0]["verdict"], calls)))
    check("R2 %s: one wall line, route chrome, scope all" % label, len(w) == 1 and w[0]["route"] == "chrome" and w[0]["scope"] == "all" and w[0]["domain"] == dom, str(w))
    check("R2 %s: both routes refused after it" % label, not g.reserve(dom, key="k1", route="plain")["ok"] and not g.reserve(dom, key="k2", route="chrome")["ok"])

# ---- R3 build_proof.main: the challenge-page wall names the Chrome route ---------------------------------------------------
class _BPage:
    url = "https://www.yelp.com/"
    def evaluate(self, *a, **k): return "UA"
    def goto(self, url, **k): return types.SimpleNamespace(status=200)
    def wait_for_timeout(self, *a, **k): pass
    def inner_text(self, *a, **k): return CFP
    def content(self): return ""
    def screenshot(self, **k): pass
    def title(self): return "t"
    def close(self): pass
class _BCtx:
    cdp_url = "fixture"
    def __enter__(self): return self
    def __exit__(self, *a): return False
class _BPw:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    @property
    def chromium(self): return self
    def connect_over_cdp(self, u): return types.SimpleNamespace(contexts=[types.SimpleNamespace(new_page=lambda: _BPage())])
_had_bc = "build_chrome" in sys.modules; _old_bc = sys.modules.get("build_chrome"); _spw = sys.modules["playwright.sync_api"].sync_playwright
sys.modules["build_chrome"] = types.SimpleNamespace(build_chrome=lambda *a, **k: _BCtx())
sys.modules["playwright.sync_api"].sync_playwright = lambda: _BPw()
import build_proof as BP
_ts = BP.time.sleep; BP.time.sleep = lambda *a, **k: None; _wc = sys.modules["owned_chrome"].window_count; sys.modules["owned_chrome"].window_count = lambda *a, **k: 0
g, lg = fresh_guard()
try: BP.main(os.path.join(TMP, "bp-out"), guard=g)
finally:
    BP.time.sleep = _ts; sys.modules["owned_chrome"].window_count = _wc; sys.modules["playwright.sync_api"].sync_playwright = _spw
    if _had_bc: sys.modules["build_chrome"] = _old_bc
    else: sys.modules.pop("build_chrome", None)
w = [x for x in lines(os.path.join(lg, "site-walls.jsonl")) if x["domain"] == "yelp.com"]
check("R3 build_proof.main challenge page: one wall line for yelp.com, route chrome, scope all", len(w) == 1 and w[0]["route"] == "chrome" and w[0]["scope"] == "all", str(w))
check("R3 ... and both routes are refused after it", not g.reserve("yelp.com", key="z1", route="plain")["ok"] and not g.reserve("yelp.com", key="z2", route="chrome")["ok"])

# ---- R5 own-search box: behaviour, not source text -------------------------------------------------------------------------
class _Sentinel(Exception): pass
class _SCtx:
    def __init__(self): self.new_page_calls = 0
    def new_page(self): self.new_page_calls += 1; raise _Sentinel()
_sg = D.GUARD
try:
    g, lg = fresh_guard(); g.wall("hotfrog.com", "Cloudflare wall", route="plain"); D.GUARD = g; cx = _SCtx(); got = None
    try: D.own_search_box(cx, None, "hotfrog.com", "SCC", "t")
    except _Sentinel: got = "sentinel"
    check("R5 own-search, plain cooled: the reserve (route chrome) is granted, the Chrome page is opened", got == "sentinel" and cx.new_page_calls == 1, str((got, cx.new_page_calls)))
    g, lg = fresh_guard(); g.wall("hotfrog.com", "Cloudflare wall", route="chrome"); D.GUARD = g; cx = _SCtx()
    r_ = D.own_search_box(cx, None, "hotfrog.com", "SCC", "t")
    check("R5 own-search, scope all: refused with site-guard:, no page opened", cx.new_page_calls == 0 and str(r_[2]).startswith("site-guard:"), str((cx.new_page_calls, r_[2])))
finally: D.GUARD = _sg


print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
