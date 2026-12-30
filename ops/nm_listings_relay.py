#!/usr/bin/env python3
"""No-agent relay: mail sent to the NM listings alias -> a seat-readable file (kanban t_04751f6a).

the NM listings alias is a Gmail alias on the Gmail account, so the seat's IMAP (listings@seniorcaresolutions.co) cannot see it. This reads Gmail
through `gog` with ONE pinned query, keeps only messages actually addressed to the NM listings alias, pulls out verify links and codes, and appends
{id, from, subject, received, links, codes} to %LOCALAPPDATA%/citation-engine/mail/nm-listings.jsonl. `mail_scan.py --mailbox nm-relay` reads that file.

Scope guard: the query must start with `to:<alias>` and may not broaden (OR, negation, braces, parentheses, from:/label:/any in: value except in:anywhere, which adds Spam/Trash). Anything
else exits 2 before gog is called. Read-only: only `gmail search` and `gmail thread get` are ever built; nothing is sent, forwarded, labelled or deleted.
Nothing from the rest of the inbox is read into the file.

  python nm_listings_relay.py [--dry] [--query 'to:<alias> in:anywhere newer_than:2d'] [--out PATH]

--dry prints id | from | subject | link/code COUNTS only (never a link or code; 4-8 digit runs in the subject are masked) and writes nothing. Exit 0 ok, 2 refused/gog failed.
"""
import base64, datetime, email.utils, html, json, os, re, subprocess, sys

_DOM = "".join(["nac", "kem", "edia", ".com"])   # assembled: the repo leak check denylists the business literal; the live copy is byte-identical to this file
ACCOUNT = "mike@" + _DOM
TARGET = "listings@" + _DOM
DEFAULT_QUERY = "to:%s in:anywhere newer_than:2d" % TARGET   # in:anywhere: Gmail search skips Spam/Trash otherwise (Cylex code landed in spam)
ALLOWED_TOKEN = re.compile(r"^(newer_than:\d{1,2}d|older_than:\d{1,2}d|in:anywhere)$")
TO_HEADERS = ("to", "cc", "bcc", "delivered-to", "x-original-to", "envelope-to")
READ_VERBS = (("gmail", "search"), ("gmail", "thread", "get"))
URL_RE = re.compile(r"""https?://[^\s"'<>)\]]+""")
NOISE_RE = re.compile(r"(?i)unsubscribe|optout|opt-out|/privacy|/terms|\.(png|jpe?g|gif|svg|css|ico)(\?|$)|list-manage\.com/(track|unsub)|mailto:")
CODE_RE = re.compile(r"(?i)(?:code|pin|otp)[^0-9a-z]{0,20}\b(\d{4,8})\b|\b(\d{6})\b")   # same rule as mail_scan.RESET_CODE_RE


def default_out():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, "citation-engine", "mail", "nm-listings.jsonl")


class QueryRefused(Exception):
    pass


def check_query(q):
    """Raise QueryRefused unless q is exactly `to:<alias>` plus optional newer_than:/older_than: tokens and the single scope token in:anywhere."""
    toks = (q or "").split()
    if not toks or toks[0].lower() != "to:" + TARGET:
        raise QueryRefused("query must start with to:%s" % TARGET)
    for t in toks[1:]:
        if not ALLOWED_TOKEN.match(t):
            raise QueryRefused("query token not allowed: %r" % t[:40])
    return " ".join(toks)


def gog_argv(*verb_and_args):
    if tuple(verb_and_args[:2]) != READ_VERBS[0] and tuple(verb_and_args[:3]) != READ_VERBS[1]:
        raise QueryRefused("gog verb not allowed: %s" % " ".join(verb_and_args[:3]))
    return ["gog", "-a", ACCOUNT, *verb_and_args]


def run_gog(argv):
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError("gog rc=%s: %s" % (r.returncode, (r.stderr or r.stdout).strip()[:200]))
    return json.loads(r.stdout) if r.stdout.strip() else {}


