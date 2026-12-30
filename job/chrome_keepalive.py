"""Keep the build Chrome (CDP 9333, persistent build profile) up for a whole batch (t_d7a907d5). No Windows-only imports, so CI tests it.

Why it died in batch 9: `build_chrome.py` starts Chrome inside a Job Object (KILL_ON_JOB_CLOSE) owned by that python process. When its `--seconds` timer ran
out, or the python process ended, the whole tree went with it, mid-batch.  Three changes:
  1. ensure_up(): if nothing answers on the port, start Chrome again on the SAME profile (cookies / logins live in the profile, so they are kept) as a
     detached process, not in a Job Object, so it outlives the runner that started it.
  2. A lease file: a card that works in the build Chrome holds a lease (card id + timestamp, refreshed by every step). build_chrome.py's timer calls
     should_close(): while a fresh lease exists it does NOT close, it waits and asks again.
  3. The runner calls ensure_up() before a step whose Chrome has gone and re-opens from the last `open` step (build_runner.run_site).
The lease is advisory and expires (LEASE_TTL seconds without a refresh), so a crashed card cannot pin Chrome open forever.
"""
import json, os, subprocess, sys, time, urllib.request

LOCAL = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
PROFILE = os.environ.get("CE_BUILD_PROFILE") or os.path.join(LOCAL, "citation-engine", "build-profile")
LEASE_PATH = os.environ.get("CE_BUILD_LEASE") or os.path.join(LOCAL, "citation-engine", "build-chrome.lease")
CHROME = os.environ.get("CE_CHROME") or "C:/Program Files/Google/Chrome/Application/chrome.exe"
PORT = 9333
# t_0c4ebee8: every Chrome this repo starts opens OFF-SCREEN so a headed read (Cloudflare still passes a real headed Chrome) never takes over Mike's screen.
# CE_CHROME_VISIBLE=1 puts the window back at 40,40 (watching a build on purpose).
OFFSCREEN_POS = "-32000,-32000"
def window_pos(env=None): return "40,40" if (os.environ if env is None else env).get("CE_CHROME_VISIBLE") == "1" else OFFSCREEN_POS
LEASE_TTL = 900   # seconds without a refresh before a lease no longer holds Chrome open


# t_df278575: a Job-Object kill counts as a crash, so the next start of the persistent profile restored whatever tabs the last session had (a stray
# localhost:3177/reviews tab appeared in batch 12; no job in this repo opens it). These flags hide the restore bubble; sweep_foreign_tabs() closes the rest.
CLEAN_FLAGS = ("--disable-session-crashed-bubble", "--hide-crash-restore-bubble", "--no-restore-session-state")
WARN_BEFORE_CLOSE = 300   # seconds: build_chrome.py logs a WARNING line this long before a timed close


def _http_json(url, urlopen=urllib.request.urlopen, method="GET", timeout=5):
    req = urllib.request.Request(url, method=method)
    with urlopen(req, timeout=timeout) as r: body = r.read()
    try: return json.loads(body.decode("utf-8", "replace"))
    except ValueError: return body.decode("utf-8", "replace")


def sweep_foreign_tabs(port=PORT, urlopen=urllib.request.urlopen, keep=("about:blank", "chrome://newtab/", "chrome://new-tab-page/")):
    """Close every page target that is not a blank tab (a restored or foreign tab). Chrome exits when its last tab closes, so a blank tab is opened FIRST
    when none exists. Call once at start / after a restart, NEVER mid-step. Uses the DevTools HTTP endpoints only. -> list of closed URLs (query stripped)."""
    base = "http://127.0.0.1:%d" % port
    pages = [t for t in _http_json(base + "/json/list", urlopen) if t.get("type") == "page"]
    foreign = [t for t in pages if (t.get("url") or "") not in keep]
    if not foreign: return []
    if not any((t.get("url") or "") in keep for t in pages):
        _http_json(base + "/json/new?about:blank", urlopen, method="PUT")
    closed = []
    for t in foreign:
        try: _http_json(base + "/json/close/" + t["id"], urlopen)
        except Exception: continue
        closed.append((t.get("url") or "").split("?")[0].split("#")[0][:80])
    return closed


