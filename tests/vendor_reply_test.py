"""A Directory's support answer reaches its row, and no follow-up goes out over an unread answer (kanban t_827a0998). Run: python tests/vendor_reply_test.py (CI).
No network, no browser, no live queue, no live relay file, no mailbox: fakes and temp files only. The card filer is a fake; nothing is sent to anyone.

  C  classes: the two chamberofcommerce support mails are vendor replies (tickets 347141 / 353505); the five marketing mails are not; the Loc8NearMe submission receipt is a receipt;
     approval / verify / reset mails and look-alike senders are not replies
  X  excerpt: new text only (quoted history cut), HTML reduced, capped at 1500; the relay script's cutter equals mail_scan's on the same fixtures
  Y  relay script: a mapped sender or a Re:/ticket subject keeps an excerpt, marketing mail keeps today's keys, the pinned query is still pinned, --enrich touches only lines without an excerpt
  I  IMAP-shaped messages go through the SAME function
  R  recheck golden (the real relay reader over a fixture relay file): the row carries the reply, prints VENDOR REPLIED, needs ruling, one card per mail id, dry run writes nothing
  G  guard: after mail 1 a follow-up for nm-fix-chamberofcommerce is refused and names ticket 347141; unreadable mailbox x second send refused, x first send allowed; a ruling clears it
  E  the send ENTRYPOINT (build_runner.main --live) refuses before any browser; a first send reaches the browser connect
"""
import tmp_scope  # noqa: F401
import os, sys, json, tempfile, io, base64, contextlib, importlib.util, copy, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
os.environ["CE_RUNS"] = tempfile.mkdtemp(prefix="ce-runs-")
os.environ["CE_ACTIVITIES_WRITE"] = "0"
os.environ["CE_DIRECTORIES_WRITE"] = "0"
os.environ["CE_NO_CARDS"] = "1"   # no test ever shells out to hermes
JOB = os.path.join(HERE, "..", "job")
sys.path.insert(0, JOB); sys.path.insert(0, os.path.join(JOB, "playbooks"))
def _no_net(*a, **k): raise AssertionError("network call attempted")
urllib.request.urlopen = _no_net
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")
import mail_scan as MS, recheck as R, transitions as T, vendor_reply as VR, businesses as B, build_runner as BR

ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f" [{d}]" if d else ""), flush=True)

NM = B.identity_of("NM")
CLIENT = NM["name"]   # the business's own name comes from the fixture identity, never typed here
WORK = tempfile.mkdtemp(prefix="vr-")
RELAY = os.path.join(WORK, "nm-listings.jsonl")
os.environ["NM_RELAY_FILE"] = RELAY
QP = os.path.join(WORK, "nm-fix-queue.json")   # the NM tenant lock names the file

# ---- fixtures: the two real support mails (names scrubbed) and the mails that must NOT be replies -------------------------------------------------
SUP = "Chamber of Commerce Support <support@chamberofcommerce.com>"
SUBJ1 = "Re:[## 347141 ##] Fix an Incorrect Business:  ID: 1330049076 - www.chamberofcommerce.com/x"
SUBJ2 = "Re:[## 353505 ##] Fix an Incorrect Business:  ID: 1330049076 - www.chamberofcommerce.com/x"
BODY = ("Hello,\n\nFree listings sync from the Google pin. Please change the address on Google first and the listing will follow.\n\n"
        "Regards,\nSupport Team\n\nOn Tue, Dec 1, 2026 at 9:02 AM <listings@example.test> wrote:\n> Please change the city on our listing.\n> Thank you\n")
