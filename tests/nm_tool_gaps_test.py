"""NM tool gaps (t_5b3b4a3f). Run: python tests/nm_tool_gaps_test.py (CI). Offline: placeholder identities, fake relay file, fake pages.
  G1 mail_scan --mailbox nm-relay --presence / --headers / --reset-link see n49 + techbehemoths mail (unlisted directories, matched by From domain / link host)
  G2 SCC unchanged: the default mailbox still returns nothing for those directories; the nm-relay flag does not leak into the next default run
  G3 recheck on an NM queue uses the NM identity (R1): passes its phone gate, refuses an SCC-phone canonical, refuses a mixed queue, records as NM
  G4 recheck on an SCC queue is unchanged (SCC identity, record as SCC)
"""
import os; os.environ["CE_DIRECTORIES_WRITE"] = "0"   # t_be2150cd: never write the prod Directory DB (tests/no_prod_directory_sink_test.py)
import tmp_scope  # noqa: F401
import contextlib, io, json, os, sys, tempfile, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CE_IDENTITY"] = os.path.join(HERE, "nm_r1_identity.json")
sys.path.insert(0, os.path.join(HERE, "..", "job"))
import os as _fo; _fo.environ["CE_PORTAL_ENV"] = _fo.path.join(_fo.path.dirname(_fo.path.abspath(__file__)), "no-such-portal.env")  # t_2ddc7067: fail closed, never the prod portal
import mail_scan as M
import recheck as R
import buildqueue as Q

def _no_net(*a, **k): raise AssertionError("network call attempted")
urllib.request.urlopen = _no_net

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f"  [{d}]" if d else ""), flush=True)

IDENT = json.load(open(os.path.join(HERE, "nm_r1_identity.json"), encoding="utf-8"))
RECENT = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
N49 = {"id": "a1", "from": "N49 <noreply@n49.com>", "subject": "N49 Password Reset", "received": RECENT,
       "links": ["https://www.n49.com/reset-password?token=abc123"], "codes": []}
TB = {"id": "b1", "from": "TechBehemoths <noreply@techbehemoths.com>", "subject": "Reset Password Notification", "received": RECENT,
      "links": ["https://techbehemoths.com/password/reset/zzz"], "codes": ["123456"]}
OTHER = {"id": "c1", "from": "Someone <hi@elsewhere.example>", "subject": "Hello", "received": RECENT, "links": [], "codes": []}

with tempfile.TemporaryDirectory() as td:
    rel = os.path.join(td, "relay.jsonl")
    open(rel, "w", encoding="utf-8").write("\n".join(json.dumps(x) for x in (N49, TB, OTHER)) + "\n")
    os.environ["NM_RELAY_FILE"] = rel

    def run(args):
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            rc = M.main(args)
        return rc, buf.getvalue()

    rc, txt = run(["--mailbox", "nm-relay", "--presence", "--directory", "n49.com", "--directory", "techbehemoths.com", "--directory", "absent.example", "--days", "5"])
    lines = txt.splitlines()
    check("G1 presence: n49.com sees its relay mail, reset + link present", rc == 0 and "mails from the Directory: 1" in lines[0] and "reset mail: yes" in lines[0] and "link present: yes" in lines[0], lines[0])
    check("G1 presence: techbehemoths.com sees its mail, code present", "mails from the Directory: 1" in lines[1] and "code present: yes" in lines[1], lines[1])
    check("G1 presence: a directory with no mail says 0 / no", "mails from the Directory: 0" in lines[2] and "reset mail: no" in lines[2], lines[2])
    check("G1 presence never prints the code or the link", "123456" not in txt and "abc123" not in txt)
    rc, txt = run(["--mailbox", "nm-relay", "--presence", "--headers", "--directory", "n49.com", "--days", "5"])
    check("G1 --headers lists the n49 mail", rc == 0 and "n49.com" in txt and "N49 Password Reset" in txt, txt[:120])
    rc, txt = run(["--mailbox", "nm-relay", "--reset-link", "--directory", "n49.com", "--days", "5"])
    check("G1 --reset-link finds the n49 reset", rc == 0 and "n49.com/reset-password" in txt, txt[:120])

    # G2: SCC (listings) behaviour is unchanged
    msgs = M.read_relay_messages(days=5)
    check("G2 SCC mode: _domain_of(n49.com) is None (flag off)", M._domain_of("n49.com") is None)
    check("G2 SCC mode: presence over the same messages finds nothing for n49.com", M.presence("n49.com", msgs)[0] == 0)
    check("G2 SCC mode: listed SCC directory unchanged", M._domain_of("bbb.org") == "bbb.org" and M._domain_of("cylex.us") == "cylex.us.com")
    check("G2 the flag does not outlive an nm-relay run", M._OPEN_DOMAINS is False)
    fake = lambda **k: msgs
    M.read_messages = fake
    fq = os.path.join(td, "queue.json"); open(fq, "w", encoding="utf-8").write(json.dumps({"fix_queue": [{"id": "fix-bbb", "directory": "bbb.org", "state": "submitted"}], "create_rows": []}))   # t_19510826: never the live queue (it now holds n49.com)
    rc, txt = run(["--presence", "--directory", "unmapped-example.invalid", "--days", "5", "--queue", fq])
    check("G2 default-mailbox run REFUSES an unmapped directory (t_2b13224d: unmapped, never a 0 count)", rc == 2 and "mails from the Directory" not in txt, txt[:100])
    del os.environ["NM_RELAY_FILE"]

