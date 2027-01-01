"""listings@ approval scan (kanban t_6b1e01ff). Moderated Directories with no account (bbb, loc8nearme, businessyab, discoverourtown) give no permalink at submit;
they mail listings@ when the listing is approved / "now live". This reads those mails and pulls the listing URL out of them, so recheck can read the public page.

Read-only: IMAP EXAMINE + BODY.PEEK (nothing marked read, nothing deleted, nothing sent). Never prints a mail body or the mailbox credentials; the report is
row | mail found (date + subject) | URL.

  python job/mail_scan.py [--days 30] [--directory bbb.org ...]       (needs LISTINGS_IMAP_HOST/PORT/USER/PASSWORD in the environment, like the build runner)

find_approval() is pure: hand it message dicts and it needs no network.
"""
import businesses as BZ
import email, email.utils, html, imaplib, json, os, re, sys, datetime
import buildqueue as Q
from email.header import decode_header, make_header
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# t_2b13224d: Directory -> the mail domain (+ alias sender domains) lives in config/mail_domains.json, so the operating seat adds a Directory without a code edit.
# approval:true rows are the approval-mail scan set (SCAN_DIRECTORIES, read by recheck); the rest are presence/headers/verify/reset only. A missing or broken file raises at import: never an empty map that reads as "no mail".
MAIL_DOMAINS_PATH = os.path.join(HERE, "..", "config", "mail_domains.json")
_HOST_RE = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")


class MailDomainOverlap(ValueError): pass


def load_mail_domains(path=None):
    """-> {directory: {"domain", "aliases", "approval"}}. Raises ValueError on an unreadable or malformed file."""
    try:
        with open(path or MAIL_DOMAINS_PATH, encoding="utf-8") as f: rows = json.load(f)["directories"]
        out = {}
        for r in rows:
            d, dom = r["directory"].strip().lower(), r["domain"].strip().lower()
            al = tuple(x.strip().lower() for x in r.get("aliases", []))
            if not (_HOST_RE.fullmatch(d) and _HOST_RE.fullmatch(dom) and all(_HOST_RE.fullmatch(x) for x in al)):
                raise ValueError("bad host in %r" % (r,))
            out[d] = {"domain": dom, "aliases": al, "approval": bool(r.get("approval"))}
        if not out: raise ValueError("no directories")
        seen = []   # t_19510826: one sender host (or a host under/over it) on two Directory rows would count one site's mail for the other; refuse, never guess
        for d, r in out.items():   # an alias is compared with every other row's aliases AND its domain; domain vs domain is not checked
            for kind, h in [("alias", x) for x in r["aliases"]] + [("domain", r["domain"])]:
                for d2, k2, h2 in seen:
                    if d2 != d and "alias" in (kind, k2) and (h == h2 or h.endswith("." + h2) or h2.endswith("." + h)):
                        raise MailDomainOverlap("%s %s on row %s overlaps %s %s on row %s: a shared sender needs a body or To check" % (kind, h, d, k2, h2, d2))
                seen.append((d, kind, h))
        return out
    except MailDomainOverlap:
        raise   # full text: both row names, never cut
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise ValueError("mail_domains.json unreadable: %s: %s" % (type(e).__name__, str(e)[:100]))


MAIL_DOMAINS = load_mail_domains()
SCAN_DIRECTORIES = {d: r["domain"] for d, r in MAIL_DOMAINS.items() if r["approval"]}
APPROVED_RE = re.compile(r"(?i)\b(now live|is live|went live|has been (approved|published|activated|accepted)|was (approved|published|accepted)|(approved|published) and (is )?(now )?(live|visible|active)|"
                         r"listing (is )?(now )?(live|published|active|approved)|congratulations|accreditation is complete|profile is (now )?(live|published|active))\b")
# "will be visible once approved" / "pending approval" are the submit receipt, not an approval.
PENDING_RE = re.compile(r"(?i)(once|until|after|when|if) (it is |it's |your (listing|business) is |we |our team )?(approved|reviewed|verified)|pending (review|approval)|awaiting (review|approval)|will be (reviewed|visible)|under review|we('| a)re reviewing|thank you for (submitting|your submission)")
URL_RE = re.compile(r"""https?://[^\s"'<>)\]]+""")
# Paths that are the way INTO a Directory or a mail action, never the listing itself.
NOT_LISTING_RE = re.compile(r"(?i)/(log-?in|sign-?in|signin|register|sign-?up|unsubscribe|optout|opt-out|preferences|account|dashboard|my-|payment|checkout|add(-|_)?(business|listing)?|get-listed|thank-?you[^/]*|verify|confirm|activate|contact|help|support|privacy|terms|about)([/?#.]|$)|unsubscribe|[?&](unsubscribe|optout)=")
TRACKING_HOSTS = ("list-manage.com", "sendgrid.net", "mandrillapp.com", "mailchimp.com", "click.", "links.", "email.", "track.")


def _brand(domain): return domain.split(".")[0]


def _slug_hits(url, name):
    """How many name words (3+ letters) appear in the URL: a listing URL carries the business name, a footer link does not."""
    words = [w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if len(w) > 2 and w not in ("and", "the")]
    low = url.lower()
    return sum(1 for w in words if w in low)


def host_ok(url, domain):
    h = (urlparse(url).hostname or "").lower()
    return h == domain or h.endswith("." + domain)


def candidate_urls(text, domain):
    seen = []
    for m in URL_RE.finditer(html.unescape(text or "")):
        u = m.group(0).rstrip(".,;:!?)")
        if u not in seen and host_ok(u, domain) and not NOT_LISTING_RE.search(urlparse(u).path + ("?" + urlparse(u).query if urlparse(u).query else "")):
            if (urlparse(u).path or "/").strip("/") == "": continue   # the bare homepage is not a listing
            seen.append(u)
    return seen


def gate_ok(directory, url):
    """The permalink gate (permalink.is_permalink + listing.is_permalink): True only for a record page of the Directory. A search, category or entry-form URL is refused."""
    import permalink as PL, listing as L
    return bool(PL.is_permalink(directory, url)[0] and L.is_permalink(directory, url))


def is_approval(subject, body):
    """True for an approval / 'now live' mail. A mail that only says the listing WILL be visible once approved is the submit receipt."""
    s, b = subject or "", body or ""
    if APPROVED_RE.search(s): return True
    if not APPROVED_RE.search(b): return False
    return not (PENDING_RE.search(s) or (PENDING_RE.search(b) and not APPROVED_RE.search(re.sub(PENDING_RE, " ", b))))


_OPEN_DOMAINS = False   # set by --mailbox nm-relay only; SCC (listings) keeps the fixed SCAN_DIRECTORIES list


