"""Passkey-dialog guard (t_c69c3138). Offline: fake CDP, fake process probe, temp files. Never touches a real Chrome."""
import tmp_scope  # noqa: F401
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "job"))
import webauthn_guard as G

VJ = {"Browser": "Chrome/158.0.8127.108", "webSocketDebuggerUrl": "ws://127.0.0.1:9333/devtools/browser/aaaa-1111"}
CMD = '"C:\\chrome.exe" --remote-debugging-port=9333 "--user-data-dir=C:\\x\\build-profile" --disable-features=WebAuthenticationUseNativeWinApi about:blank'


class FakeSrv:
    server_address = ("127.0.0.1", 54321)
    def shutdown(self): self.down = True
    def server_close(self): pass


class FakeCDP:
    """Answers the calls synthetic_create makes. `states` is the sequence window.__res returns."""
    def __init__(self, states):
        self.states, self.log = list(states), []
    def __call__(self, ws_url): self.ws = ws_url; return self
    def call(self, method, sid=None, **p):
        self.log.append(method)
        return {"Target.createTarget": {"targetId": "T1"}, "Target.attachToTarget": {"sessionId": "S1"}}.get(method, {})
    def evaluate(self, sid, expr):
        self.log.append(expr[:40])
        if expr == "document.readyState": return "complete"
        if expr == "window.__res": return self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return "ok"
    def close(self): self.closed = True


class Clock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t
    def sleep(self, s): self.t += s


class Static(unittest.TestCase):
    def test_flag_parsing_last_switch_wins(self):
        self.assertTrue(G.cmdline_has_flag(CMD))
        self.assertTrue(G.cmdline_has_flag("chrome --disable-features=Foo,WebAuthenticationUseNativeWinApi,Bar"))
        self.assertFalse(G.cmdline_has_flag("chrome --disable-features=WebAuthenticationUseNativeWinApi --disable-features=Foo"))
        self.assertFalse(G.cmdline_has_flag("chrome --disable-features=WebAuthenticationUseNativeWinApiX"))
        self.assertFalse(G.cmdline_has_flag("chrome about:blank"))

    def test_version_and_launch(self):
        self.assertEqual("158.0.8127.108", G.chrome_version(VJ))
        self.assertEqual("aaaa-1111", G.launch_id(VJ))
        self.assertTrue(G.dll_path("158.0.8127.108", "C:/App/chrome.exe").replace("\\", "/").endswith("App/158.0.8127.108/chrome.dll"))

    def test_file_scan_across_chunk_edge(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"x" * 13 + G.FEATURE.encode() + b"y" * 50); p = f.name
        for chunk in (7, 16, 20, 1 << 20):
            self.assertTrue(G.file_has_bytes(p, G.FEATURE.encode(), chunk=chunk), chunk)
        self.assertFalse(G.file_has_bytes(p, b"WebAuthenticationUseNativeWinApiRenamed", chunk=16))

    def test_tasklist_parse(self):
        class R: stdout = '"CredentialUIBroker.exe","4242","Console","1","12,000 K"\r\n'
        none = type("N", (), {"stdout": "INFO: No tasks are running which match the specified criteria.\r\n"})
        calls = []
        def run(args, **kw):
            calls.append(args[-1]); return R if "CredentialUIBroker" in args[-1] else none
        self.assertEqual({4242: "CredentialUIBroker.exe"}, G.cred_ui_pids(run=run))
        self.assertEqual(len(G.CRED_UI_PROCS), len(calls))


