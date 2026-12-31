"""Due-rows reader and card step (t_941fd06c). No network, no real card, no live queue. Run: python tests/due_rows_test.py  (CI). Exit 1 on any failure."""
import tmp_scope  # noqa: F401
import os, sys, io, json, re, tempfile, contextlib, copy, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
FENCE = tempfile.mkdtemp()   # every path the step reads or writes is fenced BEFORE the first import
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_RUNS"] = tempfile.mkdtemp()
os.environ["CE_NM_QUEUE"] = os.path.join(FENCE, "no-such-nm-queue.json")
os.environ["CE_QUEUE"] = os.path.join(FENCE, "no-such-queue.json")
os.environ["CE_LOGS"] = os.path.join(FENCE, "logs")
os.environ["CE_DIRECTORIES_WRITE"] = "0"; os.environ["CE_ACTIVITIES_WRITE"] = "0"   # the Directory sink is off before any job import
os.environ["CE_PORTAL_ENV"] = os.path.join(FENCE, "no-such-portal.env")   # fail closed, never the prod portal
os.environ.pop("CE_NO_CARDS", None)
sys.path.insert(0, os.path.join(HERE, "..", "job"))
import due_rows as DR
import businesses as BZ
import subprocess

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ((" [%s]" % d) if d else ""), flush=True)

# a tripwire: nothing in this file may reach the real hermes CLI
leaked = []
_REAL_RUN = subprocess.run
def _trip(argv, *a, **kw): leaked.append(list(argv) if isinstance(argv, (list, tuple)) else [str(argv)]); raise AssertionError("real subprocess.run reached")
subprocess.run = _trip
DR._card_runner = None

TODAY = "2026-12-30"
def row(i, state="needs-human", due=None, note="a note", rc=None, d=None, ev=None, hist=None):
    r = {"id": i, "directory": d or (i.split("-")[-1] + ".example"), "state": state,
         "history": hist if hist is not None else [{"at": "2026-11-01", "from": "queued", "to": state, "note": "first"}, {"at": "2026-11-02", "from": state, "to": state, "note": note, "reason_code": rc} if rc else {"at": "2026-11-02", "from": state, "to": state, "note": note}]}
    if due is not None: r["recheck_due"] = due
    if ev: r["evidence_url"] = ev
    return r
STOPPED = [{"wall": "hard-block", "try": n, "at": "2026-12-%02d" % n, "note": "blocked"} for n in (1, 2, 3)]
def ids(l): return [i["id"] for i in l]

Q = {"fix_queue": [
    row("r-today", due=TODAY, rc="nap", ev="https://x.example/p"),
    row("r-earlier", due="2026-12-14", note="the rule for the date: look at /listings"),
    row("r-tomorrow", due="2026-12-31"),
    row("r-nodate"),
    row("r-bad", due="12/30/2026"),
    row("r-stopped", due="2026-12-01", hist=STOPPED),
    row("r-stopped-nodate", hist=STOPPED),
    row("r-waiting", state="submitted", due="2026-11-01"),
    row("r-live", state="live", due="2026-11-01"),
]}
due, und = DR.due_rows("XX", Q, TODAY)
check("A1 due today and earlier, malformed first then oldest first", ids(due) == ["r-bad", "r-earlier", "r-today"], ids(due))
check("A2 due tomorrow is not listed", "r-tomorrow" not in ids(due) + ids(und))
check("A3 a row with no date is in the undated list only", ids(und) == ["r-nodate"] and "r-nodate" not in ids(due), ids(und))
check("A4 a malformed date counts as due and is named", [i["malformed"] for i in due] == [True, False, False])
check("A5 a STOPPED row is in neither list (dated and undated)", not {"r-stopped", "r-stopped-nodate"} & set(ids(due) + ids(und)))
check("A6 a WAITING-state row with a past date is not listed (batch recheck owns it)", not {"r-waiting", "r-live"} & set(ids(due) + ids(und)))
check("A7 empty queue gives two empty lists", DR.due_rows("XX", {}, TODAY) == ([], []) and DR.due_rows("XX", {"fix_queue": []}, TODAY) == ([], []) and DR.due_rows("XX", None, TODAY) == ([], []))
check("A8 near-miss dates are malformed, not skipped (2026-13-45, 2026-1-5, ' 2026-12-01', int)",
      all(DR.due_rows("XX", {"fix_queue": [row("r-x", due=v)]}, TODAY)[0] and DR.due_rows("XX", {"fix_queue": [row("r-x", due=v)]}, TODAY)[0][0]["malformed"] for v in ("2026-13-45", "2026-1-5", " 2026-12-01", 20261201)))
