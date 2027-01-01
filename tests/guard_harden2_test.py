"""The follow-up send guard, hardened round 2 (kanban t_84aee61a, from QA t_39d70958 on PR 182). Run: python tests/guard_harden2_test.py (CI).
No network, no browser, no live queue, no live relay file, no mailbox, no CapSolver call: fakes and temp files only. Every live path is fenced to a temp dir BEFORE any import.
One block per ruling; the fixtures are the QA probes (t_39d70958 probes/p1..p4) and REPORT F1 to F7.

  F1  --max-tries may lower the 3-solve cap, never raise it (queue rows and verify ids)
  F7c a verify-<uuid> solve is bound to the Directory host on line 1 of its prompt file (verify_send._agent_run writes it)
  F2  the prompt file must be a regular, non-empty file whose mtime is not more than 60 s ahead
  F3  relay: a `thread get` with no messages list is a soft error (no heartbeat); an empty list is a real thread
  F4  read_relay_messages: a `received` that is not an ISO date-time fails closed like an empty one
  F5  lease_release deletes only the caller's card; batch17_test and every CI lease user leave the DEFAULT lease path alone (sentinel fence)
  F6  eleven more quote styles are cut by both excerpt_of cutters; all 18 qa2 styles stay clean
  F7a unread Directory mail is ruled by id, never by date
"""
import tmp_scope  # noqa: F401
import os, sys, json, tempfile, io, contextlib, importlib.util, time, urllib.request, uuid, subprocess, re
HERE = os.path.dirname(os.path.abspath(__file__))
FENCE = tempfile.mkdtemp(prefix="gh2-")
LOGS = os.path.join(FENCE, "logs"); os.makedirs(LOGS)
os.environ["CE_BUILD_LEASE"] = os.path.join(FENCE, "build-chrome.lease")   # read at import of chrome_keepalive
os.environ["CE_LOGS"] = LOGS
os.environ["CE_SITE_GUARD"] = os.path.join(FENCE, "site-guard.json")
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_RUNS"] = os.path.join(FENCE, "runs")
os.environ["CE_ACTIVITIES_WRITE"] = "0"; os.environ["CE_DIRECTORIES_WRITE"] = "0"; os.environ["CE_NO_CARDS"] = "1"
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")
for _k in ("LISTINGS_IMAP_HOST", "LISTINGS_IMAP_USER", "LISTINGS_IMAP_PASSWORD"): os.environ.pop(_k, None)
RELAY = os.path.join(FENCE, "nm-listings.jsonl"); os.environ["NM_RELAY_FILE"] = RELAY
QP = os.path.join(FENCE, "nm-fix-queue.json")
JOB = os.path.join(HERE, "..", "job")
sys.path.insert(0, JOB); sys.path.insert(0, os.path.join(JOB, "playbooks"))
def _no_net(*a, **k): raise AssertionError("network call attempted")
urllib.request.urlopen = _no_net
import mail_scan as MS, vendor_reply as VR, businesses as B, capsolver_solve as CS, chrome_keepalive as KA, verify_send as VS
spec = importlib.util.spec_from_file_location("nm_listings_relay", os.path.join(HERE, "..", "ops", "nm_listings_relay.py")); RL = importlib.util.module_from_spec(spec); spec.loader.exec_module(RL)
import datetime as DT
# t_2e1f2f99: THE test clock (same pattern as vendor_reply_test, t_9987aac9). Every freshness read in the mail code (the relay day window, the 15 minute heartbeat test,
# the guard's read) runs on NOW, never the wall clock, so this file is green on any real date. The fixture heartbeats are written from NOW too.
import types as _types
NOW = DT.datetime(2026, 12, 30, 12, 0, 0, tzinfo=DT.timezone.utc)
def fake_dt_module(at):
    class _FixedDT(DT.datetime):
        @classmethod
        def now(cls, tz=None): return at if tz is not None else at.replace(tzinfo=None)
    class _FixedDate(DT.date):
        @classmethod
        def today(cls): return at.date()
    m = _types.ModuleType("datetime"); m.__dict__.update({k: v for k, v in vars(DT).items() if not k.startswith("__")}); m.datetime = _FixedDT; m.date = _FixedDate
    return m
MS.datetime = VR.datetime = fake_dt_module(NOW)

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f" [{d}]" if d else ""), flush=True)

