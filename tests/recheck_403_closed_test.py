"""The 403 keep-rule fails closed (t_d9f01e00, QA t_9628b4b6 attack 5). Run: python tests/recheck_403_closed_test.py (CI). No network.
rendered_listing_403() keeps a Chrome page answered HTTP 403 only when it is an allow-rule that every check agrees on. Unknown wall wording or a captcha
widget over our full placeholder NAP must not read `match`. Layer 1: fake pages. Layer 2: real Chromium serves each page HTTP 403 (plain = a 200 shell)
and also HTTP 200 (verdict pinned to what main gave). Mutants reload job/recheck.py with one change and must go red BY BEHAVIOUR. Placeholder Alder NAP only."""
import os; os.environ["CE_DIRECTORIES_WRITE"] = "0"
import sys, re, json, types, urllib.request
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

CANON = {"name": "Alder Care Consulting & Solutions", "address": "100 Example Drive, Exampleton KY 40000", "phone": "(270) 555-0142"}
URL = "http://alder.test/listing/alder-care-consulting"
NAME = "Alder Care Consulting &amp; Solutions"
FILL = "<p>" + "Directory of local senior care providers in the area. " * 6 + "</p>"
def shell(body, title="Listing"): return "<html><head><title>%s</title></head><body>%s%s</body></html>" % (title, body, FILL)
LISTING = "<h1>%s</h1><div>100 Example Drive</div><div>Exampleton, KY 40000</div><div>%s</div>"
def full(phone="(270) 555-0142"): return LISTING % (NAME, phone)
def fpage(status, html, err=None): return R.Page(status, URL, claim.html_to_text(html), [], html=html, err=err)

def mut(name, old, new):
    src = open(os.path.join(JOB, "recheck.py"), encoding="utf-8", newline="").read()
    if old not in src: check("mutant anchor present: " + name, False, "line to mutate is gone"); return R
    m = types.ModuleType("recheck_mut_" + name); m.__file__ = os.path.join(JOB, "recheck.py")
    exec(compile(src.replace(old, new, 1), m.__file__, "exec"), m.__dict__); return m

MUTS = {   # name -> (old, new): the file reloads job/recheck.py with ONE change when run with CE_MUT=<name>; the behavioural checks below must then go red
    "M1": ('len((page.text or "").strip()) < 200: return False', 'len((page.text or "").strip()) < 20: return False'),
    "M2": ("WALL_403_RE.search(page.text)", "WALL_403_RE.search(page.text[:4000])"),
    "M6": ("page.status != 403 or page.err or len", "page.status != 403 or len"),
    "M8": ("return bool(read_block(page.text, canonical))", "return bool(read_block(re.sub(r'<[^>]+>', chr(10), page.html or page.text), canonical))"),
    "M10": ("while before_masks and len(MASK_RUN_RE.findall(text)) >= before_masks and waited", "while len(MASK_RUN_RE.findall(text)) >= 0 and waited"),
    "M13": ("if captcha_widget(page.html): return False", "pass"),
    "M14": ("or WALL_403_RE.search(page.text)", ""),
}
MUT = os.environ.get("CE_MUT")
if MUT: R = mut(MUT, *MUTS[MUT]); print("RUNNING WITH MUTANT " + MUT)

PHRASES = ["Unusual traffic from your network", "Pardon our interruption", "Please enable JavaScript and cookies to continue", "Why have I been blocked?",
           "Bot detection: complete the challenge", "Too many requests", "Your IP has been temporarily restricted", "Sorry, you have been blocked", "One more step",
           "Please complete the security check to access", "Incapsula incident ID", "DDoS protection by Cloudflare", "Ray ID: 8a1b2c3d", "Forbidden", "403 Forbidden",
           "You don't have permission to access this resource", "Access to this page has been denied", "Suspicious activity detected", "robot or human?",
           "UNUSUAL TRAFFIC FROM YOUR NETWORK", "pardon our interruption"]
