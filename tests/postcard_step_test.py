"""Postcard step tests (no network, fake portal, fake Directory). Run: python tests/postcard_step_test.py  (CI). Exit 1 on any failure.
The headline test: the code never reaches stdout, stderr, any file the step writes, or any portal write body."""
import tmp_scope  # noqa: F401
import os, sys, io, json, contextlib, tempfile, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_RUNS"] = tempfile.mkdtemp()   # importing run.py makes a run dir; never the real runs folder
_fence = tempfile.mkdtemp()   # t_941fd06c: PS.main also runs the due-rows step; fence every path it reads or writes before the first import so no live queue or log is touched
os.environ["CE_NM_QUEUE"] = os.path.join(_fence, "no-such-nm-queue.json"); os.environ["CE_QUEUE"] = os.path.join(_fence, "no-such-queue.json"); os.environ["CE_LOGS"] = _fence
sys.path.insert(0, os.path.join(HERE, "..", "job"))
import os as _fo; _fo.environ["CE_PORTAL_ENV"] = _fo.path.join(_fo.path.dirname(_fo.path.abspath(__file__)), "no-such-portal.env")  # t_2ddc7067: fail closed, never the prod portal
import portal as P
import postcard_step as PS

# Tripwire (t_20ccb0b4): this test must never reach the real hermes CLI / a real Kanban card.
os.environ["CE_NO_CARDS"] = "1"
leaked = []
def _trip_runner(argv, **kw): leaked.append(list(argv))
def _trip_subprocess(argv, *a, **kw): leaked.append(list(argv) if isinstance(argv, (list, tuple)) else [str(argv)])
_REAL_SUBPROCESS_RUN = PS.subprocess.run
PS._card_runner = _trip_runner
PS.subprocess.run = _trip_subprocess

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ((" [%s]" % d) if d else ""), flush=True)

SCC = P.ALLOWED["SCC"]
NOW = datetime.datetime(2026, 10, 27, 12, 0, tzinfo=datetime.timezone.utc)
CODE = "ZQ7K4M9X"
V1, V2, V3 = ("11111111-1111-1111-1111-11111111111%d" % i for i in (1, 2, 3))


def ago(h): return (NOW - datetime.timedelta(hours=h)).isoformat()


class FakePortal:
    def __init__(self, rows, codes):
        self.rows, self.codes, self.writes, self.calls = rows, dict(codes), [], []
    def call(self, method, path, body=None, prefer=None):
        self.calls.append((method, path, body))
        if method == "GET": return list(self.rows)
        if path == "rpc/consume_postcard_code": return self.codes.pop(body["p_verification_id"], None)
        self.writes.append((method, path, body)); return None


def rows(*specs): return [{"id": v, "client_id": SCC, "directory": d, "code_received_at": ago(h)} for v, d, h in specs]


def go(portal, enterers, **kw):
    out, err = io.StringIO(), io.StringIO()
    lines = []
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        res = PS.run(portal=portal, enterers=enterers, now=NOW, log=lambda s: (lines.append(s), print(s)), **kw)
    return res, out.getvalue() + err.getvalue()


def every_byte(portal, res, text):
    """Everything this step produced or sent anywhere, as one string."""
    return text + json.dumps(res) + json.dumps(portal.writes) + json.dumps(portal.calls[:1])


# 1 accepted: consume once, enter once, one verified attempt, row state untouched
seen = []
def accept(d, code): seen.append((d, code)); return "accepted"
p = FakePortal(rows((V1, "a.example", 5)), {V1: CODE})
res, text = go(p, {"a.example": accept})
check("accepted: the Directory got the code once", seen == [("a.example", CODE)])
check("accepted: outcome accepted", res[0]["outcome"] == "accepted")
w = p.writes
check("accepted: exactly one attempt row, outcome verified, fixed note", len(w) == 1 and w[0][1] == "citation_verification_attempt" and w[0][2][0]["outcome"] == "verified" and w[0][2][0]["note"] == PS.NOTES["verified"])
check("accepted: row state is not changed by this step (no PATCH to citation_verification)", not any(x[0] == "PATCH" for x in w))
check("CODE NEVER LEAKS (accepted): not in stdout, stderr, result, or any write", CODE not in every_byte(p, res, text))
check("the code is gone from the portal after consume", V1 not in p.codes)