NM = B.identity_of("NM")
PHONE = "(%s) %s-%s" % (NM["phones"][0][:3], NM["phones"][0][3:6], NM["phones"][0][6:])
CANON = {"name": NM["name"], "address": "%s, %s %s %s" % (NM["street"], NM["city"], NM["st"], NM["zip"]), "phone": PHONE}
DOM = "chamberofcommerce.com"
SUP = "Chamber of Commerce Support <support@chamberofcommerce.com>"
SUBJ1 = "Re:[## 347141 ##] Fix an Incorrect Business:  ID: 1330049076 - www.chamberofcommerce.com/x"
def line(i, frm, subj, rec="2026-12-10T12:00:00Z", **kw): return dict({"id": i, "from": frm, "subject": subj, "received": rec, "links": [], "codes": []}, **kw)
MAIL1 = line("m1", SUP, SUBJ1, "2026-12-01T20:27:04Z", excerpt="All of our data must match with Google. Change it on Google first.")
def hb(minutes_ago=1):
    t = NOW - DT.timedelta(minutes=minutes_ago)
    json.dump({"last_ok": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "query": "pinned", "count": 0}, open(RELAY + ".heartbeat.json", "w"))
def relay(lines):
    with open(RELAY, "w", encoding="utf-8") as f: f.write("".join(json.dumps(l) + "\n" for l in lines))
    hb()
def crow(**kw):
    return dict({"id": "nm-fix-chamberofcommerce", "directory": DOM, "state": "submitted", "mike_approval": None, "kind": "fix",
                 "history": [{"at": "2026-11-30", "from": "queued", "to": "submitted", "evidence_url": None, "note": "form sent"}]}, **kw)
ROWS = [crow(), {"id": "nm-create-hub", "directory": "hub.biz", "state": "queued", "kind": "create", "history": []}]
def write_q(rows=None): json.dump({"canonical": CANON, "fix_queue": rows if rows is not None else ROWS}, open(QP, "w"))
def qrow(i="nm-fix-chamberofcommerce"): return next(r for r in json.load(open(QP))["fix_queue"] if r["id"] == i)
def vr_cli(argv):
    o, e = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e): rc = VR.main(argv + ["--queue", QP], out=lambda s: o.write(s + "\n"))
    except BaseException as x: rc = "RAISED %s" % type(x).__name__
    return rc, o.getvalue(), e.getvalue()

SOLVES = []; SLOG = os.path.join(FENCE, "solves.jsonl")
def solve_runner(cmd, **k):
    SOLVES.append(cmd); return type("P", (), {"stdout": json.dumps({"ok": True, "solution": {"gRecaptchaResponse": "tok"}})})()
def cs(row_id, url="https://www.chamberofcommerce.com/x", extra=()):
    b = io.StringIO(); e = io.StringIO()
    with contextlib.redirect_stderr(e): rc = CS.main(["--row", row_id, "--kind", "recaptcha-v2", "--url", url, "--sitekey", "6LdTestKeyOnly0123456789abcdef"] + list(extra),
                                                     runner=solve_runner, log_path=SLOG, out=b, queue_path=QP)
    return rc, b.getvalue(), e.getvalue()
def log_lines(): return open(SLOG).read().splitlines() if os.path.exists(SLOG) else []
def reset_solves():
    SOLVES.clear()
    if os.path.exists(SLOG): os.remove(SLOG)
PROMPTS = os.path.join(LOGS, "verify-prompts"); os.makedirs(PROMPTS, exist_ok=True)
def prompt_file(u, age_s=0, host=DOM, text=None):
    p = os.path.join(PROMPTS, "verify-agent-%s.txt" % u)
    if os.path.isdir(p): os.rmdir(p)
    with open(p, "w", encoding="utf-8", newline="\n") as f: f.write(text if text is not None else ("CE-DIRECTORY-HOST: %s\n" % host if host else "") + "You are the citation-submitter agent.\n")
    t = time.time() - age_s; os.utime(p, (t, t)); return p
def refused(rc, o, n_s, n_l, why=None):
    d = json.loads(o) if o.strip() else {}
    return rc == 3 and d.get("ok") is False and len(o.strip().splitlines()) == 1 and len(SOLVES) == n_s and len(log_lines()) == n_l and (why is None or why in d.get("reason", ""))

# ---- F1 solve cap --------------------------------------------------------------------------------------------------------------------------------
write_q(); relay([MAIL1]); reset_solves()
for mt in ("4", "50", "1000000"):
    rc, o, e = cs("nm-create-hub", extra=["--max-tries", mt])
    check("F1 queue row: --max-tries %s is refused (exit 3, one JSON line, runner not called, no log line) and names the hard cap" % mt, refused(rc, o, 0, 0, "hard cap of 3"), o[:200])
for typed in ("nm-create-hub", " NM-Create-Hub ", "NM-CREATE-HUB\t"):
    rc, o, e = cs(typed)
    check("F1 queue row: solve %d of 3 as %r is accepted and logs the canonical id" % (len(SOLVES), typed), rc == 0 and json.loads(log_lines()[-1])["row"] == "nm-create-hub", o[:120])