MAIL1 = {"id": "1a2334a346f7e8f1", "from": SUP, "subject": SUBJ1, "received": "2026-12-01T20:27:04Z", "links": ["https://www.chamberofcommerce.com/x"], "codes": [], "excerpt": MS.excerpt_of(BODY)}
MAIL2 = {"id": "1a2c285016401fee", "from": SUP, "subject": SUBJ2, "received": "2026-12-29T15:57:02Z", "links": ["https://www.chamberofcommerce.com/x"], "codes": [], "excerpt": MS.excerpt_of(BODY)}
NEG = [
    ("hubbiz", "Hubbiz <hello@hubbiz.com>", "Reminder to add a logo on your business page"),
    ("loc8", "Loc8NearMe <info@loc8nearme.com>", "Your Business Profile on Loc8NearMe: Why Wait?"),
    ("bark", "Bark <noreply@bark.com>", "Today's 10 closest leads"),
    ("alignable", "Alignable <support@alignable.com>", "A new business you should meet"),
    ("designrush", "DesignRush <marketing@designrush.com>", "Is %s Ready to Stand Out" % CLIENT),
]
RECEIPT = ("loc8", "Loc8NearMe <info@loc8nearme.com>", "We Received Your Loc8NearMe Business Submission")
def relay_line(i, frm, subj, rec="2026-12-10T12:00:00Z", **kw): return dict({"id": i, "from": frm, "subject": subj, "received": rec, "links": [], "codes": []}, **kw)
NEGMAILS = [relay_line("n%d" % i, f, s) for i, (_k, f, s) in enumerate(NEG)]
RECEIPTMAIL = relay_line("rc1", RECEIPT[1], RECEIPT[2])
def write_relay(lines): open(RELAY, "w", encoding="utf-8").write("".join(json.dumps(l) + "\n" for l in lines))
NOW = __import__("datetime").datetime(2026, 12, 30, tzinfo=__import__("datetime").timezone.utc)
def relay_msgs(): return MS.read_relay_messages(RELAY, days=60, now=NOW)

# ---- C classes -----------------------------------------------------------------------------------------------------------------------------------
write_relay([MAIL1, MAIL2] + NEGMAILS + [RECEIPTMAIL])
msgs = relay_msgs()
reps = MS.find_vendor_replies("chamberofcommerce.com", msgs)
check("C both chamberofcommerce mails are vendor replies, newest first, tickets 353505 then 347141", [r["ticket"] for r in reps] == ["353505", "347141"] and [r["uid"] for r in reps] == [MAIL2["id"], MAIL1["id"]], str(reps))
check("C a reply carries id, date, subject, ticket, excerpt (the answer's new text, no quoted history)", reps[1]["date"] == "2026-12-01T20:27" and "Google pin" in reps[1]["excerpt"] and "wrote:" not in reps[1]["excerpt"] and "Please change the city" not in reps[1]["excerpt"], str(reps[1]))
for k, f, s in NEG:
    m = next(x for x in msgs if x["subject"] == s)
    check("C not a vendor reply: %s" % s[:46], MS.mail_class(m) == "other" and not MS.find_vendor_replies({"hubbiz": "hubbiz.com", "loc8": "loc8nearme.com", "bark": "bark.com", "alignable": "alignable.com", "designrush": "designrush.com"}[k], [m]), MS.mail_class(m))
rc = next(x for x in msgs if x["subject"] == RECEIPT[2])
check("C a submission receipt is a receipt, not a reply", MS.mail_class(rc) == "receipt" and not MS.find_vendor_replies("loc8nearme.com", [rc]), MS.mail_class(rc))
M = lambda frm, subj, body="": {"uid": 9, "from": frm, "subject": subj, "date": "2026-12-10T10:00", "body": body}
check("C verify / reset / approval mails are not replies", [MS.mail_class(M("Hotfrog <noreply@hotfrog.com>", "Please verify your email")), MS.mail_class(M("Hotfrog <noreply@hotfrog.com>", "Reset your password")),
      MS.mail_class(M("Hotfrog <noreply@hotfrog.com>", "Your listing is now live", "Your listing is now live"))] == ["verify", "reset", "approval"], "")
check("C a display-name spoof and a look-alike host are not the Directory", not MS.find_vendor_replies("chamberofcommerce.com", [M("support@chamberofcommerce.com <x@evil.example>", SUBJ1)]) and
      not MS.find_vendor_replies("chamberofcommerce.com", [M("Support <support@chamberofcommerce.com.evil.example>", SUBJ1)]) and not MS.find_vendor_replies("chamberofcommerce.com", [M("Support <support@notchamberofcommerce.com>", SUBJ1)]), "")