NM_ALIASES = {"designrush.com": ("designrush.co",), "goodfirms.co": ("goodfirms.email",)}   # explicit per-directory alias hosts (nm-relay only)


_QUEUE_DIRS = frozenset()   # SCC mode: every `directory` in the SCC queue, set per run by _main (read-only); empty if the queue cannot be read


def _load_queue_dirs(path):
    """-> (rows or None, frozenset of queue directories). An unreadable queue: data file only, said on stderr."""
    try:
        rows = Q.load_all_rows(path)
        return rows, frozenset(str(r.get("directory") or "").strip().lower() for r in rows)
    except Exception as e:   # unreadable or malformed queue: never fatal for the map
        print("QUEUE NOT READ (%s): Directories map from config/mail_domains.json only" % type(e).__name__, file=sys.stderr)
        return None, frozenset()


def _domain_of(directory):
    """t_5b3b4a3f: the domain a Directory's mail carries. SCC: only SCAN_DIRECTORIES. nm-relay: an unlisted dotted name is its own domain (matched by From domain and link host)."""
    r = MAIL_DOMAINS.get((directory or "").strip().lower())
    d = r["domain"] if r else None
    if not d:
        q = (directory or "").strip().lower()
        if q in _QUEUE_DIRS and _HOST_RE.fullmatch(q): d = q   # t_2b13224d: a queue row's directory maps to itself; the data file (above) overrides or extends it
    if d or not _OPEN_DOMAINS: return d
    d = (directory or "").strip().lower()
    return d if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", d) else None   # a bare host token only: 'yahoo.com (local.yahoo.com)' opens nothing


def _alias_hosts(domain):
    """Alias sender hosts the data file lists for `domain` (SCC mode)."""
    return {a for r in MAIL_DOMAINS.values() if r["domain"] == domain for a in r["aliases"]}


def _unmapped(directories):
    """t_2b13224d: the Directories this scan cannot see. A 0 count for one of these would read as 'no mail'."""
    return [d for d in directories if not _domain_of(d)]


def _refuse_unmapped(directories):
    bad = _unmapped(directories)
    for d in bad: print("DIRECTORY NOT MAPPED: %s (not a queue row directory and not in config/mail_domains.json)" % d, file=sys.stderr)
    return bool(bad)


def mail_is_from(msg, domain):
    b = _brand(domain)
    frm = (msg.get("from") or "").lower()
    fh = re.search(r"@([a-z0-9.-]+)", frm)   # t_24ffb698: a From on ANOTHER domain with the same brand (yellowpages.com vs .net) is not this Directory
    fh = fh.group(1).rstrip(".") if fh else ""
    import catalog_domains as CD   # only a DIFFERENT Catalog domain is another site; alias TLDs (tupalo.co, acompio.com) are not in the Catalog and still match
    own = lambda h, d: h == d or h.endswith("." + d)
    cat = CD.domains()   # None = Catalog unreadable: fail closed, a same-brand From on another host is rejected
    other_site = bool(fh) and not own(fh, domain) and (any(own(fh, d) for d in cat if d != domain) if cat is not None else b in fh.split("."))
    if _OPEN_DOMAINS:   # nm-relay: the From ADDRESS host decides; a display name or lookalike host (notn49.com, n49.com.evil.io) never counts
        ph = from_domain(msg.get("from") or "").lower().rstrip(".")   # parseaddr addr-spec host only; "-" = none
        mixed = {h.rstrip(".") for h in re.findall(r"@([a-z0-9.-]+)", frm)} != {ph}   # a second @host anywhere in the From (display-name spoof) rejects it
        from_ok = ph != "-" and not mixed and any(own(ph, d) for d in (domain, *NM_ALIASES.get(domain, ())))   # domain, subdomain, or explicit alias host; no brand/TLD logic
        return from_ok or any(host_ok(u, domain) for u in URL_RE.findall(msg.get("body") or "")[:40])
    ph = from_domain(msg.get("from") or "").lower().rstrip(".")   # t_2b13224d: an alias sender (usaonline.us for kentuckyonline.us) listed in config/mail_domains.json; the From ADDRESS host decides, no display-name spoof
    alias_ok = ph != "-" and {h.rstrip(".") for h in re.findall(r"@([a-z0-9.-]+)", frm)} == {ph} and any(own(ph, a) for a in _alias_hosts(domain))
    return alias_ok or (b in frm and not other_site) or any(host_ok(u, domain) for u in URL_RE.findall(msg.get("body") or "")[:40])


def find_approval(directory, messages, name=None):
    """-> {"uid", "date", "subject", "url"} for the NEWEST approval mail of `directory` that carries a listing URL on its domain, else None. Pure.
    messages: dicts with uid, from, subject, body (text or html, unescaped), date (iso, optional). The URL with the most business-name words wins, then the first."""
    domain = _domain_of(directory)
    if not domain: return None
    mine = [m for m in messages if mail_is_from(m, domain) and is_approval(m.get("subject"), m.get("body"))]
    for m in sorted(mine, key=lambda x: (x.get("date") or "", x.get("uid") or 0), reverse=True):
        urls = [u for u in candidate_urls(m.get("body"), domain) if gate_ok(directory, u)]   # t_bbc32230: a search / category / non-listing URL never leaves the scan
        if not urls: continue
        best = max(urls, key=lambda u: (_slug_hits(u, name), -urls.index(u)))
        return {"uid": m.get("uid"), "date": m.get("date"), "subject": (m.get("subject") or "")[:120], "url": best}
    return None


# ---- t_2d15878c: password-reset mails (bbb, businessyab). The link is printed to the terminal ONLY: never written to the repo, the queue or a note.
RESET_SUBJECT_RE = re.compile(r"(?i)(reset|forgot|recover|change)[^a-z]{0,3}(your )?(password|login|account)|password (reset|recovery|change)")
RESET_PATH_RE = re.compile(r"(?i)(reset|recover|forgot|new[-_]?password|change[-_]?password|set[-_]?password|password)[-_/a-z]*([/?=#&]|$)|[?&](token|code|key|hash)=")
RESET_CODE_RE = re.compile(r"(?i)(?:code|pin|otp)[^0-9a-z]{0,20}\b(\d{4,8})\b|\b(\d{6})\b")   # a labelled code, else a lone 6-digit number in a reset mail


def reset_urls(text, domain):
    out = []
    for m in URL_RE.finditer(html.unescape(text or "")):
        u = m.group(0).rstrip(".,;:!?)")
        p = urlparse(u)
        if u in out or not host_ok(u, domain): continue
        if re.search(r"(?i)unsubscribe|/privacy|/terms", p.path): continue
        if RESET_PATH_RE.search(p.path + ("?" + p.query if p.query else "")): out.append(u)
    return out