check("F1 queue row: three solves ran, three log lines (case and padding forms share the one cap)", len(SOLVES) == 3 and len(log_lines()) == 3, str(len(SOLVES)))
rc, o, e = cs("Nm-Create-Hub", extra=["--max-tries", "50"])
check("F1 queue row: --max-tries 50 after 3 logged solves is refused: still 3 solves, still 3 log lines (QA p1_rowid.py V cap: this was a 4th solve)", refused(rc, o, 3, 3, "hard cap"), o[:200])
rc, o, e = cs("nm-create-hub")
check("F1 queue row: the default 4th solve still stops at the cap (exit 2, runner not called)", rc == 2 and len(SOLVES) == 3 and len(log_lines()) == 3, o[:200])
reset_solves()
rc1, o, e = cs("nm-create-hub", extra=["--max-tries", "1"]); rc2, o2, e2 = cs("nm-create-hub", extra=["--max-tries", "1"])
check("F1 --max-tries 1 still LOWERS the cap: one solve, the second is stopped (exit 2)", rc1 == 0 and rc2 == 2 and len(SOLVES) == 1, "%s %s" % (rc1, rc2))
reset_solves()
UF = str(uuid.uuid4()); prompt_file(UF)
rc, o, e = cs("verify-" + UF, extra=["--max-tries", "4"])
check("F1 verify id: --max-tries 4 on a fresh id is refused, no solve", refused(rc, o, 0, 0, "hard cap"), o[:200])
for typed in ("verify-" + UF, "  VERIFY-" + UF.upper() + " ", "verify-" + UF): cs(typed)
check("F1 verify id: three solves ran (upper and padded forms share the cap)", len(SOLVES) == 3 and len(log_lines()) == 3, str(len(SOLVES)))
rc, o, e = cs("verify-" + UF, extra=["--max-tries", "50"])
check("F1 verify id: --max-tries 50 after 3 logged solves is refused: still 3 (QA: this was a 4th solve)", refused(rc, o, 3, 3, "hard cap"), o[:200])

# ---- F7c verify id bound to its Directory host ----------------------------------------------------------------------------------------------------
reset_solves()
write_q([crow(vendor_reply=VR.to_row_reply({"uid": "m1", "date": "2026-12-01T20:27", "subject": SUBJ1, "ticket": "347141", "excerpt": "x"}))]); relay([MAIL1])
UC = str(uuid.uuid4()); prompt_file(UC, host="cylex.us")
rc, o, e = cs("verify-" + UC, url="https://www.chamberofcommerce.com/fix?x=1")
check("F7c a fresh verify id for cylex.us plus --url www.chamberofcommerce.com (a row with an unruled reply) is REFUSED: exit 3, no solve, no log line, names both hosts", refused(rc, o, 0, 0, "belongs to cylex.us") and "chamberofcommerce.com" in json.loads(o)["reason"], o[:240])
for label, url, good in [("the same host", "https://cylex.us/signup", True), ("a subdomain", "https://www.cylex.us/signup?a=b", True), ("a deep subdomain with port", "http://a.b.cylex.us:8443/x", True),
                         ("upper case host", "https://WWW.CYLEX.US./x", True),
                         ("a look-alike suffix (evilcylex.us)", "https://evilcylex.us/x", False), ("the host as a prefix (cylex.us.evil.com)", "https://cylex.us.evil.com/x", False),
                         ("the host in userinfo (cylex.us@evil.com)", "https://cylex.us@evil.com/x", False), ("the host in the query", "https://evil.com/?u=cylex.us", False),
                         ("another Directory", "https://www.yellowpages.com/x", False), ("a non-http scheme", "ftp://cylex.us/x", False), ("no host", "https:///x", False), ("an empty url", "", False)]:
    n_s, n_l = len(SOLVES), len(log_lines())
    rc, o, e = cs("verify-" + UC, url=url)
    check("F7c verify id for cylex.us, url %s (%r): %s" % (label, url[:40], "accepted" if good else "refused, no solve, no log line"),
          (rc == 0 and len(SOLVES) == n_s + 1) if good else refused(rc, o, n_s, n_l), o[:160])
    if good and len(SOLVES) >= 2: reset_solves()   # keep the 3-solve cap out of this loop
UN = str(uuid.uuid4()); prompt_file(UN, host=None)
n_s, n_l = len(SOLVES), len(log_lines()); rc, o, e = cs("verify-" + UN, url="https://www.cylex.us/x")
check("F7c a prompt file with NO host line: refused (exit 3, no solve) even for a url that looks right", refused(rc, o, n_s, n_l, "names no Directory host"), o[:200])
U2 = str(uuid.uuid4()); prompt_file(U2, host=None, text="You are the agent.\nCE-DIRECTORY-HOST: www.cylex.us\n")
n_s, n_l = len(SOLVES), len(log_lines()); rc, o, e = cs("verify-" + U2, url="https://www.cylex.us/x")
check("F7c a host line on line 2 (text inside the prompt body) does not count: only line 1 names the host", refused(rc, o, n_s, n_l, "names no Directory host"), o[:200])
for label, text in [("a host with a path", "CE-DIRECTORY-HOST: cylex.us/x\n"), ("two hosts", "CE-DIRECTORY-HOST: cylex.us evil.com\n"), ("a bare label", "CE-DIRECTORY-HOST: localhost\n"), ("trailing junk", "CE-DIRECTORY-HOST: cylex.us;rm\n")]:
    U3 = str(uuid.uuid4()); prompt_file(U3, host=None, text=text + "body\n")
    n_s, n_l = len(SOLVES), len(log_lines()); rc, o, e = cs("verify-" + U3, url="https://cylex.us/x")
    check("F7c line 1 with %s is not a host line: refused" % label, refused(rc, o, n_s, n_l), o[:200])
