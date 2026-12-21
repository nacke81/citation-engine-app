"""Category-fit filter for queued build rows (kanban t_d13bd638). Stops the build spending rows on Directories that cannot list a senior-care consulting business.

For each `queued` row in build_order: verdict fit | no-fit | dead, plus a one-line reason.
  fit      general local or senior-care Directory, or no mismatch signal
  no-fit   contractors-only, CPA-only, kids-only, non-US or non-English, developer platform, or a duplicate of another row
  dead     DNS / connection failure, HTTP 404/410, or a parked-domain page
Sources, in order: the batch 7 KNOWN table, ce_directories (category, dead flag), the playbook file (Obsidian playbooks/build/<domain>.md), one homepage GET.
Keyword gates read only category + page title + meta description + the playbook "Outcome/Blocker" lines, never the whole body, and a senior-care word in the
title or description keeps the row fit.

  python job/fit.py [--queue PATH] [--playbooks DIR] [--no-db] [--no-fetch] [--row ID ...]      dry-run table (default)
  python job/fit.py --write                                                                      move no-fit / dead rows to `rejected` through transitions.py
--write never creates a client Activities row (a fit reject is not client news) and is NOT run by the card that built it.
"""
import businesses as BZ
import concurrent.futures, json, os, re, socket, sys, urllib.error, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import buildqueue as Q

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYBOOKS = os.environ.get("CE_PLAYBOOKS") or ""   # the vault playbooks/build folder: pass --playbooks or set CE_PLAYBOOKS (no vault path lives in this repo; the leak check denies it)
SEED = os.path.join(HERE, "..", "db", "directories_seed.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
VERDICTS = ("fit", "no-fit", "dead", "flag")   # flag = homepage content says it is not a directory (needs a look); --write does NOT reject flags

# ---- Business-category fit (CE v3 slice 2, t_3163e0df). DATA decides; this is the ONE place code reads it. -------------------------------------------
# config/directory_fit.json: per Directory, `any: true` (takes any business) or `categories: [...]` (the business `category` values it takes).
# A business's category is the `category` key of config/businesses/<code>.json. No entry / no usable key = UNKNOWN, and unknown is NOT a fit
# (lessons 2026-11-30 unknown-cost-is-not-free, a-missing-key-is-not-the-default-business). Every queue writer calls require_fit / fit_verdict first.
FIT_PATH = os.path.join(HERE, "..", "config", "directory_fit.json")
OFF_CATEGORY, FIT_UNKNOWN = "off-category", "fit-unknown"   # the reason_codes (directories.REASON_CODES, site/reasons.js)
FIT_CODES = (OFF_CATEGORY, FIT_UNKNOWN)


class FitRefused(Exception):
    """A Directory the business does not fit (code off-category) or whose fit nobody has recorded (code fit-unknown). Raised before any write."""
    def __init__(self, directory, biz, code, basis):
        self.directory, self.biz, self.code, self.basis = directory, biz, code, basis
        Exception.__init__(self, "%s: %s is not a fit for %s (%s)" % (code, directory, biz, basis))


def _norm_domain(d):
    d = str(d or "").strip().lower()
    return d[4:] if d.startswith("www.") else d


def _norm_cat(c):
    return " ".join(str(c or "").lower().split())


def _read_fit(p):
    try:
        d = json.load(open(p, encoding="utf-8")).get("directories")
    except (OSError, ValueError, AttributeError):
        return {}
    return {_norm_domain(k): v for k, v in d.items()} if isinstance(d, dict) else {}


def load_fit(path=None):
    """domain -> entry. With `path`: exactly that file. Without: the repo file config/directory_fit.json, then the files named in CE_DIRECTORY_FIT_EXTRA (os.pathsep-separated;
    a later file wins) for a test fixture or a business's own extra Directories. A missing or unreadable file is an EMPTY table: everything unknown, nothing fits."""
    if path: return _read_fit(path)
    out = _read_fit(FIT_PATH)
    for p in [x for x in (os.environ.get("CE_DIRECTORY_FIT_EXTRA") or "").split(os.pathsep) if x]: out.update(_read_fit(p))
    return out


def fit_problems(data):
    """Shape problems of a fit table (the data test and a loader that wants to be strict)."""
    out = []
    for k, e in (data or {}).items():
        if not isinstance(e, dict): out.append("%s: entry is not an object" % k); continue
        a, c = e.get("any"), e.get("categories")
        if a is not None and a is not True: out.append("%s: `any` must be true or absent" % k)
        if a is True and c is not None: out.append("%s: `any` and `categories` together" % k)
        if a is not True and not (isinstance(c, list) and all(isinstance(x, str) and _norm_cat(x) for x in c)): out.append("%s: needs `any: true` or a `categories` list of strings" % k)
        if not str(e.get("basis") or "").strip(): out.append("%s: no basis" % k)
    return out


def fit_verdict(directory, biz, data=None):
    """-> (verdict, code, basis). verdict fit | no-fit. code fit | off-category | fit-unknown. `biz` is REQUIRED and must be a registered business
    (businesses.need: there is no default business here). The category comes from the business row, never from its code."""
    BZ.need(biz, "category fit")
    cat = _norm_cat(BZ.get(biz).get("category"))
    if not cat: return "no-fit", FIT_UNKNOWN, "business %s has no category, so nothing is known to fit it" % biz
    d = _norm_domain(directory)
    e = (load_fit() if data is None else {_norm_domain(k): v for k, v in data.items()}).get(d)
    if not isinstance(e, dict): return "no-fit", FIT_UNKNOWN, "no fit data for %s" % d
    if e.get("any") is True: return "fit", "fit", "%s takes any business (%s)" % (d, e.get("basis") or "no basis")
    cs = e.get("categories")
    if not isinstance(cs, list): return "no-fit", FIT_UNKNOWN, "fit data for %s has neither `any` nor `categories`" % d
    ours = [_norm_cat(x) for x in cs if isinstance(x, str) and _norm_cat(x)]
    if cat in ours: return "fit", "fit", "%s takes %s (%s)" % (d, cat, e.get("basis") or "no basis")
    return "no-fit", OFF_CATEGORY, "%s takes %s; %s is %s (%s)" % (d, ", ".join(ours) if ours else "no business we serve", biz, cat, e.get("basis") or "no basis")


def require_fit(directory, biz, data=None):
    """The gate every queue writer asks BEFORE it writes. Returns the basis string; raises FitRefused."""
    v, code, basis = fit_verdict(directory, biz, data)
    if v != "fit": raise FitRefused(_norm_domain(directory), biz, code, basis)
    return basis


def _parked_for_fit(row):
    parks = [h for h in (row.get("history") or []) if isinstance(h, dict) and h.get("to") == "needs-human"]
    return bool(parks) and parks[-1].get("reason_code") in FIT_CODES


def open_off_category(q, biz, data=None):
    """Rows a queue file still holds for a Directory the business does not fit: state not rejected / skipped, and not already parked for fit. -> [(row, code, basis)]"""
    out = []
    for r in load_rows(q):
        if r.get("id") and r.get("directory"): Q.require_bare_directory(r["directory"], r["id"])   # t_6e5dda96: a sweep refuses a non-bare row, naming it
        if r.get("state") in ("rejected", "skipped") or not r.get("directory") or _parked_for_fit(r): continue
        v, code, basis = fit_verdict(r["directory"], biz, data)
        if v != "fit": out.append((r, code, basis))
    return out


SWEEP_PARK = ("queued", "needs-human")   # the only states a sweep moves; live / submitted / pending-verify / created-unlisted are a real attempt or a proof and are never touched


def sweep(queue_path, biz, data=None, write=False, today=None, record=None, portal=None):
    """Park every queued / needs-human row whose Directory is not a fit for `biz`, with reason_code off-category (or fit-unknown). Rows are never deleted: the history gets the park.
    Dry run unless write. -> [{id, directory, state, code, action, basis}]. A row in another state is listed `left` and not touched.
    A park goes through the ONE transition writer, so for a snapshot business it also overlays its portal snapshot: `portal` is for a test or a dry run on a copy (a fake that makes no call).
    A real --write on a live queue file is a prod write and needs its own go (never run from the slice-2 build card)."""
    if record is None:
        import transitions
        record = transitions.record_transition
    q = json.load(open(queue_path, encoding="utf-8"))
    out = []
    for r, code, basis in open_off_category(q, biz, data):
        item = {"id": r["id"], "directory": r["directory"], "state": r.get("state"), "code": code, "basis": basis}
        if r.get("state") not in SWEEP_PARK:
            item["action"] = "left (%s: not touched)" % r.get("state"); out.append(item); continue
        try:
            res = record(biz, r["id"], "needs-human", None, "%s: %s" % (code, basis), queue_path=queue_path, today=today, activities_flag=False, reason_code=code, dry_run=not write, portal=portal)
            item["action"] = ("parked" if write else "would park") if not res.get("errors") else "FAILED: %s" % "; ".join(res["errors"])
        except Exception as e:
            item["action"] = "FAILED: %s" % e
        out.append(item)
    return out


# Batch 7 (t_db09baa9) findings, keyed by brand label (the part before the first dot).
KNOWN = {
    "here":            ("no-fit", "developer platform (HERE Technologies), no business listing"),
    "infobel":         ("no-fit", "duplicate of us-info.com (same data source)"),
    "activityhero":    ("no-fit", "kids activities only"),
    "vivinavi":        ("no-fit", "Japanese-language Directory"),
    "fyple":           ("dead", "domain dead (batch 7)"),
    "buildzoom":       ("no-fit", "contractors only"),
    "accountantfinder": ("no-fit", "CPA / accountants only"),
}
ALLOWED_TLDS = {"com", "org", "net", "us", "biz", "info", "co", "io", "me", "tv", "app", "online", "site", "directory", "city", "pro"}
SENIOR_RE = re.compile(r"(?i)\b(senior|seniors|elder|eldercare|aging|caregiv\w*|home care|assisted living|retirement)\b")
GATES = (  # (verdict reason, regex over category + title + description + playbook outcome lines)
    ("kids-only", re.compile(r"(?i)\b(kids|children'?s|childrens|for children|camps? for|after-?school|child ?care)\b[^.]{0,40}\b(activities|camps?|classes|directory|programs?)\b|\bactivities for (kids|children)\b|\bkids activities\b")),
    ("contractors-only", re.compile(r"(?i)\b(find|hire|compare|top|licensed|vetted)\b[^.]{0,30}\b(contractors?|roofers?|plumbers?|remodelers?)\b|\bcontractor (directory|reviews|licen[sc]e)\b|\bcontractors only\b")),
    ("CPA / accountants only", re.compile(r"(?i)\b(find|hire|directory of|compare)\b[^.]{0,30}\b(accountants?|cpas?|bookkeepers?)\b|\baccountant (directory|finder)\b|\bcpa(s)? only\b")),
    ("industrial / manufacturing only", re.compile(r"(?i)\b(industrial|manufacturing|manufacturers?)\b[^.|]{0,30}\b(directory|suppliers?|sourcing)\b|\bblue book\b[^.]{0,20}\bindustrial\b")),
    ("home-improvement pros only", re.compile(r"(?i)\b(software for construction|design professionals|home services?|homeowners?)\b[^.]{0,60}\b(pros?|professionals|design|remodel\w*|projects?)\b|\bhome improvement pros\b")),
    ("developer platform", re.compile(r"(?i)\b(developer (platform|portal|sign-?up|account)|location platform|maps? api|sdk|api keys?)\b|\bnot a directory\b")),
)
PARKED_RE = re.compile(r"(?i)domain (is )?(for sale|may be for sale)|buy this domain|this domain is parked|parked free|sedo domain parking|hugedomains|domain has expired")
LANG_RE = re.compile(r"(?is)<html[^>]*\blang\s*=\s*[\"']?([A-Za-z-]+)")
TITLE_RE = re.compile(r"(?is)<title[^>]*>(.*?)</title>")
DESC_RE = re.compile(r"(?is)<meta[^>]+name\s*=\s*[\"']description[\"'][^>]*content\s*=\s*[\"']([^\"']*)[\"']|<meta[^>]+content\s*=\s*[\"']([^\"']*)[\"'][^>]*name\s*=\s*[\"']description[\"']")


def label(domain):
    return (domain or "").lower().split(".")[0]


def tld(domain):
    return (domain or "").lower().rsplit(".", 1)[-1]


def fetch_home(domain, timeout=12):
    """One public homepage GET. Never raises. -> {status, html, err, dns}"""
    url = "https://%s/" % domain
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return {"status": r.status, "html": r.read(400000).decode("utf-8", "replace"), "err": None, "dns": False}
    except urllib.error.HTTPError as e:
        try: html = e.read(100000).decode("utf-8", "replace")
        except Exception: html = ""
        return {"status": e.code, "html": html, "err": "HTTP %s" % e.code, "dns": False}
    except urllib.error.URLError as e:
        dns = isinstance(e.reason, socket.gaierror)
        return {"status": 0, "html": "", "err": "DNS lookup failed" if dns else type(e.reason).__name__, "dns": dns}
    except Exception as e:
        return {"status": 0, "html": "", "err": type(e).__name__, "dns": False}


def playbook_text(dirpath, domain):
    """Outcome / Blocker / Steps-summary lines of the playbook file, or ''."""
    p = os.path.join(dirpath or "", "%s.md" % domain)
    try: txt = open(p, encoding="utf-8").read()
    except OSError: return ""
    return "\n".join(l for l in txt.splitlines() if re.match(r"(?i)^\s*(#|outcome|blocker|steps)\b", l))[:1500]


def _meta(html):
    t = TITLE_RE.search(html or ""); d = DESC_RE.search(html or "")
    return " ".join((t.group(1) if t else "").split())[:200], " ".join(((d.group(1) or d.group(2) or "") if d else "").split())[:300]


ADD_SIGNAL_RE = re.compile(r"(?i)\b(add|list|submit|register|claim|get)\b[^.<>]{0,25}\b(your |a |my |free )?(business|listing|company|site|website|directory)\b|\bfree (business )?listings?\b|\bbusiness directory\b|\bcompany directory\b|\bonline directory\b|\bdirectory of\b|\badd (a )?(listing|business)\b|/add[-_]?(listing|business|your)|/(submit|list)[-_]?(your[-_]?)?(business|listing|company)|/list[-_]your")
PAID_SERVICE_RE = re.compile(r"(?i)\$\s?\d{2,4}(?:\.\d\d)?\s*(?:/|per|a)\s*(?:mo|month)\b[^<]{0,200}")
MARKETING_RE = re.compile(r"(?i)\b(marketing (service|agency|plan|package)s?|seo (service|package)s?|social media management|web design)\b")


def _visible(html):
    h = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", html or "")
    return " ".join(re.sub(r"(?s)<[^>]+>", " ", h).split())


def homepage_flag(html):
    """-> a reason string when the homepage shows NO add-listing / business-directory signal, or sells a paid monthly marketing service. None when it looks like a directory.
    Catalog categories were wrong for nashvegas.com (events news) and maplenmain.com ($559/mo marketing service); the page tells the truth."""
    text = _visible(html)
    blob = text + " " + " ".join(re.findall(r'(?i)href\s*=\s*"([^"]*)"', html or ""))
    m = PAID_SERVICE_RE.search(text)
    if m and MARKETING_RE.search(text): return "paid marketing service on the homepage (%r)" % m.group(0)[:50]
    if not ADD_SIGNAL_RE.search(blob): return "homepage has no add-listing / business-directory signal"
    return None


def classify(row, cat, pb, page, others):
    """-> (verdict, reason). row: queue row; cat: ce_directories row or None; pb: playbook text; page: fetch_home result or None; others: other queue rows."""
    dom = row["directory"]; lab = label(dom)
    if lab in KNOWN:
        return KNOWN[lab]
    if cat and cat.get("dead"):
        return "dead", "Catalog flagged dead: %s" % (cat.get("dead_reason") or "no reason recorded")
    if page is not None:
        html = page.get("html") or ""
        if page.get("dns"): return "dead", "DNS lookup failed for %s" % dom
        if page.get("status") in (404, 410): return "dead", "homepage HTTP %s" % page["status"]
        if page.get("status") == 0 and page.get("err") in ("ConnectionRefusedError", "ConnectionResetError"): return "dead", "homepage unreachable (%s)" % page["err"]
        if PARKED_RE.search(html[:6000]): return "dead", "parked or for-sale domain"
    for o in others:  # duplicate: same brand on another TLD, already a row that is further along or sorts first
        if o["id"] != row["id"] and label(o.get("directory")) == lab and o.get("directory") != dom and (o.get("state") != "queued" or o["directory"] < dom):
            return "no-fit", "duplicate of %s (same brand, other TLD)" % o["directory"]
    t = tld(dom)
    if len(t) == 2 and t not in ALLOWED_TLDS:
        return "no-fit", "non-US Directory (.%s)" % t
    title = desc = ""
    if page is not None and page.get("html"):
        title, desc = _meta(page["html"])
        m = LANG_RE.search(page["html"][:3000])
        if m and not m.group(1).lower().startswith("en"):
            return "no-fit", "non-English site (html lang=%s)" % m.group(1)
    sig = " | ".join(x for x in ((cat or {}).get("category") or "", title, desc, pb) if x)
    senior = bool(SENIOR_RE.search(" ".join((title, desc, (cat or {}).get("category") or ""))))
    if not senior:
        generic = (cat or {}).get("category") == "general" or re.search(r"(?i)\b(local )?businesses\b[^.]{0,20}(,| and |&)", " ".join((title, desc)))  # a general Directory that lists contractors among many trades
        for why, rx in GATES:
            m = rx.search(sig)
            if m and not (generic and why in ("contractors-only", "CPA / accountants only", "home-improvement pros only")): return "no-fit", "%s (matched %r)" % (why, " ".join(m.group(0).split())[:40])
    if re.search(r"(?i)\b(japanese|korean|chinese|spanish)[- ]language\b", pb):
        return "no-fit", "non-English Directory (playbook)"
    c = (cat or {}).get("category")
    if c == "niche-other" and not senior:   # Catalog says not a general or senior-care Directory (t_d7a907d5: nashvegas.com events news, maplenmain.com paid marketing service)
        return "flag", "Catalog category niche-other (not a general or senior-care Directory); look before spending a build"
    if page is not None and page.get("status") == 200 and len(page.get("html") or "") > 1500:
        flag = homepage_flag(page["html"])
        if flag: return "flag", flag
    return "fit", ("senior-care Directory" if c == "niche-senior" or senior else "general local Directory" if c in ("general", "local", "aggregator") else "no mismatch signal (category %s)" % (c or "unknown"))


def load_rows(q):
    rows = list(q.get("fix_queue") or []) + list(q.get("create_rows") or [])
    cq = q.get("create_queue")
    rows += list(cq.get("rows") or []) if isinstance(cq, dict) else (list(cq) if isinstance(cq, list) else [])
    return rows


def queued_in_order(q):
    by = {r["id"]: r for r in load_rows(q)}
    return [by[i] for i in (q.get("build_order") or []) if i in by and by[i].get("state") == "queued"]


def load_catalog(use_db=True):
    """domain -> {category, dead, dead_reason}. DB first (GET only); seed file when the DB is off or fails."""
    if use_db:
        try:
            import directories as D
            rows = D.DirDB().call("GET", "ce_directories?select=domain,category,dead,dead_reason&limit=1000", None, "return=representation") or []
            return {r["domain"]: r for r in rows}, "db"
        except Exception:
            pass
    try:
        return {r["domain"]: r for r in json.load(open(SEED, encoding="utf-8"))}, "seed"
    except Exception:
        return {}, "none"


def run_filter(q, catalog, playbooks, fetch=fetch_home, only=None, workers=8):
    """-> [(row, verdict, reason)] for queued rows in build_order. fetch=None skips the homepage GET."""
    rows = queued_in_order(q)
    if only: rows = [r for r in rows if r["id"] in only]
    allrows = load_rows(q)
    pbs = {r["id"]: playbook_text(playbooks, r["directory"]) for r in rows}
    def page_for(r):
        if fetch is None or label(r["directory"]) in KNOWN or (catalog.get(r["directory"]) or {}).get("dead"): return None
        return fetch(r["directory"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        pages = list(ex.map(page_for, rows))
    return [(r,) + classify(r, catalog.get(r["directory"]), pbs[r["id"]], pg, allrows) for r, pg in zip(rows, pages)]


def table(results):
    w = max([len(r["id"]) for r, _, _ in results] + [3])
    out = ["%-*s  %-7s  %s" % (w, "row", "verdict", "reason"), "%s  %s  %s" % ("-" * w, "-" * 7, "-" * 40)]
    out += ["%-*s  %-7s  %s" % (w, r["id"], v, why) for r, v, why in results]
    c = {v: sum(1 for _, x, _ in results if x == v) for v in VERDICTS}
    out.append("")
    out.append("fit %d, no-fit %d, dead %d, flag %d (of %d queued rows)" % (c["fit"], c["no-fit"], c["dead"], c["flag"], len(results)))
    return "\n".join(out)


def write_rejects(results, queue_path, record=None, today=None):
    """Move no-fit / dead rows to rejected with the reason. Returns [(row_id, ok, message)]. Never writes a client Activities row."""
    if record is None:
        import transitions
        record = transitions.record_transition
    out = []
    for r, v, why in results:
        if v in ("fit", "flag"): continue   # a flag is for a human; only no-fit / dead are rejected
        try:
            res = record(BZ.default_code(), r["id"], "rejected", None, "%s: %s" % (v, why), queue_path=queue_path, today=today, activities_flag=False)
            out.append((r["id"], not res.get("errors"), "; ".join(res.get("errors") or []) or "rejected"))
        except Exception as e:
            out.append((r["id"], False, "refused: %s" % e))
    return out


def main(argv=None):
    import argparse
    a = argparse.ArgumentParser(description="Category-fit filter for queued SCC build rows (dry run unless --write)")
    a.add_argument("--queue", default=None); a.add_argument("--playbooks", default=PLAYBOOKS)
    a.add_argument("--no-db", action="store_true", help="use db/directories_seed.json instead of ce_directories")
    a.add_argument("--no-fetch", action="store_true", help="skip the homepage GET")
    a.add_argument("--row", action="append", default=None); a.add_argument("--write", action="store_true")
    a.add_argument("--sweep", action="store_true", help="category-fit sweep (slice 2): park queued / needs-human rows whose Directory the business does not fit (reason_code off-category). Needs --business and --queue.")
    a.add_argument("--business", default=None, help="the business code (with --sweep); no default")
    n = a.parse_args(argv)
    if n.sweep:
        if not n.business or not n.queue: print("--sweep needs --business and --queue (no default business, no default queue file)"); return 2
        res = sweep(n.queue, n.business, write=n.write)
        for x in res: print("%-12s %-30s %-12s %-12s %s" % (x["action"][:12], x["directory"], x["state"], x["code"], x["id"]))
        print("%d row(s) %s" % (len(res), "parked" if n.write else "would be parked (dry run; --write parks them)")); return 0
    path = n.queue or Q.QUEUE_PATH
    q = json.load(open(path, encoding="utf-8"))
    cat, src = load_catalog(not n.no_db)
    res = run_filter(q, cat, n.playbooks, None if n.no_fetch else fetch_home, set(n.row) if n.row else None)
    print("catalog source: %s; playbooks: %s" % (src, n.playbooks))
    print(table(res))
    if n.write:
        for rid, ok, msg in write_rejects(res, path): print("%-6s %s  %s" % ("WROTE" if ok else "FAILED", rid, msg))
    else:
        print("dry run: nothing written (use --write to reject no-fit / dead rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