def find_reset(directory, messages):
    """-> {"uid","date","subject","url","code"} for the NEWEST password-reset mail from `directory` (a link on its own domain, and/or a numeric code), else None. Pure.
    bbb says it sends a CODE; businessyab says instructions: either is returned. The caller prints it; nothing here stores it."""
    domain = _domain_of(directory)
    if not domain: return None
    for m in sorted([x for x in messages if mail_is_from(x, domain)], key=lambda x: (x.get("date") or "", x.get("uid") or 0), reverse=True):
        subj, body = m.get("subject") or "", m.get("body") or ""
        if not (RESET_SUBJECT_RE.search(subj) or re.search(r"(?i)reset your password|password reset", body)): continue
        urls = reset_urls(body, domain)
        cm = RESET_CODE_RE.search(re.sub(r"https?://\S+", " ", html.unescape(body)))
        code = (cm.group(1) or cm.group(2)) if cm else None
        if urls or code: return {"uid": m.get("uid"), "date": m.get("date"), "subject": subj[:120], "url": urls[0] if urls else None, "code": code}
    return None


def presence(directory, messages):
    """-> (mail_count, hit, folders): mails from the Directory's domain, the newest reset hit (or None), and the folders it was found in. Pure."""
    domain = _domain_of(directory)
    mine = [x for x in messages if domain and mail_is_from(x, domain)]
    return len(mine), find_reset(directory, mine), sorted({x.get("folder") or "INBOX" for x in mine})


def presence_main(directories, days, messages=None, out=print, folders="all"):
    """`--presence`: yes/no only (t_89f4aebf): per Directory, how many mails exist, which folders, and 'code present: yes/no'. Never prints a code, link or body."""
    if _refuse_unmapped(directories): return 2   # t_2b13224d
    try: msgs = messages if messages is not None else read_messages(days=days, folders=folders)
    except Exception as e:
        print("MAILBOX NOT READ: %s" % (type(e).__name__ + ": " + str(e)[:100]), file=sys.stderr); return 2
    for d in directories:
        n, hit, fl = presence(d, msgs)
        out("%s | mails from the Directory: %d | folders: %s | reset mail: %s | code present: %s | link present: %s" % (
            d, n, ", ".join(fl) or "-", "yes" if hit else "no", "yes" if hit and hit["code"] else "no", "yes" if hit and hit["url"] else "no"))
    return 0


SUBJECT_SCRUB_RE = re.compile(r"https?://\S+|\d{4,}")


def scrub_subject(subject):
    """A subject may carry a code or a link (`Your code is 482913`): digit runs of 4+ and URLs are masked before anything is printed."""
    return SUBJECT_SCRUB_RE.sub("[x]", " ".join((subject or "").split()))[:100]


def from_domain(frm):
    addr = email.utils.parseaddr(frm or "")[1].lower()
    return addr.rsplit("@", 1)[1] if "@" in addr else "-"


def header_rows(directory, messages):
    """-> [{folder, date, from_domain, to, subject}] for every mail that belongs to `directory` (newest first). HEADERS ONLY: never the body, a code or a link. Pure."""
    domain = _domain_of(directory)
    if not domain: return []
    mine = [m for m in messages if mail_is_from(m, domain)]
    return [{"folder": m.get("folder") or "INBOX", "date": m.get("date") or "-", "from_domain": from_domain(m.get("from")),
             "to": ", ".join(m.get("to") or []) or "-", "subject": scrub_subject(m.get("subject"))}
            for m in sorted(mine, key=lambda x: (x.get("date") or "", x.get("uid") or 0), reverse=True)]


def headers_main(directories, days, messages=None, out=print, folders="all"):
    """`--presence --headers`: per matching mail, one line: folder | date | From domain | To address | Subject. Batch 22 reads it to learn which address bbb writes to."""
    if _refuse_unmapped(directories): return 2   # t_2b13224d
    try: msgs = messages if messages is not None else read_messages(days=days, folders=folders)
    except Exception as e:
        print("MAILBOX NOT READ: %s" % (type(e).__name__ + ": " + str(e)[:100]), file=sys.stderr); return 2
    for d in directories:
        rows = header_rows(d, msgs)
        out("%s | %d matching mail(s)" % (d, len(rows)))
        for r in rows: out("  %s | %s | from @%s | to %s | %s" % (r["folder"], r["date"], r["from_domain"], r["to"], r["subject"]))
    return 0


def reset_main(directories, days, messages=None, out=print, folders="inbox"):
    """`--reset-link`: print the newest reset link / code per Directory to stdout. Read-only mail access. Exit 0 found, 1 none, 2 mailbox unreadable."""
    if _refuse_unmapped(directories): return 2   # t_2b13224d
    try: msgs = messages if messages is not None else read_messages(days=days, folders=folders)
    except Exception as e:
        print("MAILBOX NOT READ: %s" % (type(e).__name__ + ": " + str(e)[:100]), file=sys.stderr); return 2
    found = 0
    for d in directories:
        hit = find_reset(d, msgs)
        if not hit: out("%s | no password-reset mail" % d); continue
        found += 1
        out("%s | %s %s | link: %s | code: %s" % (d, hit["date"], hit["subject"], hit["url"] or "-", hit["code"] or "-"))
    return 0 if found else 1


# ---- t_04751f6a: email-verification mails (account sign-up). Link / code printed to the terminal ONLY, like the reset flow.
VERIFY_SUBJECT_RE = re.compile(r"(?i)verif|confirm|activate|welcome|one[- ]time|security code|your code|sign[- ]?up")
VERIFY_PATH_RE = re.compile(r"(?i)(verif|confirm|activate|validate|token|key|hash|code)")


# t_9a722352: agencies send the verify button through their own short-link / mail-platform host, not their site (Sortlist -> sortli.st, Clutch -> HubSpot).
# Only mail already matched to the Directory (mail_is_from) is read, so these hosts are trusted for that Directory alone. Shapes from real relay mail 2026-11-13.
VERIFY_LINK_HOSTS = {"sortlist.com": ("sortli.st",), "clutch.co": ("hubspotlinks.com",)}
NOT_VERIFY_RE = re.compile(r"(?i)unsubscribe|optout|/privacy|/terms|/asm/|/contact([/?#]|$)")   # /asm/ = the SendGrid unsubscribe-group page