RT = str(uuid.uuid4()); path = VS.Runtime.write_prompt(None, RT, VS.DIRECTORY_HOST_LINE % "cylex.us" + "Request id: x\n")
rc, o, e = cs("verify-" + RT, url="https://www.cylex.us/x")
check("F7c round trip: the prompt file the REAL Runtime.write_prompt writes with verify_send's host line is accepted for its host", rc == 0 and open(path, encoding="utf-8").readline() == "CE-DIRECTORY-HOST: cylex.us\n", o[:160])

# ---- F2 prompt file shape ------------------------------------------------------------------------------------------------------------------------
reset_solves()
def refuse_shape(label, mk, why):
    u = str(uuid.uuid4()); mk(u)
    n_s, n_l = len(SOLVES), len(log_lines()); rc, o, e = cs("verify-" + u)
    check("F2 %s: refused (exit 3, no solve, no log line)" % label, refused(rc, o, n_s, n_l, why), o[:200])
def mk_dir(u): os.makedirs(os.path.join(PROMPTS, "verify-agent-%s.txt" % u))
refuse_shape("a DIRECTORY named verify-agent-<uuid>.txt", mk_dir, "not a regular file")
refuse_shape("an EMPTY prompt file", lambda u: prompt_file(u, text=""), "is empty")
refuse_shape("a prompt file dated +1 hour", lambda u: prompt_file(u, age_s=-3600), "future")
refuse_shape("a prompt file dated +10 years (never expires)", lambda u: prompt_file(u, age_s=-10 * 365 * 86400), "future")
refuse_shape("a prompt file dated +120 s", lambda u: prompt_file(u, age_s=-120), "future")
refuse_shape("a prompt file older than the hard cap (905 s)", lambda u: prompt_file(u, age_s=905), "older than")
for label, age in (("+30 s (inside the 60 s slack)", -30), ("899 s old", 899), ("just written", 0)):
    u = str(uuid.uuid4()); prompt_file(u, age_s=age); n_s = len(SOLVES); rc, o, e = cs("verify-" + u)
    check("F2 a good prompt file %s is accepted" % label, rc == 0 and len(SOLVES) == n_s + 1, o[:160])

# ---- F3 relay: thread get without a messages list ---------------------------------------------------------------------------------------------------
HBO = os.path.join(FENCE, "hb-relay.jsonl"); HBF = HBO + ".heartbeat.json"
T0 = NOW
def run_relay(gog):
    for p in (HBO, HBF):
        if os.path.exists(p): os.remove(p)
    e = io.StringIO()
    with contextlib.redirect_stderr(e): rc = RL.main(["--out", HBO], gog=gog, out=lambda s: None, now=T0)
    return rc, os.path.exists(HBF), e.getvalue()
def with_thread(th): return lambda argv: {"nextPageToken": "", "threads": [{"id": "t1"}]} if argv[4] == "search" else th
for label, th in [("{}", {}), ('{"thread": {}}', {"thread": {}}), ('{"unrelated": 1}', {"unrelated": 1}), ('{"thread": {"unrelated": 1}}', {"thread": {"unrelated": 1}}),
                  ("messages null", {"messages": None}), ("messages a dict", {"messages": {"a": 1}}), ('{"thread": {"messages": "x"}}', {"thread": {"messages": "x"}}), ("a list", [])]:
    rc, hbw, e = run_relay(with_thread(th))
    check("F3 thread get returns %s: soft error (exit 2), NO heartbeat" % label, rc == 2 and not hbw, "%s %s %s" % (rc, hbw, e[:100]))
for label, th in [('{"messages": []}', {"messages": []}), ('{"thread": {"messages": []}}', {"thread": {"messages": []}})]:
    rc, hbw, e = run_relay(with_thread(th))
    check("F3 a real thread with an EMPTY messages list (%s) is not an error: exit 0, heartbeat written" % label, rc == 0 and hbw, "%s %s %s" % (rc, hbw, e[:100]))

