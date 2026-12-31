"""Per-domain read guard shared across processes (t_e34fc55c). A Directory is read once per need, spaced out, and a quota / block page stops reads to that site.

A file ledger (CE_SITE_GUARD, default %LOCALAPPDATA%/citation-engine/site-guard.json) holds per domain: last read time, reads today, cooldown_until.
  reserve(domain, key)  -> {"ok": True, "waited": s} after sleeping out the min gap (CE_SITE_GAP, default 60s), or {"ok": False, "why": ...} on cooldown / daily cap
  wall(domain, ...)     -> cooldown until the next local midnight; ONE line to logs/site-walls.jsonl
  wall_counts(days)     -> {domain: n} from site-walls.jsonl
Two processes serialise on an O_EXCL lock file; the gap slot is claimed inside the lock and slept out after it, so concurrent readers queue instead of stampeding.
Reads only. Never touches a Directory itself.
"""
import datetime, json, os, time
import re as _re_mod
import businesses as BZ

GAP_S = 60
DAILY_CAP = {"bizapedia.com": 3}   # free searches a day; the site's own quota wall is lower than our habit
SAME_READ_S = 300                  # the same URL asked again inside this window (plain, then the Chrome fallback) is one read


def _lad():
    return os.path.expandvars("%LOCALAPPDATA%/citation-engine")


def ledger_path():
    return os.environ.get("CE_SITE_GUARD") or os.path.join(_lad(), "site-guard.json")


def logs_dir():
    return os.environ.get("CE_LOGS") or os.path.join(_lad(), "logs")


def gap_s():
    try: return float(os.environ.get("CE_SITE_GAP", GAP_S))
    except ValueError: return GAP_S


def domain_of(url):
    from urllib.parse import urlparse
    h = (urlparse(url or "").hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _append(name, rec, logs=None):
    d = logs or logs_dir()
    try:
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "a", encoding="utf-8") as f: f.write(json.dumps(rec, sort_keys=True) + "\n")
    except OSError:
        pass   # a log line must never stop a read decision


class _Lock:
    def __init__(self, path, timeout=60):
        self.p, self.timeout = path + ".lock", timeout

    def __enter__(self):
        end = time.time() + self.timeout; last = None
        while True:
            try:
                self.fd = os.open(self.p, os.O_CREAT | os.O_EXCL | os.O_WRONLY); return self
            except PermissionError as e:   # Windows: the lock file is delete-pending (another process is dropping it): wait like a held lock
                last = e
                if time.time() > end: raise TimeoutError("site guard lock busy (last error: %r)" % (last,))
                time.sleep(0.05)
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.p) > 30: os.remove(self.p); continue   # a crashed holder
                except OSError: pass
                if time.time() > end: raise TimeoutError("site guard lock busy" + (" (last error: %r)" % (last,) if last else ""))
                time.sleep(0.05)

    def __exit__(self, *a):
        try: os.close(self.fd)
        except OSError: pass
        try: os.remove(self.p)
        except OSError: pass