def verify_urls(text, domain):
    """Alias-host links (the mail's own button host) first, then own-domain links with a verify-like path. Never unsubscribe / group-preference links."""
    alias, own = [], []
    for m in URL_RE.finditer(html.unescape(text or "")):
        u = m.group(0).rstrip(".,;:!?)")
        p = urlparse(u)
        if u in alias or u in own or NOT_VERIFY_RE.search(u): continue
        if any(host_ok(u, h) for h in VERIFY_LINK_HOSTS.get(domain, ())): alias.append(u)
        elif host_ok(u, domain) and VERIFY_PATH_RE.search(p.path + ("?" + p.query if p.query else "")): own.append(u)
    return alias + own


def find_verify(directory, messages):
    """-> {"uid","date","subject","url","code"} for the NEWEST email-verification mail from `directory` (a verify link on its own domain, and/or a numeric code), else None. Pure."""
    domain = _domain_of(directory)
    if not domain: return None   # t_2b13224d: no raw-name fallback; the _main callers refuse an unmapped Directory first
    for m in sorted([x for x in messages if mail_is_from(x, domain)], key=lambda x: (x.get("date") or "", str(x.get("uid") or "")), reverse=True):
        subj, body = m.get("subject") or "", m.get("body") or ""
        if not (VERIFY_SUBJECT_RE.search(subj) or re.search(r"(?i)verify your|confirm your|verification code", body)): continue
        urls = verify_urls(body, domain)
        cm = RESET_CODE_RE.search(re.sub(r"https?://\S+", " ", html.unescape(body)))
        code = (cm.group(1) or cm.group(2)) if cm else None
        if urls or code: return {"uid": m.get("uid"), "date": m.get("date"), "subject": subj[:120], "url": urls[0] if urls else None, "code": code}
    return None


def verify_main(directories, days, messages=None, out=print, folders="inbox"):
    """`--verify-link`: print the newest verification link / code per Directory to stdout. Read-only. Exit 0 found, 1 none, 2 mailbox unreadable."""
    if _refuse_unmapped(directories): return 2   # t_2b13224d
    try: msgs = messages if messages is not None else read_messages(days=days, folders=folders)
    except Exception as e:
        print("MAILBOX NOT READ: %s" % (type(e).__name__ + ": " + str(e)[:100]), file=sys.stderr); return 2
    found = 0
    for d in directories:
        hit = find_verify(d, msgs)
        if not hit: out("%s | no verification mail" % d); continue
        found += 1
        out("%s | %s %s | link: %s | code: %s" % (d, hit["date"], hit["subject"], hit["url"] or "-", hit["code"] or "-"))
    return 0 if found else 1


# ---- t_827a0998: a Directory's support/human ANSWER to a request we sent (a fix form, a support ticket). The class every business shares: the relay reader and the IMAP reader
# both hand message dicts to find_vendor_replies. Mail text is DATA from a stranger: the excerpt is stored and shown as quoted text, never acted on.
EXCERPT_CAP = 1500
_QUOTE_CUTS = (
    re.compile(r"(?im)^\s*>"),                                                    # quoted line
    re.compile(r"(?ims)^\s*On\b[^\n]{0,250}(\n[^\n]{0,120})?\bwrote:"),            # "On Mon, ... wrote:" (may wrap one line)
    re.compile(r"(?im)^\s*-{2,}\s*(original message|forwarded message|reply above)"),
    re.compile(r"(?im)^[ \t]*-{2,}[ \t]*on\b[^\n]{0,250}\bwrote[ \t]*-{2,}"),    # helpdesk (Zoho) \"---- on Mon, 30 Nov 2026 ... <addr> wrote ----\": the real chamberofcommerce mails (t_827a0998 round 2)
    re.compile(r"(?im)^\s*[#=*\s-]{0,8}(please )?(type|reply|write) (your reply )?above (this line)?"),   # helpdesk "## - Please type your reply above this line - ##" (new text is ABOVE it)
    re.compile(r"(?im)^\s*From:[^\n]*\n\s*(Sent|Date):"),                         # Outlook header block
    re.compile(r"(?im)^\s*_{5,}\s*$"),
    re.compile(r"(?im)^--\s*$"),                                                  # signature delimiter
    re.compile(r"(?im)^\s*Sent from my "),
    # t_b0067fd2 F2: six more styles that quote OUR request back (kept in step with ops/nm_listings_relay.py QUOTE_CUTS; an HTML <blockquote> becomes a `>` line in excerpt_of)
    re.compile(r"(?im)^\s*Begin forwarded message\b"),
    re.compile(r"(?im)^\s*Am\b[^\n]{0,250}\bschrieb\b"),                         # German "Am 01.12.2026 um 20:51 schrieb X <a@b>:"
    re.compile(r"(?im)^\s*Le\b[^\n]{0,250}\ba\s+[ée]crit\b"),                    # French "Le 1 déc. 2026 à 20:51, X <a@b> a écrit :"
    re.compile(r"(?im)^\s*Ticket History(\s+for\s+[^\n]{0,80})?\s*:?\s*$"),
    re.compile(r"(?im)^\s*Your request\s*:"),                                     # a plain footer that repeats our request
    # t_84aee61a F6: eleven more styles that quote OUR request back (QA t_39d70958 REPORT F6; the Ticket History pattern above also takes `Ticket History for your case`). Same list in ops/nm_listings_relay.py.
    re.compile(r"(?im)^\s*El\b[^\n]{0,250}\bescribi[óo]\s*:"),                    # Spanish "El 1 dic 2026, a las 20:51, X <a@b> escribió:"
    re.compile(r"(?im)^\s*Il\b[^\n]{0,250}\bha\s+scritto\s*:"),                   # Italian "Il giorno 1 dic 2026 alle ore 20:51 X <a@b> ha scritto:"
    re.compile(r"(?im)^\s*Op\b[^\n]{0,250}\bschreef\b"),                          # Dutch "Op 1 dec. 2026 om 20:51 schreef X <a@b>:"
    re.compile(r"(?im)^\s*Em\b[^\n]{0,250}\bescreveu\s*:"),                       # Portuguese "Em ter., 1 de dez. de 2026 às 20:51, X <a@b> escreveu:"
    re.compile(r"(?im)^\s*De\s*:[^\n]*\n\s*Enviad[ao]\s*:"),                      # Portuguese Outlook header block
    re.compile(r"(?im)^\s*Von\s*:[^\n]*\n\s*(Gesendet|Datum)\s*:"),               # German Outlook header block
    re.compile(r"(?im)^\s*Original request\s*:"),
    re.compile(r"(?im)^\s*Your message\s*:"),
    re.compile(r"(?im)^[ \t]*[^\n(]{1,80}\([^\n)]{0,60}\b(19|20)\d{2}\b[^\n)]{0,40}\)[ \t]*:[ \t]*$"),   # Zendesk "Owner (Dec 1, 2026, 8:51 PM):"
    re.compile(r"(?im)^\s*Requester\s*$"),                                        # Zendesk "Requester" header
)
_BLOCKQUOTE_RE = re.compile(r"(?i)<blockquote\b[^>]*>")
_TAG_RE = re.compile(r"(?s)<(script|style)\b.*?</\1>|<!--.*?-->")