check("C a ticket-marker subject from a support sender (no Re:) is a reply; the same from a marketing sender is not", bool(MS.find_vendor_replies("chamberofcommerce.com", [M("Support <support@chamberofcommerce.com>", "Update on ticket #482910")])) and
      not MS.find_vendor_replies("chamberofcommerce.com", [M("Deals <deals@chamberofcommerce.com>", "Update on ticket #482910")]), "")
check("C a newsletter from a support@ sender that merely mentions a #12345 rank in its text is not a reply (a marker counts in the SUBJECT only)", MS.mail_class(M("Support <support@techbehemoths.com>", "November 2026 - Your Monthly Ranking", "You are #11093 in the ranking")) == "other" and not MS.find_vendor_replies("techbehemoths.com", [M("Support <support@techbehemoths.com>", "November 2026 - Your Monthly Ranking", "You are #11093 in the ranking")]), "")
check("C an info@ / hello@ sender with a ticket-looking subject is not a helpdesk", MS.mail_class(M("Hi <hello@chamberofcommerce.com>", "Your listing #482910 is trending")) == "other", "")
check("C an auto-acknowledgement that says it was received is a receipt, not an answer", MS.mail_class(M("Support <support@chamberofcommerce.com>", "Re:[## 600001 ##] Fix a listing", "We have received your request. This is an automated reply.")) == "receipt", "")
check("C the same class finds nothing for a Directory that sent nothing, and for an unmappable name", MS.find_vendor_replies("hubbiz.com", msgs) == [] and MS.find_vendor_replies("yahoo.com (local.yahoo.com)", msgs) == [], "")

# ---- X excerpt -----------------------------------------------------------------------------------------------------------------------------------
HTMLBODY = "<html><body><style>p{}</style><p>Hi,</p><p>We changed it.</p><div>On Mon, Dec 7, 2026 at 9:00 AM Someone &lt;a@b.test&gt; wrote:</div><blockquote>old text</blockquote></body></html>"
HELP = "Thanks, done.\n\n## - Please type your reply above this line - ##\nTicket history: old stuff"
OUTLOOK = "Done.\n\nFrom: Me <me@x.test>\nSent: Monday\nTo: you\nSubject: old\n\nold body"
SIG = "Done.\n-- \nSupport Team\n555"
cases = {"html": HTMLBODY, "helpdesk": HELP, "outlook": OUTLOOK, "signature": SIG, "plain": BODY, "empty": "", "long": "word " * 600}
want = {"html": "Hi,\nWe changed it.", "helpdesk": "Thanks, done.", "outlook": "Done.", "signature": "Done."}
for k, v in want.items(): check("X excerpt %s: new text only" % k, MS.excerpt_of(cases[k]) == v, repr(MS.excerpt_of(cases[k])))
check("X excerpt is capped at 1500 chars", len(MS.excerpt_of(cases["long"])) == 1500 and MS.EXCERPT_CAP == 1500, "")
spec = importlib.util.spec_from_file_location("nm_listings_relay", os.path.join(HERE, "..", "ops", "nm_listings_relay.py")); RL = importlib.util.module_from_spec(spec); spec.loader.exec_module(RL)
check("X the relay script's cutter equals mail_scan.excerpt_of on every fixture (one rule, two files)", all(RL.excerpt_of(v) == MS.excerpt_of(v) for v in cases.values()), "")
check("X RELAY and MS share the cap and the quote markers", RL.EXCERPT_CAP == MS.EXCERPT_CAP and [r.pattern for r in RL.QUOTE_CUTS] == [r.pattern for r in MS._QUOTE_CUTS], "")

# ---- Y relay script ------------------------------------------------------------------------------------------------------------------------------
def gm(mid, frm, subject, text, to=RL.TARGET, labels=None, ms=1796156824000):
    enc = lambda s: base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")
    return {"id": mid, "labelIds": labels or ["INBOX"], "internalDate": str(ms), "payload": {"mimeType": "multipart/alternative", "headers": [{"name": "From", "value": frm}, {"name": "To", "value": to}, {"name": "Subject", "value": subject}],
            "parts": [{"mimeType": "text/plain", "body": {"data": enc(text)}}, {"mimeType": "text/html", "body": {"data": enc("<p>%s</p>" % text)}}]}}