class SiteGuard:
    def __init__(self, path=None, gap=None, caps=None, now=time.time, sleep=time.sleep, logs=None):
        self.path, self.gap, self.caps = path or ledger_path(), gap_s() if gap is None else gap, DAILY_CAP if caps is None else caps
        self.now, self.sleep, self.logs = now, sleep, logs
        self._mine = {}   # domain -> the URL THIS process reserved last: only our own plain-then-Chrome fallback is "the same read", never another process
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f: return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save(self, led):
        tmp = self.path + ".tmp%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f: json.dump(led, f, sort_keys=True)
        os.replace(tmp, self.path)

    def _day(self, t): return datetime.datetime.fromtimestamp(t).date().isoformat()

    def reserve(self, domain, key=None, route=None):
        """route: "plain" | "chrome" | None. A wall seen on the plain route cools only the plain route (and a caller that names no route); the Chrome route stays open (t_1e47883f)."""
        with _Lock(self.path):
            led = self._load(); t = self.now(); e = led.setdefault(domain, {})
            if e.get("cooldown_until", 0) > t:
                return {"ok": False, "scope": "all", "why": "cooldown until %s after a wall" % datetime.datetime.fromtimestamp(e["cooldown_until"]).strftime("%Y-%m-%d %H:%M")}
            if e.get("cooldown_plain_until", 0) > t and route != "chrome":
                return {"ok": False, "scope": "plain", "why": "cooldown until %s after a wall on the plain route" % datetime.datetime.fromtimestamp(e["cooldown_plain_until"]).strftime("%Y-%m-%d %H:%M")}
            if key and self._mine.get(domain) == key and e.get("last_key") == key and t - e.get("last", 0) < SAME_READ_S:
                return {"ok": True, "waited": 0.0, "same_read": True}
            today = self._day(t)
            n = e.get("count", 0) if e.get("day") == today else 0
            cap = self.caps.get(domain)
            if cap is not None and n >= cap:
                return {"ok": False, "why": "daily cap %d reached for %s" % (cap, domain)}
            slot = max(t, e.get("last", 0) + self.gap)   # claim the slot now; others queue behind it
            e.update(last=slot, last_key=key, day=today, count=n + 1)
            self._mine[domain] = key
            self._save(led)
        waited = max(0.0, slot - t)
        if waited > 0: self.sleep(waited)
        _append("site-reads.jsonl", {"at": datetime.datetime.fromtimestamp(slot).isoformat(timespec="seconds"), "domain": domain, "waited_s": round(waited, 1), "read": n + 1}, self.logs)
        return {"ok": True, "waited": waited}

    def wall(self, domain, reason, url=None, row=None, route=None):
        """Cooldown to the next local 00:05; one line in site-walls.jsonl (not again while a cooldown that covers it already stands).
        Scope "plain" (cooldown_plain_until) only for a wall seen on route "plain" that is not a quota page and not a 429; every other wall is scope "all" (cooldown_until)."""
        scope = wall_scope(route, reason)
        key = "cooldown_until" if scope == "all" else "cooldown_plain_until"
        with _Lock(self.path):
            led = self._load(); t = self.now(); e = led.setdefault(domain, {})
            if e.get("cooldown_until", 0) > t: return False   # an all-routes cooldown covers every wall
            if scope == "plain" and e.get("cooldown_plain_until", 0) > t: return False
            nxt = datetime.datetime.combine(datetime.datetime.fromtimestamp(t).date() + datetime.timedelta(days=1), datetime.time(0, 5))
            e[key] = nxt.timestamp()
            self._save(led)
        _append("site-walls.jsonl", {"at": datetime.datetime.fromtimestamp(t).isoformat(timespec="seconds"), "domain": domain, "reason": reason, "url": (url or "")[:200], "row": row,
                                     "cooldown_until": nxt.isoformat(timespec="minutes"), "route": route, "scope": scope}, self.logs)
        return True


_NOT_PLAIN_SCOPE = _re_mod.compile(r"(?i)quota|\b429\b")


def wall_scope(route, reason):
    """"plain" only for a wall seen on route "plain" whose reason is not a quota page and not an HTTP 429; "all" for everything else (Chrome, no route, quota, 429)."""
    return "plain" if route == "plain" and not _NOT_PLAIN_SCOPE.search(reason or "") else "all"


def wall_counts(days=7, logs=None, today=None):
    """{domain: walls in the last `days` days} from site-walls.jsonl. Missing file = {}."""
    p = os.path.join(logs or logs_dir(), "site-walls.jsonl")
    cut = (today or datetime.date.today()) - datetime.timedelta(days=days)
    out = {}
    try:
        for ln in open(p, encoding="utf-8"):
            try: r = json.loads(ln)
            except ValueError: continue
            if str(r.get("at", ""))[:10] > cut.isoformat(): out[r["domain"]] = out.get(r["domain"], 0) + 1
    except OSError:
        pass
    return dict(sorted(out.items()))


def render_counts(counts):
    if not counts: return "SITE WALLS (7d): none"
    return "SITE WALLS (7d): " + ", ".join("%s walled %d time%s" % (d, n, "" if n == 1 else "s") for d, n in counts.items())


# ---- discovery fetchers (t_e34fc55c r2): core.HttpFetcher / core.ChromeFetcher read Directories too -------------------------------------
import re as _re
_QUOTA_URL = _re.compile(r"(?i)bizapedia\.com/pro-search-subscription")
_QUOTA_TEXT = _re.compile(r"(?i)run out of (your )?free searches|out of free searches")
_CF = _re.compile(r"(?i)just a moment|quick security check|performing a quick|verify you are (a )?human|attention required|checking your browser|press (&|and) hold|error 1020|security verification")


def fetch_wall(r):
    """Why a fetcher Result is a quota / block wall, else None. Quota page (a 200) and 429 always; Cloudflare text only on a short page."""
    if _QUOTA_URL.search(getattr(r, "url", "") or "") or _QUOTA_TEXT.search((getattr(r, "text", "") or "")[:6000]): return "quota page: out of free searches"
    if getattr(r, "status", None) == 429: return "HTTP 429 rate limit"
    t = getattr(r, "text", "") or ""
    if len(t) < 4000 and _CF.search(t[:4000]): return "Cloudflare wall"
    return None