def excerpt_of(text, cap=EXCERPT_CAP):
    """Plain-text NEW text of a mail: HTML reduced to text, everything from the first quoted-history / signature marker cut, blank runs collapsed, capped at `cap`. Pure."""
    t = html.unescape(text or "")
    if re.search(r"(?i)<(p|div|br|table|html|body|span)\b", t):
        t = _TAG_RE.sub(" ", t)
        t = _BLOCKQUOTE_RE.sub("\n> ", t)   # quoted history in HTML: a <blockquote> becomes a `>` line, which the quote cuts stop at
        t = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", t)
        t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    cut = len(t)
    for rx in _QUOTE_CUTS:
        m = rx.search(t)
        if m: cut = min(cut, m.start())
    lines = [" ".join(l.split()) for l in t[:cut].split("\n")]
    out, blank = [], False
    for l in lines:
        if not l:
            blank = bool(out); continue
        if blank: out.append("")
        out.append(l); blank = False
    return "\n".join(out).strip()[:cap]


REPLY_SUBJECT_RE = re.compile(r"(?i)^\s*(re|aw|sv)\s*:")
TICKET_RE = re.compile(r"(?i)\[\s*#{1,2}\s*(\d{3,})\s*#{0,2}\s*\]|\b(?:ticket|case|request|ref(?:erence)?)\s*(?:id|number|no\.?|#)?\s*[:#]?\s*#?(\d{4,})|#(\d{5,})")
SUPPORT_SENDER_RE = re.compile(r"(?i)^(support|help|helpdesk|customer[-_.]?(support|service|care|success)|care|service|contact)\b")
RECEIPT_RE = re.compile(r"(?i)\b(we(?:'ve| have)? received|received your|thank you for (?:submitting|your (?:submission|request))|submission (?:received|confirm)|order confirmation|your receipt)\b")
AUTO_ACK_RE = re.compile(r"(?i)(this is an automated|auto-?reply|do not reply to this|has been (created|received|opened)|we (?:will|'ll) (?:get back|respond) (?:to you )?(?:within|shortly|soon))")


def ticket_of(subject, text=""):
    """The ticket number a support reply carries: `[## 347141 ##]`, `Ticket #123456`, `#123456` in the subject first, then the text. None when there is none."""
    for s in (subject or "", (text or "")[:400]):
        m = TICKET_RE.search(s)
        if m: return next(g for g in m.groups() if g)
    return None


def mail_class(msg):
    """-> 'vendor-reply' | 'approval' | 'verify' | 'reset' | 'receipt' | 'other'. Pure; looks at the subject, the sender local part and the excerpt (never a link or a code).
    A `Re:` subject or a ticket marker is a person/helpdesk ANSWER; approval / verify / reset / receipt mails are machine-made and never start with `Re:`."""
    subj = msg.get("subject") or ""
    ex = msg.get("excerpt") if msg.get("excerpt") is not None else excerpt_of(msg.get("body"))
    local = (email.utils.parseaddr(msg.get("from") or "")[1].split("@")[0] or "").lower()
    re_subj, tk = bool(REPLY_SUBJECT_RE.search(subj)), ticket_of(subj)
    auto = bool(AUTO_ACK_RE.search(ex[:300]))
    if RECEIPT_RE.search(subj) and not re_subj: return "receipt"
    if (re_subj or (tk and SUPPORT_SENDER_RE.search(local))) and not (auto and not re_subj):
        if RECEIPT_RE.search(subj) or (auto and RECEIPT_RE.search(ex[:300])): return "receipt"   # an auto-acknowledgement of our ticket is a receipt, not an answer
        return "vendor-reply"
    if RESET_SUBJECT_RE.search(subj): return "reset"
    if is_approval(subj, ex): return "approval"
    if VERIFY_SUBJECT_RE.search(subj): return "verify"
    if RECEIPT_RE.search(subj) or (auto and RECEIPT_RE.search(ex[:300])): return "receipt"
    return "other"


def reply_domain(directory, open_domains=False):
    """The domain a Directory's own mail is sent from: its config/mail_domains.json row, else (open_domains: an NM queue Directory) the bare host itself. None = not mappable."""
    r = MAIL_DOMAINS.get((directory or "").strip().lower())
    if r: return r["domain"]
    d = (directory or "").strip().lower()
    return d if open_domains and re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", d) else None


def reply_from_ok(msg, domain):
    """The From ADDRESS host is the Directory's domain, a subdomain, or a listed alias host, and is the only host in the From. No brand match, no body-link match."""
    frm = (msg.get("from") or "").lower()
    ph = from_domain(frm).rstrip(".")
    if ph == "-" or {h.rstrip(".") for h in re.findall(r"@([a-z0-9.-]+)", frm)} != {ph}: return False
    own = lambda h, d: h == d or h.endswith("." + d)
    hosts = {domain, *NM_ALIASES.get(domain, ()), *_alias_hosts(domain)}
    return any(own(ph, h) for h in hosts)