# ---- F4 received that is not an ISO date-time -----------------------------------------------------------------------------------------------------
write_q()
NOTISO = [" ", "\t", "0", "-", "!", "1x", "00:00", "2026-13-45T99:99Z", "yesterday", "12/10/2026"]
for rec in NOTISO:
    relay([line("g1", "Support <support@%s>" % DOM, "About your listing request", rec, excerpt="We changed your address as you asked.")]); write_q()
    msgs = MS.read_relay_messages()
    kept = len(msgs) == 1 and msgs[0]["date"] == ""
    v = VR.check_send(qrow())
    check("F4 received=%r: read_relay_messages keeps the mail (it is not dropped as 'old'), a second send is REFUSED naming UNREAD DIRECTORY MAIL (1)" % rec,
          kept and not v["allowed"] and "UNREAD DIRECTORY MAIL (1)" in v["reasons"][0], "%s %s" % (msgs[:1], v["reasons"]))
    rc, o, e = vr_cli(["--rule", "nm-fix-chamberofcommerce", "--card", "t_76ce8d3c", "--note", "read the Directory mail, nothing to answer"])
    check("F4 received=%r: --rule reports it (exit 0, `cleared directory mail`, the subject) and the next check allows the send" % rec, rc == 0 and "cleared directory mail" in o and "About your listing request" in o and VR.check_send(qrow())["allowed"], "%s %s" % (rc, o[:160]))
for rec, want in [("2026-12-01T20:27:04Z", "2026-12-01T20:27"), ("2026-12-01T15:27:04-05:00", "2026-12-01T20:27"), ("2026-12-01T20:27", "2026-12-01T20:27")]:
    relay([line("g2", SUP, "x", rec)]); m = MS.read_relay_messages(now=DT.datetime(2026, 12, 20, tzinfo=DT.timezone.utc))
    check("F4 a real ISO stamp %r parses to the UTC minute %s" % (rec, want), len(m) == 1 and m[0]["date"] == want, str(m[:1]))
relay([line("old", SUP, "x", "2026-01-01T12:00:00Z")])
check("F4 a REAL stamp older than the 30-day window is still dropped (parsed, not string-compared)", MS.read_relay_messages(now=DT.datetime(2026, 12, 20, tzinfo=DT.timezone.utc)) == [], "")
for bad in (12345, 1.5, True, ["2026"], {"a": 1}):
    relay([line("odd", SUP, "x", bad)])
    try: MS.read_relay_messages(); r = "returned"
    except Exception as x: r = type(x).__name__
    check("F4 a non-string received (%r) still fails closed: the read raises, so the mailbox counts as not read" % (bad,), r == "TypeError", r)

# ---- F5 lease: holder-checked release, and the fence --------------------------------------------------------------------------------------------------
LP = os.path.join(FENCE, "lease-a", "x.lease")
KA.lease_write("t_aaaaaa", LP); KA.lease_release(LP, "t_bbbbbb")
check("F5 lease_release(card=B) leaves the lease of card A on disk", os.path.exists(LP) and KA.lease_read(LP)["card"] == "t_aaaaaa", "")
KA.lease_release(LP, "t_aaaaaa")
check("F5 lease_release(card=A) deletes A's own lease", not os.path.exists(LP), "")
KA.lease_release(LP, "t_aaaaaa")
check("F5 lease_release on a missing file raises nothing", True, "")
open(LP, "w").write("{not json"); KA.lease_release(LP, "t_aaaaaa")
check("F5 an unreadable lease with a card given is left alone", os.path.exists(LP), "")
KA.lease_release(LP)
check("F5 lease_release with no card (the old call) still deletes", not os.path.exists(LP), "")
with KA.Lease("t_aaaaaa", LP): KA.lease_write("t_other9", LP)
check("F5 Lease.__exit__ does NOT delete a lease another card took over", os.path.exists(LP) and KA.lease_read(LP)["card"] == "t_other9", "")
KA.lease_release(LP)
with KA.Lease("t_aaaaaa", LP): pass
check("F5 Lease.__exit__ still releases its own lease", not os.path.exists(LP), "")
RUNNER = os.path.join(HERE, "lease_fence_runner.py")
def fence_run(script, timeout=900):
    d = tempfile.mkdtemp(prefix="gh2-sent-")
    env = dict(os.environ, FENCE_SENTINEL_DIR=d); env.pop("CE_BUILD_LEASE", None)
    r = subprocess.run([sys.executable, RUNNER, script], cwd=os.path.join(HERE, ".."), env=env, capture_output=True, text=True, timeout=timeout, errors="replace")
    return r.returncode, (r.stdout + r.stderr), d