WIDGETS = {"hcaptcha": "<iframe src='https://hcaptcha.com/captcha/v1/x' title='challenge'></iframe><div class='h-captcha'></div>",
           "turnstile": "<iframe src='https://challenges.cloudflare.com/cdn-cgi/challenge-platform/x'></iframe><div class='cf-turnstile'></div>",
           "recaptcha": "<iframe src='https://www.google.com/recaptcha/api2/anchor'></iframe><div class='g-recaptcha'></div>",
           "px-captcha": "<div id='px-captcha'></div>", "cdn-cgi script": "<script src='/cdn-cgi/challenge-platform/scripts/jsd/main.js'></script>"}
CASES = [("phrase: " + p, shell("<h3>%s</h3>" % p + full())) for p in PHRASES] + [("widget: " + k, shell(v + full())) for k, v in WIDGETS.items()]

# ---- layer 1: fake pages ------------------------------------------------------------------------------------------------------------
check("control: a clean 403 page with our full block is kept", R.rendered_listing_403(fpage(403, shell(full())), CANON) is True)
for n, h in CASES:
    check("a fake 403 not kept: " + n, R.rendered_listing_403(fpage(403, h), CANON) is False)
# floor: exactly 200 characters of text kept, 199 not (kills M1)
base_html = "<html><body>%s</body></html>" % (LISTING % (NAME, "(270) 555-0142"))
core = len(claim.html_to_text(base_html).strip())
def sized(n): return "<html><body>%s<div>%s</div></body></html>" % (LISTING % (NAME, "(270) 555-0142"), "x" * (n - core - 1))
p199, p200 = fpage(403, sized(199)), fpage(403, sized(200))
check("floor pin: text lengths are exactly 199 and 200", (len(p199.text.strip()), len(p200.text.strip())) == (199, 200), "%d %d" % (len(p199.text.strip()), len(p200.text.strip())))
check("floor pin: 199 chars not kept", R.rendered_listing_403(p199, CANON) is False)
check("floor pin: 200 chars kept", R.rendered_listing_403(p200, CANON) is True)
check("page.err set: not kept", R.rendered_listing_403(fpage(403, shell(full()), err="boom"), CANON) is False)
# hidden-only NAP with a visible 403 shell (kills M8)
ours = {"name": "Alder Care Consulting & Solutions", "street": "100 Example Drive", "city": "Exampleton", "state": "KY", "zip": "40000", "phone": "(270) 555-0142"}
HIDDEN = {"script JSON": shell("<h2>Welcome</h2><script type='application/ld+json'>%s</script>" % json.dumps(ours)),
          "input value": shell("<h2>Claim your listing</h2><form><input name=n value='Alder Care Consulting &amp; Solutions'><input name=a value='100 Example Drive'><input name=c value='Exampleton, KY 40000'><input name=p value='(270) 555-0142'></form>")}
HID2 = {}; HID2["display:none block"] = shell("<h2>Welcome</h2><div style='display:none'>%s</div>" % full())
HID2["hidden attribute block"] = shell("<h2>Welcome</h2><div hidden>%s</div>" % full())
# the visible text of a fake page is what the browser shows: hidden markup is dropped, so a fake page built from the hidden html must carry no visible NAP
def visible_only(h): return R.Page(403, URL, claim.html_to_text(shell("<h2>Welcome</h2>")), [], html=h)
for k, h in {**HIDDEN, **HID2}.items():
    check("hidden NAP only (%s), html holds it, visible text does not: not kept" % k, R.rendered_listing_403(visible_only(h), CANON) is False)
for k, h in HIDDEN.items():
    check("hidden NAP only (%s) with a visible shell: not kept" % k, R.rendered_listing_403(fpage(403, h), CANON) is False)