def guard_fetchers(core, guard):
    """Route core.HttpFetcher.fetch and core.ChromeFetcher.fetch through ONE SiteGuard. A refused read (cooldown / cap) is a Result with err "site-guard: ...", which discovery's classify() calls blocked -> couldnt_check, never absent. Returns an undo()."""
    undo = []
    def wrap(cls, route):
        orig = cls.fetch
        def f(self, url, label=""):
            dom = domain_of(url)
            if not dom or (getattr(self, "block", None) and self.block in url): return orig(self, url, label)   # blocked-on-purpose is no read
            g = guard.reserve(dom, key=url, route=route)
            if not g["ok"]: return core.Result(None, url, "", [], "site-guard: " + g["why"])
            r = orig(self, url, label)
            w = fetch_wall(r)
            if w:
                guard.wall(dom, w, url=getattr(r, "url", url), row=label or None, route=route)
                r.err = r.err or ("site-guard: " + w)   # classify() -> blocked
            return r
        cls.fetch = f
        undo.append(lambda: setattr(cls, "fetch", orig))
    wrap(core.HttpFetcher, "plain"); wrap(core.ChromeFetcher, "chrome")   # t_1e47883f: a Cloudflare page on the plain GET must not close the Chrome route
    return lambda: [u() for u in undo]


def known_listings(queue=None, runs_dir=None, skip=None):
    """{(biz, directory): listing url} we already hold: SCC queue rows with a listing_url, and the newest earlier weekly run's rows.jsonl `found` rows (SCC + NM). The weekly reads that URL instead of searching the Directory again. Best per pair: resolver permalink > permalink-shaped > first found."""
    best = {}
    try:
        q = queue if isinstance(queue, dict) else (json.load(open(queue, encoding="utf-8")) if queue else {})
    except (OSError, ValueError):
        q = {}
    for key in ("fix_queue", "create_queue"):
        v = q.get(key)
        for r in (v if isinstance(v, list) else (v or {}).get("rows", []) if isinstance(v, dict) else []):
            if isinstance(r, dict) and r.get("listing_url") and r.get("directory") and r.get("state") in ("live", "found", "submitted", "pending-verify"):
                _offer(best, (BZ.default_code(), r["directory"]), r["listing_url"], False)
    if runs_dir and os.path.isdir(runs_dir):
        for d in sorted(os.listdir(runs_dir), reverse=True):
            p = os.path.join(runs_dir, d, "rows.jsonl")
            if not os.path.isfile(p) or (skip and os.path.abspath(p) == os.path.abspath(skip)): continue
            got = 0
            for ln in open(p, encoding="utf-8"):
                try: r = json.loads(ln)
                except ValueError: continue
                if r.get("kind") == "dir" and r.get("status") == "found" and r.get("url") and r.get("biz") in BZ.codes():
                    _offer(best, (r["biz"], r["dir"]), r["url"], r.get("method") == "chrome-resolver"); got += 1
            if got: break   # newest run that holds any; older ones are staler
    return {k: v[1] for k, v in best.items()}


def _offer(best, key, url, resolver):
    """Keep the best URL per pair: the resolver's permalink beats any permalink-shaped URL beats the first found page. Ties keep the earlier offer."""
    try:
        import permalink
        shaped = permalink.is_permalink(key[1], url)[0]
    except Exception:
        shaped = False
    rank = 0 if resolver else (1 if shaped else 2)
    if key not in best or rank < best[key][0]: best[key] = (rank, url)


_MAP_WALL = _re.compile(r"(?i)unusual traffic|our systems have detected|verify you are (a )?human|are you a robot|captcha|press (&|and) hold|just a moment|checking your browser|security check|access denied|too many requests")
_MAP_WALL_URL = _re.compile(r"(?i)google\.[a-z.]+/sorry/|/captcha|/challenge|\bcf-chl")


def map_wall(res):
    """Why a mapnap.lookup result dict is a block / captcha page, else None. A rendered place panel (res["panel"]) is a real page, never a wall."""
    if not isinstance(res, dict) or res.get("panel"): return None
    if _MAP_WALL_URL.search(res.get("url") or ""): return "map captcha page (url)"
    t = res.get("text") or ""
    m = _MAP_WALL.search(t) if len(t) < 4000 else None
    return ("map wall: " + m.group(0).lower()[:40]) if m else None


def guard_mapnap(lookup, guard):
    """Wrap mapnap.lookup(ctx, rec, d, b, kind, q, caption, tag, ...) with the SiteGuard (the map boxes drive their own Chrome page). A refused read, or a result that is a captcha / block page (cooldown + one site-walls.jsonl line), returns a not-verified result: couldnt, never noresult."""
    def f(ctx, rec, d, b, kind, q, caption, tag, *a, **k):
        g = guard.reserve(d, key=tag, route="chrome")   # the map boxes drive a Chrome page
        if not g["ok"]:
            return {"text": "", "url": "", "shot": "", "note": "site-guard: " + g["why"], "verified": False, "results": 0, "links": []}
        r = lookup(ctx, rec, d, b, kind, q, caption, tag, *a, **k)
        w = map_wall(r)
        if w:
            guard.wall(d, w, url=r.get("url"), row=b, route="chrome")
            r = dict(r, verified=False, results=0, note=(r.get("note") or "") + ";site-guard: " + w)
        return r
    return f