check("A9 an empty-string date is undated", ids(DR.due_rows("XX", {"fix_queue": [row("r-e", due="")]}, TODAY)[1]) == ["r-e"])
cq = {"create_queue": {"rows": [row("c-due", due="2026-12-20")]}, "create_rows": [row("c2-due", due="2026-12-21")], "fix_queue": []}
check("A10 rows in create_queue.rows and create_rows are read too", ids(DR.due_rows("XX", cq, TODAY)[0]) == ["c-due", "c2-due"])
snap = copy.deepcopy(Q)
DR.due_rows("XX", Q, TODAY)
check("A11 the reader does not change the queue", Q == snap)
it = {i["id"]: i for i in due}
check("A12 each row carries reason code, evidence URL and the LAST note in full", it["r-today"]["reason_code"] == "nap" and it["r-today"]["evidence_url"] == "https://x.example/p" and it["r-earlier"]["note"] == "the rule for the date: look at /listings")
long_note = "x" * 3000 + " END"
check("A13 the last note is not cut", DR.due_rows("XX", {"fix_queue": [row("r-l", due=TODAY, note=long_note)]}, TODAY)[0][0]["note"] == long_note)

# ---- key
K = lambda d: DR.digest_key("XX", d)
d1, _ = DR.due_rows("XX", Q, "2026-12-30")
d2, _ = DR.due_rows("XX", Q, "2027-01-02")   # same rows, two days later (r-tomorrow now due: use a queue without it)
Q2 = copy.deepcopy(Q); Q2["fix_queue"] = [r for r in Q2["fix_queue"] if r["id"] != "r-tomorrow"]
a, _ = DR.due_rows("XX", Q2, "2026-12-30"); b, _ = DR.due_rows("XX", Q2, "2027-01-02")
check("K1 the same set of due rows on two different days gives one key", K(a) == K(b) and re.fullmatch(r"due-rows:XX:[0-9a-f]{12}", K(a)), K(a))
Q3 = copy.deepcopy(Q2); Q3["fix_queue"].append(row("r-new", due="2026-12-29"))
check("K2 adding a due row changes the key", K(DR.due_rows("XX", Q3, TODAY)[0]) != K(a))
Q4 = copy.deepcopy(Q2)
for r in Q4["fix_queue"]:
    if r["id"] == "r-earlier": r["recheck_due"] = "2026-12-29"
check("K3 re-dating a due row (still due) changes the key", K(DR.due_rows("XX", Q4, TODAY)[0]) != K(a))
Q5 = copy.deepcopy(Q2); Q5["fix_queue"].reverse()
check("K4 row order in the queue does not change the key", K(DR.due_rows("XX", Q5, TODAY)[0]) == K(a))
Q6 = copy.deepcopy(Q2)
for r in Q6["fix_queue"]:
    if r["id"] == "r-earlier": r["recheck_due"] = "2027-02-01"
check("K5 a row re-dated into the future leaves the set: smaller set, new key", K(DR.due_rows("XX", Q6, TODAY)[0]) != K(a) and "r-earlier" not in ids(DR.due_rows("XX", Q6, TODAY)[0]))
check("K6 the key is the documented digest", K(a) == "due-rows:XX:" + hashlib.sha256(json.dumps(sorted([i["id"], i["recheck_due"]] for i in a), ensure_ascii=True).encode()).hexdigest()[:12])   # t_b7f9a80f: JSON digest, not an id|date join
check("K7 the key differs per business", DR.digest_key("XX", a) != DR.digest_key("YY", a))

