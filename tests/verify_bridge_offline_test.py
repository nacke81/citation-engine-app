"""t_6e1f9668: the bridge logs the real reason class, alerts once when the portal is unreachable, and never starts a send run for a stale request.
t_0827d363: the alert is time based (OFFLINE_ALERT_S = 300), not a pass count: a 45 s DNS blip files no card.
Real portal.Portal with a fake opener. No network, no live portal, no card runner but the fake. Run: python tests/verify_bridge_offline_test.py. Exit 1 on any failure."""
import tmp_scope  # noqa: F401
import contextlib, datetime, io, json, os, socket, sys, tempfile, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()
os.environ["CE_LOGS"] = os.path.join(TMP, "logs")
os.environ["CE_SITE_GUARD"] = os.path.join(TMP, "guard.json")
os.environ["CE_VERIFY_DIRECTORIES"] = os.path.join(HERE, "verify_directories_fixture.json")
os.environ["CE_NO_CARDS"] = "1"
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json"); os.environ["CE_RUNS"] = tempfile.mkdtemp()
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "job"))
import os as _fo; _fo.environ["CE_PORTAL_ENV"] = _fo.path.join(_fo.path.dirname(_fo.path.abspath(__file__)), "no-such-portal.env")  # fail closed, never the prod portal
import verify_fakes as F
import verify_bridge as B
import portal as P

KEY = "sbp_SECRETKEY_0123456789abcdef"
ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ((" [%s]" % (d,)) if d != "" else ""), flush=True)

def quiet(fn, *a, **kw):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        r = fn(*a, **kw)
    return r, out.getvalue() + err.getvalue()

class Opener:
    """Fake urlopen. mode: 'dns' | 'timeout' | 'refused' | 'http503' | 'ok'."""
    def __init__(self, mode): self.mode, self.n = mode, 0
    def __call__(self, req):
        self.n += 1
        if self.mode == "dns": raise urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed " + KEY))
        if self.mode == "timeout": raise urllib.error.URLError(socket.timeout("timed out"))
        if self.mode == "refused": raise urllib.error.URLError(ConnectionRefusedError(10061, "refused"))
        if self.mode == "http503":
            raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", {}, io.BytesIO(json.dumps({"code": "XX000", "message": "body " + KEY}).encode()))
        return _Resp(b"[]")

class _Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False

def real_portal(mode): return P.Portal("https://example.invalid", KEY, opener=Opener(mode))

def reset_state():
    p = B._state_path()
    if os.path.exists(p): os.remove(p)

def state(): return json.load(open(B._state_path()))

def pass_(mode, cards, now=F.NOW):
    pt = real_portal(mode)
    rpc = B.VerifyRpc(pt)
    return quiet(B.run_pass, pt, rpc, now, lambda *a, **k: object(), cards)

def T(sec): return F.NOW + datetime.timedelta(seconds=sec)

# ---- 1. reason class in the log, never the key or a body -------------------------------------------------------------------------
for mode, want in (("dns", "URLError getaddrinfo"), ("timeout", "URLError timeout"), ("refused", "URLError refused"), ("http503", "HTTPError 503")):
    reset_state()
    _, text = pass_(mode, F.FakeCards())
    check("1 %s: log carries '%s'" % (mode, want), want in text, text.splitlines()[0] if text else "")
    check("1 %s: log has no key, no body, no host" % mode, KEY not in text and "SECRETKEY" not in text and "XX000" not in text and "example.invalid" not in text and "body " not in text)
    check("1 %s: every failed line names a class beyond PortalWriteError" % mode,
          all(want in l for l in text.splitlines() if " failed:" in l and "card" not in l), [l for l in text.splitlines() if " failed:" in l][:1])

# ---- 1b. fallback: an exception with NO network class in its chain -> the type name only, never its text ----------------------------
class StubPortal:
    def __init__(self, exc): self.exc = exc
    def call(self, method, path, body=None, prefer=None): raise self.exc
