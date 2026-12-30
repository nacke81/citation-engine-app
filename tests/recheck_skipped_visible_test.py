"""recheck.py never hides a skipped row (t_4520feb9). Run: python tests/recheck_skipped_visible_test.py (CI). No network, no browser, no live queue: fakes and temp files only.

  G  golden: `--any-state --write` on a created-unlisted row prints `skipped`, the note, `0 rows read; 1 skipped`, zero fetch calls, queue bytes unchanged, exit code 0, one stderr line
  P  parity: the same row with a JSON-LD LocalBusiness telephone reads `match` in a dry run and goes live with full Proof under a plain `--write`; a second `--write` changes nothing
  M  a read row and a skipped row in one report: the summary splits them
  S  a NAMED terminal-skipped row (t_782528a0) prints as skipped, dry and --write, with and without --any-state; an unnamed sweep stays silent
"""
import tmp_scope  # noqa: F401
import os, sys, json, tempfile, io, urllib.request, contextlib
HERE = os.path.dirname(os.path.abspath(__file__))
# t_b0067fd2 F7: recheck reads pages through sitegate, which writes the site-guard ledger and logs/site-reads.jsonl and sleeps the real gap (60 s). Temp paths and a tiny gap, set before any import.
_FENCE = tempfile.mkdtemp(prefix="ce-sitegate-")
os.environ["CE_SITE_GUARD"] = os.path.join(_FENCE, "site-guard.json")
os.environ["CE_LOGS"] = os.path.join(_FENCE, "logs")
os.environ["CE_SITE_GAP"] = "0.01"
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_RUNS"] = tempfile.mkdtemp(prefix="ce-runs-")
os.environ["CE_ACTIVITIES_WRITE"] = "1"
os.environ["CE_DIRECTORIES_WRITE"] = "0"
JOB = os.path.join(HERE, "..", "job")
sys.path.insert(0, JOB); sys.path.insert(0, os.path.join(JOB, "playbooks"))
def _no_net(*a, **k): raise AssertionError("network call attempted")
urllib.request.urlopen = _no_net
import os as _fo; _fo.environ["CE_PORTAL_ENV"] = _fo.path.join(_fo.path.dirname(_fo.path.abspath(__file__)), "no-such-portal.env")  # fail closed, never the prod portal
import recheck as R, transitions as T

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f" [{d}]" if d else ""), flush=True)

IDENT = json.load(open(os.path.join(HERE, "test_identity.json"), encoding="utf-8"))
import businesses as B
NM = B.identity_of("NM")   # the test fixture's NM business (tests/test_identity.json): a live Proof must carry the row's OWN business phone
PHONE = "(%s) %s-%s" % (NM["phones"][0][:3], NM["phones"][0][3:6], NM["phones"][0][6:])
ADDR = "%s, %s %s %s" % (NM["street"], NM["city"], NM["st"], NM["zip"])
CANON = {"name": NM["name"], "address": ADDR, "phone": PHONE}
PAD = " Lorem ipsum dolor sit amet." * 12
TEXT = "Home\n%s\n%s\n%s, %s %s\n%s\n" % (NM["name"], NM["street"], NM["city"], NM["st"], NM["zip"], PAD)   # no phone in the visible text
LD = '<script type="application/ld+json">' + json.dumps({"@context": "http://schema.org", "@type": "LocalBusiness", "name": NM["name"], "telephone": PHONE}) + "</script>"
URL = "https://designrush.example/agency/alder-care"
QP = os.path.join(tempfile.mkdtemp(), "nm-fix-queue.json")   # the NM tenant lock names the file
def row(i, state, **kw): return dict({"id": i, "directory": "designrush.example", "state": state, "mike_approval": None, "history": [], "listing_url": URL}, **kw)
def write_q(rows): json.dump({"canonical": CANON, "fix_queue": rows}, open(QP, "w"))
def rows_by_id(): return {r["id"]: r for r in json.load(open(QP))["fix_queue"]}

class Sink:
    owner = "owner-x"
    def __init__(s): s.calls = []
    def call(s, method, path, body=None, prefer=None): s.calls.append((method, path, body)); return []
    def latest_snapshot(s, cid): return {"payload": {"directories": [], "totals": {}}}
    def upsert_snapshot(s, cid, day, payload): pass
SINK = Sink()
def real_record(*a, **k): return T.record_transition(*a, portal=SINK, directories=SINK, activities=SINK, activities_flag=True, verification=SINK, **k)