TS = '<div class="cf-turnstile" data-sitekey="0xFAKE"></div>'
check("turnstile widget inside a contact form is not a wall (the Localstar shape): kept", R.rendered_listing_403(fpage(403, shell("<form>%s<input name=m></form>" % TS + full())), CANON) is True)
check("turnstile widget outside any form: not kept", R.rendered_listing_403(fpage(403, shell(TS + full())), CANON) is False)
check("challenge iframe inside a form: still not kept", R.rendered_listing_403(fpage(403, shell("<form><iframe src='https://challenges.cloudflare.com/x'></iframe></form>" + full())), CANON) is False)
check("hcaptcha inside a form: still not kept", R.rendered_listing_403(fpage(403, shell("<form><div class='h-captcha'></div></form>" + full())), CANON) is False)
# round 2 (Nate, live Localstar capture): Turnstile api.js in a form and Google's invisible aframe iframe are harmless; everything else still counts
TSJS = '<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async="" defer=""></script>'
AFR = '<iframe src="https://www.google.com/recaptcha/api2/aframe" style="display: none;"></iframe>'
def kept(html): return R.rendered_listing_403(fpage(403, shell(html)), CANON)
check("live shape: form with Turnstile api.js + div, aframe iframe at the end: kept", kept("<form>%s%s<input name=m></form>" % (TSJS, TS) + full() + AFR) is True)
check("aframe enterprise iframe alone: kept", kept(full() + AFR.replace("api2", "enterprise")) is True)
check("negative: Turnstile api.js script outside any form: not kept", kept(TSJS + full()) is False)
check("negative: recaptcha/api2/anchor iframe: not kept", kept(full() + AFR.replace("aframe", "anchor")) is False)
check("negative: recaptcha bframe iframe: not kept", kept(full() + AFR.replace("aframe", "bframe")) is False)
check("negative: aframe iframe plus a g-recaptcha div: not kept", kept(full() + AFR + '<div class="g-recaptcha" data-sitekey="0xFAKE"></div>') is False)
check("negative: aframe iframe carrying a g-recaptcha class: not kept", kept(full() + AFR.replace("<iframe ", '<iframe class="g-recaptcha" ')) is False)
check("negative: /cdn-cgi/challenge-platform reference inside a form: not kept", kept("<form><script src='/cdn-cgi/challenge-platform/scripts/jsd/main.js'></script><input name=m></form>" + full()) is False)
check("negative: other challenges.cloudflare.com script inside a form: not kept", kept("<form><script src='https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/b/orchestrate/x'></script></form>" + full()) is False)
check("negative: recaptcha api.js script: not kept", kept(full() + '<script src="https://www.google.com/recaptcha/api.js"></script>') is False)
check("negative: unclosed form does not shelter Turnstile: not kept", kept("<form>%s%s<input name=m>" % (TSJS, TS) + full()) is False)
check("negative: Turnstile api.js in a form but a div outside it: not kept", kept("<form>%s</form>%s" % (TSJS, TS) + full()) is False)
# a wall phrase after char 4000 (kills M2, whole text is scanned)
long_html = "<html><body>%s<div>%s</div><p>Pardon our interruption</p></body></html>" % (full(), "Directory of local senior care providers. " * 130)
lp = fpage(403, long_html)
idx = lp.text.lower().find("pardon our interruption")
check("wall phrase sits after char 4000 in the fixture", idx > 4000, str(idx))
check("wall phrase after char 4000: not kept", R.rendered_listing_403(lp, CANON) is False)
cf_long = fpage(403, "<html><body>%s<div>%s</div><p>Attention Required! Cloudflare</p></body></html>" % (full(), "Directory of local senior care providers. " * 130))
check("existing CF wall text after char 4000: not kept", R.rendered_listing_403(cf_long, CANON) is False)
# the other keep conditions stay
for st in (200, 401, 404, 429, 500): check("status %d is not the 403 keep-rule" % st, R.rendered_listing_403(fpage(st, shell(full())), CANON) is False)
check("no canonical: not kept", R.rendered_listing_403(fpage(403, shell(full())), None) is False)
# 200 path unchanged: the broader list is scoped to the 403 keep-rule
foot = shell(full() + "<footer>Forbidden</footer>")
fp = fpage(200, foot)
check("scope: WALL_RE is unchanged (no Forbidden / Pardon in it)", not R.WALL_RE.search("Forbidden Pardon our interruption captcha Ray ID") and not R.CF_WALL_RE.search("Forbidden Pardon our interruption"))
check("scope: a 200 page with Forbidden in a footer is not walled", R.walled(fp) is False and R.wall_reason(fp) is None)
pg, how, c = R.read_listing(URL, lambda u: fp, lambda u: (_ for _ in ()).throw(AssertionError("chrome must not run")), CANON)
check("scope: a 200 page with Forbidden in a footer still reads match on the plain route", c["verdict"] == "match" and how == "plain", "%s %s" % (how, c["verdict"]))

