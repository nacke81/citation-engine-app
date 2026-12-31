"""Recheck reads a phone hidden behind Localstar's "Show phone" (t_60bc57bc). Run: python tests/recheck_reveal_test.py (CI). No network.
Fixture: tests/fixtures/recheck/localstar.html (static page, phone masked as "(270) 8" + bullets) + localstar_reveal.json (the page's own POST answer).
Two layers: (1) a fake page with a simulated clock (runs everywhere); (2) real Playwright Chromium with `page.route` mocks (skipped, with a printed note, when no Chromium).
Mutants (RECHECK_MUTANT env) reload job/recheck.py with one line changed and must go red."""
import os; os.environ["CE_DIRECTORIES_WRITE"] = "0"
import sys, re, types, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
JOB = os.path.join(HERE, "..", "job")
sys.path.insert(0, JOB)
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")   # placeholders; never the runtime identity file
import recheck as R

def _no_net(*a, **k): raise AssertionError("network call attempted")
urllib.request.urlopen = _no_net

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f"  [{d}]" if d else ""), flush=True)

FX = os.path.join(HERE, "fixtures", "recheck")
def rd(n): return open(os.path.join(FX, n), encoding="utf-8").read()
HTML, REVEAL = rd("localstar.html"), rd("localstar_reveal.json")
CANON = {"name": "Alder Care Consulting & Solutions", "address": "100 Example Drive, Exampleton KY 40000", "phone": "(270) 841-2550"}
URL = "https://www.localstar.org/alder-care-consulting-and-solutions"
MASKED = "(270) 8\u2022\u2022-\u2022\u2022\u2022\u2022"

def mutant_unchanged(src):
    m = types.ModuleType("recheck_unchanged"); m.__file__ = os.path.join(JOB, "recheck.py"); exec(compile(src, m.__file__, "exec"), m.__dict__); return m

def mutant(name, old, new):
    src = open(os.path.join(JOB, "recheck.py"), encoding="utf-8").read()
    if old not in src: check("mutant anchor present: " + name, False, "line to mutate is gone (the reveal wait is not in this recheck.py)"); return mutant_unchanged(src)
    m = types.ModuleType("recheck_mut_" + name); m.__file__ = os.path.join(JOB, "recheck.py")
    exec(compile(src.replace(old, new, 1), m.__file__, "exec"), m.__dict__)
    return m

def verdict(mod, text, raw):
    return mod.compare(text, CANON, raw)

# ---- layer 1: fake page, simulated clock ----------------------------------------------------------------------------------------
BODY = "Alder Care Consulting & Solutions\nSenior Care Consultant in Exampleton, KY\nAddress 100 Example Drive, Exampleton, KY 40000\nPhone %s Show phone\nWebsite aldercare.example\n" + "Listing 312370 on Localstar. " * 12
class Fake:
    """Click starts a reveal that answers `delay` ms later with `phone` (None = the POST failed)."""
    def __init__(s, delay=2500, phone="(270) 841-2550"): s.delay, s.phone, s.clock, s.t_click = delay, phone, 0, None; s.waits = []
    def goto(s, u, **k): return type("R", (), {"status": 200})()
    def wait_for_timeout(s, ms): s.clock += ms; s.waits.append(ms)
    def _shown(s): return s.phone if (s.t_click is not None and s.phone and s.clock - s.t_click >= s.delay) else MASKED
    def inner_text(s, sel, **k): return BODY % s._shown()
    def evaluate(s, js, *a):
        if "bare" in js: s.t_click = s.clock; return 1
        return []
    def content(s): return "<html><body>" + (BODY % s._shown()) + "</body></html>"

def fake_read(mod, **kw):
    pg = Fake(**kw); st, text, links, raw = mod.read_rendered(pg, URL, 30, CANON)
    return pg, text, raw

def phone_of(c): return re.sub(r"\D", "", c["nap"].get("phone", "") if isinstance(c.get("nap"), dict) else "")

pg, text, raw = fake_read(R)
c = verdict(R, text, raw)
check("a fake: reveal answering after 2.5 s is read -> match", c["verdict"] == "match" and "841-2550" in text and not c["masked"], str(c))
check("a fake: phone read is 2708412550", "2708412550" in re.sub(r"\D", "", str(c["nap"])), str(c["nap"]))
check("a fake: the wait is bounded (<= 6 s after the click)", pg.clock - pg.t_click <= getattr(R, "REVEAL_MAX_MS", 1500) + 500, str(pg.clock - pg.t_click))
pg, text, raw = fake_read(R, phone=None)
c = verdict(R, text, raw)
check("b fake: reveal fails -> nap-incomplete, gaps [phone], not mismatch", c["verdict"] == "nap-incomplete" and c["gaps"] == ["phone"] and not c["wrong"], str(c))
check("b fake: a failed reveal is waited on for the full 6 s bound, no longer", 6000 <= pg.clock - pg.t_click <= 6500, str(pg.clock - pg.t_click))
pg, text, raw = fake_read(R, phone="(270) 841-9999")
c = verdict(R, text, raw)
check("c fake: revealed wrong number -> mismatch phone", c["verdict"] == "mismatch" and c["wrong"] and c["wrong"][0][0] == "phone", str(c))
pg, text, raw = fake_read(R, delay=0)
check("fast reveal still reads (no extra wait needed)", verdict(R, text, raw)["verdict"] == "match")