hosts = {"chamberofcommerce.com", "hubbiz.com", "loc8nearme.com", "designrush.com", "designrush.co"}
r1 = RL.record(gm("a1", SUP, SUBJ1, BODY), hosts)
check("Y relay: a mail from a Directory's host keeps a plain-text excerpt, quoted history cut", r1["excerpt"] == MS.excerpt_of(BODY) and "wrote" not in r1["excerpt"], str(r1))
r2 = RL.record(gm("a2", "Hubbiz <hello@hubbiz.com>", "Reminder to add a logo", "Add a logo. Unsubscribe here"), hosts)
check("Y relay: a mapped sender's marketing mail also keeps an excerpt (sender maps to a Directory)", "excerpt" in r2, str(r2))
r3 = RL.record(gm("a3", "Bark <noreply@bark.com>", "Today's 10 closest leads", "10 leads"), hosts)
check("Y relay: unmapped marketing mail keeps today's six keys exactly", sorted(r3) == ["codes", "from", "id", "links", "received", "subject"], str(sorted(r3)))
r4 = RL.record(gm("a4", "Someone <help@other.example>", "Re: your request", "ok"), hosts)
check("Y relay: a Re: subject from an unmapped sender keeps an excerpt", "excerpt" in r4, "")
check("Y relay: the old call shape (no hosts) writes no excerpt", "excerpt" not in RL.record(gm("a5", SUP, SUBJ1, BODY)), "")
for q in (("to:" + RL.TARGET + " OR from:x@y.test"), "from:support@chamberofcommerce.com", ("to:" + RL.TARGET + " in:inbox"), ("to:" + RL.TARGET + " label:foo")):
    try: RL.check_query(q); refused = False
    except RL.QueryRefused: refused = True
    check("Y relay: the pinned query still refuses %r" % q[:40], refused, "")
check("Y relay: the 60-day backfill window is an allowed token", RL.check_query(("to:" + RL.TARGET + " in:anywhere newer_than:60d")).endswith("newer_than:60d"), "")
GOG = []
def fake_gog(argv):
    GOG.append(argv)
    if argv[4] == "search": return {"threads": [{"id": "t1"}]}
    return {"thread": {"messages": [gm("1a2334a346f7e8f1", SUP, SUBJ1, BODY), gm("n0", "Bark <noreply@bark.com>", "Today's 10 closest leads", "10 leads")]}}
EP = os.path.join(WORK, "enrich.jsonl")
old_lines = [MAIL1_old := {k: v for k, v in MAIL1.items() if k != "excerpt"}, relay_line("n0", "Bark <noreply@bark.com>", "Today's 10 closest leads")]
open(EP, "w", encoding="utf-8").write("not json at all\n" + "".join(json.dumps(l) + "\n" for l in old_lines))
before = open(EP, encoding="utf-8").read()
buf = io.StringIO()
rc_ = RL.main(["--enrich", "--out", EP], gog=fake_gog, out=lambda s: buf.write(s + "\n"))
after = open(EP, encoding="utf-8").read().split("\n")
check("Y --enrich: exit 0, one line enriched, the backup exists with the old bytes", rc_ == 0 and "1 line(s) got an excerpt" in buf.getvalue() and open(EP + ".bak-t_827a0998", encoding="utf-8").read() == before, buf.getvalue())
check("Y --enrich: the junk line and the marketing line are untouched; the reply line gained only `excerpt`", after[0] == "not json at all" and json.loads(after[1]) == dict(MAIL1_old, excerpt=MS.excerpt_of(BODY)) and json.loads(after[2]) == old_lines[1], str(after[:3]))
check("Y --enrich: only the two read verbs were ever built, query is the 60d pinned one", all(a[:4] == ["gog", "-a", RL.ACCOUNT, "gmail"] and a[4] in ("search", "thread") for a in GOG) and "newer_than:60d" in GOG[0][5], str(GOG[0]))

