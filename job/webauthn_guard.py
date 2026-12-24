"""Alarm when a Chrome update silently breaks the build profile's passkey-dialog guard (t_c69c3138).

The build Chrome (CDP 9333) launches with --disable-features=WebAuthenticationUseNativeWinApi so a website's
navigator.credentials.create() stays inside Chrome instead of opening the Windows Security "Save your passkey" dialog
on Mike's desktop (t_3bb4b66d). Chrome ignores an unknown feature name WITHOUT any error, so an auto-update that renames
or drops the feature would bring the dialog back silently. This module checks it once per Chrome launch:

  1. the running browser's command line still carries the flag (the LAST --disable-features switch wins in Chrome);
  2. the feature name is still compiled into the running version's chrome.dll (cheap, and a missing name fails BEFORE any
     WebAuthn request, so a known-broken build never puts a dialog on screen);
  3. a synthetic WebAuthn create() on a throwaway http://localhost:<ephemeral>/ page in a background tab, aborted after a
     few seconds. It passes only if no NEW CredentialUIBroker / CredentialEnrollmentManager process appears and nothing is
     created. If one appears, the request is aborted at once (that closes the native dialog).

The check runs when the Chrome launch (browser GUID in /json/version) or version changes, and again when the last full
check is older than FULL_EVERY. A failure is sticky for that launch: it is not re-run (no second dialog), and every keeper
tick reports it until a later launch passes. No Windows-only imports at module level, so CI tests it with fakes.
Test hook: CE_WEBAUTHN_GUARD_FORCE_FAIL=1 makes the credential-UI probe report a fake broker, which exercises the abort and
alarm path on a healthy Chrome without a real bad flag and without any real dialog.
"""
import json, os, re, subprocess, sys, threading, time, urllib.request
import http.server

FEATURE = "WebAuthenticationUseNativeWinApi"
FLAG = "--disable-features=" + FEATURE
LOCAL = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
STATE_PATH = os.environ.get("CE_WEBAUTHN_GUARD_STATE") or os.path.join(LOCAL, "citation-engine", "logs", "webauthn-guard.json")
CHROME = os.environ.get("CE_CHROME") or "C:/Program Files/Google/Chrome/Application/chrome.exe"
FULL_EVERY = 7 * 86400          # seconds: re-run the full check at least weekly on a long-lived launch
WAIT_S = 5.0                    # how long the synthetic create() is watched before it is aborted
FORCE_FAIL_ENV = "CE_WEBAUTHN_GUARD_FORCE_FAIL"
CRED_UI_PROCS = ("CredentialUIBroker.exe", "CredentialEnrollmentManager.exe", "CredentialEnrollmentManagerForUser.exe")
MAX_INCONCLUSIVE = 6            # consecutive errors (not lease deferrals) before "cannot verify" becomes an alarm


# ---- static gates --------------------------------------------------------------------------------------------------------
def disabled_features(cmd):
    """Feature names disabled on a Chrome command line. Chrome keeps only the LAST --disable-features switch."""
    vals = re.findall(r'--disable-features=("[^"]*"|[^\s"]+)', cmd or "")
    return [f for f in vals[-1].strip('"').split(",") if f] if vals else []


def cmdline_has_flag(cmd, feature=FEATURE):
    return feature in disabled_features(cmd)


def chrome_version(version_json):
    return (version_json.get("Browser") or "").split("/", 1)[-1]


def launch_id(version_json):
    """The browser GUID in webSocketDebuggerUrl: new on every Chrome start."""
    return (version_json.get("webSocketDebuggerUrl") or "").rstrip("/").rsplit("/", 1)[-1]


def dll_path(version, chrome=CHROME):
    return os.path.join(os.path.dirname(chrome), version, "chrome.dll")


def file_has_bytes(path, needle, chunk=8 * 1024 * 1024):
    """Streamed search (chrome.dll is ~250 MB), with overlap so a match across a chunk edge is found."""
    keep, tail = len(needle) - 1, b""
    with open(path, "rb") as f:
        while True:
            block = f.read(chunk)
            if not block: return False
            buf = tail + block
            if needle in buf: return True
            tail = buf[-keep:] if keep else b""