# ---- Localstar: the saved page, served 403, still match through the 403 path ----------------------------------------------------------------
FX = os.path.join(HERE, "fixtures", "recheck")
LHTML = open(os.path.join(FX, "localstar_saved.html"), encoding="utf-8").read()
MASKED = "(270) 5\u2022\u2022-\u2022\u2022\u2022\u2022"
LCAN = {"name": "Alder Care Consulting & Solutions", "address": "100 Example Drive, Exampleton KY 40000", "phone": "(270) 555-0142"}
LURL = "https://www.localstar.org/alder-care-consulting-and-solutions"
lh = LHTML.replace(MASKED, "(270) 555-0142")
lpg = R.Page(403, LURL, claim.html_to_text(lh), [], html=lh)
check("Localstar saved page (403, phone revealed): rendered_listing_403 is True", R.rendered_listing_403(lpg, LCAN) is True)
check("Localstar fixture carries the live Turnstile api.js script inside the form and the recaptcha aframe iframe", "turnstile/v0/api.js" in lh and "recaptcha/api2/aframe" in lh and lh.index("api.js") < lh.index("cf-turnstile") < lh.index("</form>") < lh.index("aframe"))
check("Localstar saved page: captcha_widget(fixture) is False", R.captcha_widget(lh) is False)
check("Localstar saved page: no new wall phrase hits it", not R.WALL_403_RE.search(lpg.text))
pg, how, c = R.read_listing(LURL, lambda u: R.Page(200, LURL, claim.html_to_text(LHTML), [], html=LHTML), lambda u: lpg, LCAN)
check("Localstar saved page through the 403 path reads match via chrome", c["verdict"] == "match" and how == "chrome", "%s %s" % (how, c["verdict"]))

# ---- reveal wait with nothing masked returns at once (kills M10) -------------------------------------------------------------------------------
class FakePg:
    def __init__(self, html): self.html, self.waits, self.url = html, [], URL
    def goto(self, url, **k): return types.SimpleNamespace(status=403)
    def inner_text(self, sel, timeout=0): return claim.html_to_text(self.html)
    def content(self): return self.html
    def evaluate(self, js): return 1 if js == R.REVEAL_JS else []
    def wait_for_timeout(self, ms): self.waits.append(ms)
def reveal_waits(mod):
    mod.STABLE_POLL_MS = 300; pg = FakePg(shell(full()))
    mod.read_rendered(pg, URL, 6, CANON); return pg.waits
w = reveal_waits(R)
check("reveal wait: nothing masked -> no reveal poll step, total after click is 1500 ms", R.REVEAL_STEP_MS not in w and sum(w) < R.REVEAL_MAX_MS, str(w))
R.STABLE_POLL_MS = 3000

# ---- layer 2: real Chromium ------------------------------------------------------------------------------------------------------------------
# What main (before this fix) read for the same page served 200 through the plain route. The 200 path does not use the 403 keep-rule or the broader list.
EXPECT200 = {"phrase: Unusual traffic from your network": "match", "phrase: Pardon our interruption": "match", "phrase: Please enable JavaScript and cookies to continue": "match", "phrase: Why have I been blocked?": "match", "phrase: Bot detection: complete the challenge": "match", "phrase: Too many requests": "match", "phrase: Your IP has been temporarily restricted": "match", "phrase: Sorry, you have been blocked": "match", "phrase: One more step": "match", "phrase: Please complete the security check to access": "match", "phrase: Incapsula incident ID": "match", "phrase: DDoS protection by Cloudflare": "match", "phrase: Ray ID: 8a1b2c3d": "match", "phrase: Forbidden": "match", "phrase: 403 Forbidden": "match", "phrase: You don't have permission to access this resource": "match", "phrase: Access to this page has been denied": "match", "phrase: Suspicious activity detected": "match", "phrase: robot or human?": "match", "phrase: UNUSUAL TRAFFIC FROM YOUR NETWORK": "match", "phrase: pardon our interruption": "match", "widget: hcaptcha": "match", "widget: turnstile": "match", "widget: recaptcha": "match", "widget: px-captcha": "match", "widget: cdn-cgi script": "match"}

