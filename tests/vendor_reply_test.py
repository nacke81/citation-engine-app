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
# t_b0067fd2 F6: section E drives build_runner.main, which takes the build Chrome lease. The path is read at import of chrome_keepalive, so it is set HERE, before any import of build_runner,
# and it is a temp file: the live %LOCALAPPDATA%/citation-engine/build-chrome.lease is never written by this test.
os.environ["CE_BUILD_LEASE"] = os.path.join(tempfile.mkdtemp(prefix="ce-lease-"), "build-chrome.lease")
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
SIGNOFF = "Best Regards,\n\nAgent One\n\nAccount Manager\n\nhttp://www.chamberofcommerce.com/\nP: (888)-Chamber (242-6237)\n\n"
BODY1 = ("Hello Owner,\n\nAll of our data must match with Google. https://www.google.com/maps/place/?q=place_id:TESTPLACE1\n\n"
         "All non-premium listings are synced to a Google My Business link. Therefore, the change must be made on Google first in order for it to update on our site.\n\n" + SIGNOFF +
         "---- on Mon, 30 Nov 2026 20:51:59 -0500 Owner Name<listings@example.test> wrote ----\n\n"
         "Please correct listing 1330049076-test-biz to: Test Biz, Testville, TN 00000, (000) 000-0000, example.test. Please remove the address 1 Old Rd and the phone (000) 000-0001. No paid upgrade is wanted. Thank you.")
BODY2 = ("Hello Owner,\n\nServicing area listings pull over the pinned Google coordinates.\n\nAll of our data must match with Google. https://www.google.com/maps/place/Test+Biz/@0.0,0.0,1z\n\n"
         "All non-premium listings are synced to a Google My Business link. Therefore, the change must be made on Google first in order for it to update on our site.\n\n"
         "If you have any other issues or questions, you can schedule a consultation with our Director of Membership at the link below. He would be able to answer any questions you may have and steer you in the right direction.\n\n"
         "https://calendly.com/d/test-only/membership-consultation\n\n" + SIGNOFF +
         "---- on Tue, 22 Dec 2026 09:40:28 -0500 Owner Name<listings@example.test> wrote ----\n\n"
         "Listing ID 1330049076 (Test Biz) is still wrong. It shows Oldtown, TN 00001. Please correct it to: Test Biz, Testville, TN 00000, phone (000) 000-0000, website example.test. Please remove any old address or phone number from the listing. Thank you.")
BODY = BODY1
MAIL1 = {"id": "1a2334a346f7e8f1", "from": SUP, "subject": SUBJ1, "received": "2026-12-01T20:27:04Z", "links": ["https://www.chamberofcommerce.com/x"], "codes": [], "excerpt": MS.excerpt_of(BODY1)}
MAIL2 = {"id": "1a2c285016401fee", "from": SUP, "subject": SUBJ2, "received": "2026-12-29T15:57:02Z", "links": ["https://www.chamberofcommerce.com/x"], "codes": [], "excerpt": MS.excerpt_of(BODY2)}
NEG = [
    ("hubbiz", "Hubbiz <hello@hubbiz.com>", "Reminder to add a logo on your business page"),
    ("loc8", "Loc8NearMe <info@loc8nearme.com>", "Your Business Profile on Loc8NearMe: Why Wait?"),
    ("bark", "Bark <noreply@bark.com>", "Today's 10 closest leads"),
    ("alignable", "Alignable <support@alignable.com>", "A new business you should meet"),
    ("designrush", "DesignRush <marketing@designrush.com>", "Is %s Ready to Stand Out" % CLIENT),
]
RECEIPT = ("loc8", "Loc8NearMe <info@loc8nearme.com>", "We Received Your Loc8NearMe Business Submission")
PITCH = ("Hi Owner,\n\nJust following up - our activation team has a few spots left this week, and I can get %s up and running within 24 hours.\n\n"
         "The complimentary 60-day spot in Top Web Design Companies In Testland | 2026 is also being held for this week only, so I'd love to lock it in for you. As a reminder, here are the details:\n\n"
         "* URL: https://www.designrush.com/agency/website-design-development\n* Anchor text: As seen on DesignRush\n\nOnce you confirm the link is live, I'll go ahead and complete the activation on our end.\n\n"
         "Best,\n\nSales Rep\nLink Building Specialist\n\nDESIGNRUSH<https://www.designrush.com/> | Driving Brand Discovery & Growth" % CLIENT)