FETCH = []
def plain(url): FETCH.append(("plain", url)); return R.Page(200, url, TEXT, html="<html>%s%s</html>" % (LD, TEXT))
def chrome(url): FETCH.append(("chrome", url)); return R.Page(0, url, "", err="none")

def cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = R.main(argv, plain=plain, chrome=chrome)
    return rc, out.getvalue(), err.getvalue()

# ---- G golden ------------------------------------------------------------------------------------------------------------------------------------
write_q([row("nm-create-designrush", "created-unlisted")]); b = open(QP, "rb").read(); FETCH.clear(); SINK.calls.clear()
rc, out, err = cli(["--queue", QP, "--row", "nm-create-designrush", "--any-state", "--write", "--no-chrome", "--today", "2026-12-28"])
print("---- golden report (stdout) ----\n" + out + "---- golden stderr ----\n" + err + "----")
line = out.splitlines()[0]
check("G the report line says `skipped` in the verdict column, not a verdict", " skipped " in line + " " and line.startswith("nm-create-designrush") and "created-unlisted" in line, line)
check("G the report line carries the note (needs-human only, not read, nothing written)", "(--any-state --write promotes needs-human rows only; this row is created-unlisted: not read, nothing written)" in line, line)
check("G summary: `0 rows read; 1 skipped (not read); 0 to live; mode=WRITE`", "0 rows read; 1 skipped (not read); 0 to live; mode=WRITE" in out, out)
check("G zero fetch calls (plain and chrome)", FETCH == [], str(FETCH))
check("G stderr: one line saying to rerun without --any-state", err.count("\n") == 1 and "Rerun without --any-state" in err and "created-unlisted" in err, err)
check("G exit code unchanged (0), queue bytes unchanged, no sink call", rc == 0 and open(QP, "rb").read() == b and not SINK.calls, str(rc))

# a non-WAITING skipped row (live): still skipped in the report, no rerun hint (live rows are not recheck candidates by default)
write_q([row("nm-create-live", "live", evidence_url=URL)]); FETCH.clear()
rc, out, err = cli(["--queue", QP, "--row", "nm-create-live", "--any-state", "--write", "--no-chrome", "--today", "2026-12-28"])
check("G live row under --any-state --write: skipped, 0 read, no WAITING hint, no fetch", "skipped" in out and "0 rows read; 1 skipped" in out and "Rerun" not in err and not FETCH, out + err)

# ---- P parity: the same row reads match in a dry run and goes live under plain --write ----------------------------------------------------------
def recheck(write, any_state=False):
    SINK.calls.clear(); FETCH.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        return R.recheck(json.load(open(QP)), IDENT, plain=plain, chrome=None, record=real_record, db=SINK, queue_path=QP, today="2026-12-28", use_chrome=False, only={"nm-create-designrush"}, write=write, any_state=any_state)
write_q([row("nm-create-designrush", "created-unlisted")]); b = open(QP, "rb").read()
res = recheck(False)
check("P dry run: verdict match, would go live, queue bytes unchanged, no sink call", res[0]["verdict"] == "match" and res[0]["after"] == "live" and not res[0].get("skipped") and open(QP, "rb").read() == b and not SINK.calls, str(res[0]))
rep = R.format_report(res)
check("P a read row prints its verdict, never `skipped`", "match" in rep and "skipped" not in rep, rep)
res = recheck(True)
r = rows_by_id()["nm-create-designrush"]
pf = next((c[2][0] for c in SINK.calls if c[1].startswith("ce_directory_status") and c[2] and c[2][0].get("queue_state") == "live"), None)
check("P plain --write: row is live, history created-unlisted -> live", r["state"] == "live" and r["history"][-1]["from"] == "created-unlisted" and r["history"][-1]["to"] == "live", str(r))
check("P full Proof in the same status upsert (proof_url, nap, match True)", bool(pf) and not T.proof_problems(pf) and pf["proof_url"] == URL and pf["proof_nap_match"] is True, str(pf))
after = open(QP, "rb").read()
res2 = recheck(True)
check("P second --write changes nothing (queue bytes identical, no sink call, no fetch: live rows are not candidates)", open(QP, "rb").read() == after and not SINK.calls and not FETCH and res2 == [], str(res2))