HOSTBODY = "https://example.invalid/rest/v1/rpc/x body-secret-payload " + KEY
for label, exc, tname in (("PortalWriteError plain message", P.PortalWriteError(HOSTBODY), "PortalWriteError"), ("RuntimeError plain message", RuntimeError(HOSTBODY), "RuntimeError")):
    reset_state(); sp = StubPortal(exc)
    _, text = quiet(B.run_pass, sp, B.VerifyRpc(sp), F.NOW, lambda *a, **k: object(), F.FakeCards())
    failed = [l for l in text.splitlines() if " failed:" in l and "card" not in l]
    check("1b %s: logged as the type name" % label, bool(failed) and all(l.rstrip().endswith("failed: %s: %s" % (tname, tname)) for l in failed), failed[:1])
    check("1b %s: no key, no body, no host in the log" % label, KEY not in text and "SECRETKEY" not in text and "body-secret" not in text and "example.invalid" not in text and "rest/v1" not in text)
    check("1b %s: not counted as unreachable" % label, not os.path.exists(B._state_path()) or state()["consecutive"] == 0)

# ---- 2. unreachable for OFFLINE_ALERT_S (time, not pass count) -> one card ---------------------------------------------------------
check("2 threshold is 300 s", B.OFFLINE_ALERT_S == 300)
reset_state(); cards = F.FakeCards()
def offline_keys(): return [k for k in cards.by_key if k.startswith("verify-bridge-offline:")]
def offline_argvs(): return [a for a in cards.argvs if any(x.startswith("Verify bridge offline") for x in a)]
# the 12/15 blip: 3 sub-passes 15 s apart, then the portal answers in the same tick
for s_ in (0, 15, 30): pass_("dns", cards, now=T(s_))
check("2 a 45 s blip (3 passes) files no card", offline_keys() == [] and offline_argvs() == [] and state()["consecutive"] == 3 and state()["alerted"] is False)
good = F.StrictPortal(requests=[], verifications=[])
_, tr = quiet(B.run_pass, good, B.VerifyRpc(good), T(45), lambda *a, **k: object(), cards)
check("2 blip recovery logs the pass count and resets state", "portal reachable again after 3 unreachable passes" in tr and state() == {"consecutive": 0, "since": "", "alerted": False}, tr)
# a real outage: 15 s passes from T(100)
base = 100
for s_ in range(0, 285, 15): pass_("dns", cards, now=T(base + s_))
check("2 no card at 270 s unreachable (still under 300 s)", offline_keys() == [] and offline_argvs() == [])
pass_("dns", cards, now=T(base + 299))
check("2 no card at 299 s", offline_keys() == [] and offline_argvs() == [])
_, t5 = pass_("dns", cards, now=T(base + 300))
check("2 exactly one card at 300 s unreachable", len(offline_keys()) == 1 and len(offline_argvs()) == 1, len(offline_argvs()))
argv = cards.by_key[offline_keys()[0]]
title = argv[argv.index("create") + 1]
body = argv[argv.index("--body") + 1]
check("2 title is 'Verify bridge offline: portal unreachable since <time>'", title.startswith("Verify bridge offline: portal unreachable since ") and len(title) > 52, title)
check("2 body says 'for 5 min', not passes", "for 5 min (first failure" in body and "passes in a row" not in body, body[:90])
check("2 card goes to the reviewer board and assignee, same path as the VERIFY NOW cards",
      argv[argv.index("--board") + 1] == B.card_argv(F.RID, "starting", 700)[B.card_argv(F.RID, "starting", 700).index("--board") + 1]
      and argv[argv.index("--assignee") + 1] == B.card_argv(F.RID, "starting", 700)[B.card_argv(F.RID, "starting", 700).index("--assignee") + 1] and "--workspace" in argv)
check("2 card text has no key and no body", KEY not in " ".join(argv) and "XX000" not in " ".join(argv))
check("2 the alerting pass logs the unreachable count", "in a row" in t5)
for s_ in (315, 330, 600): pass_("dns", cards, now=T(base + s_))
check("2 no duplicate while the outage lasts (state alerted, runner launched once)", len(offline_keys()) == 1 and len(offline_argvs()) == 1 and state()["alerted"] is True)
check("2 state file is under the logs dir", B._state_path().startswith(os.environ["CE_LOGS"]) and os.path.exists(B._state_path()))
n_unreach = state()["consecutive"]
_, tr = quiet(B.run_pass, good, B.VerifyRpc(good), T(base + 700), lambda *a, **k: object(), cards)
check("2 recovery line logged once with the pass count", tr.count("portal reachable again after %d unreachable passes" % n_unreach) == 1, tr)
check("2 state cleared after recovery", state() == {"consecutive": 0, "since": "", "alerted": False})
_, tr2 = quiet(B.run_pass, good, B.VerifyRpc(good), T(base + 715), lambda *a, **k: object(), cards)
check("2 no second recovery line", "reachable again" not in tr2)
# a new outage after recovery files a new card (new since)
for s_ in (3600, 3900): pass_("dns", cards, now=T(s_))
check("2 a new outage files its own card", len(offline_keys()) == 2)