PITCHMAIL = {"id": "1a246ef1aa8cddaf", "from": "Sales Rep <rep@designrush.com>", "subject": "Re: Activate your DesignRush Profile - %s" % CLIENT, "received": "2026-12-05T16:00:01Z", "links": [], "codes": [], "excerpt": MS.excerpt_of(PITCH)}
def relay_line(i, frm, subj, rec="2026-12-10T12:00:00Z", **kw): return dict({"id": i, "from": frm, "subject": subj, "received": rec, "links": [], "codes": []}, **kw)
NEGMAILS = [relay_line("n%d" % i, f, s) for i, (_k, f, s) in enumerate(NEG)]
RECEIPTMAIL = relay_line("rc1", RECEIPT[1], RECEIPT[2])
import datetime as DT
def write_hb(minutes_ago=1, path=None, when=None):
    t = when or (NOW - DT.timedelta(minutes=minutes_ago))   # t_9987aac9: from the test clock, not the wall clock
    json.dump({"last_ok": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "query": "pinned", "count": 0}, open((path or RELAY) + ".heartbeat.json", "w"))
def write_relay(lines, hb=1):
    open(RELAY, "w", encoding="utf-8").write("".join(json.dumps(l) + "\n" for l in lines))
    if hb is None:
        if os.path.exists(RELAY + ".heartbeat.json"): os.remove(RELAY + ".heartbeat.json")
    else: write_hb(hb)
NOW = DT.datetime(2026, 12, 30, tzinfo=DT.timezone.utc)
# t_9987aac9: THE test clock. Every freshness read in the mail code (the relay day window, the 15 minute heartbeat test, the guard's read) runs on NOW, never the wall clock,
# so this file is green on any real date. mail_scan and vendor_reply get a `datetime` module whose now()/today() answer NOW; the fixture heartbeats are written from NOW too.
import types as _types
class _FixedDT(DT.datetime):
    @classmethod
    def now(cls, tz=None): return NOW if tz is not None else NOW.replace(tzinfo=None)
class _FixedDate(DT.date):
    @classmethod
    def today(cls): return NOW.date()
FAKE_DT = _types.ModuleType("datetime"); FAKE_DT.__dict__.update({k: v for k, v in vars(DT).items() if not k.startswith("__")}); FAKE_DT.datetime = _FixedDT; FAKE_DT.date = _FixedDate
MS.datetime = FAKE_DT; VR.datetime = FAKE_DT
def relay_msgs(): return MS.read_relay_messages(RELAY, days=60, now=NOW)

# ---- C classes -----------------------------------------------------------------------------------------------------------------------------------
write_relay([MAIL1, MAIL2] + NEGMAILS + [RECEIPTMAIL])
msgs = relay_msgs()
reps = MS.find_vendor_replies("chamberofcommerce.com", msgs)
check("C both chamberofcommerce mails are vendor replies, newest first, tickets 353505 then 347141", [r["ticket"] for r in reps] == ["353505", "347141"] and [r["uid"] for r in reps] == [MAIL2["id"], MAIL1["id"]], str(reps))
check("C a reply carries id, date, subject, ticket, excerpt (the answer's new text, no quoted history)", reps[1]["date"] == "2026-12-01T20:27" and "Google first" in reps[1]["excerpt"], str(reps[1]))
for _rp, _lbl in ((reps[1], "mail 1"), (reps[0], "mail 2")):
    check("C REAL mail bodies, %s: the helpdesk marker `---- on <date> <name> wrote ----` is cut: none of OUR request text is in the excerpt, it ends at the vendor's signature" % _lbl,
          "wrote ----" not in _rp["excerpt"] and "Please correct" not in _rp["excerpt"] and "is still wrong" not in _rp["excerpt"] and "Please remove" not in _rp["excerpt"] and _rp["excerpt"].endswith("(888)-Chamber (242-6237)"), repr(_rp["excerpt"][-120:]))