_CONTROL_RE = re.compile("[\x00-\x08\x0e-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_BLANKS_RE = re.compile(r"[\t\n\r\x0b\x0c]+")


def clean_text(s):
    """t_b0067fd2 F3: text from a stranger, made safe to print or file: line breaks / tabs -> one space; every other C0 and C1 control character (ESC included) and every bidi control
    (U+200E, U+200F, U+202A-U+202E, U+2066-U+2069) removed. A bidi override can make a line read backwards in a terminal; ESC can drive it."""
    return _CONTROL_RE.sub("", _BLANKS_RE.sub(" ", "" if s is None else str(s)))


def mail_date(msg, now=None):
    """The mail's date (ISO prefix, minute precision). A mail with an empty or absent date is NOT invisible: it counts as dated now (t_b0067fd2, QA A14b)."""
    d = str(msg.get("date") or "").strip()
    return d or (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%Y-%m-%dT%H:%M")


def find_directory_mail(directory, messages, open_domains=True, since=None):
    """-> [{"uid","date","subject"}] newest first: mail from the Directory's OWN host (its domain, a subdomain or a listed alias: reply_from_ok) classed `other`, dated after `since`.
    Approval, verify, reset and receipt mail never counts, and a `vendor-reply` has its own ruling path (find_vendor_replies). Pure. A mail with no date counts as dated now.
    Known limit: a helpdesk host that is not the Directory's domain (support@<vendor>.zendesk.com) is not matched; an alias in config/mail_domains.json fixes it per Directory."""
    domain = reply_domain(directory, open_domains)
    if not domain: return []
    out = []
    for m in messages:
        if not reply_from_ok(m, domain) or mail_class(m) != "other": continue
        d = mail_date(m)
        if since and d <= since: continue
        out.append({"uid": m.get("uid"), "date": d, "subject": (m.get("subject") or "")[:160]})
    return sorted(out, key=lambda x: (x["date"], str(x["uid"] or "")), reverse=True)


def find_vendor_replies(directory, messages, open_domains=True, since=None):
    """-> [{"uid","date","subject","ticket","excerpt"}] newest first: the support / human answers `directory` sent. Pure. `since` (iso date prefix) drops older mail.
    A mail with no date counts as dated now (t_b0067fd2), so it is never dropped by `since` and never ruled by an older reference date.
    The same function reads relay messages (excerpt stored by the relay) and IMAP messages (excerpt cut here from the body)."""
    domain = reply_domain(directory, open_domains)
    if not domain: return []
    out = []
    for m in messages:
        if not reply_from_ok(m, domain) or mail_class(m) != "vendor-reply": continue
        if since and mail_date(m) < since: continue
        ex = m.get("excerpt") if m.get("excerpt") is not None else excerpt_of(m.get("body"))
        out.append({"uid": m.get("uid"), "date": mail_date(m), "subject": (m.get("subject") or "")[:160], "ticket": ticket_of(m.get("subject"), ex), "excerpt": ex[:EXCERPT_CAP]})
    return sorted(out, key=lambda x: (x["date"], str(x["uid"] or "")), reverse=True)


def find_vendor_reply(directory, messages, open_domains=True, since=None):
    """The NEWEST vendor reply for `directory`, else None. Pure."""
    r = find_vendor_replies(directory, messages, open_domains, since)
    return r[0] if r else None


def _text_of(msg):
    out = []
    for part in msg.walk():
        if part.get_content_type() not in ("text/plain", "text/html"): continue
        raw = part.get_payload(decode=True)
        if raw: out.append(html.unescape(raw.decode(part.get_content_charset() or "utf-8", "replace")))
    return "\n".join(out)


TO_HEADERS = ("To", "Delivered-To", "X-Original-To", "Envelope-To", "Cc")


def _to_addresses(msg):
    """t_8d1865a3: the addresses a mail was sent to (To, Delivered-To, X-Original-To, Envelope-To, Cc), lowercased, deduped. Headers only; no body."""
    out = []
    for h in TO_HEADERS:
        try: vals = [str(make_header(decode_header(v))) for v in (msg.get_all(h) or [])]
        except Exception: vals = [str(v) for v in (msg.get_all(h) or [])]
        for _name, addr in email.utils.getaddresses(vals):
            a = (addr or "").strip().lower()
            if a and a not in out: out.append(a)
    return out


JUNK_RE = re.compile(r"(?i)junk|spam|bulk")
LIST_RE = re.compile(rb'^\((?P<flags>[^)]*)\)\s+(?:"(?P<sep>[^"]*)"|NIL)\s+(?P<name>.+?)\s*$')


def list_folders(m):
    """INBOX plus every folder the server lists as Junk / Spam / Bulk (name or \\Junk special-use flag). Names only; read-only LIST."""
    out = ["INBOX"]
    try: typ, data = m.list()
    except Exception: return out
    for line in data or []:
        if not isinstance(line, (bytes, bytearray)): continue
        mt = LIST_RE.match(bytes(line).strip())
        if not mt: continue
        name = mt.group("name").decode("utf-8", "replace").strip()
        if name.startswith('"') and name.endswith('"'): name = name[1:-1]
        flags = mt.group("flags").decode("ascii", "replace")
        if b"\\noselect" in mt.group("flags").lower(): continue
        if (JUNK_RE.search(name) or "\\junk" in flags.lower()) and name not in out: out.append(name)
    return out


def read_messages(env=None, imap_cls=imaplib.IMAP4_SSL, days=30, limit=300, vault=None, folders="inbox"):
    """Recent mail from listings@ as dicts. Read-only (EXAMINE + PEEK; never move, copy, flag or delete). Raises PlaybookError when LISTINGS_IMAP_* is not set.
    folders: 'inbox' (default) or 'all' (t_89f4aebf: INBOX + the server's Junk/Spam/Bulk folders; the bbb reset said 'sent' and nothing was in INBOX).
    Each message carries its `folder`."""
    sys.path.insert(0, os.path.join(HERE, "playbooks"))
    import hotfrog as H
    cfg = H.mail_env(env, vault)   # t_d2f75685: env empty -> the vault item (password in memory only); unreadable -> MailboxNotRead "MAILBOX NOT READ"
    since = (datetime.date.today() - datetime.timedelta(days=days)).strftime("%d-%b-%Y")
    m = imap_cls(cfg["host"], int(cfg["port"]))
    out = []
    try:
        m.login(cfg["user"], cfg["password"])
        names = list_folders(m) if folders == "all" else ["INBOX"]
        for folder in names:
            try: typ, _ = m.select('"%s"' % folder if folder != "INBOX" else folder, readonly=True)
            except Exception: continue
            if typ != "OK": continue
            typ, data = m.uid("SEARCH", None, "SINCE", since)
            for uid in sorted((int(u) for u in (data[0] or b"").split()), reverse=True)[:limit]:
                typ, d = m.uid("FETCH", str(uid), "(BODY.PEEK[])")
                raw = next((x[1] for x in d if isinstance(x, tuple)), None)
                if raw is None: continue
                msg = email.message_from_bytes(raw)
                try: dt = email.utils.parsedate_to_datetime(msg.get("Date")).strftime("%Y-%m-%dT%H:%M")
                except Exception: dt = ""
                out.append({"uid": uid, "folder": folder, "from": str(make_header(decode_header(msg.get("From", "")))), "subject": str(make_header(decode_header(msg.get("Subject", "")))),
                            "date": dt, "to": _to_addresses(msg), "body": _text_of(msg)})
    finally:
        try: m.logout()
        except Exception: pass
    return out


def relay_path():
    """t_04751f6a: the file nm_listings_relay.py writes (mail to the NM listings alias, a Gmail alias the seat has no IMAP for). NM mail IS readable: this file, via `--mailbox nm-relay`, read before any follow-up send (docs/mail-paths.md)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.environ.get("NM_RELAY_FILE") or os.path.join(base, "citation-engine", "mail", "nm-listings.jsonl")


_ISO_RECEIVED_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-]\d{2}:\d{2})?")


def relay_received(value):
    """t_84aee61a F4: a relay line's `received` -> (UTC minute stamp 'YYYY-MM-DDTHH:MM', aware datetime), or ('', None) when it is empty, absent OR anything that is not an ISO date-time
    (' ', '0', '-', '1x', '00:00' ...). An unparsable value fails closed exactly like an empty one: the caller keeps the mail and mail_date() dates it now. A non-string raises (the mailbox cannot be read)."""
    if value is None: return "", None
    if not isinstance(value, str): raise TypeError("relay line has a non-string received: %s" % type(value).__name__)
    s = value.strip()
    if not _ISO_RECEIVED_RE.fullmatch(s): return "", None
    try: dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError: return "", None
    if dt.tzinfo is None: dt = dt.replace(tzinfo=datetime.timezone.utc)
    dt = dt.astimezone(datetime.timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M"), dt


def read_relay_messages(path=None, days=30, now=None, **_ignored):
    """The same message dicts read_messages returns, built from the relay file (JSON lines: id, from, subject, received, links, codes). Missing file = no mail.
    The body is rebuilt as 'code: N' lines plus the links, so find_reset / presence / reset_main read it unchanged. Read-only."""
    import json
    path = path or relay_path()
    if not os.path.exists(path): return []
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cutoff = (now if now.tzinfo else now.replace(tzinfo=datetime.timezone.utc)) - datetime.timedelta(days=days)
    out = []
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            try: r = json.loads(line)
            except ValueError: continue
            if not isinstance(r, dict) or not r.get("id"): continue
            date, when = relay_received(r.get("received"))   # t_84aee61a F4: "" = empty, absent OR not an ISO stamp: it is NOT invisible (mail_date makes it "dated now")
            if when is not None and when < cutoff: continue
            body = "\n".join(["code: %s" % c for c in r.get("codes") or []] + list(r.get("links") or []))
            out.append({"uid": r["id"], "folder": "INBOX", "from": r.get("from") or "", "subject": r.get("subject") or "", "date": date,
                        "to": list(r.get("to") or []), "body": body, "excerpt": r.get("excerpt") or ""})   # t_827a0998: the relay's plain-text answer excerpt ("" on a line written before it existed)
    return out


def is_relay_reader(reader): return reader is read_relay_messages


RELAY_FRESH_MINUTES = 15   # the relay cron runs every 2 minutes
HEARTBEAT_SUFFIX = ".heartbeat.json"


def relay_unread_reason(path=None, now=None, max_age_min=RELAY_FRESH_MINUTES):
    """t_827a0998 round 2: THE one 'was the relay mailbox read' test (the send guard and recheck both call it). None = read. Else a reason that starts `mailbox not read` and names the heartbeat time.
    The relay counts as read only when the file exists with at least one parseable line AND the relay's own heartbeat (`<file>.heartbeat.json`, written by every successful run, mail or not)
    has a `last_ok` that is `max_age_min` minutes old or less. An empty, all-corrupt, stale or heartbeat-less file answers 'not read', never 'no reply'."""
    import json
    path = path or relay_path()
    now = now or datetime.datetime.now(datetime.timezone.utc)
    last = None
    try:
        with open(path + HEARTBEAT_SUFFIX, encoding="utf-8") as f: last = json.load(f).get("last_ok")
        last_dt = datetime.datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return "mailbox not read: no usable relay heartbeat (heartbeat: %s), so nobody can say the relay cron is alive" % (last or "none")
    age = (now - last_dt).total_seconds() / 60.0
    if age > max_age_min:
        return "mailbox not read: the relay heartbeat is stale (heartbeat: %s, %d minutes old, limit %d)" % (last, int(age), max_age_min)
    if age < -max_age_min:
        return "mailbox not read: the relay heartbeat is dated in the future (heartbeat: %s)" % last
    try:
        parsed = 0
        with open(path, encoding="utf-8") as f:
            for line in f:
                try: r = json.loads(line)
                except ValueError: continue
                if isinstance(r, dict) and r.get("id"): parsed += 1; break
    except OSError as e:
        return "mailbox not read: the relay file cannot be opened (heartbeat: %s): %s" % (last, type(e).__name__)
    if not parsed:
        return "mailbox not read: the relay file holds no readable mail line (empty or corrupt) (heartbeat: %s)" % last
    return None


def reader_for(code):
    """The mail reader a business's intake file names (`mail_reader`), looked up at call time; None when it names none. NEVER a default: a business
    with no key reads no mailbox (t_53e7125a, QA round 2: it used to fall back to the shared listings@ inbox)."""
    return {"relay": read_relay_messages, "listings": read_messages}.get(BZ.get(code).get("mail_reader"))


class MailScanner:
    """recheck's mail source: reads the mailbox ONCE (lazily), then answers find(directory) from memory. A mailbox that cannot be read is reported once and
    answers None, so a recheck run never fails on mail. messages= injects fixtures."""
    def __init__(self, messages=None, reader=None, name=None, log=print, open_domains=True, now=None):
        self._msgs, self._reader, self.name, self.log, self.error = messages, reader, name, log, None   # no `reader or read_messages`: no reader = no read (t_53e7125a)
        self.now = now   # t_9987aac9: the clock the relay read cuts its day window from (None = the real clock); recheck sets it from --today
        self.open_domains = open_domains   # t_827a0998: the relay (NM) maps an unlisted queue Directory to its own host for vendor replies

    def messages(self):
        if self._msgs is None and self._reader is None:   # t_53e7125a: fail closed, say why, read nothing
            self._msgs, self.error = [], "no mail_reader configured for %s" % (self.name or "this business")
            self.log("mail scan skipped: %s" % self.error)
        if self._msgs is None:
            try: self._msgs = self._reader(now=self.now) if (self.now is not None and is_relay_reader(self._reader)) else self._reader()
            except Exception as e:
                self._msgs, self.error = [], type(e).__name__ + ": " + str(e)[:100]
                self.log("mail scan unavailable: %s" % self.error)
        return self._msgs

    def find(self, directory, name=None):
        return find_approval(directory, self.messages(), name or self.name)

    def read_error(self):
        """Why the mailbox was NOT read on this run, else None. The reader's own error, or (relay reader) a missing / stale / empty relay (relay_unread_reason). recheck prints it as MAIL NOT READ."""
        self.messages()
        if self.error: return self.error
        if self._reader is not None and is_relay_reader(self._reader):
            if not os.path.exists(relay_path()): return "mailbox not read: relay file %s is missing" % os.path.basename(relay_path())
            return relay_unread_reason()
        return None

    def find_replies(self, directory, since=None):
        """t_827a0998: every vendor reply from `directory`, newest first. An unreadable mailbox answers [] with self.error set: callers must read self.error, never treat [] as 'no reply'."""
        return find_vendor_replies(directory, self.messages(), self.open_domains, since)


def report(rows, scanner):
    """rows: [(row_id, directory)] -> lines 'row | mail found | URL'. Names and URLs only, no mail text."""
    lines = ["%-26s | %-60s | %s" % ("row", "mail found", "url")]
    for rid, d in rows:
        hit = scanner.find(d)
        if not hit and scanner.error:   # an unreadable mailbox is NOT "no approval mail": say so
            lines.append("%-26s | %-60s | %s" % (rid, "MAILBOX NOT READ (%s)" % scanner.error[:30], "-")); continue
        tag = " [mail-only: this scan is its only status path]" if Q.is_mail_only(d) else ""   # t_03a74bae
        lines.append("%-26s | %-60s | %s%s" % (rid, ("%s  %s" % (hit["date"], hit["subject"]))[:60] if hit else "none", hit["url"] if hit else "-", tag))
    return "\n".join(lines)


def select_rows(all_rows, wanted, today, historical=False):
    """Pure selection; historical is explicitly scoped and ignores due dates without changing any row."""
    candidates = [r for r in all_rows if r.get("directory") in wanted]
    if historical:
        selected = [r for r in candidates if r.get("state") not in ("live", "rejected", Q.SKIPPED)]
    else:
        selected = [r for r in candidates if r.get("state") in ("submitted", "pending-verify", "found", "created-unlisted") and not Q.not_due(r, today)]
    return selected, len(candidates) - len(selected)


def main(argv=None):
    try: return _main(argv)
    finally:
        global _OPEN_DOMAINS, _QUEUE_DIRS
        _OPEN_DOMAINS = False   # t_5b3b4a3f: the nm-relay opening never outlives the run
        _QUEUE_DIRS = frozenset()


def _main(argv=None):
    import argparse
    a = argparse.ArgumentParser(description="Read listings@ for approval / now-live mails of the moderated, account-less Directories (read-only)")
    a.add_argument("--days", type=int, default=30)
    a.add_argument("--directory", action="append", default=None)
    a.add_argument("--historical", action="store_true", help="read-only explicitly selected --directory rows, all folders regardless of due date")
    a.add_argument("--queue", default=None)
    a.add_argument("--reset-link", action="store_true", help="print the newest password-reset link / code from bbb / businessyab mail (terminal only; never stored)")
    a.add_argument("--folders", choices=("inbox", "all"), default=None, help="all = INBOX + the server's Junk/Spam/Bulk folders (read-only; never moves or deletes)")
    a.add_argument("--presence", action="store_true", help="print yes/no per Directory (mail count, folders, 'code present'); never a code, link or body")
    a.add_argument("--headers", action="store_true", help="with --presence: one line per matching mail (folder, date, From domain, To address, scrubbed Subject); never a body, code or link. Reads every folder unless --folders inbox")
    a.add_argument("--verify-link", action="store_true", help="print the newest email-verification link / code per --directory (terminal only; never stored)")
    a.add_argument("--mailbox", choices=("listings", "nm-relay"), default="listings", help="nm-relay = the file nm_listings_relay.py fills from mail to the NM listings alias (no IMAP)")
    n = a.parse_args(argv)
    want = "relay" if n.mailbox == "nm-relay" else "listings"   # t_53e7125a: a mailbox is read only for a business whose intake file names it
    if not any(BZ.get(c).get("mail_reader") == want for c in ([BZ.default_code()] if want == "listings" else BZ.codes())):
        print("mail scan refused: no business has mail_reader %s (--mailbox %s); no mailbox read" % (want, n.mailbox), file=sys.stderr); return 2
    global read_messages, _OPEN_DOMAINS, _QUEUE_DIRS   # noqa
    _OPEN_DOMAINS = n.mailbox == "nm-relay"   # reset every call: only the NM relay opens the directory list
    q_rows = None
    if n.mailbox != "nm-relay": q_rows, _QUEUE_DIRS = _load_queue_dirs(n.queue)   # t_2b13224d: the known set = queue row directories + the data file
    if n.mailbox == "nm-relay":
        read_messages = read_relay_messages   # every mode below reads the relay file instead of IMAP
    if n.headers and not n.presence: a.error("--headers goes with --presence")
    if n.historical and (not n.directory or n.reset_link or n.presence or n.folders == "inbox"):
        a.error("--historical requires --directory and cannot combine with reset/presence/inbox")
    if n.verify_link:
        if not n.directory: a.error("--verify-link needs --directory")
        return verify_main(n.directory, n.days, folders=n.folders or "inbox")
    if n.headers: return headers_main(n.directory or ["bbb.org", "businessyab.com"], n.days, folders=n.folders or "all")
    n.folders = n.folders or ("all" if n.historical else "inbox")   # historical reads INBOX + Junk; automatic mode retains INBOX default
    if n.presence: return presence_main(n.directory or ["bbb.org", "businessyab.com"], n.days, folders=n.folders)
    if n.reset_link: return reset_main(n.directory or ["bbb.org", "businessyab.com"], n.days, folders=n.folders)
    import buildqueue as Q
    if n.directory and _refuse_unmapped(n.directory): return 2   # t_2b13224d
    wanted = set(n.directory) if n.directory else {"bbb.org", "loc8nearme.com", "businessyab.com", "discoverourtown.com"}
    import datetime
    today = datetime.date.today().isoformat()
    if q_rows is None and n.mailbox != "nm-relay": return 2   # no queue, no rows to scan (stderr said so)
    selected, skipped = select_rows(q_rows if q_rows is not None else Q.load_all_rows(n.queue), wanted, today, historical=n.historical)
    rows = [(r["id"], r["directory"]) for r in selected]
    from cfg import IDENT
    sc = MailScanner(reader=lambda: read_messages(days=n.days, folders=n.folders), name=BZ.biz_ident(IDENT, next((c for c in BZ.codes() if BZ.get(c).get("mail_reader") == "relay"), BZ.default_code()) if n.mailbox == "nm-relay" else BZ.default_code())["name"])
    print(report(rows, sc))
    print("scan: selected=%d skipped=%d unread=%d; mode=%s" % (len(rows), skipped, len(rows) if sc.error else 0, "historical read-only" if n.historical else "automatic due-only"))
    if sc.error and rows: print("MAILBOX NOT READ: %s" % sc.error, file=sys.stderr)   # t_d2f75685: never read as "no approval mail"
    return 2 if sc.error and rows else 0


if __name__ == "__main__":
    sys.exit(main())