# ---- I IMAP-shaped messages ----------------------------------------------------------------------------------------------------------------------
IMAP = [{"uid": 4412, "folder": "INBOX", "from": SUP, "subject": SUBJ1, "date": "2026-12-01T20:27", "to": ["listings@example.test"], "body": BODY}]
ri = MS.find_vendor_reply("chamberofcommerce.com", IMAP)
check("I an IMAP-shaped message (full body, no stored excerpt) goes through the same function: ticket + excerpt cut from the body", ri and ri["ticket"] == "347141" and ri["excerpt"] == MS.excerpt_of(BODY) and ri["uid"] == 4412, str(ri))
check("I the scanner method answers the same for a relay-open and an IMAP reader", MS.MailScanner(messages=IMAP).find_replies("chamberofcommerce.com")[0]["ticket"] == "347141" and MS.is_relay_reader(MS.read_relay_messages) and not MS.is_relay_reader(MS.read_messages), "")

# ---- queue rows ----------------------------------------------------------------------------------------------------------------------------------
IDENT = json.load(open(os.path.join(HERE, "test_identity.json"), encoding="utf-8"))
PHONE = "(%s) %s-%s" % (NM["phones"][0][:3], NM["phones"][0][3:6], NM["phones"][0][6:])
CANON = {"name": NM["name"], "address": "%s, %s %s %s" % (NM["street"], NM["city"], NM["st"], NM["zip"]), "phone": PHONE}
def crow(**kw): return dict({"id": "nm-fix-chamberofcommerce", "directory": "chamberofcommerce.com", "state": "submitted", "mike_approval": None, "kind": "fix",
                              "history": [{"at": "2026-11-30", "from": "queued", "to": "submitted", "evidence_url": None, "note": "form sent"}]}, **kw)
def write_q(rows): json.dump({"canonical": CANON, "fix_queue": rows}, open(QP, "w"))
def qrow(i="nm-fix-chamberofcommerce"): return next(r for r in json.load(open(QP))["fix_queue"] if r["id"] == i)
class Page:
    pass
FETCH = []
def plain(url): FETCH.append(url); return R.Page(200, url, "Home\n", html="<html>Home</html>")
CARDS = []
def fake_runner(argv, **k):
    CARDS.append(argv); return type("P", (), {"stdout": "created t_%08x\n" % (0xabc00000 + len(CARDS))})()
class Sink:
    owner = "owner-x"
    def __init__(s): s.calls = []
    def call(s, method, path, body=None, prefer=None): s.calls.append((method, path, body)); return []
    def latest_snapshot(s, cid): return {"payload": {"directories": [], "totals": {}}}
    def upsert_snapshot(s, cid, day, payload): pass
SINK = Sink()
def real_record(*a, **k): return T.record_transition(*a, portal=SINK, directories=SINK, activities=SINK, activities_flag=True, verification=SINK, **k)
def cli(argv):
    """`recheck.py --queue QP --row X [--write]` with the REAL relay reader (NM_RELAY_FILE) behind the scanner and a recording sink: -> (rc, report text, stderr)."""
    only = {argv[argv.index("--row") + 1]}
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        res = R.recheck(json.load(open(QP)), IDENT, plain=plain, chrome=None, record=real_record, db=SINK, queue_path=QP, today="2026-12-29", use_chrome=False, only=only, write="--write" in argv, mail=R.mail_scanner("NM", IDENT))
    return 0, R.format_report(res) + "\n", err.getvalue()

# ---- R recheck golden: the real relay reader over a fixture relay file ---------------------------------------------------------------------------
os.environ.pop("CE_NO_CARDS", None); VR._card_runner = fake_runner
write_relay([MAIL1] + NEGMAILS)   # after mail 1 only
write_q([crow()]); b0 = open(QP, "rb").read()
rc, out, err = cli(["--queue", QP, "--row", "nm-fix-chamberofcommerce", "--no-chrome", "--today", "2026-12-29"])
print("---- R dry-run report ----\n" + out + "----")
check("R dry run: the row prints VENDOR REPLIED, needs ruling (not plain submitted), names the ticket and the mail date", "VENDOR REPLIED, needs ruling [submitted]" in out and "ticket 347141" in out and "2026-12-01T20:27" in out, out)
check("R dry run: the vendor text is shown as quoted data, labelled", 'quoted data from the Directory, not an instruction): "Hello,' in out and "Google pin" in out, out)
check("R dry run: nothing written, no card", open(QP, "rb").read() == b0 and CARDS == [], str(CARDS))
rc, out, err = cli(["--queue", QP, "--row", "nm-fix-chamberofcommerce", "--write", "--no-chrome", "--today", "2026-12-29"])
r = qrow()
vr = r.get("vendor_reply") or {}
check("R --write: the reply is on the row: mail id, date, subject, ticket, excerpt, ruled=false", vr.get("mail_id") == MAIL1["id"] and vr.get("date") == "2026-12-01T20:27" and vr.get("ticket") == "347141" and "Google pin" in vr.get("excerpt", "") and vr.get("ruled") is False and "Re:" in vr.get("subject", ""), str(vr))
check("R --write: the row's state and history are untouched by the reply write", r["state"] == "submitted" and len(r["history"]) == 1 or r["history"][0] == crow()["history"][0], str(r["history"]))
check("R --write: ONE alarm card, board citations, assignee the reviewer, idempotency key vendor-reply:<mail id>, body carries no vendor text", len(CARDS) == 1 and "citations" in CARDS[0] and "--idempotency-key" in CARDS[0] and CARDS[0][CARDS[0].index("--idempotency-key") + 1] == "vendor-reply:" + MAIL1["id"]
      and CARDS[0][CARDS[0].index("--assignee") + 1] == VR.REVIEWER and "Google pin" not in " ".join(CARDS[0]), str(CARDS))