# ---- argv, title, body
cfg = {"assignee": "someone", "title_prefix": "PAUSED (X): "}
argv = DR.card_argv("XX", a, TODAY, cfg, exe="hermes")
check("C1 argv: board citations, assignee from config, idempotency key, list argv", argv[:2] == ["hermes", "-p"] and argv[argv.index("--board") + 1] == "citations" and argv[argv.index("--assignee") + 1] == "someone" and argv[argv.index("--idempotency-key") + 1] == K(a) and "create" in argv)
check("C2 title: prefix, code, today, count", argv[argv.index("create") + 1] == "PAUSED (X): XX due rows 2026-12-30: %d parked rows are due for a recheck" % len(a), argv[argv.index("create") + 1])
body = argv[argv.index("--body") + 1]
check("C3 body: every row id, due date, reason code, evidence URL and note", all(i["id"] in body for i in a) and "2026-12-14" in body and "reason code nap" in body and "https://x.example/p" in body and "the rule for the date: look at /listings" in body)
check("C4 body: the fixed rules block, all lines", all(l.replace("{REVIEWER}", DR.REVIEWER) in body for l in DR.RULES) and "{REVIEWER}" not in body)
check("C5 body: the malformed date is named", "MALFORMED" in body)
em = row("r-mail", due=TODAY, note="signed up as listings@example.org and called +1 (555) 010-0100\u202e")
eb = DR.card_body("XX", DR.due_rows("XX", {"fix_queue": [em]}, TODAY)[0])
check("C6 no email address in the body; the phone the note holds stays; no bidi control", "@" not in eb.split("Rules for this card")[0] and "[email removed]" in eb and "+1 (555) 010-0100" in eb and "\u202e" not in eb)
doc = open(os.path.join(HERE, "..", "docs", "due-rows-card.md"), encoding="utf-8").read()
blk = doc.split("RULES-BEGIN\n")[1].split("RULES-END")[0].strip().split("\n") if "RULES-BEGIN\n" in doc.replace("\r\n", "\n") else []
doc = doc.replace("\r\n", "\n"); blk = doc.split("RULES-BEGIN\n")[1].split("RULES-END")[0].strip().split("\n")
check("C7 docs/due-rows-card.md rules block equals due_rows.RULES", blk == list(DR.RULES), str(blk))
check("C8 no em dash in the docs page or the module", "\u2014" not in doc and "\u2014" not in open(DR.__file__, encoding="utf-8").read())

# ---- filing with a fake runner
calls = []
def fake(argv, **kw): calls.append((list(argv), kw))
lines = []
log = lambda s: lines.append(s)
files = {}
def loader_of(q):
    return lambda code: (copy.deepcopy(q), None)
res1 = DR.step(today="2026-12-30", runner=fake, log=log, codes=["NM"], loader=loader_of(Q2))
res2 = DR.step(today="2026-12-30", runner=fake, log=log, codes=["NM"], loader=loader_of(Q2))
key = lambda c: c[0][c[0].index("--idempotency-key") + 1]
check("F1 two runs on one day give the same idempotency key", len(calls) == 2 and key(calls[0]) == key(calls[1]))
res3 = DR.step(today="2027-01-02", runner=fake, log=log, codes=["NM"], loader=loader_of(Q2))
check("F2 a run on a later day over the same rows gives the same key", key(calls[2]) == key(calls[0]))
check("F3 step returns counts", res1["NM"]["due"] == 3 and res1["NM"]["filed"] is True and res1["NM"]["undated"] == 1, str(res1))
calls.clear(); os.environ["CE_NO_CARDS"] = "1"
DR.step(today=TODAY, runner=fake, log=log, codes=["NM"], loader=loader_of(Q2))
check("F4 CE_NO_CARDS=1 gives no runner call", calls == [])
del os.environ["CE_NO_CARDS"]
def boom(argv, **kw): raise OSError("cannot run hermes")
lines.clear()
r = DR.step(today=TODAY, runner=boom, log=log, codes=["NM"], loader=loader_of(Q2))
check("F5 a runner that raises does not fail the host run: one log line, type only", r["NM"]["filed"] is False and sum("FAILED: OSError" in l for l in lines) == 1 and not any("cannot run" in l for l in lines), str(lines))
def boom2(argv, **kw): raise KeyError("x")
DR.step(today=TODAY, runner=boom2, log=log, codes=["NM"], loader=loader_of(Q2))
def bad_loader(code): raise RuntimeError("loader blew up")
lines.clear()
r = DR.step(today=TODAY, runner=fake, log=log, codes=["NM", "SCC"], loader=bad_loader)
check("F6 a loader that raises is one log line per business, step returns", len(lines) == 2 and all("FAILED: RuntimeError" in l for l in lines), str(lines))
calls.clear(); lines.clear()
r = DR.step(today=TODAY, runner=fake, log=log, codes=["NM"], loader=loader_of({"fix_queue": [row("r-future", due="2027-02-01")]}))
check("F7 nothing due: no card, one log line", calls == [] and len(lines) == 1 and "nothing due" in lines[0], str(lines))
calls.clear(); lines.clear()
r = DR.step(today=TODAY, runner=fake, log=log, codes=["NM"], loader=loader_of({}))
check("F8 an empty queue files no card", calls == [] and r["NM"]["due"] == 0)