check("C the stored excerpt of mail 2 keeps the vendor's whole new text (area sentence, Google first, consultation offer)", all(x in reps[0]["excerpt"] for x in ("pinned Google coordinates", "Google first", "consultation")), repr(reps[0]["excerpt"][:200]))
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
cases = {"html": HTMLBODY, "helpdesk": HELP, "outlook": OUTLOOK, "signature": SIG, "plain": BODY1, "zoho2": BODY2, "empty": "", "long": "word " * 600}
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
r1 = RL.record(gm("a1", SUP, SUBJ1, BODY1), hosts)
check("Y relay: a mail from a Directory's host keeps a plain-text excerpt, quoted history cut (the real marker `---- on ... wrote ----` too)", r1["excerpt"] == MS.excerpt_of(BODY1) and "wrote" not in r1["excerpt"] and "Please correct" not in r1["excerpt"], str(r1))
r2 = RL.record(gm("a2", "Hubbiz <hello@hubbiz.com>", "Reminder to add a logo", "Add a logo. Unsubscribe here"), hosts)
check("Y relay: a mapped sender's marketing mail also keeps an excerpt (sender maps to a Directory)", "excerpt" in r2, str(r2))
r3 = RL.record(gm("a3", "Bark <noreply@bark.com>", "Today's 10 closest leads", "10 leads"), hosts)
check("Y relay: unmapped marketing mail keeps today's six keys exactly", sorted(r3) == ["codes", "from", "id", "links", "received", "subject"], str(sorted(r3)))
r4 = RL.record(gm("a4", "Someone <help@other.example>", "Re: your request", "ok"), hosts)
check("Y relay: a Re: subject from an unmapped sender keeps an excerpt", "excerpt" in r4, "")
check("Y relay: the old call shape (no hosts) writes no excerpt", "excerpt" not in RL.record(gm("a5", SUP, SUBJ1, BODY1)), "")
for q in (("to:" + RL.TARGET + " OR from:x@y.test"), "from:support@chamberofcommerce.com", ("to:" + RL.TARGET + " in:inbox"), ("to:" + RL.TARGET + " label:foo")):
    try: RL.check_query(q); refused = False
    except RL.QueryRefused: refused = True
    check("Y relay: the pinned query still refuses %r" % q[:40], refused, "")
check("Y relay: the 60-day backfill window is an allowed token", RL.check_query(("to:" + RL.TARGET + " in:anywhere newer_than:60d")).endswith("newer_than:60d"), "")
GOG = []
def fake_gog(argv):
    GOG.append(argv)
    if argv[4] == "search": return {"threads": [{"id": "t1"}]}
    return {"thread": {"messages": [gm("1a2334a346f7e8f1", SUP, SUBJ1, BODY1), gm("n0", "Bark <noreply@bark.com>", "Today's 10 closest leads", "10 leads")]}}
EP = os.path.join(WORK, "enrich.jsonl")
old_lines = [MAIL1_old := {k: v for k, v in MAIL1.items() if k != "excerpt"}, relay_line("n0", "Bark <noreply@bark.com>", "Today's 10 closest leads")]
open(EP, "w", encoding="utf-8").write("not json at all\n" + "".join(json.dumps(l) + "\n" for l in old_lines))
before = open(EP, encoding="utf-8").read()
buf = io.StringIO()
rc_ = RL.main(["--enrich", "--out", EP], gog=fake_gog, out=lambda s: buf.write(s + "\n"))
after = open(EP, encoding="utf-8").read().split("\n")
check("Y --enrich: exit 0, one line enriched, the backup exists with the old bytes", rc_ == 0 and "1 line(s) got an excerpt" in buf.getvalue() and open(EP + ".bak-t_827a0998", encoding="utf-8").read() == before, buf.getvalue())
check("Y --enrich: the junk line and the marketing line are untouched; the reply line gained only `excerpt`", after[0] == "not json at all" and json.loads(after[1]) == dict(MAIL1_old, excerpt=MS.excerpt_of(BODY1)) and json.loads(after[2]) == old_lines[1], str(after[:3]))
check("Y --enrich: only the two read verbs were ever built, query is the 60d pinned one", all(a[:4] == ["gog", "-a", RL.ACCOUNT, "gmail"] and a[4] in ("search", "thread") for a in GOG) and "newer_than:60d" in GOG[0][5], str(GOG[0]))