# ---- recheck
TMP = tempfile.mkdtemp()
def row(rid, directory, state, **kw):
    r = {"id": rid, "directory": directory, "state": state, "mike_approval": None, "evidence_url": None, "history": []}
    r.update(kw); return r
def queue(canon, rows):
    p = os.path.join(TMP, "q.json"); json.dump({"canonical": canon, "fix_queue": rows}, open(p, "w")); return p
NM_CANON = {"name": "Birch Media", "address": "200 Sample Ave, Testville TN 39999", "phone": "(615) 555-0111"}
SCC_CANON = {"name": IDENT["BIZ"]["SCC"]["name"], "address": "100 Example Drive, Exampleton KY 40000", "phone": IDENT["BIZ"]["SCC"]["phones"][0]}
DAY = "2026-11-14"
def go(canon, rows, **kw):
    calls = []
    def record(*a, **k): calls.append(a); return {}
    p = queue(canon, rows); q = json.load(open(p))
    res = R.recheck(q, IDENT, plain=lambda u: R.Page(404, u, "", err="HTTP 404"), chrome=None, record=record, queue_path=p, today=DAY, write=True, use_chrome=False, **kw)
    return res, calls

nm_rows = [row("nm-n49", "n49.com", "submitted")]
try: res, calls = go(NM_CANON, nm_rows); err = None
except Exception as e: res, calls, err = [], [], e
check("G3 NM queue with the NM (R1) phone is accepted (no identity refusal)", err is None and [r["row"] for r in res] == ["nm-n49"], repr(err))
check("G3 a transition recorded for an NM row is recorded as NM, never SCC", calls and all(c[0] == "NM" for c in calls), str([c[:2] for c in calls]))
try: go(SCC_CANON, nm_rows); refused = False
except Q.QueueError: refused = True
check("G3 NM queue carrying the SCC phone is still refused", refused)
try: go(NM_CANON, nm_rows + [row("e1", "a.example", "submitted")]); refused = False
except Q.QueueError as e: refused = "mixes" in str(e)
check("G3 a mixed NM/SCC queue is refused", refused)
try: go({**NM_CANON, "phone": "(615) 555-9999"}, nm_rows); refused = False
except Q.QueueError: refused = True
check("G3 NM queue with a wrong phone is refused", refused)
check("G3 queue_biz: NM / SCC / empty", R.queue_biz({"fix_queue": nm_rows}) == "NM" and R.queue_biz({"fix_queue": [row("e1", "a.example", "queued")]}) == "SCC" and R.queue_biz({"fix_queue": []}) == "SCC")

scc_rows = [row("e1", "a.example", "submitted")]
try: res, calls = go(SCC_CANON, scc_rows); err = None
except Exception as e: res, calls, err = [], [], e
check("G4 SCC queue with the SCC phone is accepted", err is None and [r["row"] for r in res] == ["e1"], repr(err))
check("G4 SCC rows still record as SCC", calls and all(c[0] == "SCC" for c in calls), str([c[:2] for c in calls]))
try: go(NM_CANON, scc_rows); refused = False
except Q.QueueError: refused = True
check("G4 SCC queue carrying the NM phone is refused", refused)

# ---- round 2 (review): lookalike From, non-host directory, NM recheck never reads listings@
def _msg(frm, **kw):
    m = {"id": "x", "from": frm, "subject": "Password Reset", "received": RECENT, "links": [], "codes": ["424242"]}; m.update(kw); return m