# d: the masked prefix alone is never a match (Nate: four visible digits do not prove the number)
c = verdict(R, BODY % MASKED, None)
check("d masked prefix '(270) 8' + bullets, no reveal: nap-incomplete, gap phone", c["verdict"] == "nap-incomplete" and c["gaps"] == ["phone"] and not c["wrong"] and not c["masked"], str(c))
check("d masked_match is not True for the prefix", R.masked_match(MASKED, "2708412550") is None or R.masked_match(MASKED, "2708412550") is False)
# kept: the existing masked behaviors
check("kept: +127****2550 still masked-matches", R.masked_match("+127" + "*" * 4 + "2550", "2708412550") is True)
check("kept: (270) 841-2*** trailing stars still masked-matches", R.masked_match("(270) 841-2***", "2708412550") is True)

# mutants on layer 1
m = mutant("nowait", "REVEAL_MAX_MS = 6000", "REVEAL_MAX_MS = 1500")
pg, text, raw = fake_read(m); c = verdict(m, text, raw)
check("mutant wait removed: a): red (not a match)", c["verdict"] != "match", c["verdict"])
# two edits in one module: the guard gone, and the regex taking a one-digit prefix
src = open(os.path.join(JOB, "recheck.py"), encoding="utf-8").read()
src = src.replace("if not suf and len(pre) < 6: return False", "pass", 1).replace(r"\d{3}[\s.\-]{0,2}\d{0,2})\s*[*\u2022]{2,})", r"\d{1,3}[\s.\-]{0,2}\d{0,2})\s*[*\u2022\-]{2,})", 1)
mp = types.ModuleType("recheck_mut_prefix_match"); mp.__file__ = os.path.join(JOB, "recheck.py"); exec(compile(src, mp.__file__, "exec"), mp.__dict__)
c = mp.compare(BODY % MASKED, CANON, None)
check("mutant masked-prefix-as-match: d) red (prefix reads as a match)", c["verdict"] == "match", str(c))

# ---- layer 2: real Chromium, Playwright route mocks ----------------------------------------------------------------------------------
def real_layer():
    try:
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start(); br = pw.chromium.launch()
    except Exception as e:
        print("SKIP real-Chromium layer (no Playwright Chromium here): " + type(e).__name__); return
    R.STABLE_POLL_MS = 300   # the stability polls are not what is under test
    def run(mod, reveal_status, reveal_body, delay_ms):
        ctx = br.new_context(); pg = ctx.new_page(); posts = []
        def page_route(route): route.fulfill(status=200, content_type="text/html; charset=utf-8", body=HTML)
        def reveal_route(route):
            posts.append((route.request.method, route.request.headers.get("x-token")))
            route.fulfill(status=reveal_status, content_type="application/json", body=reveal_body)
        # the answer is slow in the PAGE (a route handler that sleeps would freeze the reader's own waits too)
        pg.add_init_script("(() => { const f = window.fetch; window.fetch = (u, o) => String(u).includes('/reveal/') ? new Promise(r => setTimeout(r, %d)).then(() => f(u, o)) : f(u, o); })()" % delay_ms)
        pg.route("**/alder-care-consulting-and-solutions", page_route); pg.route("**/reveal/312370", reveal_route)
        try:
            st, text, links, raw = mod.read_rendered(pg, URL, 6, CANON)
        finally: ctx.close()
        return text, raw, posts
    text, raw, posts = run(R, 200, REVEAL, 2500); c = verdict(R, text, raw)
    check("a real: Localstar fixture, reveal after 2.5 s -> match, phone 2708412550", c["verdict"] == "match" and "2708412550" in re.sub(r"\D", "", str(c["nap"])), str(c))
    check("a real: the page's own POST carried its data-token", posts == [("POST", "tok-312370-abc")], str(posts))
    text, raw, posts = run(R, 403, '{"error":"forbidden"}', 0); c = verdict(R, text, raw)
    check("b real: reveal 403 -> nap-incomplete, gaps [phone], not mismatch", c["verdict"] == "nap-incomplete" and c["gaps"] == ["phone"] and not c["wrong"], str(c))
    text, raw, posts = run(R, 200, '{"phone":{"text":"(270) 841-9999","href":"tel:2708419999"}}', 100); c = verdict(R, text, raw)
    check("c real: revealed wrong number -> mismatch", c["verdict"] == "mismatch" and c["wrong"][0][0] == "phone", str(c))
    m = mutant("nowait_real", "REVEAL_MAX_MS = 6000", "REVEAL_MAX_MS = 1500"); m.STABLE_POLL_MS = 300
    text, raw, posts = run(m, 200, REVEAL, 2500); c = verdict(m, text, raw)
    check("mutant wait removed (real): a) red", c["verdict"] != "match", c["verdict"])
    br.close(); pw.stop()
real_layer()

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
