"""Recheck on a SAVED Localstar page (t_60bc57bc, round 2). Run: python tests/recheck_localstar_page_test.py (CI). No network.
Fixture tests/fixtures/recheck/localstar_saved.html is the real page's HTML as the 12/30 read-only diagnostic saved it, redacted to the placeholder business
(Alder Care Consulting, (270) 555-0142, fake token). Cause found by that read: the rendered read clicks the reveal and reads the phone, but Localstar answers the
Chrome document HTTP 403 with the whole listing, and get_page() threw that page away as a wall and kept the plain 200 page (phone still masked).
Layer 1: fake readers (runs everywhere). Layer 2: real Chromium, the saved HTML served HTTP 403 by page.route, a stand-in app.js that POSTs _token like the real one (skipped without Chromium).
Mutants reload job/recheck.py with one change and must go red."""
import os; os.environ["CE_DIRECTORIES_WRITE"] = "0"
import sys, re, types, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
JOB = os.path.join(HERE, "..", "job")
sys.path.insert(0, JOB)
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
import recheck as R, claim

def _no_net(*a, **k): raise AssertionError("network call attempted")
urllib.request.urlopen = _no_net

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f"  [{d}]" if d else ""), flush=True)

FX = os.path.join(HERE, "fixtures", "recheck")
HTML = open(os.path.join(FX, "localstar_saved.html"), encoding="utf-8").read()
CANON = {"name": "Alder Care Consulting & Solutions", "address": "100 Example Drive, Exampleton KY 40000", "phone": "(270) 555-0142"}
URL = "https://www.localstar.org/alder-care-consulting-and-solutions"
MASKED = "(270) 5\u2022\u2022-\u2022\u2022\u2022\u2022"
check("fixture is the saved page: masked phone, reveal box, no real digits", MASKED in HTML and "data-reveal-box" in HTML and "555-0142" not in HTML and "841" not in HTML)

def page(status, phone, html=HTML):
    h = html.replace(MASKED, phone) if phone else html
    return R.Page(status, URL, claim.html_to_text(h), [], html=h)

def readers(chrome_page):
    return (lambda u: page(200, None)), (lambda u: chrome_page)

def run(mod, chrome_page, canon=CANON):
    plain, chrome = readers(chrome_page)
    pg, how, c = mod.read_listing(URL, plain, chrome, canon)
    return how, c

def mut(name, old, new):
    src = open(os.path.join(JOB, "recheck.py"), encoding="utf-8").read()
    if old not in src: check("mutant anchor present: " + name, False, "line to mutate is gone"); return R
    m = types.ModuleType("recheck_mut_" + name); m.__file__ = os.path.join(JOB, "recheck.py")
    exec(compile(src.replace(old, new, 1), m.__file__, "exec"), m.__dict__); return m

# ---- layer 1 ---------------------------------------------------------------------------------------------------------------------
how, c = run(R, page(403, "(270) 555-0142"))
check("a fake: rendered 403 with the revealed phone -> match via chrome, phone 2705550142", c["verdict"] == "match" and how == "chrome" and "2705550142" in re.sub(r"\D", "", str(c["nap"])), f"{how} {c}")
how, c = run(R, page(403, None))
check("b fake: reveal failed (rendered 403, still masked) -> nap-incomplete, gaps [phone], not mismatch", c["verdict"] == "nap-incomplete" and c["gaps"] == ["phone"] and not c["wrong"], f"{how} {c}")
how, c = run(R, page(403, "(270) 555-0199"))
check("c fake: revealed wrong number -> mismatch phone", c["verdict"] == "mismatch" and c["wrong"] and c["wrong"][0][0] == "phone", str(c))
how, c = run(R, page(200, "(270) 555-0142"))
check("kept: rendered 200 with the revealed phone -> match", c["verdict"] == "match", str(c))
# negatives: a 403 stays a wall unless it is a clean page with our own block
wall = R.Page(403, URL, "Just a moment... Checking your browser before accessing the site. " * 8, [], html="<html></html>")
how, c = run(R, wall)
check("neg fake: 403 wall text is still a wall (plain page kept, masked -> nap-incomplete, never a match)", c["verdict"] == "nap-incomplete" and how == "chrome", f"{how} {c}")
other = R.Page(403, URL, "Some other business\n12 Other Road, Elsewhere, KY 40001\n(270) 555-0142\n" + "Filler text. " * 30, [], html="<html></html>")
check("neg fake: 403 page without our business block is not usable", R.rendered_listing_403(other, CANON) is False)
for st in (401, 429, 500, 503):
    check(f"neg fake: HTTP {st} stays a wall even with our block", R.rendered_listing_403(page(st, "(270) 555-0142"), CANON) is False)
check("neg fake: no canonical -> never usable", R.rendered_listing_403(page(403, "(270) 555-0142"), None) is False)
cf = page(403, "(270) 555-0142"); cf.text = "Attention Required! Cloudflare\n" + cf.text
check("neg fake: 403 with a Cloudflare notice before the listing stays a wall", R.rendered_listing_403(cf, CANON) is False)
check("d masked prefix alone is never a match", R.compare(claim.html_to_text(HTML), CANON, HTML)["verdict"] == "nap-incomplete")