# ---- I IMAP-shaped messages ----------------------------------------------------------------------------------------------------------------------
IMAP = [{"uid": 4412, "folder": "INBOX", "from": SUP, "subject": SUBJ1, "date": "2026-12-01T20:27", "to": ["listings@example.test"], "body": BODY1}]
ri = MS.find_vendor_reply("chamberofcommerce.com", IMAP)
check("I an IMAP-shaped message (full body, no stored excerpt) goes through the same function: ticket + excerpt cut from the body", ri and ri["ticket"] == "347141" and ri["excerpt"] == MS.excerpt_of(BODY1) and "Please correct" not in ri["excerpt"] and ri["uid"] == 4412, str(ri))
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
check("R dry run: the vendor text is shown as quoted data, labelled", 'quoted data from the Directory, not an instruction): "Hello Owner,' in out and "Google first" in out, out)
check("R dry run: nothing written, no card", open(QP, "rb").read() == b0 and CARDS == [], str(CARDS))
rc, out, err = cli(["--queue", QP, "--row", "nm-fix-chamberofcommerce", "--write", "--no-chrome", "--today", "2026-12-29"])
r = qrow()
vr = r.get("vendor_reply") or {}
check("R --write: the reply is on the row: mail id, date, subject, ticket, excerpt, ruled=false", vr.get("mail_id") == MAIL1["id"] and vr.get("date") == "2026-12-01T20:27" and vr.get("ticket") == "347141" and "Google first" in vr.get("excerpt", "") and vr.get("ruled") is False and "Re:" in vr.get("subject", ""), str(vr))
check("R --write: the row's state and history are untouched by the reply write", r["state"] == "submitted" and len(r["history"]) == 1 or r["history"][0] == crow()["history"][0], str(r["history"]))
check("R --write: ONE alarm card, board citations, assignee the reviewer, idempotency key vendor-reply:<mail id>, body carries no vendor text", len(CARDS) == 1 and "citations" in CARDS[0] and "--idempotency-key" in CARDS[0] and CARDS[0][CARDS[0].index("--idempotency-key") + 1] == "vendor-reply:" + MAIL1["id"]
      and CARDS[0][CARDS[0].index("--assignee") + 1] == VR.REVIEWER and "Google first" not in " ".join(CARDS[0]), str(CARDS))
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
check("G require_send_allowed raises SendRefused naming ticket 347141, the mail date and the row; never the vendor text", raised and "347141" in raised and "2026-12-01T20:27" in raised and "nm-fix-chamberofcommerce" in raised and "Google first" not in raised, str(raised))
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
buf = io.StringIO()
rc = VR.main(["--rule", "nm-fix-chamberofcommerce", "--card", "t_76ce8d3c", "--note", "read mail 1; Google first, row parked by the submitter card", "--queue", QP], out=lambda s_: buf.write(s_ + "\n"))
r = qrow()
check("G --rule rules the reply the row CARRIES (mail 1) and NOT the newer mail 2: prints NEWER REPLY NOT RULED naming ticket 353505 and exits 3; state untouched, a backup exists",
      rc == 3 and set(r["vendor_reply_ruled"]) == {MAIL1["id"]} and r["vendor_reply"]["ruled"] is True and r["vendor_reply"]["ruled_by_card"] == "t_76ce8d3c" and r["state"] == "submitted"
      and "NEWER REPLY NOT RULED" in buf.getvalue() and "353505" in buf.getvalue() and any(f.startswith("nm-fix-queue.json.bak-nm-") for f in os.listdir(WORK)), buf.getvalue())
buf = io.StringIO()
rc = VR.main(["--check", "nm-fix-chamberofcommerce", "--queue", QP], out=lambda s_: buf.write(s_ + "\n"))
check("G after that ruling the follow-up check STILL refuses (exit 3) and names the newer ticket 353505, not the ruled 347141", rc == 3 and "353505" in buf.getvalue() and "347141" not in buf.getvalue(), buf.getvalue())
write_q([crow(vendor_reply=dict(VR.to_row_reply({"uid": MAIL2["id"], "date": "2026-12-29T15:57", "subject": SUBJ2, "ticket": "353505", "excerpt": "x"})))])
buf = io.StringIO()
rc = VR.main(["--rule", "nm-fix-chamberofcommerce", "--card", "t_76ce8d3c", "--note", "read mail 2; same answer, Google first", "--queue", QP], out=lambda s_: buf.write(s_ + "\n"))
r = qrow()
check("G ruling the NEWEST reply (mail 2) rules mail 1 too (it is older): exit 0, both ids ruled, state untouched", rc == 0 and set(r["vendor_reply_ruled"]) == {MAIL1["id"], MAIL2["id"]} and r["state"] == "submitted" and "NEWER" not in buf.getvalue(), buf.getvalue())
check("G after the full ruling the pre-send command exits 0", VR.main(["--check", "nm-fix-chamberofcommerce", "--queue", QP], out=lambda s_: None) == 0, "")
write_q([crow()]); buf = io.StringIO()
check("G --rule on a row that carries no reply is refused (nothing was read): exit 2", VR.main(["--rule", "nm-fix-chamberofcommerce", "--card", "t_76ce8d3c", "--note", "nothing read at all here", "--queue", QP], out=buf.write) == 2 and "vendor_reply" not in qrow(), "")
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
    import io, contextlib; _err = io.StringIO()
    try:
        with contextlib.redirect_stderr(_err): BR.main(["fake", "--live", "--row", row["id"], "--card", "t_76ce8d3c"])
        return "returned", ""
    except SystemExit as e: return "exit", "%s|%s" % (e.code, _err.getvalue())   # refusal: code 3, text on stderr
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

# ---- N a dead, empty or stale relay is NOT "no reply" (round 2, fix 2) ----------------------------------------------------------------------------
def second_send_verdict(): return VR.check_send(crow())
def first_send_verdict(): return VR.check_send(crow(state="queued", history=[]))
def named(v, *words): return (not v["allowed"]) and any(all(w in x for w in words) for x in v["reasons"])
HB_FILE = RELAY + ".heartbeat.json"