# ---- synthetic WebAuthn --------------------------------------------------------------------------------------------------
CREATE_JS = r"""(() => { window.__ac = new AbortController(); window.__res = 'pending';
  const ch = new Uint8Array(32); crypto.getRandomValues(ch);
  navigator.credentials.create({ signal: window.__ac.signal, publicKey: {
    challenge: ch, rp: { name: 'build Chrome passkey-dialog guard', id: 'localhost' },
    user: { id: new Uint8Array([1, 2, 3, 4]), name: 'guard@example.invalid', displayName: 'guard' },
    pubKeyCredParams: [{ type: 'public-key', alg: -7 }, { type: 'public-key', alg: -257 }],
    authenticatorSelection: { residentKey: 'required', userVerification: 'required' }, timeout: 30000 } })
  .then(() => { window.__res = 'CREATED' }, e => { window.__res = 'rejected:' + e.name });
  return 'started' })()"""


def cred_ui_pids(run=subprocess.run):
    """{pid: image} of running Windows credential-UI processes (CredentialUIBroker = the Windows Security passkey dialog)."""
    out = {}
    for image in CRED_UI_PROCS:
        r = run(["tasklist", "/FO", "CSV", "/NH", "/FI", "IMAGENAME eq %s" % image], capture_output=True, text=True, timeout=30,
                creationflags=0x08000000 if sys.platform == "win32" else 0)
        for line in (r.stdout or "").splitlines():
            cells = [c.strip('"') for c in line.split('","')]
            if len(cells) > 1 and cells[0].lower() == image.lower() and cells[1].isdigit(): out[int(cells[1])] = image
    return out


class _CDP:
    """Minimal browser-level CDP client over websockets (in the Hermes venv the keeper runs with)."""
    def __init__(self, ws_url):
        from websockets.sync.client import connect
        self.ws, self.n = connect(ws_url, max_size=16 * 1024 * 1024, open_timeout=10), 0
    def call(self, method, sid=None, timeout=20, **params):
        self.n += 1
        msg = {"id": self.n, "method": method, "params": params}
        if sid: msg["sessionId"] = sid
        self.ws.send(json.dumps(msg))
        while True:
            m = json.loads(self.ws.recv(timeout=timeout))
            if m.get("id") == self.n:
                if "error" in m: raise RuntimeError("%s: %s" % (method, m["error"]))
                return m.get("result", {})
    def evaluate(self, sid, expr):
        r = self.call("Runtime.evaluate", sid=sid, expression=expr, returnByValue=True)
        return r.get("result", {}).get("value")
    def close(self):
        try: self.ws.close()
        except Exception: pass


def _serve_blank():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"<html><body>build Chrome passkey-dialog guard</body></html>"
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(body)
        def log_message(self, format, *args): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def synthetic_create(ws_url, probe=None, cdp_factory=_CDP, serve=_serve_blank, wait_s=WAIT_S, poll=0.25, sleep=time.sleep, clock=time.monotonic):
    """-> {"result": "pass"|"fail", "state": <create() outcome>, "new_cred_ui": [...], "watched_s": float}.
    pass = no new credential-UI process appeared while create() was pending, and nothing was created."""
    probe = probe or cred_ui_pids
    srv = serve()
    b = cdp_factory(ws_url)
    tid, out = None, {}
    try:
        baseline = set(probe())
        url = "http://localhost:%d/" % srv.server_address[1]
        tid = b.call("Target.createTarget", url=url, background=True)["targetId"]
        sid = b.call("Target.attachToTarget", targetId=tid, flatten=True)["sessionId"]
        for _ in range(20):   # page load
            if b.evaluate(sid, "document.readyState") == "complete": break
            sleep(0.25)
        b.evaluate(sid, CREATE_JS)
        t0, hits, state = clock(), [], "pending"
        while clock() - t0 < wait_s:
            hits = sorted("%s:%s" % (img, pid) for pid, img in probe().items() if pid not in baseline)
            state = b.evaluate(sid, "window.__res")
            if hits or state == "CREATED": break
            sleep(poll)
        b.evaluate(sid, "window.__ac.abort(); 'aborted'")   # closes a native dialog if one opened; a no-op on a settled request
        out = {"state": state, "new_cred_ui": hits, "watched_s": round(clock() - t0, 2)}
        if hits:
            sleep(1.5)
            out["cred_ui_after_abort"] = sorted("%s:%s" % (img, pid) for pid, img in probe().items() if pid not in baseline)
        out["result"] = "fail" if hits or state == "CREATED" else "pass"
        return out
    finally:
        if tid:
            try: b.call("Target.closeTarget", targetId=tid)
            except Exception: pass
        b.close()
        try: srv.shutdown(); srv.server_close()
        except Exception: pass