# mutants on layer 1
m = mut("no403", "or rendered_listing_403(cp, canonical) ", "")
how, c = run(m, page(403, "(270) 555-0142"))
check("mutant 403 page thrown away again: a) red (not a match)", c["verdict"] != "match", c["verdict"])
m = mut("anystatus", "page.status != 403 or", "False or")
check("mutant any status usable: 429 page read as usable -> red", m.rendered_listing_403(page(429, "(270) 555-0142"), CANON) is True)
m = mut("nowall", "if WALL_RE.search(page.text) or CF_WALL_RE.search(page.text) or WALL_403_RE.search(page.text): return False", "pass")
check("mutant wall text ignored: Cloudflare 403 read as usable -> red", m.rendered_listing_403(cf, CANON) is True)

# ---- layer 2: real Chromium ---------------------------------------------------------------------------------------------------------
APPJS = """document.querySelectorAll('[data-reveal]').forEach(function (b) { b.addEventListener('click', function () {
  var box = b.closest('[data-reveal-box]') || document.querySelector('[data-reveal-box]'); var fd = new FormData(); fd.append('_token', box.dataset.token);
  fetch(box.dataset.url, {method: 'POST', body: fd, headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(function (r) { return r.ok ? r.json() : null; })
   .then(function (j) { if (j && j.phone) document.querySelectorAll('[data-field=phone] .reveal-value').forEach(function (e) { e.textContent = j.phone.text; }); }).catch(function () {}); }); });"""

def real_layer():
    try:
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start(); br = pw.chromium.launch()
    except Exception as e:
        print("SKIP real-Chromium layer (no Playwright Chromium here): " + type(e).__name__); return
    R.STABLE_POLL_MS = 300
    def rendered(mod, doc_status, reveal_status, reveal_body, delay_ms):
        ctx = br.new_context(); pg = ctx.new_page(); posts = []
        pg.route("**/*", lambda r: r.abort())
        pg.route("**/alder-care-consulting-and-solutions", lambda r: r.fulfill(status=doc_status, content_type="text/html; charset=utf-8", body=HTML))
        pg.route("**/assets/js/app.js", lambda r: r.fulfill(status=200, content_type="text/javascript", body=APPJS))
        def rv(r):
            posts.append((r.request.method, "tok-312370-fake" in (r.request.post_data or "")))
            r.fulfill(status=reveal_status, content_type="application/json", body=reveal_body)
        pg.route("**/reveal/312370", rv)
        pg.add_init_script("(() => { const f = window.fetch; window.fetch = (u, o) => String(u).includes('/reveal/') ? new Promise(r => setTimeout(r, %d)).then(() => f(u, o)) : f(u, o); })()" % delay_ms)
        try:
            st, text, links, raw = mod.read_rendered(pg, URL, 6, CANON)
        finally: ctx.close()
        return R.Page(st, URL, text, links, html=raw), posts
    GOOD = '{"phone":{"text":"(270) 555-0142","href":"tel:2705550142"},"mobile":null,"fax":null,"whatsapp":null,"email":null}'
    def go(mod, doc_status, rs, body, delay):
        box = {}
        def chrome(u): box["p"], box["posts"] = rendered(mod, doc_status, rs, body, delay); return box["p"]
        pg, how, c = mod.read_listing(URL, lambda u: page(200, None), chrome, CANON)
        return how, c, box["p"], box["posts"]
    how, c, cp, posts = go(R, 403, 200, GOOD, 1500)
    check("a real: saved page served 403 + reveal -> match, phone 2705550142", c["verdict"] == "match" and "2705550142" in re.sub(r"\D", "", str(c["nap"])), f"{how} {c}")
    check("a real: the rendered document status really was 403", cp.status == 403, str(cp.status))
    check("a real: the page's POST carried its data-token (click fired)", len(posts) >= 1 and all(p == ("POST", True) for p in posts), str(posts))
    how, c, cp, posts = go(R, 403, 403, '{"error":"forbidden"}', 0)
    check("b real: reveal POST 403 -> nap-incomplete, gaps [phone], not mismatch", c["verdict"] == "nap-incomplete" and c["gaps"] == ["phone"] and not c["wrong"], f"{how} {c}")
    how, c, cp, posts = go(R, 403, 200, GOOD.replace("555-0142", "555-0199").replace("5550142", "5550199"), 100)
    check("c real: revealed wrong number -> mismatch phone", c["verdict"] == "mismatch" and c["wrong"][0][0] == "phone", f"{how} {c}")
    m = mut("no403_real", "or rendered_listing_403(cp, canonical) ", ""); m.STABLE_POLL_MS = 300
    how, c, cp, posts = go(m, 403, 200, GOOD, 100)
    check("mutant 403 page thrown away (real): a) red", c["verdict"] != "match", c["verdict"])
    m = mut("nowait_real", "REVEAL_MAX_MS = 6000", "REVEAL_MAX_MS = 1500"); m.STABLE_POLL_MS = 300
    how, c, cp, posts = go(m, 403, 200, GOOD, 2500)
    check("mutant reveal wait cut to 1.5 s (real): a) red", c["verdict"] != "match", c["verdict"])
    br.close(); pw.stop()
real_layer()

print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