def close_warning(end_time, warned, now=time.time, lease_path=None):
    """The line to print once, WARN_BEFORE_CLOSE seconds before a timed close (None when there is nothing to say yet / it was already said)."""
    if end_time is None or warned: return None
    left = end_time - now()
    if left > WARN_BEFORE_CLOSE: return None
    held = lease_active(lease_path or LEASE_PATH, now) is not None
    return "WARNING: build Chrome closes in %d s (--seconds timer)%s. A batch should start it with --seconds 0 and stop it itself." % (
        max(0, int(left)), "; a card lease is fresh, so it will wait while the lease holds" if held else "; no card lease is held, it WILL close")


def cdp_alive(port=PORT, urlopen=urllib.request.urlopen, timeout=2):
    """True when something answers /json/version on 127.0.0.1:port."""
    try:
        urlopen("http://127.0.0.1:%d/json/version" % port, timeout=timeout)
        return True
    except Exception:
        return False


# Only the fixed build profile gets these controls. A website login must not
# sign Chrome itself in, or hand passkey enrollment to Windows Hello on Mike's
# desktop. Disabling WebAuthenticationUseNativeWinApi keeps
# navigator.credentials.create() in Chrome (no CredentialUIBroker); live-checked
# on Chrome 158.0.8127.108. Chrome ignores an unknown feature name silently, so
# job/webauthn_guard.py re-checks it on every launch (keeper) and alarms.
BUILD_PROFILE = os.path.join(LOCAL, "citation-engine", "build-profile")
BUILD_DIALOG_FLAGS = ("--disable-features=WebAuthenticationUseNativeWinApi",)


def is_build_profile(profile):
    return os.path.normcase(os.path.abspath(profile)) == os.path.normcase(os.path.abspath(BUILD_PROFILE))


def prepare_build_profile(profile):
    """Offline only, immediately before launching the fixed profile. Never call on a running Chrome."""
    if not is_build_profile(profile): return
    path = os.path.join(profile, "Default", "Preferences")
    try:
        with open(path, encoding="utf-8") as f: prefs = json.load(f)
    except FileNotFoundError:
        prefs = {}
    # Chrome copies allowed_on_next_startup into allowed during startup. Set
    # both, otherwise the live browser silently turns allowed back to true.
    signin = prefs.setdefault("signin", {})
    signin["allowed"] = False
    signin["allowed_on_next_startup"] = False
    # Password-save UI is browser chrome too and can escape the off-screen
    # window after a website login. The vault, not Chrome, owns these logins.
    prefs["credentials_enable_service"] = False
    prefs.setdefault("profile", {})["password_manager_enabled"] = False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Same directory, atomic replacement. Malformed prefs fail closed; never
    # replace them with an empty profile and lose Directory logins.
    tmp = path + ".build-dialogs.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def chrome_args(profile=PROFILE, port=PORT, chrome=CHROME):
    dialog_flags = BUILD_DIALOG_FLAGS if is_build_profile(profile) else ()
    return [chrome, "--remote-debugging-port=%d" % port, "--user-data-dir=%s" % profile, "--window-position=%s" % window_pos(), "--window-size=1400,900",
            "--no-first-run", "--no-default-browser-check", *CLEAN_FLAGS, *dialog_flags, "about:blank"]


