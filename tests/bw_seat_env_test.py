"""t_559f5bfe: the seat login lives in <HERMES_HOME>/bw-seat.env. The bridge must not pin BW_ENV_FILE to the profile .env, signin_send must find
bw-seat.env, and a failed vault check must log the helper's reason code (allowlisted, never the username). Fakes only: no vault, network, portal or secrets.
Run: python tests/bw_seat_env_test.py (CI). Exit 1 on any failure."""
import tmp_scope  # noqa: F401
import contextlib, io, json, os, re, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()
os.environ["CE_LOGS"] = os.path.join(TMP, "logs"); os.environ["CE_SITE_GUARD"] = os.path.join(TMP, "guard.json"); os.environ["CE_VERIFY_LOCKS"] = os.path.join(TMP, "locks")
os.environ["CE_VERIFY_DIRECTORIES"] = os.path.join(HERE, "verify_directories_fixture.json"); os.environ["CE_NO_CARDS"] = "1"
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json"); os.environ["CE_RUNS"] = tempfile.mkdtemp()
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")   # fail closed, never the prod portal
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "job"))
import verify_fakes as F
import verify_bridge as B
import verify_send as S
import verify_step as ST; __import__("verify_fakes").default_evidence(ST)
import signin_send as SS

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ("" if c else "   " + str(d)))
def quiet(fn, *a, **kw):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        r = fn(*a, **kw)
    return r, out.getvalue() + err.getvalue()

# ---- 1 the scheduler entry sets no BW_ENV_FILE and names no .env ----------------------------------------------------------------------
cmd = open(os.path.join(HERE, "..", "job", "verify_bridge.cmd"), encoding="utf-8").read()
code_lines = [l for l in cmd.splitlines() if not l.lower().startswith("rem ")]
check("verify_bridge.cmd sets no BW_ENV_FILE (the helper picks bw-seat.env itself)", not any("BW_ENV_FILE" in l for l in code_lines), code_lines)
check("verify_bridge.cmd still sets HERMES_HOME to the submitter profile", any(re.match(r'set "HERMES_HOME=.*profiles\\citation-submitter"', l) for l in code_lines))
check("verify_bridge.cmd comment no longer claims BW_ENV_FILE points at the profile", "BW_ENV_FILE point" not in cmd and "bw-seat.env" in cmd)
launchers = [f for f in os.listdir(os.path.join(HERE, "..", "job")) if f.endswith((".cmd", ".ps1", ".bat", ".vbs", ".xml"))]
pins = [f for f in launchers if re.search(r"BW_ENV_FILE\s*=.*\.env\b", open(os.path.join(HERE, "..", "job", f), encoding="utf-8", errors="replace").read())]
check("no launcher in job/ pins BW_ENV_FILE to a .env", pins == [], pins)

# ---- 2 signin_send.creds_available: bw-seat.env only -----------------------------------------------------------------------------------
def home(files):
    h = tempfile.mkdtemp()
    for name, body in files.items(): open(os.path.join(h, name), "w", encoding="utf-8").write(body)
    return h
FULL = "BW_CLIENTID=a\nBW_CLIENTSECRET=b\nBW_PASSWORD=c\n"
check("bw-seat.env holds the creds, .env holds none, BW_ENV_FILE unset -> available", SS.creds_available({"HERMES_HOME": home({"bw-seat.env": FULL, ".env": "OTHER=1\n"})}))
check("bw-seat.env only (no .env at all) -> available", SS.creds_available({"HERMES_HOME": home({"bw-seat.env": FULL})}))
check("legacy: no bw-seat.env, creds in .env -> available", SS.creds_available({"HERMES_HOME": home({".env": FULL})}))
check("neither file -> not available", not SS.creds_available({"HERMES_HOME": home({})}))
check("bw-seat.env wins over a credless .env pin only when BW_ENV_FILE is unset: the old pin fails", not SS.creds_available({"HERMES_HOME": (h := home({"bw-seat.env": FULL, ".env": "X=1\n"})), "BW_ENV_FILE": os.path.join(h, ".env")}))
check("incomplete bw-seat.env (one name missing) -> not available", not SS.creds_available({"HERMES_HOME": home({"bw-seat.env": "BW_CLIENTID=a\nBW_CLIENTSECRET=b\n"})}))

# ---- 3 the reason code in the failure log -----------------------------------------------------------------------------------------------
EMAIL = "someone-else@example.com"
class R:
    def __init__(self, rc, so="", se=""): self.returncode, self.stdout, self.stderr = rc, so, se
def reason_of(stderr): return S.vault_reason_code(stderr)
check("credentials-unavailable is kept", reason_of("username=failed reason=credentials-unavailable") == "credentials-unavailable")
check("invalid-item is kept", reason_of("username=failed reason=invalid-item") == "invalid-item")
check("a code outside the allowlist is `other` (never echoed)", reason_of("username=failed reason=" + EMAIL.split("@")[0]) == "other")
check("no reason= in stderr -> no-reason", reason_of("boom") == "no-reason" and reason_of(None) == "no-reason")
tenant = ("NM", "org", "item", "https://x.example/")
rt = S.Runtime(runner=lambda argv, **kw: R(1, "", "username=failed reason=credentials-unavailable"))
check("Runtime.login_username -> None and rt.vault_reason = credentials-unavailable", rt.login_username(tenant) is None and rt.vault_reason == "credentials-unavailable")
rt = S.Runtime(runner=lambda argv, **kw: R(0, json.dumps({"username": ""})))
check("empty username -> no-username", rt.login_username(tenant) is None and rt.vault_reason == "no-username")
rt = S.Runtime(runner=lambda argv, **kw: R(0, json.dumps({"username": EMAIL})))
check("good read clears the reason", rt.login_username(tenant) == EMAIL and rt.vault_reason is None)

def run_failed(stderr=None, rc=1, so="", username=None):
    p = F.StrictPortal(requests=[F.request(status="starting", channel="sms", client=F.NM)], verifications=[F.verification(client=F.NM, directory="agentdir.example")], queued_code="906417")
    fake = F.FakeRuntime(F.FakePage(), agent_factory=lambda rt: F.FakeAgent([], hang=True))
    real = S.Runtime(runner=lambda argv, **kw: R(rc, so, stderr or ""))
    fake.login_username = lambda t: (real.login_username(t), setattr(fake, "vault_reason", real.vault_reason))[0]
    return quiet(S.run, F.RID, p, B.VerifyRpc(p), fake, F.NOW)
r, text = run_failed("username=failed reason=credentials-unavailable")
check("failed vault check: result failed:signin_failed", r == "failed:signin_failed", r)
check("the log says reason=credentials-unavailable", "vault identity check failed reason=credentials-unavailable; killing the agent" in text, text[-300:])
r, text = run_failed("username=failed reason=invalid-item")
check("the log says reason=invalid-item", "reason=invalid-item" in text, text[-300:])
r, text = run_failed(rc=0, so=json.dumps({"username": EMAIL}))
check("wrong username -> reason=username-mismatch and the username is not logged", "reason=username-mismatch" in text and EMAIL not in text and EMAIL.split("@")[0] not in text, text[-300:])
r, text = run_failed("username=failed reason=" + EMAIL.split("@")[0])
check("an unknown stderr code is logged as other, not echoed", "reason=other" in text and EMAIL.split("@")[0] not in text, text[-300:])

print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