# ---- missing and broken queue files (real loader, fenced paths)
calls.clear(); lines.clear()
r = DR.step(today=TODAY, runner=fake, log=log, codes=["NM", "SCC"])
check("M1 a missing queue file: no card, one log line per business", calls == [] and len(lines) == 2 and all("queue file missing" in l for l in lines), str(lines))
badq = os.path.join(FENCE, "bad.json"); open(badq, "w").write("{not json")
os.environ["CE_NM_QUEUE"] = badq
calls.clear(); lines.clear()
DR.step(today=TODAY, runner=fake, log=log, codes=["NM"])
check("M2 an unreadable queue file: no card, one log line, never an empty-queue pass", calls == [] and len(lines) == 1 and "unreadable" in lines[0], str(lines))
goodq = os.path.join(FENCE, "good.json"); json.dump(Q2, open(goodq, "w"))
os.environ["CE_NM_QUEUE"] = goodq
before = open(goodq, "rb").read(); calls.clear()
DR.step(today=TODAY, runner=fake, log=log, codes=["NM"])
check("M3 the real loader reads the file from the business's queue path, files one card, and does not write the queue", len(calls) == 1 and open(goodq, "rb").read() == before)

# ---- config routing
def cfg_of(code): return BZ.get(code).get("due_rows_card")
calls.clear()
DR.step(today=TODAY, runner=fake, log=log, codes=["NM"], loader=loader_of(Q2))
nm_argv = calls[0][0]
check("G1 NM routes to citation-submitter, no prefix", nm_argv[nm_argv.index("--assignee") + 1] == "citation-submitter" and nm_argv[nm_argv.index("create") + 1].startswith("NM due rows "), str(nm_argv[nm_argv.index("create") + 1]))
calls.clear()
DR.step(today=TODAY, runner=fake, log=log, codes=["SCC"], loader=loader_of(Q2))
scc_argv = calls[0][0]
check("G1b NM argv has no --initial-status and no pause line", "--initial-status" not in nm_argv and "Created blocked" not in nm_argv[nm_argv.index("--body") + 1])
check("G6 the live SCC config routes to citation-submitter, empty prefix, no --initial-status", scc_argv[scc_argv.index("--assignee") + 1] == "citation-submitter" and scc_argv[scc_argv.index("create") + 1].startswith("SCC due rows ") and "--initial-status" not in scc_argv and "initial_status" not in cfg_of("SCC") and cfg_of("SCC")["title_prefix"] == "", str(scc_argv[scc_argv.index("create") + 1]))
bcfg = {"assignee": "citation-submitter", "title_prefix": "", "initial_status": "blocked"}
bargv = DR.card_argv("QQ", a, TODAY, bcfg, exe="hermes")
bbody = bargv[bargv.index("--body") + 1]
check("G2 a fixture business with initial_status blocked: --initial-status blocked in argv, pause line with the fixture name first in the body", "--initial-status" in bargv and bargv[bargv.index("--initial-status") + 1] == "blocked" and bbody.splitlines()[0] == "Created blocked: QQ delivery is paused. Nate rules on each row; no worker runs this card until then.", bbody.splitlines()[0])
check("G2b the blocked card still has the key, rows and rules", bargv[bargv.index("--idempotency-key") + 1] == DR.digest_key("QQ", a) and all(l.replace("{REVIEWER}", DR.REVIEWER) in bbody for l in DR.RULES))
rr = dict(BZ.get("NM")); rr["due_rows_card"] = bcfg
try: BZ.validate_intake(rr); ok5 = True
except BZ.BusinessError: ok5 = False
check("G5b intake accepts initial_status blocked", ok5)
check("G3 NM and SCC keys differ for the same rows", key(calls[0]) != key([nm_argv]))
# a business with no key
extra = tempfile.mkdtemp()
rec = dict(BZ.get("NM")); rec.update(code="ZZ", queue={"file": "zz-queue.json", "row_prefix": "zz-"}, default=False); rec.pop("due_rows_card", None); rec["browser_port"] = 9399
for k in ("nm_only",): rec.pop(k, None)
json.dump(rec, open(os.path.join(extra, "zz.json"), "w"))
os.environ["CE_BUSINESSES_EXTRA"] = extra
calls.clear(); lines.clear()
r = DR.step(today=TODAY, runner=fake, log=log, codes=["ZZ"], loader=loader_of(Q2))
check("G4 a business with no due_rows_card files nothing and logs one line", calls == [] and len(lines) == 1 and "no due_rows_card" in lines[0] and r["ZZ"]["filed"] is False, str(lines))
del os.environ["CE_BUSINESSES_EXTRA"]
for bad in ({"assignee": ""}, {"assignee": "Has Space"}, {"title_prefix": "x"}, "string", {"assignee": 5}, {"assignee": "x", "initial_status": "ready"}, {"assignee": "x", "initial_status": ""}, {"assignee": "x", "initial_status": True}):
    rr = dict(BZ.get("NM")); rr["due_rows_card"] = bad
    try: BZ.validate_intake(rr); refused = False
    except BZ.BusinessError: refused = True
    check("G5 intake refuses a bad due_rows_card %r" % (bad,), refused)