# ---- M mixed report: one needs-human row read, one created-unlisted row skipped --------------------------------------------------------------------
write_q([row("nm-nh", "needs-human"), row("nm-cu", "created-unlisted")]); FETCH.clear()
rc, out, err = cli(["--queue", QP, "--row", "nm-nh", "--row", "nm-cu", "--any-state", "--no-chrome", "--today", "2026-12-28"])
check("M dry run reads both (no skip without --write): `2 rows read; 0 skipped (not read)`", "2 rows read; 0 skipped (not read); 2 to live; mode=dry run" in out, out)
write_q([row("nm-nh", "needs-human"), row("nm-cu", "created-unlisted")]); FETCH.clear(); SINK.calls.clear()
with contextlib.redirect_stdout(io.StringIO()):
    res = R.recheck(json.load(open(QP)), IDENT, plain=plain, chrome=None, record=real_record, db=SINK, queue_path=QP, today="2026-12-28", use_chrome=False, only={"nm-nh", "nm-cu"}, write=True, any_state=True)
rep = R.format_report(res)
check("M --write: needs-human row promoted, created-unlisted row skipped and untouched", rows_by_id()["nm-nh"]["state"] == "live" and rows_by_id()["nm-cu"]["state"] == "created-unlisted" and [r.get("skipped") for r in res] == [None, True], str([(r["row"], r.get("skipped")) for r in res]))
check("M report: the skipped row prints `skipped` + note, the read row prints `match`", any(l.startswith("nm-cu") and "skipped" in l and "(--any-state --write promotes" in l for l in rep.splitlines()) and any(l.startswith("nm-nh") and "match" in l for l in rep.splitlines()), rep)

# ---- S named terminal-skipped row (t_782528a0): `--row X` surfaces it as skipped; never read, never written ---------------------------------------------
SK_LINE = "nm-sk  skipped -> skipped  skipped  (terminal skipped state: not read, nothing written)"
def sk_run(extra, mate=False):
    write_q([row("nm-sk", "skipped")] + ([row("nm-nh", "needs-human")] if mate else [])); bq = open(QP, "rb").read(); FETCH.clear(); SINK.calls.clear()
    rc, out, err = cli(["--queue", QP, "--row", "nm-sk"] + extra + ["--no-chrome", "--today", "2026-12-28"])
    return rc, out, err, bq
for label, extra in (("dry", []), ("dry --any-state", ["--any-state"]), ("--write", ["--write"]), ("--any-state --write", ["--any-state", "--write"])):
    rc, out, err, bq = sk_run(extra)
    ls = out.splitlines()
    check("S %s: the named skipped row prints its line, verdict `skipped`" % label, len(ls) >= 1 and ls[0].split() == SK_LINE.split() and ls[0].split()[3] == "skipped", out)
    check("S %s: summary `0 rows read; 1 skipped (not read)`" % label, "0 rows read; 1 skipped (not read); 0 to live" in out, out)
    check("S %s: output only: fetch=0, sink=0, queue bytes identical, exit 0, no stderr hint" % label, not FETCH and not SINK.calls and open(QP, "rb").read() == bq and rc == 0 and err == "", "%s %s %r" % (FETCH, SINK.calls, err))
write_q([row("nm-sk", "skipped"), row("nm-nh", "needs-human")]); FETCH.clear()
rc, out, err = cli(["--queue", QP, "--row", "nm-sk", "--row", "nm-nh", "--any-state", "--no-chrome", "--today", "2026-12-28"])
check("S mixed named run: `1 rows read; 1 skipped (not read)`, skipped line printed, the needs-human row is read", "1 rows read; 1 skipped (not read)" in out and any(l.startswith("nm-sk") and l.split()[3] == "skipped" for l in out.splitlines()) and any(l.startswith("nm-nh") and "match" in l for l in out.splitlines()), out)
# control: an UNNAMED sweep still skips terminal rows silently
write_q([row("nm-sk", "skipped"), row("nm-nh", "needs-human")]); FETCH.clear(); SINK.calls.clear(); bq = open(QP, "rb").read()
rc, out, err = cli(["--queue", QP, "--no-chrome", "--today", "2026-12-28"])
check("S control: an unnamed sweep prints no line for the skipped row, counts none", "nm-sk" not in out and "skipped" not in out.replace("skipped (not read)", "") and "0 skipped (not read)" in out, out)
# a --row naming an id that does not exist still prints nothing (read + skipped = named rows that EXIST)
write_q([row("nm-sk", "skipped")]); rc, out, err = cli(["--queue", QP, "--row", "nm-nope", "--no-chrome", "--today", "2026-12-28"])
check("S a named id that does not exist: no line, `0 rows read; 0 skipped`", "nm-nope" not in out and "0 rows read; 0 skipped (not read)" in out, out)

print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