class Synthetic(unittest.TestCase):
    def run_create(self, states, probe):
        c, cdp = Clock(), FakeCDP(states)
        r = G.synthetic_create("ws://x", probe=probe, cdp_factory=cdp, serve=FakeSrv, sleep=c.sleep, clock=c)
        return r, cdp

    def test_pass_when_rejected_inside_chrome(self):
        r, cdp = self.run_create(["pending", "rejected:NotAllowedError"], lambda: {77: "CredentialUIBroker.exe"})   # pre-existing broker ignored
        self.assertEqual("pass", r["result"]); self.assertEqual([], r["new_cred_ui"])
        self.assertIn("Target.closeTarget", cdp.log)
        self.assertTrue(any(e.startswith("window.__ac.abort()") for e in cdp.log))
        self.assertTrue(r["watched_s"] >= G.WAIT_S)

    def test_fail_and_abort_at_once_when_broker_appears(self):
        seq = iter([{}, {}, {501: "CredentialUIBroker.exe"}, {}])
        r, cdp = self.run_create(["pending"], lambda: next(seq, {}))
        self.assertEqual("fail", r["result"]); self.assertEqual(["CredentialUIBroker.exe:501"], r["new_cred_ui"])
        self.assertLess(r["watched_s"], 1.0)   # aborted on the first sighting, not after the full wait
        self.assertEqual([], r["cred_ui_after_abort"])
        self.assertIn("Target.closeTarget", cdp.log)

    def test_fail_if_created(self):
        r, _ = self.run_create(["CREATED"], lambda: {})
        self.assertEqual("fail", r["result"])

    def test_forced_probe_fakes_broker_after_baseline(self):
        p = G.forced_probe(real=lambda: {})
        self.assertEqual({}, p()); self.assertIn(999999, p())
        r, _ = self.run_create(["pending", "rejected:NotAllowedError"], G.forced_probe(real=lambda: {}))
        self.assertEqual("fail", r["result"]); self.assertTrue(r["new_cred_ui"][0].startswith("CredentialUIBroker.exe(FORCED-TEST)"))


class Check(unittest.TestCase):
    def setUp(self):
        self.state = os.path.join(tempfile.mkdtemp(), "g.json")
        self.created = []

    def create(self, result="pass"):
        def f(ws, **kw):
            self.created.append(kw); return {"result": result, "state": "rejected:NotAllowedError", "new_cred_ui": [] if result == "pass" else ["CredentialUIBroker.exe:9"], "watched_s": 5}
        return f

    def check(self, cmd=CMD, has=True, result="pass", lease=False, env=None):
        return G.run_check(VJ, cmd, lease_held=lease, env=env or {}, has_bytes=lambda p, n: has, create=self.create(result))

    def test_pass(self):
        st = self.check(); self.assertEqual("pass", st["result"]); self.assertEqual(1, len(self.created))

    def test_missing_flag_fails_without_webauthn(self):
        st = self.check(cmd="chrome about:blank"); self.assertEqual("fail", st["result"]); self.assertIn("flag_missing", st["reason"]); self.assertEqual([], self.created)

    def test_renamed_feature_fails_without_webauthn(self):
        st = self.check(has=False); self.assertEqual("fail", st["result"]); self.assertIn("not_in_chrome_dll", st["reason"]); self.assertEqual([], self.created)

    def test_lease_defers_only_the_dialog_check(self):
        st = self.check(lease=True); self.assertEqual("deferred", st["result"]); self.assertEqual([], self.created)

    def test_broker_fails(self):
        st = self.check(result="fail"); self.assertEqual("fail", st["result"]); self.assertIn("native Windows passkey UI", st["reason"])

    def test_force_hook_passes_forced_probe(self):
        st = self.check(env={G.FORCE_FAIL_ENV: "1"}); self.assertTrue(st["forced_test"]); self.assertIn("probe", self.created[0])