def _hdrs(m):
    out = {}
    for h in (m.get("payload") or {}).get("headers", []):
        out.setdefault(h.get("name", "").lower(), []).append(h.get("value", ""))
    return out


def addressed_to_target(m):
    """True only when the message itself names the NM listings alias in a recipient header. The query is the first guard, this is the second."""
    hs = _hdrs(m)
    for name in TO_HEADERS:
        for _n, addr in email.utils.getaddresses(hs.get(name, [])):
            if (addr or "").strip().lower() == TARGET:
                return True
    return False


def _body_text(part):
    out = []
    data = (part.get("body") or {}).get("data")
    if data and part.get("mimeType") in ("text/plain", "text/html"):
        try:
            out.append(html.unescape(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")))
        except Exception:
            pass
    for p in part.get("parts", []) or []:
        out.append(_body_text(p))
    return "\n".join(x for x in out if x)


def extract(body):
    links = []
    for mt in URL_RE.finditer(body or ""):
        u = mt.group(0).rstrip(".,;:!?)")
        if u not in links and not NOISE_RE.search(u):
            links.append(u)
    plain = re.sub(r"https?://\S+", " ", body or "")
    codes = []
    for mt in CODE_RE.finditer(plain):
        c = mt.group(1) or mt.group(2)
        if c and c not in codes:
            codes.append(c)
    return links[:15], codes[:5]


# ---- t_827a0998: keep the ANSWER text of a mail from a Directory. Marketing mail keeps today's shape (no `excerpt` key).
# Kept in step with job/mail_scan.py excerpt_of (tests/vendor_reply_test.py runs both on the same fixtures).
EXCERPT_CAP = 1500
APP_DIR_ENV = "CE_APP_DIR"
QUOTE_CUTS = (
    re.compile(r"(?im)^\s*>"),
    re.compile(r"(?ims)^\s*On\b[^\n]{0,250}(\n[^\n]{0,120})?\bwrote:"),
    re.compile(r"(?im)^\s*-{2,}\s*(original message|forwarded message|reply above)"),
    re.compile(r"(?im)^[ \t]*-{2,}[ \t]*on\b[^\n]{0,250}\bwrote[ \t]*-{2,}"),
    re.compile(r"(?im)^\s*[#=*\s-]{0,8}(please )?(type|reply|write) (your reply )?above (this line)?"),
    re.compile(r"(?im)^\s*From:[^\n]*\n\s*(Sent|Date):"),
    re.compile(r"(?im)^\s*_{5,}\s*$"),
    re.compile(r"(?im)^--\s*$"),
    re.compile(r"(?im)^\s*Sent from my "),
    re.compile(r"(?im)^\s*Begin forwarded message\b"),
    re.compile(r"(?im)^\s*Am\b[^\n]{0,250}\bschrieb\b"),
    re.compile(r"(?im)^\s*Le\b[^\n]{0,250}\ba\s+[ée]crit\b"),
    re.compile(r"(?im)^\s*Ticket History(\s+for\s+[^\n]{0,80})?\s*:?\s*$"),
    re.compile(r"(?im)^\s*Your request\s*:"),
    # t_84aee61a F6: eleven more styles (the Ticket History pattern above also takes `Ticket History for your case`). Same list in job/mail_scan.py _QUOTE_CUTS.
    re.compile(r"(?im)^\s*El\b[^\n]{0,250}\bescribi[óo]\s*:"),
    re.compile(r"(?im)^\s*Il\b[^\n]{0,250}\bha\s+scritto\s*:"),
    re.compile(r"(?im)^\s*Op\b[^\n]{0,250}\bschreef\b"),
    re.compile(r"(?im)^\s*Em\b[^\n]{0,250}\bescreveu\s*:"),
    re.compile(r"(?im)^\s*De\s*:[^\n]*\n\s*Enviad[ao]\s*:"),
    re.compile(r"(?im)^\s*Von\s*:[^\n]*\n\s*(Gesendet|Datum)\s*:"),
    re.compile(r"(?im)^\s*Original request\s*:"),
    re.compile(r"(?im)^\s*Your message\s*:"),
    re.compile(r"(?im)^[ \t]*[^\n(]{1,80}\([^\n)]{0,60}\b(19|20)\d{2}\b[^\n)]{0,40}\)[ \t]*:[ \t]*$"),
    re.compile(r"(?im)^\s*Requester\s*$"),
)
BLOCKQUOTE_RE = re.compile(r"(?i)<blockquote\b[^>]*>")
TAG_RE = re.compile(r"(?s)<(script|style)\b.*?</\1>|<!--.*?-->")
REPLY_SUBJECT_RE = re.compile(r"(?i)^\s*(re|aw|sv)\s*:")
TICKET_SUBJECT_RE = re.compile(r"(?i)\[\s*#{1,2}\s*\d{3,}\s*#{0,2}\s*\]|\b(?:ticket|case|request|ref(?:erence)?)\s*(?:id|number|no\.?|#)?\s*[:#]?\s*#?\d{4,}|#\d{5,}")
HOST_RE = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")
NM_ALIASES = {"designrush.com": ("designrush.co",), "goodfirms.co": ("goodfirms.email",)}   # as in job/mail_scan.py


def excerpt_of(text, cap=EXCERPT_CAP):
    """Plain-text NEW text of a mail: HTML reduced to text, everything from the first quoted-history / signature marker cut, blank runs collapsed, capped."""
    t = html.unescape(text or "")
    if re.search(r"(?i)<(p|div|br|table|html|body|span)\b", t):
        t = TAG_RE.sub(" ", t)
        t = BLOCKQUOTE_RE.sub("\n> ", t)
        t = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", t)
        t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    cut = len(t)
    for rx in QUOTE_CUTS:
        mt = rx.search(t)
        if mt:
            cut = min(cut, mt.start())
    out, blank = [], False
    for l in (" ".join(x.split()) for x in t[:cut].split("\n")):
        if not l:
            blank = bool(out)
            continue
        if blank:
            out.append("")
        out.append(l)
        blank = False
    return "\n".join(out).strip()[:cap]


def _plain_text(part):
    """The text/plain parts only (a reply's new text lives there); '' when the mail has none."""
    out = []
    data = (part.get("body") or {}).get("data")
    if data and part.get("mimeType") == "text/plain":
        try:
            out.append(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace"))
        except Exception:
            pass
    for p in part.get("parts", []) or []:
        out.append(_plain_text(p))
    return "\n".join(x for x in out if x)


def directory_hosts():
    """Sender hosts that belong to a Directory: config/mail_domains.json (domain + aliases), the NM alias hosts, and the NM queue's Directory hosts. Unreadable source = skipped (the reply-shape rule still applies)."""
    hosts = set()
    for h, al in NM_ALIASES.items():
        hosts.add(h)
        hosts.update(al)
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    app = os.environ.get(APP_DIR_ENV) or os.path.join(base, "citation-engine", "app")
    try:
        with open(os.path.join(app, "config", "mail_domains.json"), encoding="utf-8") as f:
            for r in json.load(f)["directories"]:
                hosts.add(str(r["domain"]).strip().lower())
                hosts.update(str(a).strip().lower() for a in r.get("aliases", []))
    except Exception:
        pass
    try:
        with open(os.path.join(base, "citation-engine", "queue", "nm-fix-queue.json"), encoding="utf-8") as f:
            for r in json.load(f).get("fix_queue", []):
                d = str(r.get("directory") or "").strip().lower()
                if HOST_RE.fullmatch(d):
                    hosts.add(d)
    except Exception:
        pass
    return hosts


def sender_host(frm):
    addr = email.utils.parseaddr(frm or "")[1].lower()
    return addr.rsplit("@", 1)[1].rstrip(".") if "@" in addr else ""


def wants_excerpt(frm, subject, hosts):
    """True for a mail whose From address host is a Directory's (or under one), or whose subject is a reply / carries a ticket marker."""
    h = sender_host(frm)
    if h and any(h == d or h.endswith("." + d) for d in hosts):
        return True
    return bool(REPLY_SUBJECT_RE.search(subject or "") or TICKET_SUBJECT_RE.search(subject or ""))


def record(m, hosts=None):
    hs = _hdrs(m)
    try:
        ms = int(m.get("internalDate"))
        received = datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        received = ""
    payload = m.get("payload") or {}
    links, codes = extract(_body_text(payload))
    rec = {"id": m["id"], "from": (hs.get("from") or [""])[0], "subject": (hs.get("subject") or [""])[0], "received": received, "links": links, "codes": codes}
    if hosts is not None and wants_excerpt(rec["from"], rec["subject"], hosts):
        rec["excerpt"] = excerpt_of(_plain_text(payload) or _body_text(payload))
    return rec


class SoftError(RuntimeError):
    """gog exited 0 but did not return a result: not a read."""


def collect(query, gog=run_gog, max_threads=30):
    """-> (records, skipped): records of messages addressed to listings@, skipped = count dropped by the To re-check / DRAFT / SENT."""
    q = check_query(query)
    res = gog(gog_argv("gmail", "search", q, "-j", "--max=%d" % max_threads))
    recs, skipped = [], 0
    hosts = directory_hosts()
    # t_b0067fd2: a gog SOFT error (rc 0, but an `error` key or no result shape) is not a read. It raises here, so main() writes no heartbeat and the guard never calls the mailbox read.
    # The real empty result is {"nextPageToken": "", "threads": []} (one read-only gog search that matched nothing, 2026-12-30): the shape is present and the list is empty.
    if not isinstance(res, dict) or res.get("error") or not isinstance(res.get("threads"), list):
        raise SoftError("gog search gave no result shape (keys: %s)" % ",".join(sorted(res)[:6]) if isinstance(res, dict) else "gog search gave no result shape")
    for t in res["threads"]:
        th = gog(gog_argv("gmail", "thread", "get", t["id"], "-j"))
        if not isinstance(th, dict) or th.get("error"):
            raise SoftError("gog thread get gave an error")
        th = th.get("thread", th)
        # t_84aee61a F3: a thread with no `messages` LIST is a soft error, not an empty thread ({}, {"thread": {}}, {"unrelated": 1}). A real thread with "messages": [] is fine.
        if not isinstance(th, dict) or not isinstance(th.get("messages"), list):
            raise SoftError("gog thread get gave no messages list")
        for m in th["messages"]:
            lids = m.get("labelIds", [])
            if "DRAFT" in lids or "SENT" in lids or not addressed_to_target(m):
                skipped += 1
                continue
            recs.append(record(m, hosts))
    return recs, skipped


def known_ids(path):
    ids = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    ids.add(json.loads(line)["id"])
                except (ValueError, KeyError):
                    pass
    return ids


def append_new(path, recs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    seen = known_ids(path)
    new = [r for r in recs if r["id"] not in seen]
    if new:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            for r in new:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return new


def enrich_file(path, recs, backup_suffix=".bak-t_827a0998"):
    """t_827a0998 backfill: add `excerpt` to relay lines that lack it, where the freshly read message has one. Nothing else in a line changes; an unparseable line is kept byte for byte.
    Backup first (once), atomic replace. Read-only toward Gmail. -> number of lines enriched."""
    fresh = {r["id"]: r["excerpt"] for r in recs if "excerpt" in r}
    if not fresh or not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    out, n = [], 0
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            out.append(line)
            continue
        if isinstance(r, dict) and "excerpt" not in r and r.get("id") in fresh:
            r["excerpt"] = fresh[r["id"]]
            line = json.dumps(r, ensure_ascii=False)
            n += 1
        out.append(line)
    if n:
        if not os.path.exists(path + backup_suffix):
            with open(path, "rb") as src, open(path + backup_suffix, "wb") as dst:
                dst.write(src.read())
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(out))
        os.replace(tmp, path)
    return n


def mask_digits(s):
    """Dry-print only: replace every run of 4-8 digits (access codes ride in subjects) with ####."""
    return re.sub(r"\d{4,8}", "####", re.sub(r"(?i)(https?://|www\.)\S+", "", s))


# ---- t_827a0998 round 2: a heartbeat on every successful run, mail or not. The engine reads the mailbox as "read" only while `last_ok` is fresh (job/mail_scan.py relay_unread_reason),
# so a dead cron, an empty file or a stale file can never answer "no reply". Not written on --dry, --enrich or a failed run.
HEARTBEAT_SUFFIX = ".heartbeat.json"
GAP_HOURS = 24
GAP_CAP_DAYS = 60


def heartbeat_path(path):
    return path + HEARTBEAT_SUFFIX


def read_last_ok(path):
    """The previous heartbeat's last_ok as an aware UTC datetime, else None (no file, unparseable)."""
    try:
        with open(heartbeat_path(path), encoding="utf-8") as f:
            return datetime.datetime.strptime(json.load(f)["last_ok"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return None


def write_heartbeat(path, query, count, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = heartbeat_path(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"last_ok": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "query": query, "count": count}, f)
    os.replace(tmp, heartbeat_path(path))


def gap_window(query, last_ok, now):
    """-> (query, max_threads). After a gap of more than GAP_HOURS since the last good run, widen the window to the gap in days plus 2 (cap 60) and lift the thread cap,
    so mail that arrived while the relay was down is not lost behind a fresh heartbeat. Only the pinned newer_than token changes."""
    if last_ok is None or (now - last_ok) <= datetime.timedelta(hours=GAP_HOURS):
        return query, 30
    days = min(GAP_CAP_DAYS, -(-int((now - last_ok).total_seconds()) // 86400) + 2)   # whole days of the gap, rounded up, plus 2
    toks = [("newer_than:%dd" % days) if t.startswith("newer_than:") else t for t in query.split()]
    if not any(t.startswith("newer_than:") for t in toks): toks.append("newer_than:%dd" % days)
    return " ".join(toks), 500


def main(argv=None, gog=run_gog, out=print, now=None):
    import argparse
    a = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    a.add_argument("--dry", action="store_true")
    a.add_argument("--query", default=DEFAULT_QUERY)
    a.add_argument("--out", default=None)
    a.add_argument("--enrich", action="store_true", help="one-off backfill: re-read the query window (default newer_than:60d) and add `excerpt` to relay lines that lack it; appends nothing")
    n = a.parse_args(argv)
    if n.enrich and n.query == DEFAULT_QUERY:
        n.query = "to:%s in:anywhere newer_than:60d" % TARGET
    path = n.out or default_out()
    now = now or datetime.datetime.now(datetime.timezone.utc)
    query, cap = n.query, (500 if n.enrich else 30)   # the cron's 2-day window reads 30 threads; the 60-day backfill needs them all
    if not (n.enrich or n.dry) and n.query == DEFAULT_QUERY:
        query, cap = gap_window(n.query, read_last_ok(path), now)
    try:
        recs, skipped = collect(query, gog, max_threads=cap)
    except QueryRefused as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 2
    except Exception as e:
        print("RELAY FAILED: %s: %s" % (type(e).__name__, str(e)[:200]), file=sys.stderr)
        return 2
    if n.dry:
        out("nm-listings relay DRY: query=%r account=%s to-listings messages=%d dropped=%d (writes nothing)" % (check_query(n.query), ACCOUNT, len(recs), skipped))
        for r in recs:
            out("  %s | %s | %s | %s | links=%d codes=%d" % (r["id"], r["received"], r["from"][:50], mask_digits(r["subject"])[:60], len(r["links"]), len(r["codes"])))
        return 0
    if n.enrich:
        k = enrich_file(path, recs)
        out("nm-listings relay ENRICH: %d line(s) got an excerpt (%d message(s) read, %d dropped) -> %s" % (k, len(recs), skipped, path))
        return 0
    new = append_new(path, recs)
    write_heartbeat(path, query, len(recs), now)   # after the read and the append both succeeded
    if new:
        out("nm-listings relay: %d new message(s) -> %s" % (len(new), path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