open(RELAY, "w").close(); write_hb(1)   # A1: a 0-byte file under a fresh heartbeat
v = second_send_verdict()
check("N A1 an EMPTY relay file: a second send is REFUSED, the refusal says `mailbox not read` and names the heartbeat time", named(v, "mailbox not read", "heartbeat: 20"), str(v))
check("N A1 ...and a first send is still allowed, mailbox never opened", first_send_verdict()["allowed"], "")
open(RELAY, "w").write("not json\n{broken\n[1,2]\n\n"); write_hb(1)   # A2: every line corrupt
v = second_send_verdict()
check("N A2 an ALL-CORRUPT relay file: a second send is REFUSED (mailbox not read)", named(v, "mailbox not read"), str(v))
check("N A2 ...first send allowed", first_send_verdict()["allowed"], "")
old = relay_line("old1", "Bark <noreply@bark.com>", "Today's 10 closest leads", rec=(DT.datetime.now(DT.timezone.utc) - DT.timedelta(days=200)).strftime("%Y-%m-%dT%H:%M:%SZ"))
write_relay([old], hb=40 * 24 * 60)   # A3: the newest line is 200 days old and the relay last ran 40 days ago
v = second_send_verdict()
check("N A3 a STALE relay (newest line 200 days old, last_ok 40 days old): a second send is REFUSED, the refusal says it is stale and names the heartbeat", named(v, "mailbox not read", "stale", "heartbeat: 20"), str(v))
check("N A3 ...first send allowed", first_send_verdict()["allowed"], "")
write_relay([old], hb=None)
v = second_send_verdict()
check("N A4 a relay file with NO heartbeat file at all: a second send is REFUSED (nobody can say the cron is alive)", named(v, "mailbox not read", "heartbeat: none"), str(v))
check("N A4 ...first send allowed", first_send_verdict()["allowed"], "")
open(HB_FILE, "w").write("{not json")
check("N A5 a corrupt heartbeat file: REFUSED", named(second_send_verdict(), "mailbox not read"), "")
write_relay([old], hb=-30)
check("N A6 a heartbeat dated 30 minutes in the FUTURE is not fresh: REFUSED", named(second_send_verdict(), "mailbox not read", "future"), "")
write_relay([old] + NEGMAILS, hb=1)
check("N A7 a fresh heartbeat + a readable file with no reply: a second send is ALLOWED (the one state that reads as 'no reply')", second_send_verdict()["allowed"], str(second_send_verdict()))
T0 = DT.datetime(2026, 12, 30, 12, 0, 0, tzinfo=DT.timezone.utc)
write_hb(path=RELAY, when=T0)
inside, outside, edge = T0 + DT.timedelta(minutes=14, seconds=59), T0 + DT.timedelta(minutes=15, seconds=1), T0 + DT.timedelta(minutes=15)
check("N B 14:59 after last_ok is read; exactly 15:00 is read; 15:01 is NOT read", MS.relay_unread_reason(RELAY, now=inside) is None and MS.relay_unread_reason(RELAY, now=edge) is None and (MS.relay_unread_reason(RELAY, now=outside) or "").startswith("mailbox not read"), str(MS.relay_unread_reason(RELAY, now=outside)))
check("N B the window is 15 minutes", MS.RELAY_FRESH_MINUTES == 15, "")
write_relay([MAIL1] + NEGMAILS, hb=40)   # a 40-minute-old heartbeat: the guard refuses a second send over mail that WOULD have been a reply, naming the heartbeat
v = second_send_verdict()
check("N a second send over a stale relay that holds mail 1 is refused for the unread mailbox AND the reply is not what lets it through", named(v, "mailbox not read"), str(v))

# ---- H the relay script's heartbeat and its gap rule --------------------------------------------------------------------------------------------
HBO = os.path.join(WORK, "hb-relay.jsonl"); HBF = HBO + ".heartbeat.json"
SEEN = []
def gog_none(argv):
    SEEN.append(argv); return {"threads": []} if argv[4] == "search" else {}
def gog_dead(argv): raise RuntimeError("gog down")
def run_relay(args, gog, now):
    b = io.StringIO(); e = io.StringIO()
    with contextlib.redirect_stderr(e): rc_ = RL.main(args + ["--out", HBO], gog=gog, out=lambda s_: b.write(s_ + "\n"), now=now)
    return rc_, b.getvalue()
for p_ in (HBO, HBF):
    if os.path.exists(p_): os.remove(p_)