def set_window(show, port=PORT, cdp=None):
    """--show / --hide (t_0c4ebee8, no restart): move EVERY window of the Chrome on `port` to 40,40 (show) or off-screen (hide), over CDP Browser.getWindowForTarget +
    Browser.setWindowBounds. This is how a person reaches the build Chrome for a WALL:cloudflare-click while it sits off-screen. `cdp(method, params) -> dict` is injectable
    (the test uses a fake); the real one is a Playwright browser-level CDP session. -> list of window ids moved."""
    pos = (40, 40) if show else tuple(int(x) for x in OFFSCREEN_POS.split(","))
    if cdp is None:
        from playwright.sync_api import sync_playwright
        p = sync_playwright().start()
        try:
            b = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % port)
            s = b.new_browser_cdp_session()
            return set_window(show, port, lambda m, params=None: s.send(m, params or {}))
        finally:
            p.stop()
    done = []
    for t in cdp("Target.getTargets").get("targetInfos", []):
        if t.get("type") != "page": continue
        try: wid = cdp("Browser.getWindowForTarget", {"targetId": t["targetId"]})["windowId"]
        except Exception: continue
        if wid in done: continue
        cdp("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "normal"}})   # a minimized / maximized window ignores left/top
        cdp("Browser.setWindowBounds", {"windowId": wid, "bounds": {"left": pos[0], "top": pos[1]}})
        done.append(wid)
    return done


def _detached_flags():
    # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: not a child of this console, not in this process's Job Object
    return (0x00000008 | 0x00000200) if sys.platform == "win32" else 0


def ensure_up(port=PORT, profile=PROFILE, *, alive=None, popen=None, sleep=time.sleep, wait_s=40, chrome=CHROME):
    """-> "up" (already answering) or "restarted" (started it on the same profile). RuntimeError when it does not come up in wait_s."""
    alive = alive or (lambda: cdp_alive(port))
    if alive(): return "up"
    os.makedirs(profile, exist_ok=True)
    prepare_build_profile(profile)
    kw = {"creationflags": _detached_flags()} if sys.platform == "win32" else {"start_new_session": True}
    (popen or subprocess.Popen)(chrome_args(profile, port, chrome), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **kw)
    for _ in range(max(1, int(wait_s / 0.5))):
        if alive(): return "restarted"
        sleep(0.5)
    raise RuntimeError("build Chrome did not answer on port %d within %ds after a restart (profile %s)" % (port, wait_s, profile))


# ---- lease ---------------------------------------------------------------------------------------------------------------
def lease_write(card, path=LEASE_PATH, now=time.time):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f: json.dump({"card": card, "at": now(), "pid": os.getpid()}, f)


def lease_read(path=LEASE_PATH):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except Exception:
        return None


def lease_active(path=LEASE_PATH, now=time.time, ttl=LEASE_TTL):
    """-> the lease dict while it is fresh, else None."""
    lease = lease_read(path)
    return lease if lease and (now() - float(lease.get("at") or 0)) < ttl else None


def lease_release(path=LEASE_PATH, card=None):
    """Delete the lease. With `card` (t_84aee61a F5), delete it only when the card in the file is that card: a holder never removes a lease another card has taken over.
    A missing or unreadable file with a card given = nothing to delete."""
    if card is not None:
        cur = lease_read(path)
        if not isinstance(cur, dict) or cur.get("card") != card: return
    try: os.remove(path)
    except OSError: pass


def should_close(end_time, path=LEASE_PATH, now=time.time, ttl=LEASE_TTL):
    """The `--seconds` timer's question. False while a card holds a fresh lease (the timer does not fire), True once the timer is out and nobody holds it."""
    if end_time is None or now() < end_time: return False
    return lease_active(path, now, ttl) is None


class Lease:
    """with Lease("t_xxxx"): ...  Holds the build Chrome for a card; touch() refreshes it (the runner does this before every step)."""
    def __init__(self, card, path=LEASE_PATH, now=time.time):
        self.card, self.path, self.now = card, path, now
    def touch(self): lease_write(self.card, self.path, self.now)
    def __enter__(self): self.touch(); return self
    def __exit__(self, *a): lease_release(self.path, self.card); return False

if __name__ == "__main__":   # t_0c4ebee8: python job/chrome_keepalive.py --show | --hide   (the build Chrome on 9333, no restart)
    import argparse
    ap = argparse.ArgumentParser(description="Bring the running build Chrome on screen (--show) or put it back off-screen (--hide)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--show", action="store_true"); g.add_argument("--hide", action="store_true")
    ap.add_argument("--port", type=int, default=PORT)
    a = ap.parse_args()
    if not cdp_alive(a.port): print("no Chrome answers on port %d" % a.port, file=sys.stderr); sys.exit(1)
    moved = set_window(a.show, a.port)
    print("%s %d window(s) on port %d" % ("showed" if a.show else "hid", len(moved), a.port))