# ---- 3. what must NOT count ---------------------------------------------------------------------------------------------------------
reset_state(); c2 = F.FakeCards()
for s_ in range(0, 600, 60): pass_("http503", c2, now=T(s_))
check("3 HTTP 503 passes (portal answered) never count or alert", [k for k in c2.by_key if k.startswith("verify-bridge-offline")] == [])
check("3 HTTP 503 leaves no outage state", not os.path.exists(B._state_path()) or state()["consecutive"] == 0)
reset_state(); c3 = F.FakeCards()
pass_("dns", c3, now=T(0)); pass_("dns", c3, now=T(200))
good2 = F.StrictPortal(requests=[], verifications=[]); quiet(B.run_pass, good2, B.VerifyRpc(good2), T(250), lambda *a, **k: object(), c3)
pass_("dns", c3, now=T(400)); pass_("dns", c3, now=T(500))
check("3 control: a reachable pass in the middle restarts the outage clock (no card at 200+100 s)", [k for k in c3.by_key if k.startswith("verify-bridge-offline")] == [] and state()["consecutive"] == 2)
# mixed pass: one call answered, others dead -> not an unreachable pass
class Mixed:
    def __init__(self): self.n = 0
    def call(self, m, path, body=None, prefer=None):
        self.n += 1
        if self.n == 1: return []
        raise P.PortalWriteError("x") from urllib.error.URLError(socket.gaierror(11001, "x"))
reset_state(); c4 = F.FakeCards()
for s_ in range(0, 1200, 300): quiet(B.run_pass, Mixed(), None or B.VerifyRpc(Mixed()), T(s_), lambda *a, **k: object(), c4)
check("3 a pass where the portal answered once is not counted", [k for k in c4.by_key if k.startswith("verify-bridge-offline")] == [])

# ---- 4. a failed card is retried, still one card lands -----------------------------------------------------------------------------
reset_state()
class FlakyOnce(F.FakeCards):
    def __init__(self): super().__init__(); self.fail = True
    def __call__(self, argv, **kw):
        if self.fail and "Verify bridge offline" in " ".join(argv): self.fail = False; raise OSError("hermes missing")
        return super().__call__(argv, **kw)
fc = FlakyOnce()
for s_ in (0, 150, 300): pass_("dns", fc, now=T(s_))
check("4 card failure at 300 s leaves alerted False", state()["alerted"] is False and [k for k in fc.by_key if k.startswith("verify-bridge-offline")] == [])
pass_("dns", fc, now=T(315)); pass_("dns", fc, now=T(330))
check("4 retried on the next pass, exactly one card, then quiet", len([k for k in fc.by_key if k.startswith("verify-bridge-offline")]) == 1 and state()["alerted"] is True)

# ---- 5. stale claim: swept, not started --------------------------------------------------------------------------------------------
reset_state()
def stale_case(age_s):
    p = F.StrictPortal(requests=[F.request(age_s=age_s)], verifications=[F.verification()])
    cards = F.FakeCards(); spawned = []
    orig = B.stale_requests; B.stale_requests = lambda *a, **k: []   # the pass's sweep list saw nothing (the portal was down then); the row is claimed afterwards
    try:
        res, text = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, lambda argv, **kw: spawned.append(argv) or object(), cards)
    finally: B.stale_requests = orig
    return p, res, text, cards, spawned
p, res, text, cards, spawned = stale_case(19 * 60)
check("5 a 19-minute-old request starts no send run", spawned == [] and res["started"] == [])
check("5 it is swept first: could_not_start/timeout + a VERIFY NOW card", p.requests[F.RID]["status"] == "could_not_start" and F.RID in res["swept"] and "verify-now:" + F.RID in cards.by_key, p.requests[F.RID]["status"])
check("5 the log says why", "not starting" in text and "swept %s" % F.RID in text)
p, res, text, cards, spawned = stale_case(5 * 60)
check("5 control: a 5-minute-old request still starts", len(spawned) == 1 and res["started"] == [F.RID] and p.requests[F.RID]["status"] == "starting")
p, res, text, cards, spawned = stale_case(599)
check("5 control: 599 s still starts (edge)", len(spawned) == 1)
p, res, text, cards, spawned = stale_case(600)
check("5 edge: 600 s is swept, not started", spawned == [] and res["swept"] == [F.RID])

print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