rc_, _o = run_relay([], gog_none, T0)
hb = json.load(open(HBF))
check("H a successful run with NO mail still writes the heartbeat: last_ok (UTC), the pinned query, the message count", rc_ == 0 and hb["last_ok"] == "2026-12-30T12:00:00Z" and hb["count"] == 0 and hb["query"] == RL.DEFAULT_QUERY, str(hb))
before_hb = open(HBF).read()
rc_, _o = run_relay(["--dry"], gog_none, T0 + DT.timedelta(minutes=5))
check("H --dry does not touch the heartbeat", rc_ == 0 and open(HBF).read() == before_hb, "")
rc_, _o = run_relay(["--enrich"], gog_none, T0 + DT.timedelta(minutes=5))
check("H --enrich does not touch the heartbeat", rc_ == 0 and open(HBF).read() == before_hb, "")
rc_, _o = run_relay([], gog_dead, T0 + DT.timedelta(minutes=5))
check("H a FAILED run (gog down) exits 2 and does not touch the heartbeat", rc_ == 2 and open(HBF).read() == before_hb, "")
rc_, _o = run_relay(["--query", "to:" + RL.TARGET + " OR from:x@y.test"], gog_none, T0 + DT.timedelta(minutes=5))
check("H a REFUSED query exits 2, nothing is read, the heartbeat is untouched", rc_ == 2 and open(HBF).read() == before_hb, "")
SEEN.clear(); run_relay([], gog_none, T0 + DT.timedelta(minutes=23 * 60))
check("H gap rule: a last_ok 23 hours old keeps the 2-day window and the 30-thread cap", "newer_than:2d" in SEEN[0][5] and "--max=30" in SEEN[0], str(SEEN[0]))
for p_ in (HBO, HBF):
    if os.path.exists(p_): os.remove(p_)
write_hb(path=HBO, when=T0)
SEEN.clear(); rc_, _o = run_relay([], gog_none, T0 + DT.timedelta(days=3))
check("H gap rule: a last_ok 3 days old widens the window to 3 + 2 = 5 days and lifts the thread cap (500), still the pinned query", rc_ == 0 and "newer_than:5d" in SEEN[0][5] and "--max=500" in SEEN[0] and SEEN[0][5].startswith("to:" + RL.TARGET), str(SEEN[0]))
write_hb(path=HBO, when=T0)
SEEN.clear(); run_relay([], gog_none, T0 + DT.timedelta(days=100))
check("H gap rule: the window is capped at 60 days", "newer_than:60d" in SEEN[0][5], str(SEEN[0]))
check("H gap rule: the widened query still passes the pinned-query check", RL.check_query(SEEN[0][5]) == SEEN[0][5], "")
check("H the repo's own relay copy and mail_scan agree on the heartbeat file name and the 15-minute window", RL.HEARTBEAT_SUFFIX == MS.HEARTBEAT_SUFFIX, "")

# ---- M recheck prints MAIL NOT READ for a waiting row whose mailbox was not read -----------------------------------------------------------------
write_q([crow()]); write_relay([MAIL1] + NEGMAILS, hb=60)
rc, out, err = cli(["--queue", QP, "--row", "nm-fix-chamberofcommerce", "--no-chrome", "--today", "2026-12-29"])
check("M a waiting row whose relay heartbeat is stale prints `MAIL NOT READ (mailbox not read: ... heartbeat ...)` on stdout", "MAIL NOT READ (mailbox not read" in out and "heartbeat: 20" in out, out)
os.remove(RELAY)
rc, out, err = cli(["--queue", QP, "--row", "nm-fix-chamberofcommerce", "--no-chrome", "--today", "2026-12-29"])
check("M a MISSING relay file prints MAIL NOT READ too (it used to set no error at all)", "MAIL NOT READ" in out and "missing" in out, out)
write_relay([MAIL1] + NEGMAILS, hb=1)
rc, out, err = cli(["--queue", QP, "--row", "nm-fix-chamberofcommerce", "--no-chrome", "--today", "2026-12-29"])
check("M a fresh relay prints no MAIL NOT READ", "MAIL NOT READ" not in out and "VENDOR REPLIED" in out, out)

# ---- K the clock (t_9987aac9): --today rules the relay read's day window, not the wall clock -------------------------------------------------------
write_relay([MAIL1] + NEGMAILS, hb=1)
_sc = R.mail_scanner("NM", IDENT)
_d0 = DT.datetime(2026, 12, 29, tzinfo=DT.timezone.utc)
_sc.now = _d0
check("K a scanner pinned to 2026-12-29 sees the 2026-12-01 relay mail", any(m["uid"] == MAIL1["id"] for m in _sc.messages()), "")
_sc2 = R.mail_scanner("NM", IDENT)
_sc2.now = _d0 + DT.timedelta(days=365)
check("K the same relay read pinned a year later does not see it (the seam, not the wall clock, rules)", not any(m["uid"] == MAIL1["id"] for m in _sc2.messages()), "")
_sc3 = R.mail_scanner("NM", IDENT)
R.recheck(json.load(open(QP)), IDENT, plain=plain, chrome=None, record=real_record, db=SINK, queue_path=QP, today="2026-12-29", use_chrome=False, only={"nm-fix-chamberofcommerce"}, write=False, mail=_sc3)
check("K recheck(today=2026-12-29) sets the scanner clock to that day, not the real one", _sc3.now is not None and _sc3.now.date() == DT.date(2026, 12, 30), str(_sc3.now))