# 2 rejected: failed attempt, no leak
p = FakePortal(rows((V1, "a.example", 5)), {V1: CODE})
res, text = go(p, {"a.example": lambda d, c: "rejected"})
check("rejected: failed attempt recorded", res[0]["outcome"] == "rejected" and p.writes[0][2][0]["outcome"] == "failed")
check("CODE NEVER LEAKS (rejected)", CODE not in every_byte(p, res, text))

# 3 the Directory step blows up with the code in the message: only the fact survives
def boom(d, c): raise RuntimeError("form said bad code " + c)
p = FakePortal(rows((V1, "a.example", 5)), {V1: CODE})
res, text = go(p, {"a.example": boom})
check("exception: outcome error, retry attempt recorded", res[0]["outcome"] == "error" and p.writes[0][2][0]["outcome"] == "retry")
check("CODE NEVER LEAKS (exception text carried it)", CODE not in every_byte(p, res, text))

# 4 no entry registered: consume NOT called, code left in the portal
p = FakePortal(rows((V1, "nowhere.example", 5)), {V1: CODE})
res, text = go(p, {"a.example": accept}, alert=[].append)
check("no entry for the Directory: skipped", res[0]["outcome"] == "skipped-no-entry")
check("no entry: consume was NOT called and the code is still waiting", not any(c[1] == "rpc/consume_postcard_code" for c in p.calls) and p.codes == {V1: CODE})

# 5 dry run: nothing consumed, nothing entered, nothing written
seen.clear()
p = FakePortal(rows((V1, "a.example", 5)), {V1: CODE})
res, text = go(p, {"a.example": accept}, dry=True)
check("dry: would-consume only; no consume, no enter, no write", res[0]["outcome"] == "would-consume" and not seen and not p.writes and p.codes == {V1: CODE} and not any(c[1].startswith("rpc") for c in p.calls))

# 6 already purged: no-code, no attempt, no retry loop
p = FakePortal(rows((V1, "a.example", 5)), {})
res, text = go(p, {"a.example": accept})
check("purged code: no-code, nothing entered, nothing recorded", res[0]["outcome"] == "no-code" and not p.writes)

# 7 age warning at 48h
p = FakePortal(rows((V1, "nowhere.example", 50), (V2, "nowhere.example", 3)), {})
res, text = go(p, {}, alert=[].append)
check("waiting 50h warns; 3h does not", text.count("POSTCARD WARNING") == 1 and V1 in text.split("POSTCARD WARNING")[1].split("\n")[0])

# 8 consume failure: error outcome, message holds no code
class Down(FakePortal):
    def call(self, method, path, body=None, prefer=None):
        if path.startswith("rpc"): raise RuntimeError("down " + CODE)
        return super().call(method, path, body, prefer)
p = Down(rows((V1, "a.example", 5)), {})
res, text = go(p, {"a.example": accept})
check("consume failure: error, no write", res[0]["outcome"] == "error" and not p.writes)

# 9 query shape: SCC only, postcard, waiting, code received
p = FakePortal([], {}); go(p, {})
q = p.calls[0][1]
check("query asks for postcard + requires_verification + code_received_at set + SCC only", all(s in q for s in ("verification_type=eq.postcard", "state=eq.requires_verification", "code_received_at=not.is.null", "client_id=eq." + SCC)))