# ---- undated report
calls.clear(); lines.clear()
DR.step(today=TODAY, runner=fake, log=log, codes=["NM"], loader=loader_of(Q2), report=True, out_dir=FENCE)
rp = os.path.join(FENCE, DR.REPORT_FILE)
rep = json.load(open(rp))
check("U1 report=True prints the undated list and writes the JSON file", any("r-nodate" in l and "report, not an order" in l for l in lines) and rep["businesses"]["NM"]["undated"] == [{"id": "r-nodate", "directory": "nodate.example"}] and rep["as_of"] == TODAY, str(rep))
check("U2 the undated list files no card by itself (one card, for the due rows)", len(calls) == 1 and "r-nodate" not in calls[0][0][calls[0][0].index("--body") + 1])
os.remove(rp); lines.clear()
DR.step(today=TODAY, runner=fake, log=log, codes=["NM"], loader=loader_of(Q2), report=False, out_dir=FENCE)
check("U3 report=False (the postcards run) writes no report file and prints no undated line", not os.path.exists(rp) and not any("no recheck_due" in l for l in lines))
calls.clear()
DR.step(today=TODAY, runner=fake, log=log, codes=["NM"], loader=loader_of({"fix_queue": [row("r-nodate-only")]}), report=True, out_dir=FENCE)
check("U4 only undated rows: no card", calls == [])

# ---- wiring
import postcard_step as PS
import run as R
src_ps = open(PS.__file__, encoding="utf-8").read(); src_run = open(R.__file__, encoding="utf-8").read()
seen = []
real_step = DR.step
DR.step = lambda **kw: seen.append(kw) or {}
_o = io.StringIO()
PS._card_runner = None
_run0 = PS.run; PS.run = lambda **kw: []
with contextlib.redirect_stdout(_o): rc = PS.main([]); rc_dry = PS.main(["--dry"])
PS.run = _run0
check("W1 the postcards run calls the step with cards on, report off, and not on --dry", len(seen) == 1 and seen[0] == {"cards": True} and rc == 0 and rc_dry == 0, str(seen))
def _raise(**kw): raise RuntimeError("step blew up")
DR.step = _raise
_e = io.StringIO(); PS.run = lambda **kw: []
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_e): rc = PS.main([])
PS.run = _run0
check("W2 a step that raises does not fail the postcards run (exit 0, one stderr line)", rc == 0 and _e.getvalue().count("DUE ROWS step FAILED: RuntimeError") == 1, _e.getvalue())
seen.clear(); DR.step = lambda **kw: seen.append(kw) or {}
check("W3 the weekly run's due_rows_step calls the step with cards and report on", R.due_rows_step() is True and seen == [{"cards": True, "report": True}], str(seen))
DR.step = _raise
_e = io.StringIO()
with contextlib.redirect_stderr(_e): w = R.due_rows_step()
check("W4 a failing step never fails the weekly run", w is False and "DUE ROWS FAILED: RuntimeError" in _e.getvalue())
DR.step = real_step
check("W5 run.main calls due_rows_step after postcard_step", re.search(r"\n    postcard_step\(\).*\n    due_rows_step\(\)", src_run) is not None)
check("W6 no new scheduled task, cron or schedule is created by this module", not re.search(r"schtasks|cron|Register-ScheduledTask|apscheduler", open(DR.__file__, encoding="utf-8").read(), re.I))
check("W7 the module opens no Directory, mailbox, portal or queue-write path", not re.search(r"urllib|requests|imaplib|smtplib|playwright|import portal|json\.dump\(.*queue|save_queue|T\.save|open\([^)]*[\"']w", open(DR.__file__, encoding="utf-8").read().replace('open(tmp, "w", encoding="utf-8")', "")), "")

check("Z no test reached the real subprocess runner", leaked == [], str(leaked))
subprocess.run = _REAL_RUN
print("\n%d/%d checks passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