def forced_probe(real=None):
    """Test hook probe: the real baseline, then a fake broker on every later call."""
    real, calls = real or cred_ui_pids, {"n": 0}
    def probe():
        calls["n"] += 1
        found = dict(real())
        if calls["n"] > 1: found[999999] = "CredentialUIBroker.exe(FORCED-TEST)"
        return found
    return probe


# ---- the check -----------------------------------------------------------------------------------------------------------
def run_check(version_json, cmd, *, chrome=CHROME, lease_held=False, env=None, now=time.time, has_bytes=file_has_bytes, create=synthetic_create):
    """Full check of the running Chrome. -> state dict with result pass | fail | deferred | error."""
    env = os.environ if env is None else env
    ver = chrome_version(version_json)
    st = {"at": now(), "version": ver, "launch": launch_id(version_json), "checks": {}}
    forced = env.get(FORCE_FAIL_ENV) == "1"
    if forced: st["forced_test"] = True
    if cmd is not None:
        st["checks"]["cmdline_flag"] = ok = cmdline_has_flag(cmd)
        if not ok:
            st.update(result="fail", reason="flag_missing_from_launch: running build Chrome has no --disable-features=%s" % FEATURE); return st
    else:
        st["checks"]["cmdline_flag"] = "unknown"
    path = dll_path(ver, chrome)
    try:
        st["checks"]["dll_feature_name"] = ok = has_bytes(path, FEATURE.encode("ascii"))
    except OSError as e:
        st.update(result="error", reason="dll_unreadable: %s" % e); return st
    if not ok:
        st.update(result="fail", reason="feature_name_not_in_chrome_dll: %s has no %s (renamed or dropped by an update)" % (path, FEATURE)); return st
    if lease_held:
        st.update(result="deferred", reason="build lease held: full WebAuthn check waits for an idle Chrome"); return st
    try:
        r = create(version_json["webSocketDebuggerUrl"], **({"probe": forced_probe()} if forced else {}))
    except Exception as e:
        st.update(result="error", reason="synthetic_create_error: %s: %s" % (type(e).__name__, e)); return st
    st["checks"]["synthetic_create"] = r
    if r["result"] == "fail":
        st.update(result="fail", reason="native Windows passkey UI opened for a WebAuthn create() (%s; request state %s)%s" % (
            ", ".join(r["new_cred_ui"]) or "nothing created", r["state"], " [FORCED TEST HOOK]" if forced else ""))
    else:
        st.update(result="pass", reason="no Windows credential UI; create() %s" % r["state"])
    return st


def load_state(path=STATE_PATH):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except Exception:
        return None


def save_state(st, path=STATE_PATH):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(st, f, indent=1)
    os.replace(tmp, path)


CARD_KEYS = ("card_id", "card_rc", "card_at", "card_tries")


def card_needed(alarm, st):
    """File the alarm card on this tick? Yes on EVERY alarming tick (fresh or sticky) until one filing returned rc=0 with
    a card id. The caller's idempotency key (per version + launch) keeps it to one card even if a 'failed' call landed."""
    return bool(alarm and st and st.get("result") in ("fail", "error") and not st.get("card_id"))