def _relay_msgs(msgs):
    with tempfile.TemporaryDirectory() as t:
        pth = os.path.join(t, "r.jsonl"); open(pth, "w", encoding="utf-8").write("\n".join(json.dumps(x) for x in msgs) + "\n")
        return M.read_relay_messages(path=pth, days=5)
M._OPEN_DOMAINS = True
try:
    for label, frm in (("notn49.com", "N49 <noreply@notn49.com>"), ("n49.com.evil.io", "Support <noreply@n49.com.evil.io>"), ("display-name only", "N49 <noreply@evil.io>")):
        ms = _relay_msgs([_msg(frm)])
        check("G5 spoof %s: no presence" % label, M.presence("n49.com", ms)[0] == 0)
        check("G5 spoof %s: no reset code returned" % label, not M.find_reset("n49.com", ms))
    ms = _relay_msgs([_msg("N49 <noreply@mail.n49.com>")])
    check("G5 a subdomain of the directory still matches", M.presence("n49.com", ms)[0] == 1)
    for d, frm in (("designrush.com", "DesignRush <no-reply@designrush.co>"), ("goodfirms.co", "GoodFirms <hello@goodfirms.email>")):
        ms = _relay_msgs([_msg(frm)])
        check("G5 real alias %s still matches" % d, M.presence(d, ms)[0] == 1, str(M.presence(d, ms)))
    for d, frm in (("n49.com", "N49 <reset@n49.xyz>"), ("n49.com", "N49 <reset@n49.email>"), ("brownbook.net", "x <x@brownbook.top>"), ("techbehemoths.com", "x <x@techbehemoths.io>"),
                   ("n49.com", '"n49.com" <x@evil.io>'), ("n49.com", "noreply@n49.com <x@evil.io>"), ("designrush.com", "x <x@designrush.xyz>"), ("n49.com", "N49 <noreply@designrush.co>")):
        ms = _relay_msgs([_msg(frm)])
        check("G8 spoof %s from %s: no presence, no code" % (d, frm), M.presence(d, ms)[0] == 0 and not M.find_reset(d, ms))
    for d, frm in (("n49.com", "N49 <a@n49.com>"), ("n49.com", "N49 <a@mail.n49.com>"), ("designrush.com", "D <a@mail.designrush.co>")):
        check("G8 real %s from %s matches" % (d, frm), M.presence(d, _relay_msgs([_msg(frm)]))[0] == 1)
    check("G8 no brand-label logic left in mail_scan", "lab[-2]" not in open(M.__file__, encoding="utf-8").read())
    check("G6 _domain_of: bare host accepted", M._domain_of("n49.com") == "n49.com")
    check("G6 _domain_of: parenthesised/spaced string opens nothing", M._domain_of("yahoo.com (local.yahoo.com)") is None and M._domain_of("a b.com") is None and M._domain_of("x.com/path") is None)
    ms = _relay_msgs([_msg("Pal <someone@yahoo.com>")])
    check("G6 a person on yahoo.com is not 'yahoo.com (local.yahoo.com)' mail", M.presence("yahoo.com (local.yahoo.com)", ms)[0] == 0)
finally:
    M._OPEN_DOMAINS = False

# G7: an NM queue never reads SCC's listings@ mailbox
scc_hit = {"uid": 9, "from": "BBB <noreply@bbb.org>", "subject": "Your listing is now live", "date": RECENT, "body": "Approved. https://www.bbb.org/us/ky/exampleton/profile/scc-business/0000-1234 now live"}
reads = []
orig_rm = M.read_messages
M.read_messages = lambda *a, **k: (reads.append(1), [scc_hit])[1]
with tempfile.TemporaryDirectory() as t:
    os.environ["NM_RELAY_FILE"] = os.path.join(t, "none.jsonl")
    try:
        nm_bbb = [row("nm-bbb", "bbb.org", "submitted")]
        res, calls = go(NM_CANON, nm_bbb, mail=R.mail_scanner("NM", IDENT))
        check("G7 NM bbb.org row with no permalink: listings@ reader never called", not reads, str(reads))
        check("G7 NM row never gets SCC's approval URL", not any("0000-1234" in json.dumps(c, default=str) for c in calls) and not any(r.get("mail") for r in res), str(calls)[:200])
        res, calls = go(SCC_CANON, [row("e2", "bbb.org", "submitted")], mail=R.mail_scanner("SCC", IDENT))
        check("G7 SCC queue still reads listings@ (unchanged)", bool(reads))
    finally:
        del os.environ["NM_RELAY_FILE"]; M.read_messages = orig_rm

print("%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