ctl = os.path.join(FENCE, "ctl_touch.py")
open(ctl, "w").write('import os\np = os.path.join(os.environ["LOCALAPPDATA"], "citation-engine", "build-chrome.lease")\nos.path.exists(p)\n')
rc, out, d = fence_run(ctl)
check("F5 fence control: a script that stats the DEFAULT lease path is caught (exit 97)", rc == 97 and "LEASE FENCE" in out, out[-200:])
ctl2 = os.path.join(FENCE, "ctl_write.py")
open(ctl2, "w").write('import os, sys\nsys.path.insert(0, %r)\nimport chrome_keepalive as KA\nKA.lease_write("t_card", KA.LEASE_PATH)\n' % os.path.abspath(JOB))
rc, out, d = fence_run(ctl2)
check("F5 fence control: chrome_keepalive.lease_write on the default LEASE_PATH is caught (exit 97) and the sentinel file is what it wrote, not a live one", rc == 97 and os.path.exists(os.path.join(d, "citation-engine", "build-chrome.lease")), out[-200:])
ctl3 = os.path.join(FENCE, "ctl_ok.py")
open(ctl3, "w").write('import os, sys, tempfile\nos.environ["CE_BUILD_LEASE"] = os.path.join(tempfile.mkdtemp(), "x.lease")\nsys.path.insert(0, %r)\nimport chrome_keepalive as KA, build_runner\nKA.lease_write("t_card", KA.LEASE_PATH); KA.lease_release(KA.LEASE_PATH, "t_card")\n' % os.path.abspath(JOB))
rc, out, d = fence_run(ctl3)
check("F5 fence control: a script that sets CE_BUILD_LEASE first and imports build_runner passes (exit 0)", rc == 0, out[-200:])
WF = open(os.path.join(HERE, "..", ".github", "workflows", "test-and-deploy.yml"), encoding="utf-8").read()
STEPS = []
for m in re.finditer(r"(?m)^\s*run:\s*python (tests/[A-Za-z0-9_]+\.py)\s*$", WF):
    if m.group(1) not in STEPS: STEPS.append(m.group(1))
USERS = [s for s in STEPS if os.path.basename(s) not in ("guard_harden2_test.py",) and re.search(r"chrome_keepalive|build_runner|build_chrome", open(os.path.join(HERE, "..", s), encoding="utf-8").read())]
check("F5 the fence found the CI lease users (batch17_test among them)", len(USERS) >= 20 and "tests/batch17_test.py" in USERS, str(len(USERS)))
for s in USERS:
    rc, out, d = fence_run(os.path.join(HERE, "..", s))
    bad_lease = "LEASE FENCE" in out
    check("F5 %s run under the sentinel fence: the default lease path is never stat'ed, opened or written (and the test itself is green)" % s, rc == 0 and not bad_lease and not os.path.exists(os.path.join(d, "citation-engine", "build-chrome.lease")), "rc=%s %s" % (rc, out[-240:].replace("\n", " | ")))

# ---- F6 quote cuts ----------------------------------------------------------------------------------------------------------------------------------
OURS = "Please correct listing 1330049076 to Test Biz phone 555-0100 OUR-REQUEST-TEXT"
NEW11 = {
    "Spanish 'El ... escribi\u00f3:'": "Respuesta.\n\nEl 1 dic 2026, a las 20:51, Owner <listings@x.test> escribi\u00f3:\n" + OURS,
    "Italian 'Il giorno ... ha scritto:'": "Risposta.\n\nIl giorno 1 dic 2026 alle ore 20:51 Owner <listings@x.test> ha scritto:\n" + OURS,
    "Dutch 'Op ... schreef'": "Antwoord.\n\nOp 1 dec. 2026 om 20:51 schreef Owner <listings@x.test>:\n" + OURS,
    "Portuguese 'Em ... escreveu:'": "Resposta.\n\nEm ter., 1 de dez. de 2026 \u00e0s 20:51, Owner <listings@x.test> escreveu:\n" + OURS,
    "Portuguese Outlook 'De:/Enviada:' block": "Resposta.\n\nDe: Owner <listings@x.test>\nEnviada: ter\u00e7a-feira, 1 de dezembro de 2026 20:51\nPara: Support\nAssunto: Fix\n\n" + OURS,
    "German Outlook 'Von:/Gesendet:' block": "Antwort.\n\nVon: Owner <listings@x.test>\nGesendet: Dienstag, 1. Dezember 2026 20:51\nAn: Support\nBetreff: Fix\n\n" + OURS,
    "'Original request:' footer": "Answer line.\n\nOriginal request:\n" + OURS,
    "'Your message:' footer": "Answer line.\n\nYour message:\n" + OURS,
    "Zendesk 'Owner (Dec 1, 2026, 8:51 PM):'": "Answer line.\n\nOwner (Dec 1, 2026, 8:51 PM):\n" + OURS,
    "Zendesk 'Requester' header": "Answer line.\n\nRequester\nOwner\n" + OURS,
    "'Ticket History for your case'": "Answer line.\n\nTicket History for your case\n" + OURS,
}
check("F6 the fixture holds the 11 leaking styles of REPORT F6", len(NEW11) == 11, str(len(NEW11)))
for name, body in NEW11.items():
    a, b = MS.excerpt_of(body), RL.excerpt_of(body)
    check("F6 %s: both cutters cut our request and keep the answer, same text" % name, a == b and "OUR-REQUEST-TEXT" not in a and "1330049076" not in a and a.split()[0].rstrip(".") in ("Answer", "Antwort", "Respuesta", "Risposta", "Antwoord", "Resposta"), "%r | %r" % (a[:50], b[:50]))
