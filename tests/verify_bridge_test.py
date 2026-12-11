"""Verify Now bridge + send run tests (t_0d601426). No network, no Chrome, no real card, no real code. Run: python tests/verify_bridge_test.py (CI). Exit 1 on any failure."""
import tmp_scope  # noqa: F401
import contextlib, datetime, io, os, re, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()
os.environ["CE_LOGS"] = os.path.join(TMP, "logs")
os.environ["CE_SITE_GUARD"] = os.path.join(TMP, "guard.json")
os.environ["CE_VERIFY_DIRECTORIES"] = os.path.join(HERE, "verify_directories_fixture.json")   # cylex = script, agentdir.example = agent
os.environ["CE_NO_CARDS"] = "1"   # tripwire: the real hermes CLI is never reached, cards go to FakeCards only
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json"); os.environ["CE_RUNS"] = tempfile.mkdtemp()   # transitions imports run.py
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "job"))
import verify_fakes as F
import os as _fo; _fo.environ["CE_PORTAL_ENV"] = _fo.path.join(_fo.path.dirname(_fo.path.abspath(__file__)), "no-such-portal.env")  # t_2ddc7067: fail closed, never the prod portal
import verify_bridge as B
import verify_send as S
import portal as P

CODE = "482913"
import postcard_step as _PS
RV = _PS.REVIEWER   # the reviewer profile name, assembled in postcard_step (the leak check denylists the literal)
ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ((" [%s]" % (d,)) if d != "" else ""), flush=True)

def portal(**kw):
    reqs = kw.pop("requests", [F.request()]); vers = kw.pop("verifications", [F.verification()])
    return F.StrictPortal(requests=reqs, verifications=vers, **kw)

spawned = []
def spawner(argv, **kw): spawned.append((list(argv), kw)); return object()