# 10 cadence: the scheduler file runs this step, and the interval constants cover the 72h window
cmd = open(os.path.join(HERE, "..", "job", "postcards.cmd"), encoding="utf-8").read()
check("postcards.cmd runs postcard_step.py", "postcard_step.py" in cmd and "every 12 hours" in cmd.lower())
check("warn threshold sits inside the 72h expiry", PS.WARN_AFTER_HOURS < PS.EXPIRY_HOURS == 72)

# 11 static: the module never writes a file
src = open(os.path.join(HERE, "..", "job", "postcard_step.py"), encoding="utf-8").read()
check("postcard_step has no file writes and no logging module", "open(" not in src and "import logging" not in src and "json.dump(" not in src)

# 12 run.py hook is non-fatal and prints ids/outcomes only
import run as R
buf = io.StringIO(); eb = io.StringIO()
with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(eb):
    good = R.postcard_step(run=lambda: [{"id": V1, "outcome": "accepted", "directory": "a.example", "age_hours": 1.0}])
    bad = R.postcard_step(run=lambda: (_ for _ in ()).throw(RuntimeError(CODE)))
check("run.py hook: ok path prints POSTCARD OK, failure is non-fatal and names the type only", good is True and bad is False and "POSTCARD OK" in buf.getvalue() and "RuntimeError" in eb.getvalue() and CODE not in buf.getvalue() + eb.getvalue())

# 13 alerts (t_fbb3b5b3): a waiting code with no enterer, or 48h+, alerts through the engine's loud path; --dry never does
def go_alert(portal, enterers, **kw):
    sent = []
    res, text = go(portal, enterers, alert=sent.append, **kw)
    return res, text, sent

p = FakePortal(rows((V1, "nowhere.example", 5)), {V1: CODE})
res, text, sent = go_alert(p, {})
check("alert: skipped-no-entry with a code waiting alerts once", len(sent) == 1 and res[0]["outcome"] == "skipped-no-entry")
check("alert: carries row id, Directory and age", V1 in sent[0] and "nowhere.example" in sent[0] and "5h" in sent[0])
check("CODE NEVER LEAKS (alert payload, skipped)", CODE not in sent[0] + every_byte(p, res, text))
check("alert: consume semantics unchanged (code still waiting, not consumed)", p.codes == {V1: CODE} and not p.writes)

p = FakePortal(rows((V1, "a.example", 50)), {V1: CODE})
res, text, sent = go_alert(p, {"a.example": accept})
check("alert: 48h+ alerts even when an enterer exists, and the row is still processed", len(sent) == 1 and "50h" in sent[0] and res[0]["outcome"] == "accepted")
check("CODE NEVER LEAKS (alert payload, 48h+)", CODE not in sent[0] + every_byte(p, res, text))

p = FakePortal(rows((V1, "a.example", 5)), {V1: CODE})
res, text, sent = go_alert(p, {"a.example": accept})
check("alert: young row with an enterer does not alert", sent == [] and "alerted" not in res[0])

p = FakePortal(rows((V1, "nowhere.example", 60)), {V1: CODE})
res, text, sent = go_alert(p, {}, dry=True)
check("alert: --dry never alerts, even for skipped and 48h+", sent == [] and "alerted" not in res[0])

check("no test reaches the real card runner (cases 1-13)", leaked == [], leaked)

# CE_NO_CARDS=1 (the permanent guard): the default alert prints, skips the card, and never calls any runner
p = FakePortal(rows((V1, "nowhere.example", 60)), {V1: CODE})
res, text = go(p, {})
check("CE_NO_CARDS=1: default alert is loud, says CARD SKIPPED: CE_NO_CARDS, and runs nothing",
      "POSTCARD ALERT" in text and "POSTCARD ALERT CARD SKIPPED: CE_NO_CARDS" in text and "CARD FAILED" not in text and leaked == [] and res[0].get("alerted") and CODE not in text)

# section 14 uses its own fake runner and needs the guard off; the tripwire comes back right after
del os.environ["CE_NO_CARDS"]
calls = []
def fake_runner(argv, **kw): calls.append((argv, kw))
PS._card_runner = fake_runner   # never call the real hermes from tests