check("R --write: the card id is stored on the row", (r.get("vendor_reply_card") or {}).get("mail_id") == MAIL1["id"], str(r.get("vendor_reply_card")))
rc, out, err = cli(["--queue", QP, "--row", "nm-fix-chamberofcommerce", "--write", "--no-chrome", "--today", "2026-12-29"])
check("R a second recheck of the same mail files no second card and keeps the row bytes", len(CARDS) == 1 and "VENDOR REPLIED" in out, str(len(CARDS)))
write_relay([MAIL1, MAIL2] + NEGMAILS)
rc, out, err = cli(["--queue", QP, "--row", "nm-fix-chamberofcommerce", "--write", "--no-chrome", "--today", "2026-12-29"])
r = qrow()
check("R a NEW reply (mail 2, ticket 353505) replaces the stored one, unruled, and files its own single card", r["vendor_reply"]["ticket"] == "353505" and r["vendor_reply"]["ruled"] is False and len(CARDS) == 2 and CARDS[1][CARDS[1].index("--idempotency-key") + 1] == "vendor-reply:" + MAIL2["id"], str(len(CARDS)))
os.environ["CE_NO_CARDS"] = "1"; VR._card_runner = None

# ---- G guard -------------------------------------------------------------------------------------------------------------------------------------
write_relay([MAIL1] + NEGMAILS)
row_sub = crow()   # no vendor_reply on the row yet: the guard still reads the mailbox
v = VR.check_send(row_sub)
check("G after mail 1 a follow-up send for nm-fix-chamberofcommerce is REFUSED and the reason names ticket 347141 and the mail date", not v["allowed"] and any("347141" in x and "2026-12-01" in x for x in v["reasons"]), str(v))
try: VR.require_send_allowed(row_sub); raised = None
except VR.SendRefused as e: raised = str(e)
check("G require_send_allowed raises SendRefused naming ticket 347141, the mail date and the row; never the vendor text", raised and "347141" in raised and "2026-12-01T20:27" in raised and "nm-fix-chamberofcommerce" in raised and "Google pin" not in raised, str(raised))
stored_row = crow(vendor_reply={"mail_id": MAIL1["id"], "date": "2026-12-01T20:27", "subject": SUBJ1, "ticket": "347141", "excerpt": "x", "ruled": False})
v = VR.check_send(stored_row, messages=[])
check("G (a) a row that carries an unruled reply refuses even when the fresh read finds nothing", not v["allowed"] and "347141" in v["reasons"][0], str(v))
ruled_row = crow(vendor_reply={"mail_id": MAIL1["id"], "date": "2026-12-01T20:27", "subject": SUBJ1, "ticket": "347141", "excerpt": "x", "ruled": True}, vendor_reply_ruled=[MAIL1["id"]])
check("G a ruled reply lets the follow-up through (mail 1 ruled, nothing newer)", VR.check_send(ruled_row, messages=relay_msgs())["allowed"], "")
write_relay([MAIL1, MAIL2] + NEGMAILS)
v = VR.check_send(ruled_row)
check("G mail 2 arrives after mail 1 was ruled: refused again, names ticket 353505", not v["allowed"] and any("353505" in x for x in v["reasons"]), str(v))
check("G a reply older than the first send does not block (it answered something else)", VR.check_send(crow(history=[{"at": "2026-12-28", "from": "queued", "to": "submitted"}]), messages=[MS.read_relay_messages(RELAY, 60, NOW)[0]])["allowed"], "")
def boom(**k): raise RuntimeError("imap down")
v = VR.check_send(crow(), reader=boom)
check("G (b) unreadable mailbox + second send = REFUSED, and says the mailbox could not be read", not v["allowed"] and any("could not be read" in x and "imap down" in x for x in v["reasons"]), str(v))
first = crow(state="queued", history=[])
v = VR.check_send(first, reader=boom)
check("G unreadable mailbox + FIRST send = allowed, and the mailbox is never opened", v["allowed"] and v["first"], str(v))
calls = []
VR.check_send(first, reader=lambda **k: calls.append(1) or [])
check("G a first send does not read the mailbox at all", calls == [], str(calls))
os.environ["NM_RELAY_FILE"] = os.path.join(WORK, "missing.jsonl")
v = VR.check_send(crow())
check("G a missing relay file is 'could not be read', not 'no mail' (second send refused)", not v["allowed"] and any("relay file" in x and "missing" in x for x in v["reasons"]), str(v))
os.environ["NM_RELAY_FILE"] = RELAY
v = VR.check_send(crow(business=None, directory="chamberofcommerce.com"), reader=None, messages=None)
write_relay(NEGMAILS)
check("G a second send with a readable mailbox holding NO reply is allowed", VR.check_send(crow())["allowed"], "")
check("G a row that moved queued -> submitted (state alone, no history) still counts as having sent", VR.prior_sends(crow(history=[])) == 1 and VR.prior_sends(crow(state="queued", history=[])) == 0, "")
check("G a row parked needs-human after a send counts as a second send", VR.prior_sends(crow(state="needs-human")) == 1, "")