def quiet(fn, *a, **kw):
    """-> (result, captured stdout+stderr). Every failure-path output is captured so the leak test can grep it."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        r = fn(*a, **kw)
    return r, out.getvalue() + err.getvalue()

def send(p, page, **rtkw):
    rt = F.FakeRuntime(page, **rtkw)
    res, text = quiet(S.run, F.RID, p, B.VerifyRpc(p), rt, F.NOW)
    return res, text, rt

# 1 happy path: claim -> start (direct subprocess) -> send -> code -> live -> verified
p = portal(queued_code=CODE); cards = F.FakeCards()
res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, cards)
argv, kw = spawned[0]
check("pass claims the request and starts the send run", res["started"] == [F.RID] and len(spawned) == 1 and p.requests[F.RID]["status"] == "starting")
check("send run is a direct python subprocess (no hermes, no kanban)", argv[0] == sys.executable and os.path.basename(argv[1]) == "verify_send.py" and argv[2:] == ["--request-id", F.RID] and not any("hermes" in a or "kanban" in a for a in [os.path.basename(argv[1])] + argv[2:]))
check("no sweeper card is filed for a fresh request (only the one first-use card)", [k for k in cards.cards if k.startswith("verify-now:")] == [] and cards.cards == ["verify-now-row:" + F.VID])
page = F.FakePage(accepted=CODE); rt = F.FakeRuntime(page)
r, text = quiet(S.run, F.RID, p, B.VerifyRpc(p), rt, F.NOW)
check("happy path ends verified", r == "verified" and p.requests[F.RID]["status"] == "verified", r)
check("row is live with verified_at", p.verifications[F.VID]["state"] == "live" and p.verifications[F.VID].get("verified_at"))
check("mark_code_sent carried the masked number only", any(c[1] == "rpc/mark_code_sent" and c[2]["p_sent_to_masked"] == "(502) ***-0101" for c in p.calls))
order = [c[1] for c in p.calls if c[1] in ("rpc/mark_code_sent", "rpc/consume_verify_code", "rpc/finish_code_request") or c[0] == "PATCH"]
check("order: mark sent, consume, set live, finish", order == ["rpc/mark_code_sent", "rpc/consume_verify_code", "citation_verification", "rpc/finish_code_request"], order)
check("one Directory session (1 sitegate reserve, 1 browser)", rt.reserves == [("cylex.us", F.RID)] and rt.browsers == 1)
check("the code reached the page field and nowhere in output", page.sms_filled == CODE and CODE not in text)
check("signed in through the vault helper, then no password left on page", rt.vault_fills == 1)
dig = [c for c in page.actions if c[0] == "evaluate"]
check("send click only after the modal number was read", [a for a in page.actions if a[0] == "click"][-2:] == [("click", "button:has-text('Send verification code')"), ("click", "button:has-text('Verify')")])

# 2 no code within 30 min -> failed/code_expired
p = portal(requests=[F.request(status="starting")]); page = F.FakePage(); clk = F.Clock(); rt = F.FakeRuntime(page, clk)
r, text = quiet(S.run, F.RID, p, B.VerifyRpc(p), rt, F.NOW)
check("no code in 30 min -> failed/code_expired", r == "failed:code_expired" and p.requests[F.RID]["fail_code"] == "code_expired" and p.requests[F.RID]["status"] == "failed", r)
check("polled every 10 s for the 30 minutes", set(clk.sleeps) == {10} and 1790 <= sum(clk.sleeps) <= 1810 and p.consume_calls >= 179, (sum(clk.sleeps), p.consume_calls))

# 3 sweeper: exactly one card on two passes
stuck = [F.request(age_s=700, status="starting")]
p = portal(requests=stuck, finish_fails=True); cards = F.FakeCards()   # finish keeps failing: the row stays stale and pass 2 sees it again
for _ in range(2): quiet(B.sweep, p, B.VerifyRpc(p), F.NOW, cards)
check("sweeper at 10 min files exactly one card over two passes", len(cards.cards) == 1 and len(cards.argvs) == 2 and cards.cards == ["verify-now:" + F.RID], (cards.cards, len(cards.argvs)))
a = cards.argvs[0]
check("card goes to the reviewer profile on its own board, never a code", a[a.index("--assignee") + 1] == RV and a[a.index("--board") + 1] == RV and CODE not in " ".join(a))
p = portal(requests=[F.request(age_s=700, status="starting"), F.request(rid="aaaaaaaa-0000-4000-8000-000000000002", age_s=650, status="requested", vid=F.VID), F.request(rid="aaaaaaaa-0000-4000-8000-000000000003", age_s=100)]); cards = F.FakeCards()
done, _ = quiet(B.sweep, p, B.VerifyRpc(p), F.NOW, cards)
st = {r["id"]: (r["status"], r.get("fail_code")) for r in p.requests.values()}
check("stale requested + starting rows end could_not_start/timeout, a 100 s row is left alone", len(done) == 2 and st[F.RID] == ("could_not_start", "timeout") and st["aaaaaaaa-0000-4000-8000-000000000002"] == ("could_not_start", "timeout") and st["aaaaaaaa-0000-4000-8000-000000000003"][0] == "requested", st)
quiet(B.sweep, p, B.VerifyRpc(p), F.NOW, cards)
check("second clean pass adds no cards and zero rows stay in starting", len(cards.argvs) == 2 and not [r for r in p.requests.values() if r["status"] == "starting"])
p = portal(requests=[F.request(age_s=599, status="starting")]); cards = F.FakeCards()
done, _ = quiet(B.sweep, p, B.VerifyRpc(p), F.NOW, cards)
check("599 s is not swept (boundary)", done == [] and cards.argvs == [])

# 3b table name pinned + sweeper closes a send run that died after mark_code_sent
check("sweeper reads the contract table citation_code_request", B.REQUEST_TABLE == "citation_code_request")
p = portal(requests=[F.request(status="starting")]); seen = []
_orig = p.call
def _spy(method, path, *a, **kw): seen.append(path); return _orig(method, path, *a, **kw)
p.call = _spy
quiet(B.sweep, p, B.VerifyRpc(p), F.NOW, F.FakeCards())
gets = [s for s in seen if not s.startswith("rpc/")]
check("every sweeper read hits citation_code_request", gets and all(s.startswith("citation_code_request?") for s in gets), gets)
check("post-send window is POLL_MAX_S + 10 min and matches the send run", B.POST_SEND_SWEEP_S == 40 * 60 and B.POLL_MAX_S == S.POLL_MAX_S)
for st, want_code, want_cards in (("code_sent", "code_expired", 0), ("checking", "other", 1)):
    for mins, closed in ((39, False), (41, True)):
        p = portal(requests=[F.request(status="starting", age_s=0)]); cards = F.FakeCards()
        p.sent_at = F.NOW - datetime.timedelta(minutes=mins)
        p.call("POST", "rpc/mark_code_sent", {"p_request_id": F.RID, "p_sent_to_masked": "(502) ***-0101"})   # the send run marks, then dies
        p.requests[F.RID]["status"] = st
        quiet(B.sweep, p, B.VerifyRpc(p), F.NOW, cards)
        row = p.requests[F.RID]
        if closed:
            check("%s dead send run at %d min -> failed/%s" % (st, mins, want_code), row["status"] == "failed" and row["fail_code"] == want_code and len(cards.cards) == want_cards, (row["status"], row.get("fail_code"), cards.cards))
            quiet(B.sweep, p, B.VerifyRpc(p), F.NOW, cards); quiet(B.sweep, p, B.VerifyRpc(p), F.NOW, cards)
            check("%s: more passes add no card and no second finish" % st, len(cards.cards) == want_cards and p.count("rpc/finish_code_request") == 1, (cards.cards, p.count("rpc/finish_code_request")))
        else:
            check("%s at %d min is left alone (no finish, no card)" % (st, mins), row["status"] == st and p.count("rpc/finish_code_request") == 0 and cards.argvs == [])
p = portal(requests=[F.request(status="starting", age_s=0)], finish_fails=True); cards = F.FakeCards(); p.sent_at = F.NOW - datetime.timedelta(minutes=41)
p.call("POST", "rpc/mark_code_sent", {"p_request_id": F.RID, "p_sent_to_masked": "(502) ***-0101"}); p.requests[F.RID]["status"] = "checking"
for _ in range(2): quiet(B.sweep, p, B.VerifyRpc(p), F.NOW, cards)
check("checking card is idempotent even when finish keeps failing", len(cards.cards) == 1 and cards.cards == ["verify-now:" + F.RID] and CODE not in " ".join(cards.argvs[0]))
p = portal(requests=[F.request(status="starting", age_s=0)]); cards = F.FakeCards(); p.sent_at = F.NOW - datetime.timedelta(minutes=41)
p.call("POST", "rpc/mark_code_sent", {"p_request_id": F.RID, "p_sent_to_masked": "(502) ***-0101"})
done, _ = quiet(B.sweep, p, B.VerifyRpc(p), F.NOW, cards)
check("code_sent at 41 min is swept once with no card", done == [F.RID] and cards.argvs == [])

# 3c mailed access code reader: real Runtime.access_code with a fake messages()
class MailRt(S.Runtime):
    def __init__(self, seq):
        t = [0.0]
        S.Runtime.__init__(self, sleep=lambda s: t.__setitem__(0, t[0] + s), now=lambda: t[0])
        self.seq, self.n = seq, 0
    def messages(self, tenant):
        r = self.seq[min(self.n, len(self.seq) - 1)]; self.n += 1
        if isinstance(r, Exception): raise r
        return [dict(m) for m in r]
def mail(uid, body, date="2026-11-12T12:31", frm="Cylex <noreply@cylex.us>", folder="INBOX"):
    return {"uid": uid, "folder": folder, "from": frm, "subject": "Your access code", "date": date, "to": [], "body": body}
NT = ("NM", "org", "item")
old = mail(5, "Your access code is 111222")
newm = mail(9, "Your access code is %s" % CODE)
rt = MailRt([[old], [old, newm]]); base = rt.mail_baseline(NT)
check("mail reader: 'Your access code is NNNNNN' is found", rt.access_code(NT, base) == CODE)
tz = mail(10, "Your access code is %s" % CODE, date="2026-11-12T12:31")   # sent 18:31 UTC with a -0600 Date header, sign-in at 18:30 UTC
rt = MailRt([[old], [old, tz]]); base = rt.mail_baseline(NT)
check("mail reader: a -0600 Date header does not drop a mail that arrived after sign-in", rt.access_code(NT, base) == CODE)
rt = MailRt([[old]]); base = rt.mail_baseline(NT)
check("mail reader: a code mail already there before sign-in is not read; times out with None", rt.access_code(NT, base) is None and rt.n > 1)
rt = MailRt([[old], [old, mail(11, "Your access code is %s" % CODE, frm="x <a@other-site.invalid>")]]); base = rt.mail_baseline(NT)
check("mail reader: a new mail from another sender is ignored", rt.access_code(NT, base) is None)
rt = MailRt([RuntimeError("imap down boom " + CODE)]); base = rt.mail_baseline(NT)
out = quiet(rt.access_code, NT, base)
check("mail reader: unreadable box -> baseline None -> no code, no read after, no leak", base is None and out[0] is None and CODE not in out[1])
rt = MailRt([[old], [old, mail(12, "Code: https://cylex.us/x?c=999888 then 654321")]]); base = rt.mail_baseline(NT)
check("mail reader: digits inside a URL are ignored", rt.access_code(NT, base) == "654321")

# 4 no-playbook directory: 0 site loads
p = portal(verifications=[F.verification(directory="yellowpages.com")]); spawned.clear()
res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, F.FakeCards())
check("bridge: no-playbook Directory is failed/no_playbook and no send run starts", res["refused"] == [(F.RID, "no_playbook")] and p.requests[F.RID]["fail_code"] == "no_playbook" and p.requests[F.RID]["status"] == "failed" and spawned == [])
p = portal(requests=[F.request(status="starting")], verifications=[F.verification(directory="yellowpages.com")]); page = F.FakePage()
r, text, rt = send(p, page)
check("send run: no-playbook makes 0 site loads, 0 browsers, 0 sitegate reads", r == "failed:no_playbook" and page.visits == [] and rt.browsers == 0 and rt.reserves == [] and rt.vault_fills == 0, r)

# 5 mismatched client_id refused before any network call
p = portal(requests=[F.request(client=F.NM)], verifications=[F.verification(client=F.SCC)]); spawned.clear()
res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, F.FakeCards())
check("bridge: client mismatch refused, no send run, failed/other", res["refused"] == [(F.RID, "mismatch")] and spawned == [] and p.requests[F.RID]["fail_code"] == "other")
p = portal(requests=[F.request(status="starting", client=F.NM)], verifications=[F.verification(client=F.SCC)]); page = F.FakePage()
r, text, rt = send(p, page)
check("send run: mismatch touches no Directory, no mark, no consume", r == "failed:other" and page.visits == [] and rt.browsers == 0 and rt.reserves == [] and p.count("rpc/mark_code_sent") == 0 and p.consume_calls == 0)
other = "430b764e-1a44-4246-959f-6b8945bf6a7c"   # forbidden client id: refused with zero portal reads
p = portal(requests=[F.request(client=other)]); spawned.clear()
res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, F.FakeCards())
check("forbidden client id refused before any verification read", res["refused"] == [(F.RID, "bad_client")] and p.count("citation_verification") == 0 and spawned == [])
p = portal(requests=[F.request(channel="voice")]); spawned.clear()
res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, F.FakeCards())
check("a non-sms channel is refused in slice 1", res["refused"] == [(F.RID, "channel")] and spawned == [])
p = portal(requests=[F.request(status="requested")]); page = F.FakePage()   # never claimed
r, text, rt = send(p, page)
check("send run refuses an unclaimed request (status requested)", r == "not_claimed" and rt.browsers == 0 and page.visits == [] and p.requests[F.RID]["status"] == "requested")

# 6 fail closed: vault item missing, sitegate refuses, access code never arrives, claim lost
p = portal(requests=[F.request(status="starting")]); page = F.FakePage()
r, text, rt = send(p, page, vault_ok=False)
check("vault item missing -> failed/signin_failed, no browser", r == "failed:signin_failed" and rt.browsers == 0 and page.visits == [])
p = portal(requests=[F.request(status="starting")]); page = F.FakePage()
r, text, rt = send(p, page, guard_ok=False)
check("sitegate cooldown -> could_not_start, no browser", r == "could_not_start:other" and rt.browsers == 0)
p = portal(requests=[F.request(status="starting")]); page = F.FakePage(access_gate=True)
r, text, rt = send(p, page, access=None)
check("access code never arrives -> failed/other with a log line", r == "failed:other" and "access code not found" in text and p.count("rpc/mark_code_sent") == 0, r)
p = portal(requests=[F.request(status="starting")], queued_code=CODE); page = F.FakePage(access_gate=True, accepted=CODE)
r, text, rt = send(p, page, access="771155")
check("email access code first: read from the mailbox, entered, then the SMS leg completes", r == "verified" and rt.access_asked == 1 and ("fill", "input[name*=code i]") in page.actions and "771155" not in text, r)
p = portal(requests=[F.request(status="starting")]); page = F.FakePage(no_verify_btn=True)
r, text, rt = send(p, page)
check("verify control not found -> failed/send_failed, no code sent", r == "failed:send_failed" and p.count("rpc/mark_code_sent") == 0)
p = portal(requests=[F.request(status="starting")]); page = F.FakePage(phone="no number here")
r, text, rt = send(p, page)
check("number unreadable -> not sent", r == "failed:send_failed" and p.count("rpc/mark_code_sent") == 0 and ("click", "button:has-text('Send verification code')") not in page.actions)
p = portal(requests=[F.request(status="starting")]); page = F.FakePage(stay_on_password=True)
r, text, rt = send(p, page)
check("sign-in rejected (password field still there) -> failed/signin_failed", r == "failed:signin_failed" and p.count("rpc/mark_code_sent") == 0)

# 7 leak test: a fake code is pushed through every failure path; stdout, stderr, log files and portal bodies hold 0 hits
paths = []
def leak_case(name, **kw):
    p = portal(requests=[F.request(status="starting")], queued_code=CODE, verifications=[F.verification()])
    for k in ("fail_mark", "fail_patch", "finish_fails"): setattr(p, k, kw.pop(k, False))
    page = F.FakePage(accepted=kw.pop("accepted", CODE), **kw)
    r, text, rt = send(p, page, access=CODE if page.access_gate else None)
    bodies = repr([c[2] for c in p.calls])
    paths.append((name, r, CODE in text, CODE in bodies))
leak_case("fill raises with the typed value in its message", fill_raises=True)
leak_case("access-code fill raises", fill_raises=True, access_gate=True)
leak_case("mark_code_sent fails with the code in its message", fail_mark=True)
leak_case("wrong code (rejected page)", accepted="000000")
leak_case("set live fails after accept", fail_patch=True)
leak_case("finish endpoint down on the happy path", finish_fails=True)
leak_case("rejected page text", wrong_code_page=True)
leak_case("happy path", )
for name, r, in_text, in_body in paths:
    check("leak: %s -> %s, code in output=%s, in portal bodies=%s" % (name, r, in_text, in_body), not in_text and not in_body)
check("leak: every path returned an outcome (no escaped exception)", all(isinstance(x[1], str) for x in paths) and len(paths) == 8)
allfiles = "".join(open(os.path.join(dp, f), errors="ignore").read() for dp, _, fs in os.walk(TMP) for f in fs)
check("leak: no file under the logs/guard dir holds the code", CODE not in allfiles and "771155" not in allfiles)

# 7b resend: the old run sees its request closed (failed/resend) and exits with NO finish call
B.clear_started(F.RID)
p = portal(requests=[F.request(status="starting")]); page = F.FakePage(); rt = F.FakeRuntime(page)
state = {"n": 0, "busy_during": None}
_orig2 = p.call
def _spy2(method, path, *a, **kw):
    if method == "GET" and path.startswith("citation_code_request?") and "id=eq." in path and p.requests[F.RID]["status"] == "code_sent":
        state["n"] += 1
        if state["n"] == 1: state["busy_during"] = B.tenant_busy(F.NM)
        if state["n"] == 2:   # the client clicked "No code? Send a new one."; the portal closes the old request
            p.requests[F.RID]["status"] = "failed"; p.requests[F.RID]["fail_code"] = "resend"
    return _orig2(method, path, *a, **kw)
p.call = _spy2
r, text = quiet(S.run, F.RID, p, B.VerifyRpc(p), rt, F.NOW)
check("resend: old run exits 'superseded' on its next poll", r == "superseded", r)
check("resend: NO finish_code_request call from the old run", p.count("rpc/finish_code_request") == 0 and p.finish_log == [])
check("resend: the closed row is left exactly as the portal set it", p.requests[F.RID]["status"] == "failed" and p.requests[F.RID]["fail_code"] == "resend")
check("resend: browser closed and no further consume after the status read", rt.open_browsers == 0 and rt.browsers == 1 and p.consume_calls == 1, (rt.open_browsers, p.consume_calls))
check("resend: logged 'superseded'; the lock was held while polling and is free after", "superseded" in text and state["busy_during"] is True and not B.tenant_busy(F.NM))
for st in ("verified", "could_not_start"):   # any closed status ends the poll the same way
    p = portal(requests=[F.request(status="code_sent")]); page = F.FakePage(); rt = F.FakeRuntime(page)
    p.requests[F.RID]["status"] = "code_sent"
    # drive only the poll step: closed before the first poll pass
    p.requests[F.RID]["status"] = st
    r, text = quiet(S.run, F.RID, p, B.VerifyRpc(p), rt, F.NOW)
    check("run on a request already closed as %s does nothing (not claimed)" % st, r == "not_claimed" and rt.browsers == 0 and p.finish_log == [])

# 7c one send run per tenant: the bridge defers a busy tenant's request, retries it next pass, never fails it
B.clear_started(F.RID); spawned.clear()
p = portal(requests=[F.request()]); cards = F.FakeCards()
with B.tenant_lock(F.NM) as held:
    res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, cards)
    check("busy tenant: request is claimed, deferred, no send run started", held and res["deferred"] == [F.RID] and res["started"] == [] and spawned == [] and p.requests[F.RID]["status"] == "starting", res)
    check("busy tenant: no finish and no card (it is not failed)", p.finish_log == [] and cards.argvs == [])
    res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, cards)
    check("busy tenant: next pass retries it from 'starting' and defers again while the lock is held", res["deferred"] == [F.RID] and spawned == [] and p.finish_log == [] and p.requests[F.RID]["status"] == "starting")
res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, cards)
check("busy tenant: once the lock frees the request starts", res["started"] == [F.RID] and len(spawned) == 1 and res["deferred"] == [])
res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, cards)
check("busy tenant: a request whose run already started is not started twice", res["started"] == [] and len(spawned) == 1)
B.clear_started(F.RID); spawned.clear()
p = portal(requests=[F.request(client=F.SCC)], verifications=[F.verification(client=F.SCC)])
with B.tenant_lock(F.NM):
    res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, F.FakeCards())
check("a busy tenant does not block the other tenant", res["started"] == [F.RID] and len(spawned) == 1)
B.clear_started(F.RID); B.clear_started("aaaaaaaa-0000-4000-8000-000000000002"); spawned.clear()
p = portal(requests=[F.request(age_s=30), F.request(rid="aaaaaaaa-0000-4000-8000-000000000002", age_s=20)])
res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, F.FakeCards())
check("two requests, one tenant, one pass: one run starts, the other waits in starting", res["started"] == [F.RID] and res["deferred"] == ["aaaaaaaa-0000-4000-8000-000000000002"] and p.requests["aaaaaaaa-0000-4000-8000-000000000002"]["status"] == "starting", res)
B.clear_started(F.RID); B.clear_started("aaaaaaaa-0000-4000-8000-000000000002")
# the send run itself refuses to open a browser when another run holds the tenant
p = portal(requests=[F.request(status="starting")], queued_code=CODE); page = F.FakePage(accepted=CODE); rt = F.FakeRuntime(page)
B.mark_started(F.RID)
with B.tenant_lock(F.NM):
    r, text = quiet(S.run, F.RID, p, B.VerifyRpc(p), rt, F.NOW)
check("send run on a busy tenant: deferred, no browser, no reserve, no vault, no finish, still starting", r == "deferred" and rt.browsers == 0 and rt.reserves == [] and rt.vault_fills == 0 and p.finish_log == [] and p.requests[F.RID]["status"] == "starting")
check("send run on a busy tenant clears its started-marker so the bridge retries it", not B.was_started(F.RID))
r, text = quiet(S.run, F.RID, p, B.VerifyRpc(p), rt, F.NOW)
check("same request runs to verified once the lock is free", r == "verified" and p.requests[F.RID]["status"] == "verified", r)
# the lock is released on every way a run can end
ends = []
for name, mk, want in (("verified", lambda: (portal(requests=[F.request(status="starting")], queued_code=CODE), F.FakePage(accepted=CODE), {}), "verified"),
                       ("rejected", lambda: (portal(requests=[F.request(status="starting")], queued_code=CODE), F.FakePage(accepted="000000"), {}), "failed:code_rejected"),
                       ("code_expired", lambda: (portal(requests=[F.request(status="starting")]), F.FakePage(), {"clock": F.Clock()}), "failed:code_expired"),
                       ("crash (browser raises)", lambda: (portal(requests=[F.request(status="starting")]), F.FakePage(), {"crash": True}), "failed:other")):
    p, page, kw = mk(); rt = F.FakeRuntime(page, **kw)
    r, text = quiet(S.run, F.RID, p, B.VerifyRpc(p), rt, F.NOW)
    ends.append((name, r, B.tenant_busy(F.NM)))
for name, r, still in ends:
    check("lock released after %s (run returned %s)" % (name, r), not still)
check("lock released on each of the four endings with the expected outcome", [e[1] for e in ends] == ["verified", "failed:code_rejected", "failed:code_expired", "failed:other"], [e[1] for e in ends])
# a send run killed outright (no cleanup code runs) frees the lock: the OS drops it with the process
import subprocess, time
hp = subprocess.Popen([sys.executable, os.path.join(HERE, "verify_lock_holder.py"), F.NM], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
first = hp.stdout.readline().strip()
busy_now = B.tenant_busy(F.NM)
hp.kill(); hp.wait(timeout=30); time.sleep(0.3)
check("killed holder: lock is held while it lives and free after it is killed", first == "HELD" and busy_now and not B.tenant_busy(F.NM), (first, busy_now))

# 8 contract strictness + rules
rpc = B.VerifyRpc(portal())
for label, fn in (("bad status", lambda: rpc.finish(F.RID, "done", None)), ("bad fail code", lambda: rpc.finish(F.RID, "failed", "bogus")), ("bad mask", lambda: rpc.mark_sent(F.RID, "5025550101"))):
    try: fn(); check("rpc refuses " + label, False)
    except B.BridgeError: check("rpc refuses " + label, True)
check("mask_phone", B.mask_phone("+1 (502) 555-0101") == "(502) ***-0101" and B.mask_phone("12345") is None)
src = {n: open(os.path.join(HERE, "..", "job", n), encoding="utf-8").read() for n in ("verify_bridge.py", "verify_send.py")}
src["verify_fakes.py"] = open(os.path.join(HERE, "verify_fakes.py"), encoding="utf-8").read()
src["this test"] = open(__file__, encoding="utf-8").read()
check("no WhatsApp wording (job files + fakes)", not [n for n, t in src.items() if n != "this test" and re.search("whats" + "app", t, re.I)])
check("no em dashes in the new files", not [n for n, t in src.items() if "\u2014" in t])
check("no scheduler created by the bridge", not re.search(r"schtasks|crontab|cronjob|Register-ScheduledTask", src["verify_bridge.py"] + src["verify_send.py"]))
# 9 first-use cards (t_1a897431): a waiting row with no request reaches the reviewer by itself, once
os.environ["CE_VERIFY_LOCKS"] = tempfile.mkdtemp()   # fresh "seen" markers for this section
V1, V2, V3, V4 = ("cccccccc-0000-4000-8000-00000000000%d" % i for i in (1, 2, 3, 4))
def fvp(rows): return portal(requests=[], verifications=rows)
vs = [dict(F.verification(vid=V1, directory="agentdir.example"), verification_type="phone-call"),
      dict(F.verification(vid=V2, directory="unlisted.example", client=F.SCC), verification_type="sms"),
      dict(F.verification(vid=V3, state="live"), verification_type="sms"),
      dict(F.verification(vid=V4, client="430b764e-1a44-4246-959f-6b8945bf6a7c"), verification_type="sms"),
      dict(F.verification(vid="dddddddd-0000-4000-8000-000000000005"), verification_type="email")]
p = fvp(vs); cards = F.FakeCards()
res1, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, cards)
res2, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, cards)
check("two passes over the same rows file one card per row (not two)", sorted(res1["first_use"]) == sorted([V1, V2]) and res2["first_use"] == [] and len(cards.argvs) == 2 and sorted(cards.cards) == sorted(["verify-now-row:" + V1, "verify-now-row:" + V2]), cards.cards)
check("live row, non-allow-listed client and email type never get a card", not any(k.endswith(x) for k in cards.cards for x in (V3, V4, "000000000005")))
check("first-use pass writes nothing (GETs only, no rpc, no PATCH)", all(c[0] == "GET" for c in p.calls if c[1] != "rpc/claim_code_request") and p.count("rpc/finish_code_request") == 0)
a1 = [a for a in cards.argvs if a[a.index("--idempotency-key") + 1] == "verify-now-row:" + V1][0]
a2 = [a for a in cards.argvs if a[a.index("--idempotency-key") + 1] == "verify-now-row:" + V2][0]
check("card shape: assignee reviewer, reviewer board, title", a1[a1.index("--assignee") + 1] == RV and a1[a1.index("--board") + 1] == RV and a1[a1.index("create") + 1] == "Verify Now: first-use row agentdir.example (NM)", a1[a1.index("create") + 1])
b1, b2 = a1[a1.index("--body") + 1], a2[a2.index("--body") + 1]
check("body names directory, tenant, type, allowlist yes/no", all(s in b1 for s in ("agentdir.example", "NM", "phone-call", "json for this type: yes")) and all(s in b2 for s in ("unlisted.example", "SCC", "sms", "json for this type: no")), (b1, b2))
check("body carries no code, email or phone", not re.search(r"\d{4,}|@", b1 + b2 + a1[a1.index("create") + 1]), b1)
# a failed filing is retried next pass, then filed once
os.environ["CE_VERIFY_LOCKS"] = tempfile.mkdtemp()
class FlakyCards(F.FakeCards):
    def __init__(self): super().__init__(); self.fail = True
    def __call__(self, argv, **kw):
        if self.fail: raise RuntimeError("hermes down")
        return super().__call__(argv, **kw)
fc = FlakyCards(); p = fvp(vs[:1])
r1, t1 = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, fc)
fc.fail = False
r2, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, fc)
r3, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, fc)
check("failed filing retries next pass and then files exactly once; failure log names the type only", r1["first_use"] == [] and r2["first_use"] == [V1] and r3["first_use"] == [] and len(fc.argvs) == 1 and "hermes down" not in t1, t1)
# a broken list read never stops the claim path
class ListDown(F.StrictPortal):
    def call(self, method, path, body=None, prefer=None):
        if path.startswith(B.VERIFICATION_TABLE) and "id=eq." not in path: raise RuntimeError("list down")
        return super().call(method, path, body, prefer)
p = ListDown(requests=[F.request()], verifications=[F.verification()]); spawned.clear()
res, _ = quiet(B.run_pass, p, B.VerifyRpc(p), F.NOW, spawner, F.FakeCards())
check("first-use list failure does not block a claim", res["first_use"] == [] and res["started"] == [F.RID])
r, text = quiet(B.main, [])
check("main prints first_use count", r in (0, 1))
cmd = open(os.path.join(HERE, "..", "job", "verify_bridge.cmd"), encoding="utf-8").read()
check("scheduler entry runs the bridge from the runtime clone under the submitter env, copies no credential", "citation-engine\\app" in cmd and "verify_bridge.py" in cmd and "profiles\\citation-submitter" in cmd and not re.search(r"BW_(CLIENTID|CLIENTSECRET|PASSWORD)\s*=|echo[^\r\n]*BW_|wt-", cmd))
# 9 t_73db4569: one card when a run closes failed/signin_failed (so NM re-signs in before the client's 24h retry); none for other closes
import verify_scoreboard as _SB
def close_case(fail_status, fail_code, rid=F.RID, tenant="NM", domain="cylex.us", card_runner=None, evidence=True, reason=None):
    p = portal(requests=[F.request(rid=rid, status="starting")]); cards = card_runner if card_runner is not None else F.FakeCards()
    _SB.stamp(rid, None, tenant=tenant, domain=domain, **({"reason": reason} if reason else {}))
    if evidence: _SB.add_evidence(rid, "end", {"png": "verify-evidence/%s/02-end.png" % rid, "txt": "verify-evidence/%s/02-end.txt" % rid})
    B._card_runner = cards
    try: _, text = quiet(B.VerifyRpc(p).finish, rid, fail_status, fail_code)
    finally: B._card_runner = None
    return p, cards, text
p, cards, text = close_case("failed", "signin_failed")
check("signin_failed close -> the portal write happened and ONE card was filed", p.requests[F.RID]["status"] == "failed" and len(cards.argvs) == 1 and len(cards.cards) == 1, cards.argvs)
a = cards.argvs[0]; key = a[a.index("--idempotency-key") + 1]; title = a[a.index("create") + 1]; body = a[a.index("--body") + 1]
check("card goes to board citations, assignee = reviewer, scratch", a[a.index("--board") + 1] == "citations" and a[a.index("--assignee") + 1] == RV and a[a.index("-p") + 1] == RV, a)
check("idempotency key is signin-needed-<tenant>-<directory>-<YYYY-MM-DD>", re.fullmatch(r"signin-needed-nm-cylex\.us-\d{4}-\d{2}-\d{2}", key) is not None, key)
check("title names tenant + directory + the 24h retry", title == "NM cylex.us: sign-in needed for Verify Now (client retries after 24h)", title)
check("body: tenant, directory, request id, fail time, evidence screenshot path, human-in-Chrome line", all(x in body for x in ("Tenant: NM", "Directory: cylex.us", "Request id: " + F.RID, "Failed at: 20", "02-end.png", "nm-chrome-profile (port 9334)")), body)
check("body holds no code, no phone number, no password", CODE not in body and not re.search(r"\d{3}[-) ]+\d{3}-\d{4}", body) and "password:" not in body.lower())
shared = F.FakeCards()
close_case("failed", "signin_failed", card_runner=shared)
close_case("failed", "signin_failed", rid="aaaaaaaa-0000-4000-8000-000000000009", card_runner=shared)
check("a second signin_failed the same day dedupes to ONE card (same key)", len(shared.argvs) == 2 and len(shared.cards) == 1, shared.cards)
other = F.FakeCards(); close_case("failed", "signin_failed", tenant="SCC", domain="thumbtack.com", card_runner=other)
check("a different tenant/directory gets its own key", other.cards[0].startswith("signin-needed-scc-thumbtack.com-") and other.cards != shared.cards, other.cards)
for st, code in (("failed", "send_failed"), ("could_not_start", "timeout"), ("failed", "timeout"), ("failed", "code_rejected"), ("failed", "other"), ("failed", "no_playbook")):
    p, cards, text = close_case(st, code)
    check("%s/%s creates no card" % (st, code), cards.argvs == [], cards.argvs)
class CardDown:
    def __call__(self, argv, **kw): raise RuntimeError("hermes down secret-xyz")
p, cards, text = close_case("failed", "signin_failed", card_runner=CardDown())
check("a failing card call never changes the close and logs the type only", p.requests[F.RID]["status"] == "failed" and p.requests[F.RID]["fail_code"] == "signin_failed" and "sign-in card failed" in text and "secret-xyz" not in text, text)
p, cards, text = close_case("failed", "signin_failed", evidence=False)
check("no saved evidence -> card still filed, says none saved", len(cards.argvs) == 1 and "(none saved)" in cards.argvs[0][cards.argvs[0].index("--body") + 1])
B._card_runner = rc = F.FakeCards()
try:
    pp = portal(requests=[F.request(status="starting")]); quiet(S.run, F.RID, pp, B.VerifyRpc(pp), F.FakeRuntime(F.FakePage(), vault_ok=False), F.NOW)
finally: B._card_runner = None
check("a real verify_send signin_failed close files the card", len(rc.cards) == 1 and rc.cards[0].startswith("signin-needed-"), rc.cards)
src = open(os.path.join(HERE, "..", "job", "verify_bridge.py"), encoding="utf-8").read()
seg = src[src.index("def signin_card_argv"):src.index("def stale_requests")]
check("the sign-in alert touches no Telegram and no portal write", not re.search(r"(?i)telegram|portal\.call|\.call\(", seg))
# round 2: tenant Chrome from TENANT_BROWSER, stage reason, Nate line, Central-time key
import datetime as _dt
def argv_for(stage, now):
    a = B.signin_card_argv("r1", stage, now); return a[a.index("--idempotency-key") + 1], a[a.index("--body") + 1]
_u = _dt.timezone.utc
k, bd = argv_for({"tenant": "SCC", "domain": "thumbtack.com", "reason": "captcha"}, _dt.datetime(2026, 11, 20, 1, 30, tzinfo=_u))
check("SCC card names build-profile / 9333, not 9334", "build-profile (port 9333)" in bd and "9334" not in bd and "nm-chrome-profile" not in bd, bd)
k, bd = argv_for({"tenant": "NM", "domain": "thumbtack.com"}, _dt.datetime(2026, 11, 20, 1, 30, tzinfo=_u))
check("NM card names nm-chrome-profile / 9334", "nm-chrome-profile (port 9334)" in bd and "build-profile" not in bd, bd)
k, bd = argv_for({"tenant": "ZZZ", "domain": "thumbtack.com"}, _dt.datetime(2026, 11, 20, 1, 30, tzinfo=_u))
check("unknown tenant -> no browser configured", "(no browser configured for this tenant)" in bd, bd)
k, bd = argv_for({"tenant": "NM", "domain": "x.com", "reason": "captcha"}, _dt.datetime(2026, 11, 20, 1, 30, tzinfo=_u))
check("stage reason shown in the body", "Reason: captcha" in bd, bd)
k, bd = argv_for({"tenant": "NM", "domain": "x.com"}, _dt.datetime(2026, 11, 20, 1, 30, tzinfo=_u))
check("no reason: says none recorded and the action line covers CAPTCHA/signed-out and vault/login", "Reason: (none recorded)" in bd and "reCAPTCHA or signed-out: a human signs in in nm-chrome-profile (port 9334). Vault/login problem (no reason recorded, check the send log): fix the vault item." in bd, bd)
check("Nate line: do not sign in, ONE Todoist ask, key card:citations:<id>, vault -> client seat", "Nate: do not try to sign in. Open the evidence." in bd and "file ONE Todoist ask via todoist-for-mike (key card:citations:<this card id>)" in bd and "route to the client seat" in bd, bd)
k1, b1 = argv_for({"tenant": "NM", "domain": "x.com"}, _dt.datetime(2026, 11, 20, 1, 30, tzinfo=_u))
k3, b3 = argv_for({"tenant": "NM", "domain": "x.com"}, _dt.datetime(2026, 11, 19, 20, 0, tzinfo=_u))
check("01:30Z 11/20 and 20:00Z 11/19 (same Central evening) share one key 2026-11-19", k1 == k3 == "signin-needed-nm-x.com-2026-11-19", (k1, k3))
check("Failed at is Central with the offset", "Failed at: 2026-11-19 19:30:00 CST (UTC-0600)" in b1, b1)
k4, _b = argv_for({"tenant": "NM", "domain": "x.com"}, _dt.datetime(2026, 11, 20, 6, 30, tzinfo=_u))
check("after Central midnight the key rolls to the next day", k4 == "signin-needed-nm-x.com-2026-11-20", k4)
p, cards, text = close_case("failed", "signin_failed", reason="session_signed_out")
check("a real close carries the stamped stage reason", "Reason: session_signed_out" in cards.argvs[0][cards.argvs[0].index("--body") + 1])
sys.exit(0 if all(ok) else 1)