QA2 = {
    "zoho ---- on ... wrote ----": "Answer line.\n\n---- on Mon, 30 Nov 2026 20:51:59 -0500 Owner<listings@x.test> wrote ----\n\n" + OURS,
    "gmail On ... wrote:": "Answer line.\n\nOn Tue, Dec 1, 2026 at 8:51 PM Owner <listings@x.test> wrote:\n> " + OURS,
    "gmail wrapped wrote": "Answer line.\n\nOn Tue, Dec 1, 2026 at 8:51 PM Owner Name With A Long Display Name\n<listings@x.test> wrote:\n" + OURS,
    "outlook From/Sent": "Answer line.\n\nFrom: Owner <listings@x.test>\nSent: Tuesday, December 1, 2026 8:51 PM\nTo: Support\nSubject: Fix\n\n" + OURS,
    "outlook From/Date": "Answer line.\n\nFrom: Owner <listings@x.test>\nDate: Tuesday, December 1, 2026\n\n" + OURS,
    "zendesk reply above": "Answer line.\n\n##- Please type your reply above this line -##\n\n" + OURS,
    "freshdesk On ... wrote (no colon first)": "Answer line.\n\nOn Dec 1, 2026, 8:51 PM, Owner wrote:\n" + OURS,
    "-----Original Message-----": "Answer line.\n\n-----Original Message-----\nFrom: x\n" + OURS,
    "Original message with spaces": "Answer line.\n\n--- Original Message ---\n" + OURS,
    "Begin forwarded message": "Answer line.\n\nBegin forwarded message:\n\nFrom: Owner\n" + OURS,
    "German Am ... schrieb": "Antwort.\n\nAm 01.12.2026 um 20:51 schrieb Owner <listings@x.test>:\n" + OURS,
    "French Le ... a \u00e9crit": "R\u00e9ponse.\n\nLe 1 d\u00e9c. 2026 \u00e0 20:51, Owner <listings@x.test> a \u00e9crit :\n" + OURS,
    "Helpscout 'Reply above' variant": "Answer line.\n\n-- Reply ABOVE THIS LINE --\n" + OURS,
    "Zoho Desk 'Sent using Zoho' + thread": "Answer line.\n\n---- On Mon, 30 Nov 2026 20:51:59 -0500 Owner<listings@x.test> wrote ---- \n\n" + OURS,
    "html blockquote": "<div>Answer line.</div><blockquote type='cite'><div>" + OURS + "</div></blockquote>",
    "html gmail_quote div": "<div>Answer line.</div><div class=\"gmail_quote\"><div>On Tue Owner wrote:</div><blockquote>" + OURS + "</blockquote></div>",
    "no marker at all (own text as a plain footer)": "Answer line.\n\nYour request: " + OURS,
    "Ticket history header": "Answer line.\n\nTicket History\nOwner (Dec 1, 2026 8:51 PM):\n" + OURS,
}
check("F6 the fixture holds the 18 qa2 styles", len(QA2) == 18, str(len(QA2)))
for name, body in QA2.items():
    a, b = MS.excerpt_of(body), RL.excerpt_of(body)
    check("F6 qa2 style %s stays clean in both cutters (same text)" % name, a == b and "OUR-REQUEST-TEXT" not in a and a.split()[0].rstrip(".") in ("Answer", "Antwort", "R\u00e9ponse"), "%r | %r" % (a[:50], b[:50]))
check("F6 both cutters hold the same quote patterns, in the same order (one list, two copies)", [p.pattern for p in MS._QUOTE_CUTS] == [p.pattern for p in RL.QUOTE_CUTS] and len(MS._QUOTE_CUTS) >= 24, str(len(MS._QUOTE_CUTS)))
for text in ("Your message was received. We changed the phone number on the listing.", "Thanks. The requester of this change is now confirmed; the update is live.\nTicket History is kept for 90 days.",
             "We changed it. Original request was handled on Monday.", "El perfil fue actualizado.", "Em breve o seu perfil estar\u00e1 ativo."):
    a, b = MS.excerpt_of(text), RL.excerpt_of(text)
    check("F6 control: an ordinary answer is not cut (%r)" % text[:40], a == b == " ".join(text.split("\n")[0].split()) + ("\n" + text.split("\n")[1] if "\n" in text else ""), "%r | %r" % (a[:60], b[:60]))