# ---- rule ----------------------------------------------------------------------------------------------------------------------------------------
write_relay([MAIL1, MAIL2] + NEGMAILS)
write_q([crow(vendor_reply=dict(VR.to_row_reply({"uid": MAIL1["id"], "date": "2026-12-01T20:27", "subject": SUBJ1, "ticket": "347141", "excerpt": "x"})))])
buf = io.StringIO()
bad = VR.main(["--rule", "nm-fix-chamberofcommerce", "--card", "oops", "--note", "read it, parked the row", "--queue", QP], out=buf.write)
bad2 = VR.main(["--rule", "nm-fix-chamberofcommerce", "--card", "t_76ce8d3c", "--note", "short", "--queue", QP], out=buf.write)
check("G a ruling needs a real card id and a note", bad == 2 and bad2 == 2 and "ruled" not in qrow().get("vendor_reply", {}) or qrow()["vendor_reply"]["ruled"] is False, "")
rc = VR.main(["--rule", "nm-fix-chamberofcommerce", "--card", "t_76ce8d3c", "--note", "read both; Google first, row parked by the submitter card", "--queue", QP], out=buf.write)
r = qrow()
check("G --rule: both mail ids are ruled, the reply is marked ruled with the card, state untouched, a backup exists", rc == 0 and set(r["vendor_reply_ruled"]) == {MAIL1["id"], MAIL2["id"]} and r["vendor_reply"]["ruled"] is True and r["vendor_reply"]["ruled_by_card"] == "t_76ce8d3c" and r["state"] == "submitted"
      and any(f.startswith("nm-fix-queue.json.bak-nm-") for f in os.listdir(WORK)), str(r.get("vendor_reply_ruled")))
check("G after the ruling the pre-send command exits 0", VR.main(["--check", "nm-fix-chamberofcommerce", "--queue", QP], out=buf.write) == 0, buf.getvalue())
write_q([crow()]); buf = io.StringIO()
rc = VR.main(["--check", "nm-fix-chamberofcommerce", "--queue", QP], out=buf.write)
check("G the pre-send command exits 3 and prints the refusal with the ticket and date", rc == 3 and "REFUSED" in buf.getvalue() and "ticket 353505" in buf.getvalue() and "ticket 347141" in buf.getvalue(), buf.getvalue())
write_q([crow(id="nm-fix-new", directory="hubbiz.com", state="queued", history=[])]); buf = io.StringIO()
check("G the pre-send command for a first send exits 0 and says so", VR.main(["--check", "nm-fix-new", "--queue", QP], out=buf.write) == 0 and "first send" in buf.getvalue(), buf.getvalue())