def record_card(st, rc, card_id, path=STATE_PATH, now=time.time):
    """Store one filing attempt in the state file. card_id is set only on rc=0 with an id; anything else retries next tick."""
    st["card_tries"] = int(st.get("card_tries") or 0) + 1
    st["card_rc"], st["card_at"] = rc, now()
    if rc == 0 and card_id: st["card_id"] = card_id
    save_state(st, path)
    return st


def due(prev, version_json, now=time.time):
    """Run the full check? Not again for a launch that already failed (no second dialog); yes for a new launch/version,
    after a deferral or error, or when the last full check is older than FULL_EVERY."""
    if not prev: return True
    if prev.get("launch") != launch_id(version_json) or prev.get("version") != chrome_version(version_json): return True
    if prev.get("result") == "fail": return False
    if prev.get("result") in ("deferred", "error"): return True
    return now() - float(prev.get("full_at") or prev.get("at") or 0) >= FULL_EVERY


def tick(port=9333, *, cmd_lookup=None, lease_held=None, state_path=STATE_PATH, http_json=None, now=time.time, check=run_check):
    """One keeper tick, called after the build Chrome answers. -> (alarm: bool, line: str, state: dict|None, ran: bool).
    alarm is True on a fresh failure AND on every later tick of the same failed launch."""
    http_json = http_json or (lambda p: json.loads(urllib.request.urlopen("http://127.0.0.1:%d/json/version" % p, timeout=5).read().decode("utf-8")))
    vj = http_json(port)
    prev = load_state(state_path)
    if not due(prev, vj, now):
        if prev.get("result") == "fail":
            return True, "ALARM webauthn_guard still failing on Chrome %s since %s: %s" % (
                prev.get("version"), time.strftime("%Y-%m-%d %H:%M", time.localtime(prev.get("at", 0))), prev.get("reason")), prev, False
        return False, "", prev, False
    st = check(vj, cmd_lookup() if cmd_lookup else None, lease_held=bool(lease_held and lease_held()))
    same = prev and prev.get("launch") == st["launch"]
    st["errors_in_row"] = ((prev or {}).get("errors_in_row", 0) + 1) if (st["result"] == "error" and same) else (1 if st["result"] == "error" else 0)
    st["full_at"] = st["at"] if st["result"] in ("pass", "fail") else (prev or {}).get("full_at") if same else None
    if same and prev:   # an error re-check on the same launch keeps the alarm-card record, so the card is not re-filed every tick
        st.update({k: prev[k] for k in CARD_KEYS if k in prev})
    save_state(st, state_path)
    tag = "Chrome %s launch %s" % (st["version"], st["launch"][:8])
    if st["result"] == "fail":
        return True, "ALARM webauthn_guard FAIL %s: %s" % (tag, st["reason"]), st, True
    if st["result"] == "error" and st["errors_in_row"] >= MAX_INCONCLUSIVE:
        return True, "ALARM webauthn_guard cannot verify %s (%d errors in a row): %s" % (tag, st["errors_in_row"], st["reason"]), st, True
    return False, "webauthn_guard %s %s: %s" % (st["result"], tag, st["reason"]), st, True


if __name__ == "__main__":   # manual: python job/webauthn_guard.py [--port 9333] [--state PATH]   (prints the tick result as JSON)
    import argparse
    ap = argparse.ArgumentParser(description="Check that the build Chrome still keeps WebAuthn out of the Windows passkey dialog")
    ap.add_argument("--port", type=int, default=9333)
    ap.add_argument("--state", default=STATE_PATH)
    a = ap.parse_args()
    alarm, line, st, ran = tick(a.port, state_path=a.state)
    print(json.dumps({"alarm": alarm, "line": line, "ran": ran, "state": st}, indent=1))
    sys.exit(6 if alarm else 0)