p = FakePortal(rows((V1, "nowhere.example", 60)), {V1: CODE})
res, text = go(p, {})
check("alert: default path is loud on stderr and names the row", "POSTCARD ALERT" in text and V1 in text and CODE not in text)

# 14 Kanban card (board citations) through the default alert, with a fake runner
check("card: one runner call, list argv, no shell, timeout <= 60", len(calls) == 1 and isinstance(calls[0][0], list) and not calls[0][1].get("shell") and 0 < calls[0][1].get("timeout", 999) <= 60)
av = calls[0][0]
def opt(k): return av[av.index(k) + 1]
check("card: board citations, assignee and profile = reviewer, workspace scratch",
      av[1:3] == ["-p", PS.REVIEWER] and "kanban" in av and opt("--board") == "citations" and "create" in av and opt("--assignee") == PS.REVIEWER and opt("--workspace") == "scratch")
check("card: idempotency key postcard-alert:<row>:no-enterer", opt("--idempotency-key") == "postcard-alert:%s:no-enterer" % V1)
check("card: title and body carry row id, Directory, age, reason, next step", V1 in av[av.index("create") + 1] and "nowhere.example" in opt("--body") and "60h" in opt("--body") and "no-enterer" in opt("--body") and "RUNBOOK" in opt("--body"))
check("CODE NEVER LEAKS (card argv, title and body)", CODE not in " ".join(av))
calls.clear()
go(FakePortal(rows((V1, "nowhere.example", 60)), {V1: CODE}), {})
check("card: same row on a second real run gives the same idempotency key", calls[0][0][calls[0][0].index("--idempotency-key") + 1] == "postcard-alert:%s:no-enterer" % V1)
calls.clear()
go(FakePortal(rows((V1, "a.example", 50)), {V1: CODE}), {"a.example": accept})
check("card: 48h reason key when an enterer exists", len(calls) == 1 and calls[0][0][calls[0][0].index("--idempotency-key") + 1] == "postcard-alert:%s:48h" % V1)
calls.clear()
go(FakePortal(rows((V1, "nowhere.example", 60)), {V1: CODE}), {}, dry=True)
check("card: --dry makes no runner call", calls == [])

def boom(argv, **kw): raise OSError("cannot run " + CODE)
PS._card_runner = boom
res, text = go(FakePortal(rows((V1, "nowhere.example", 60)), {V1: CODE}), {})
check("card: failing runner prints CARD FAILED with the type only, run continues", "POSTCARD ALERT CARD FAILED: OSError" in text and res[0].get("alerted") and CODE not in text and "cannot run" not in text)
PS._card_runner = fake_runner

_real_run = PS.run
def _wired(**kw): return _real_run(portal=FakePortal(rows((V1, "nowhere.example", 60)), {V1: CODE}), now=NOW, **kw)
PS.run = _wired
_o, _e = io.StringIO(), io.StringIO()
with contextlib.redirect_stdout(_o), contextlib.redirect_stderr(_e):
    rc_real = PS.main([]); rc_dry = PS.main(["--dry"])
PS.run = _real_run
check("main: exit 1 and ALERT on stderr for a real run; exit 0 and no ALERT for --dry", rc_real == 1 and rc_dry == 0 and _e.getvalue().count("POSTCARD ALERT") == 1 and CODE not in _o.getvalue() + _e.getvalue())
check("ENTERERS stays empty (no Directory registered)", PS.ENTERERS == {})

# end of section 14: tripwire back, guard back on
PS._card_runner = _trip_runner
os.environ["CE_NO_CARDS"] = "1"
go(FakePortal(rows((V1, "nowhere.example", 60)), {V1: CODE}), {})
check("no test reaches the real card runner (whole file outside section 14)", leaked == [], leaked)
PS.subprocess.run = _REAL_SUBPROCESS_RUN

print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