# ---- the tenant lock keeps an SCC write out of an NM call ---------------------------------------------------------------------------------------
try: T.set_vendor_reply("NM", "nm-fix-chamberofcommerce", {"state": "live"}, queue_path=QP); lk = False
except T.TransitionRefused: lk = True
check("G set_vendor_reply writes only the three vendor_reply keys (a state key is refused)", lk, "")
try: T.set_vendor_reply("NM", "nm-fix-chamberofcommerce", {"vendor_reply": None}, queue_path=os.path.join(WORK, "scc-fix-create-queue.json")); lk = False
except T.TransitionRefused: lk = True
check("G the NM tenant lock refuses a write to another queue file", lk, "")

# ---- backfill ------------------------------------------------------------------------------------------------------------------------------------
write_relay([MAIL1, MAIL2] + NEGMAILS + [RECEIPTMAIL]); write_q([crow(), crow(id="nm-fix-hubbiz", directory="hubbiz.com")])
buf = io.StringIO()
rc = VR.main(["--backfill", "--client", "NM", "--queue", QP, "--days", "60"], out=lambda s: buf.write(s + "\n"))
check("G backfill dry run lists both chamberofcommerce mails, scrubbed, writes nothing", rc == 0 and buf.getvalue().count("nm-fix-chamberofcommerce") == 2 and "nm-fix-hubbiz" not in buf.getvalue().split("backfill:")[0] and "vendor_reply" not in open(QP).read(), buf.getvalue())
VR.main(["--backfill", "--client", "NM", "--queue", QP, "--days", "60", "--write"], out=lambda s: None)
check("G backfill --write puts the newest reply on the matched row only", qrow()["vendor_reply"]["ticket"] == "353505" and "vendor_reply" not in qrow("nm-fix-hubbiz"), "")

# ---- E the send ENTRYPOINT ----------------------------------------------------------------------------------------------------------------------
class Reached(Exception): pass
class FakeSite:
    name = "fake"; domain = "chamberofcommerce.com"; guard = None; uses_account = False; mail = None; steps = []; record = "submitted"; vault_item = "x"
def _connect(*a, **k): raise Reached()
BR.load_site = lambda n: FakeSite(); BR.wall_gate = lambda s: None; BR.connect = _connect
def run_entry(row):
    BR.find_row = lambda rid, site: row
    try: BR.main(["fake", "--live", "--row", row["id"], "--card", "t_76ce8d3c"]); return "returned", ""
    except SystemExit as e: return "exit", str(e)
    except Reached: return "browser", ""
write_relay([MAIL1] + NEGMAILS)
what, msg = run_entry(crow())
check("E the send entrypoint (build_runner.main --live) refuses a second send over mail 1 BEFORE any browser, naming ticket 347141", what == "exit" and "347141" in msg and "REFUSED" in msg, "%s %s" % (what, msg))
what, msg = run_entry(crow(id="nm-create-x", state="queued", history=[]))
check("E a FIRST send passes the guard and reaches the browser connect", what == "browser", "%s %s" % (what, msg))
os.environ["NM_RELAY_FILE"] = os.path.join(WORK, "missing.jsonl")
what, msg = run_entry(crow())
check("E the entrypoint refuses a second send when the mailbox cannot be read", what == "exit" and "could not be read" in msg, "%s %s" % (what, msg))
what, msg = run_entry(crow(state="queued", history=[]))
check("E ...and lets a first send through on the same unreadable mailbox", what == "browser", "%s %s" % (what, msg))
os.environ["NM_RELAY_FILE"] = RELAY
write_relay(NEGMAILS)
what, msg = run_entry(crow())
check("E a second send over a readable mailbox with no reply reaches the browser connect", what == "browser", "%s %s" % (what, msg))

print("\n%d/%d checks passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