# ---- F7a rule by id ----------------------------------------------------------------------------------------------------------------------------------
def later(i, rec, subj="A later note"): return line(i, "Support <support@%s>" % DOM, subj, rec, excerpt="more")
write_q([crow(directory_mail_ruled_through="2026-12-12T08:00", directory_mail_ruled_ids=["fn2"])])
relay([later("fn2", "2026-12-12T08:00:00Z", "Ruled note"), later("old1", "2026-12-05T08:00:00Z", "Older-dated note")])
v = VR.check_send(qrow())
check("F7a a mail dated BEFORE directory_mail_ruled_through whose id is not in the ruled ids BLOCKS (listed by id, the ruled one is not)", not v["allowed"] and "UNREAD DIRECTORY MAIL (1)" in v["reasons"][0] and "Older-dated note" in v["reasons"][0] and "Ruled note" not in v["reasons"][0], str(v["reasons"]))
relay([later("und", "")])
write_q([crow(directory_mail_ruled_through="2099-01-01T00:00", directory_mail_ruled_ids=["fn2"])])
v = VR.check_send(qrow())
check("F7a an UNDATED mail is never covered by the date, even a ruled-through date in 2099", not v["allowed"] and "UNREAD DIRECTORY MAIL (1)" in v["reasons"][0], str(v["reasons"]))
relay([later("und", "")]); write_q([crow(directory_mail_ruled_through="2099-01-01T00:00", directory_mail_ruled_ids=["und"])])
check("F7a ...and the same undated mail is ruled once its id is in the list", VR.check_send(qrow())["allowed"], "")
# t_2e1f2f99 pin: the guard's 60-day read runs on the test clock. Move that clock a year forward (heartbeat moved with it) and the 12-05 mail leaves the window, so the block above must go;
# if the guard read the wall clock instead, this check would not follow the fake clock and F7a would go red on its own on 2027-02-03.
write_q([crow(directory_mail_ruled_through="2026-12-12T08:00", directory_mail_ruled_ids=["fn2"])]); relay([later("fn2", "2026-12-12T08:00:00Z", "Ruled note"), later("old1", "2026-12-05T08:00:00Z", "Older-dated note")])
_real_now = NOW; NOW = _real_now + DT.timedelta(days=365); MS.datetime = VR.datetime = fake_dt_module(NOW); hb()
v_far = VR.check_send(qrow())
NOW = _real_now; MS.datetime = VR.datetime = fake_dt_module(NOW); hb()
v_near = VR.check_send(qrow())
check("F7a clock pin: the guard's read follows the test clock (a year later the 12-05 mail is outside GUARD_DAYS and the block goes; at NOW it blocks)", v_far["allowed"] and not v_near["allowed"], "%s | %s" % (v_far["reasons"], v_near["reasons"]))
rc, o, e = cs("nm-fix-chamberofcommerce"); write_q([crow(directory_mail_ruled_through="2026-12-12T08:00", directory_mail_ruled_ids=["fn2"])]); relay([later("old1", "2026-12-05T08:00:00Z")])
n_s = len(SOLVES); rc, o, e = cs("nm-fix-chamberofcommerce")
check("F7a capsolver_solve refuses the same row too (exit 3, no solve)", rc == 3 and len(SOLVES) == n_s and "UNREAD DIRECTORY MAIL (1)" in json.loads(o)["reason"], o[:200])
write_q([crow()]); relay([later("n1", "2026-12-05T08:00:00Z"), later("n2", "2026-12-06T08:00:00Z", "Second")])
rc, o, e = vr_cli(["--rule", "nm-fix-chamberofcommerce", "--card", "t_76ce8d3c", "--note", "read both Directory mails, nothing to answer"])
r = qrow(); relay([later("n1", "2026-12-05T08:00:00Z"), later("n2", "2026-12-06T08:00:00Z", "Second"), later("n0", "2026-12-04T08:00:00Z", "Arrived late, dated earlier")])
v = VR.check_send(r)
check("F7a --rule stores the ids; a mail that arrives LATER with an EARLIER date than the ruling blocks (was silently ruled by date)", rc == 0 and sorted(r.get("directory_mail_ruled_ids") or []) == ["n1", "n2"] and not v["allowed"] and "Arrived late" in v["reasons"][0], "%s %s" % (rc, v["reasons"]))

# ---- docs -----------------------------------------------------------------------------------------------------------------------------------------
MP = open(os.path.join(HERE, "..", "docs", "mail-paths.md"), encoding="utf-8").read()
check("F7b docs/mail-paths.md names the accepted limits: receipt/verify subject words class a real answer as receipt, and a helpdesk host with no alias", "t_84aee61a" in MP and "receipt" in MP and "no alias" in MP.lower(), "")
check("F7c docs/mail-paths.md names the verify id binding, the prompt file shape, the hard cap and the id-only ruling", all(s in MP for s in ("CE-DIRECTORY-HOST", "regular file", "--max-tries", "directory_mail_ruled_ids")), "")

print("\n%d/%d checks passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