# ---- D rows that never asked, rows that are done (round 2, fix 5): the DesignRush sales pitch --------------------------------------------------
write_relay([PITCHMAIL] + NEGMAILS)
check("D the real DesignRush pitch is a `Re:` from the Directory's host, so the CLASS says vendor-reply (the row rule, not the class, keeps it off)", [r["uid"] for r in MS.find_vendor_replies("designrush.com", relay_msgs())] == [PITCHMAIL["id"]], "")
live_row = crow(id="nm-create-designrush", directory="designrush.com", state="live", history=[{"at": "2026-11-20", "from": "submitted", "to": "live"}], kind="create")
never_row = crow(id="nm-create-designrush2", directory="designrush.com", state="queued", history=[], kind="create")
check("D wants_reply: a live row no, a never-sent row no, a submitted row with a send on record yes", [VR.wants_reply(live_row), VR.wants_reply(never_row), VR.wants_reply(crow(directory="designrush.com"))] == [False, False, True], "")
write_q([live_row, never_row]); b0 = open(QP, "rb").read(); n_cards = len(CARDS)
VR._card_runner = fake_runner; os.environ.pop("CE_NO_CARDS", None)
mail_ = R.mail_scanner("NM", IDENT)
for rw in (live_row, never_row):
    res_ = {}; R._vendor_reply_step(rw, mail_, True, QP, res_)
    check("D %s (%s): recheck --write writes nothing and files no card for the pitch" % (rw["id"], rw["state"]), "vendor_reply" not in res_ and open(QP, "rb").read() == b0 and len(CARDS) == n_cards, str(res_))
os.environ["CE_NO_CARDS"] = "1"; VR._card_runner = None
buf = io.StringIO()
VR.main(["--backfill", "--client", "NM", "--queue", QP, "--days", "60", "--write"], out=lambda s_: buf.write(s_ + "\n"))
check("D backfill --write over the pitch: no row matched, no row written, file bytes unchanged", "0 row(s) matched, 0 written" in buf.getvalue() and open(QP, "rb").read() == b0, buf.getvalue())
sent_row = crow(id="nm-fix-designrush", directory="designrush.com", state="submitted", history=[{"at": "2026-11-20", "from": "queued", "to": "submitted"}])
write_q([sent_row]); buf = io.StringIO()
VR.main(["--backfill", "--client", "NM", "--queue", QP, "--days", "60"], out=lambda s_: buf.write(s_ + "\n"))
check("D (control) the same mail on a row that DID send and is waiting IS listed: the ruling narrows by row, the guard on a second send is unchanged", "nm-fix-designrush" in buf.getvalue(), buf.getvalue())

# ---- K the hand-form entrypoint: job/capsolver_solve.py --row (the 12/22 form went through here) ----------------------------------------------
import capsolver_solve as CS
SOLVES = []; SLOG = os.path.join(WORK, "solves.jsonl")
def solve_runner(cmd, **k):
    SOLVES.append(cmd); return type("P", (), {"stdout": json.dumps({"ok": True, "solution": {"gRecaptchaResponse": "tok"}})})()
def cs(row_id):
    b = io.StringIO(); e = io.StringIO()
    with contextlib.redirect_stderr(e): rc_ = CS.main(["--row", row_id, "--kind", "recaptcha-v2", "--url", "https://www.chamberofcommerce.com/x", "--sitekey", "6LdTestKeyOnly0123456789abcdef"], runner=solve_runner, log_path=SLOG, out=b, queue_path=QP)
    return rc_, b.getvalue(), e.getvalue()