def real_layer():
    try:
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start(); br = pw.chromium.launch()
    except Exception as e:
        print("SKIP real-Chromium layer (no Playwright Chromium here): " + type(e).__name__); return
    R.STABLE_POLL_MS = 300
    shellp = R.Page(200, URL, "Loading directory. " * 20, [], html="<html><body>" + "Loading directory. " * 20 + "</body></html>")
    def rendered(mod, html, status):
        ctx = br.new_context(); pg = ctx.new_page()
        pg.route("**/*", lambda r: r.abort())
        pg.route("**/listing/**", lambda r: r.fulfill(status=status, content_type="text/html; charset=utf-8", body=html))
        try: st, text, links, raw = mod.read_rendered(pg, URL, 6, CANON)
        finally: ctx.close()
        return R.Page(st, URL, text, links, html=raw)
    def go(mod, html, status):
        box = {}
        def chrome(u): box["p"] = rendered(mod, html, status); return box["p"]
        pg, how, c = mod.read_listing(URL, lambda u: shellp, chrome, CANON)
        return how, c, box.get("p")
    how, c, cp = go(R, shell(full()), 403)
    check("real control: clean 403 page with our full block -> match via chrome", c["verdict"] == "match" and how == "chrome" and cp.status == 403, "%s %s" % (how, c["verdict"]))
    for n, h in CASES:
        how, c, cp = go(R, h, 403)
        check("real 403 not match: " + n, c["verdict"] != "match" and cp.status == 403, "%s %s" % (how, c["verdict"]))
    bad = []
    for n, h in CASES:
        pg, how, c = R.read_listing(URL, lambda u: fpage(200, h), None, CANON)
        if EXPECT200.get(n) != c["verdict"]: bad.append((n, c["verdict"], EXPECT200.get(n)))
    check("same pages served 200 (plain path): verdicts equal main's, pinned", not bad and len(EXPECT200) == len(CASES), str(bad))
    how, c, cp = go(R, shell("<h2>Welcome</h2><div style='display:none'>%s</div>" % full()), 403)
    check("real: NAP only in display:none with a visible 403 shell -> not match", c["verdict"] != "match" and R.rendered_listing_403(cp, CANON) is False, "%s %s" % (how, c["verdict"]))
    # real-Chromium mutant: the broad list dropped reads the Pardon page as match, so the real 403 case above goes red
    old = mut("M14real", "or WALL_403_RE.search(page.text)", ""); old.STABLE_POLL_MS = 300
    how, c, cp = go(old, shell("<h3>Pardon our interruption</h3>" + full()), 403)
    check("M14 real: with the broad list dropped the Pardon page reads match (so the real test would go red)", c["verdict"] == "match", c["verdict"])
    br.close(); pw.stop()
real_layer()

print("\n%d/%d passed" % (sum(ok), len(ok)))
if not MUT and not os.environ.get("CE_NO_MUTANTS"):   # every mutant runs this same file and must exit red BY BEHAVIOUR (a FAIL line that is not the anchor check)
    import subprocess
    for name in MUTS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__)], env=dict(os.environ, CE_MUT=name), capture_output=True, text=True, encoding="utf-8", errors="replace")
        fails = [l for l in r.stdout.splitlines() if l.startswith("FAIL ")]
        behav = [l for l in fails if "mutant anchor present" not in l]
        print("mutant %-4s exit=%d, %d behavioural FAIL lines; first: %s" % (name, r.returncode, len(behav), behav[0][:150] if behav else "-"), flush=True)
        check("mutant %s goes red by behaviour" % name, r.returncode != 0 and bool(behav))
sys.exit(0 if all(ok) else 1)