class Tick(unittest.TestCase):
    def setUp(self):
        self.state = os.path.join(tempfile.mkdtemp(), "g.json")
        self.runs, self.t = [], [1000.0]

    def check(self, result):
        def f(vj, cmd, lease_held=False):
            self.runs.append(cmd)
            return {"at": self.t[0], "version": G.chrome_version(vj), "launch": G.launch_id(vj), "result": result, "reason": "r-" + result, "checks": {}}
        return f

    def tick(self, result="pass", vj=VJ):
        return G.tick(9333, cmd_lookup=lambda: CMD, state_path=self.state, http_json=lambda p: vj, now=lambda: self.t[0], check=self.check(result))

    def test_once_per_launch_then_weekly(self):
        first = self.tick()
        self.assertEqual((False, True), (first[0], first[3]))
        self.assertFalse(self.tick()[3])                       # same launch: no rerun
        self.t[0] += G.FULL_EVERY + 1
        self.assertTrue(self.tick()[3])                        # weekly rerun
        new = dict(VJ, webSocketDebuggerUrl="ws://127.0.0.1:9333/devtools/browser/bbbb-2222")
        self.assertTrue(self.tick(vj=new)[3])                  # new launch
        self.assertEqual(3, len(self.runs))

    def test_failure_is_sticky_and_not_rerun(self):
        alarm, line, st, ran = self.tick("fail")
        self.assertTrue(alarm and ran); self.assertTrue(line.startswith("ALARM webauthn_guard FAIL"))
        alarm, line, _, ran = self.tick("pass")
        self.assertTrue(alarm); self.assertFalse(ran); self.assertIn("still failing", line)
        self.assertEqual(1, len(self.runs))                    # no second WebAuthn request on the failed launch
        upd = dict(VJ, Browser="Chrome/160.0.1.1", webSocketDebuggerUrl="ws://x/devtools/browser/cccc")
        alarm, line, _, ran = self.tick("pass", vj=upd)
        self.assertFalse(alarm); self.assertTrue(ran)          # a later launch that passes clears it

    def test_errors_retry_then_alarm(self):
        for i in range(G.MAX_INCONCLUSIVE - 1):
            self.assertFalse(self.tick("error")[0])
        alarm, line, st, _ = self.tick("error")
        self.assertTrue(alarm); self.assertIn("cannot verify", line); self.assertEqual(G.MAX_INCONCLUSIVE, st["errors_in_row"])

    def keeper_tick(self, filer, result="fail", vj=VJ):
        """Mirror of keeper.guard(): tick, then file/record the card when card_needed()."""
        alarm, line, st, ran = self.tick(result, vj)
        if G.card_needed(alarm, st):
            rc, cid = filer(st)
            G.record_card(st, rc, cid, path=self.state, now=lambda: self.t[0])
        return alarm, st

    def test_failed_card_filing_is_retried_until_rc0_then_never_refiled(self):
        calls, outcomes = [], [(1, ""), (0, "")] + [(0, "t_card01")] * 5   # CLI error, rc0 without id, then success
        def filer(st): calls.append(st["launch"]); return outcomes[len(calls) - 1]
        self.keeper_tick(filer)                                  # fresh fail: filing rc=1
        s = G.load_state(self.state); self.assertEqual((1, None), (s["card_rc"], s.get("card_id")))
        self.keeper_tick(filer)                                  # sticky tick (not ran): retried, rc0 but no id -> still open
        self.assertIsNone(G.load_state(self.state).get("card_id"))
        self.keeper_tick(filer)                                  # third alarming tick: filed
        self.assertEqual("t_card01", G.load_state(self.state)["card_id"])
        for _ in range(4): self.assertTrue(self.keeper_tick(filer)[0])   # still alarming every tick ...
        self.assertEqual(3, len(calls))                          # ... but nothing re-filed after success
        self.assertEqual(3, G.load_state(self.state)["card_tries"])
        self.assertEqual(1, len(self.runs))                      # and still only one WebAuthn request on the failed launch

    def test_error_alarm_keeps_card_record_across_rechecks(self):
        calls = []
        def filer(st): calls.append(1); return 0, "t_card02"
        for _ in range(G.MAX_INCONCLUSIVE + 3): self.keeper_tick(filer, "error")
        self.assertEqual(1, len(calls)); self.assertEqual("t_card02", G.load_state(self.state)["card_id"])

    def test_new_launch_gets_its_own_card(self):
        calls = []
        def filer(st): calls.append(st["launch"]); return 0, "t_" + st["launch"][:4]
        self.keeper_tick(filer); self.keeper_tick(filer)
        new = dict(VJ, webSocketDebuggerUrl="ws://127.0.0.1:9333/devtools/browser/dddd-3333")
        self.keeper_tick(filer, vj=new)
        self.assertEqual(2, len(calls)); self.assertEqual("t_dddd", G.load_state(self.state)["card_id"])

    def test_no_card_without_alarm(self):
        self.assertFalse(G.card_needed(False, {"result": "fail"}))
        self.assertFalse(G.card_needed(True, {"result": "fail", "card_id": "t_x"}))
        self.assertTrue(G.card_needed(True, {"result": "error", "card_rc": 1}))

    def test_deferral_retries_without_alarm(self):
        for _ in range(10): self.assertFalse(self.tick("deferred")[0])
        self.assertEqual(10, len(self.runs))


if __name__ == "__main__": unittest.main()