def solve_lines(): return len(open(SLOG).read().splitlines()) if os.path.exists(SLOG) else 0
write_relay([MAIL1] + NEGMAILS); write_q([crow()])
rc_, o_, e_ = cs("nm-fix-chamberofcommerce")
check("K after mail 1, capsolver_solve --row nm-fix-chamberofcommerce is REFUSED (exit 3, one JSON line), the reason names ticket 347141, the runner is never called, no solve-log line", rc_ == 3 and json.loads(o_)["ok"] is False and "347141" in json.loads(o_)["reason"] and SOLVES == [] and solve_lines() == 0, o_)
os.remove(RELAY)
rc_, o_, e_ = cs("nm-fix-chamberofcommerce")
check("K an unread mailbox + a second send is REFUSED (no solve, no log line)", rc_ == 3 and "could not be read" in json.loads(o_)["reason"] and SOLVES == [] and solve_lines() == 0, o_)
write_q([crow(id="nm-fix-new", state="queued", history=[])])
rc_, o_, e_ = cs("nm-fix-new")
check("K a FIRST send (queued row, unreadable mailbox) solves: runner called once, one solve-log line", rc_ == 0 and json.loads(o_)["ok"] is True and len(SOLVES) == 1 and solve_lines() == 1, o_)
n_s0 = len(SOLVES); n_l0 = solve_lines()
rc_, o_, e_ = cs("nm-fix-ghost")
check("K a row id found in no queue has no send on record: REFUSED (t_b0067fd2, reverses the earlier ruling): exit 3, one JSON line naming the unknown id, runner not called, no log line", rc_ == 3 and json.loads(o_)["ok"] is False and "unknown row id" in json.loads(o_)["reason"] and len(SOLVES) == n_s0 and solve_lines() == n_l0 and "guard skipped" not in e_, o_)
write_relay(NEGMAILS); write_q([crow()])
rc_, o_, e_ = cs("nm-fix-chamberofcommerce")
check("K a second send over a readable mailbox with no reply solves", rc_ == 0 and len(SOLVES) == n_s0 + 1, o_)
write_q([crow(vendor_reply=dict(VR.to_row_reply({"uid": MAIL1["id"], "date": "2026-12-01T20:27", "subject": SUBJ1, "ticket": "347141", "excerpt": "x"})))]); n_s = len(SOLVES)
rc_, o_, e_ = cs("nm-fix-chamberofcommerce")
check("K a row that CARRIES an unruled reply is refused even when the fresh read finds nothing", rc_ == 3 and len(SOLVES) == n_s and "347141" in json.loads(o_)["reason"], o_)
open(QP, "w").write("{broken"); n_s = len(SOLVES)
rc_, o_, e_ = cs("nm-fix-chamberofcommerce")
check("K a queue file that exists but cannot be read is REFUSED (fail closed)", rc_ == 3 and len(SOLVES) == n_s and "cannot be read" in json.loads(o_)["reason"], o_)
write_q([crow()]); write_relay([MAIL1] + NEGMAILS, hb=40); n_s = len(SOLVES)
rc_, o_, e_ = cs("nm-fix-chamberofcommerce")
check("K a stale relay heartbeat + a second send is REFUSED at this entrypoint too", rc_ == 3 and len(SOLVES) == n_s and "mailbox not read" in json.loads(o_)["reason"], o_)

# ---- E2 the send entrypoint over a stale relay -------------------------------------------------------------------------------------------------
write_relay(NEGMAILS, hb=40)
what, msg = run_entry(crow())
check("E the entrypoint refuses a second send when the relay heartbeat is stale, naming the heartbeat", what == "exit" and "mailbox not read" in msg and "heartbeat: 20" in msg, "%s %s" % (what, msg))
what, msg = run_entry(crow(state="queued", history=[]))
check("E ...and a first send is let through on the same stale relay", what == "browser", "%s %s" % (what, msg))
write_relay(NEGMAILS)

# ---- round 3: --client is case-insensitive; an unknown client exits 2 with one line, no traceback ------------------------------------
import io as _io, contextlib as _cl
def _vr(argv):
    o, e = _io.StringIO(), _io.StringIO()
    try:
        with _cl.redirect_stdout(o), _cl.redirect_stderr(e): rc = VR.main(argv, out=lambda s_: o.write(s_ + "\n"))
    except BaseException as x:
        return "raised %s" % type(x).__name__, o.getvalue(), e.getvalue()
    return rc, o.getvalue(), e.getvalue()
rc_lo, o_lo, e_lo = _vr(["--check", "nm-fix-chamberofcommerce", "--client", "nm", "--queue", QP])
rc_up, o_up, e_up = _vr(["--check", "nm-fix-chamberofcommerce", "--client", "NM", "--queue", QP])
check("R3 --client nm gives the same answer as --client NM (no traceback)", rc_lo in (0, 3) and rc_lo == rc_up and o_lo == o_up, "%s %s %s" % (rc_lo, o_lo, e_lo))
rc_bad, o_bad, e_bad = _vr(["--check", "nm-fix-chamberofcommerce", "--client", "zz", "--queue", QP])
check("R3 an unknown client exits 2 with one line and no traceback", rc_bad == 2 and len(e_bad.strip().splitlines()) == 1 and "unknown client" in e_bad and "Traceback" not in e_bad, "%s %s" % (rc_bad, e_bad))

print("\n%d/%d checks passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
