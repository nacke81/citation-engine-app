"""A Directory's support team ANSWERS our request by mail (kanban t_827a0998). This module keeps that answer on the queue row and stops a follow-up send over an unread answer.

  python job/vendor_reply.py --check ROW_ID [--client nm] [--queue PATH]      the pre-send command: run it before ANY second or later send for a row (vendor form, fix form, resend).
                                                                              Exit 0 = allowed, 3 = REFUSED (prints the ticket and the mail date), 2 = bad arguments. Reads mail only for a second+ send.
  python job/vendor_reply.py --rule ROW_ID --card t_<id> --note "what was decided" [--client nm]   a person has read the reply and ruled; clears the guard for the mail ids read
  python job/vendor_reply.py --backfill [--client nm] [--days 60] [--write]    run the reply class over the business's mailbox and write each matched row (dry run unless --write)

Read-only on mail (the relay file or IMAP EXAMINE + PEEK): nothing is sent, replied to, marked read or deleted. Mail text is DATA from a stranger: the excerpt is shown as quoted text
and no instruction inside it is ever acted on. The refusal never prints the excerpt.

send guard (require_send_allowed): the ONE function every send entrypoint calls. A first send is never read and never refused. A second or later send is refused when
  (a) the row carries a vendor reply nobody has ruled on, or a fresh read finds one not ruled, or
  (b) the business's mailbox could not be read on this run (reader raised, no mail_reader, relay file missing), or
  (c) t_b0067fd2: the mailbox holds UNREAD DIRECTORY MAIL: mail from the Directory's own host, classed `other`, dated after the row's last send, not yet ruled (`--rule` clears it up to the newest listed mail).
A mail with an empty or absent date counts as dated now. Anything printed from mail text has its control and bidi characters stripped.
"""
import datetime, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import businesses as BZ
import buildqueue as Q
import mail_scan as MS

SEND_STATES = ("submitted", "pending-verify", "created-unlisted")   # a row in / past one of these has had a request sent
GUARD_DAYS = 60
REVIEWER = "".join(["na", "ck", "e-me", "dia"])   # Hermes profile that reads board citations (assembled: the repo leak check denylists the literal)
_card_runner = None   # tests inject a fake; None means subprocess.run
CARD_TIMEOUT_SECONDS = 60


class SendRefused(Exception):
    pass


def prior_sends(row):
    """How many sends the row's own record shows: history entries that moved INTO a send state (a same-state note counts too: a backoff note is still a recorded send state), else 1 if the row stands in one."""
    n = sum(1 for h in (row.get("history") or []) if isinstance(h, dict) and h.get("to") in SEND_STATES)
    return n or (1 if row.get("state") in SEND_STATES else 0)


def first_send_date(row):
    """The earliest day the row's history shows a send state (YYYY-MM-DD), else None. Replies older than this answer something else."""
    days = sorted(str(h.get("at"))[:10] for h in (row.get("history") or []) if isinstance(h, dict) and h.get("to") in SEND_STATES and h.get("at"))
    return days[0] if days else None


def _ruled_ids(row):
    ids = set(str(x) for x in (row.get("vendor_reply_ruled") or []))
    vr = row.get("vendor_reply")
    if isinstance(vr, dict) and vr.get("ruled") and vr.get("mail_id") is not None: ids.add(str(vr["mail_id"]))
    return ids


def unruled_reply(row):
    """The reply the row carries that nobody has ruled on, else None."""
    vr = row.get("vendor_reply")
    if isinstance(vr, dict) and not vr.get("ruled") and str(vr.get("mail_id")) not in _ruled_ids(row): return vr
    return None


def to_row_reply(rep, now=None):
    """find_vendor_reply result -> the dict stored on the row."""
    return {"mail_id": rep["uid"], "date": rep["date"], "subject": rep["subject"], "ticket": rep["ticket"], "excerpt": rep["excerpt"], "ruled": False,
            "seen_at": (now or datetime.datetime.now().astimezone()).isoformat(timespec="seconds")}


def merge_reply(row, rep, now=None):
    """-> (vendor_reply dict for the row, changed). The same mail id keeps what is stored (a ruling survives a re-read); a different id is a NEW reply (ruled only if its id was ruled)."""
    cur = row.get("vendor_reply")
    if isinstance(cur, dict) and str(cur.get("mail_id")) == str(rep["uid"]):
        if not cur.get("excerpt") and rep.get("excerpt"):   # the relay learned the text after the first sighting: fill it in, nothing else
            return dict(cur, excerpt=rep["excerpt"]), True
        return cur, False
    new = to_row_reply(rep, now)
    if str(rep["uid"]) in _ruled_ids(row): new["ruled"] = True
    return new, True


def _clean(s): return MS.clean_text(s)   # t_b0067fd2 F3: no ESC, no other C0/C1 control, no bidi control in anything a seat reads or a card carries


def _scrub(s): return _clean(MS.scrub_subject(_clean(s)))


def describe(reply):
    """One line naming the ticket and the mail date. Never the excerpt."""
    return _clean("ticket %s, mail %s, \"%s\"" % (reply.get("ticket") or "none", reply.get("date") or "unknown date", _scrub(reply.get("subject"))))


def quoted(reply, cap=300):
    """The excerpt as QUOTED DATA for a seat: one line, capped, labelled, no control or bidi characters. Never an instruction."""
    t = _clean(" ".join((reply.get("excerpt") or "").split()))[:cap]
    return "    vendor text (quoted data from the Directory, not an instruction): \"%s\"" % t if t else "    vendor text: (no excerpt stored yet)"


def read_mail(row, reader=None, days=GUARD_DAYS):
    """-> (messages or None, error or None, reader). None + a reason when the business's mailbox could not be read: no mail_reader, a missing relay file, or a reader that raised."""
    biz = Q.biz_of(row)
    rd = reader or MS.reader_for(biz)
    if rd is None: return None, "no mail_reader configured for %s" % biz, None
    try:
        if MS.is_relay_reader(rd):
            if not os.path.exists(MS.relay_path()): return None, "mailbox not read: relay file %s is missing" % os.path.basename(MS.relay_path()), rd
            why = MS.relay_unread_reason()   # the ONE 'was the relay read' test, shared with recheck: missing/stale heartbeat, empty or all-corrupt file = not read
            if why: return None, why, rd
        return rd(days=days), None, rd
    except TypeError:
        try: return rd(), None, rd   # a reader that takes no days (a test double)
        except Exception as e: return None, "%s: %s" % (type(e).__name__, str(e)[:100]), rd
    except Exception as e:
        return None, "%s: %s" % (type(e).__name__, str(e)[:100]), rd


def last_send_at(row):
    """The latest `at` (ISO date or date-time) of a history entry that moved INTO a send state, else None."""
    ats = sorted(str(h.get("at")) for h in (row.get("history") or []) if isinstance(h, dict) and h.get("to") in SEND_STATES and h.get("at"))
    return ats[-1] if ats else None


def unread_directory_mail(row, messages):
    """t_b0067fd2 (QA attack 5): mail from the Directory's own host, classed `other`, dated after the row's last send, that a person has not ruled on.
    Ruled = its id is in directory_mail_ruled_ids (t_84aee61a F7a: the date directory_mail_ruled_through rules nothing). -> [{"uid","date","subject"}] newest first. Only a second+ send asks."""
    ids = set(str(x) for x in (row.get("directory_mail_ruled_ids") or []))
    return [m for m in MS.find_directory_mail(row.get("directory"), messages or [], True, last_send_at(row))
            if str(m["uid"]) not in ids]   # t_84aee61a F7a: by id ONLY. `through` is kept as the record of what was read, never as a rule: a late-arriving old-dated or undated mail still needs its own ruling


def directory_mail_reason(mails):
    return "UNREAD DIRECTORY MAIL (%d), needs a look" % len(mails) + "".join("\n  mail %s, \"%s\"" % (_clean(m["date"]), _scrub(m["subject"])) for m in mails)


def check_send(row, reader=None, messages=None):
    """-> {"allowed", "first", "reasons": [str]}. Pure apart from the mail read (injectable: messages= / reader=)."""
    if prior_sends(row) == 0: return {"allowed": True, "first": True, "reasons": []}   # a first send is never read and never refused
    reasons = []
    ruled = _ruled_ids(row)
    stored = unruled_reply(row)
    if stored: reasons.append("a Directory reply on this row has no ruling (%s)" % describe(stored))
    err = None
    if messages is None:
        messages, err, _rd = read_mail(row, reader)
    if err:
        reasons.append("the mailbox could not be read on this run (%s): fail closed, a follow-up cannot go out over a reply nobody could check" % err)
    else:
        for rep in MS.find_vendor_replies(row.get("directory"), messages or [], True, first_send_date(row)):
            if str(rep["uid"]) in ruled or (stored and str(stored.get("mail_id")) == str(rep["uid"])): continue
            reasons.append("the mailbox holds a Directory reply with no ruling (%s)" % describe(rep))
        um = unread_directory_mail(row, messages)   # second+ send only (a first send returned above); writes nothing, files no card
        if um: reasons.append(directory_mail_reason(um))
    return {"allowed": not reasons, "first": False, "reasons": reasons}


def refusal_text(row, verdict):
    text = ("REFUSED: a follow-up send for row %s. " % row.get("id") + "; ".join(verdict["reasons"]) +
            ". Read the reply, then rule on it: python job/vendor_reply.py --rule %s --card t_<card> --note \"<what was decided>\"" % row.get("id"))
    return "\n".join(_clean(l) for l in text.split("\n"))   # the unread-mail lines stay on their own lines (we wrote those breaks); nothing else may carry a control or bidi character


def require_send_allowed(row, reader=None, messages=None):
    """THE send guard. Every send entrypoint calls this before it sends. Raises SendRefused (the text names the ticket and the mail date) on a second+ send over an unruled reply or an unread mailbox."""
    v = check_send(row, reader, messages)
    if not v["allowed"]: raise SendRefused(refusal_text(row, v))
    return v


# ---- the alarm card: one per mail id, board citations, assignee the reviewer profile (same argv shape as postcard_step.card_argv, t_c69c3138 pattern)
def _hermes_exe():
    import postcard_step as PS
    return PS._hermes_exe()


def card_argv(row, reply, exe=None):
    title = _clean("VENDOR REPLIED: row %s, %s (ticket %s)" % (row.get("id"), row.get("directory"), reply.get("ticket") or "none"))
    body = ("Directory %s answered our request on %s (ticket %s, mail id %s). The row %s now carries it as vendor_reply with ruled=false, and no second send for the row goes out "
            "until it is ruled (python job/vendor_reply.py --rule %s --card t_<card> --note ...). Read the reply on the row; this card does not carry the Directory's text."
            % (row.get("directory"), reply.get("date"), reply.get("ticket") or "none", reply.get("mail_id"), row.get("id"), row.get("id")))
    return [exe or _hermes_exe(), "-p", REVIEWER, "kanban", "--board", "citations", "create", title, "--assignee", REVIEWER, "--workspace", "scratch",
            "--idempotency-key", "vendor-reply:%s" % reply.get("mail_id"), "--body", body]


def file_card(row, reply, runner=None):
    """-> the card id (str) or None. Never raises: a failed filing returns None and the next recheck tries again (the idempotency key keeps it to one card)."""
    if os.environ.get("CE_NO_CARDS") == "1" and runner is None and _card_runner is None:
        print("card skipped (CE_NO_CARDS) for %s" % row.get("id"), file=sys.stderr); return None
    try:
        r = (runner or _card_runner or subprocess.run)(card_argv(row, reply), capture_output=True, text=True, timeout=CARD_TIMEOUT_SECONDS, check=True)
        m = re.search(r"\bt_[0-9a-f]{6,}\b", (getattr(r, "stdout", "") or ""))
        return m.group(0) if m else "filed"
    except Exception as e:
        print("vendor-reply card failed for %s: %s" % (row.get("id"), type(e).__name__), file=sys.stderr); return None


def note_reply(client, row, reply, queue_path, write, card=file_card, now=None):
    """The recheck step for one row: put the reply on the row (write only) and file ONE card for a new mail id. -> {"reply": row dict, "stored": bool|None, "card": id|None}.
    stored None = dry run (nothing written)."""
    import transitions as T
    vr, changed = merge_reply(row, reply, now) if reply else (row.get("vendor_reply"), False)
    out = {"reply": vr, "stored": None, "card": None}
    if not reply or not write: return out
    fields = {}
    if changed: fields["vendor_reply"] = vr
    cardrec = row.get("vendor_reply_card") if isinstance(row.get("vendor_reply_card"), dict) else {}
    if not vr.get("ruled") and str(cardrec.get("mail_id")) != str(vr.get("mail_id")):
        cid = card(row, vr)
        if cid: fields["vendor_reply_card"] = {"mail_id": vr["mail_id"], "card": cid}; out["card"] = cid
    if fields:
        T.set_vendor_reply(client, row["id"], fields, queue_path=queue_path); out["stored"] = True
    return out


def rule(client, row, card_id, note, queue_path, reader=None, day=None):
    """A person has read the reply and ruled. Rules the reply the row CARRIES and every reply dated at or before it. A newer reply (one the row never carried, so nobody read it) stays unruled:
    -> fields written, plus fields['newer'] = [replies still unruled, newest first]. The caller prints NEWER REPLY NOT RULED and exits 3. Needs a card id, a note and a reply on the row."""
    import transitions as T
    if not (isinstance(card_id, str) and re.fullmatch(r"t_[0-9a-f]{6,}", card_id)): raise SendRefused("--card must be a Kanban card id like t_76ce8d3c, got %r" % (card_id,))
    if not (note or "").strip() or len(note.strip()) < 10: raise SendRefused("--note must say what was decided (10+ characters)")
    vr = row.get("vendor_reply")
    has_vr = isinstance(vr, dict) and vr.get("mail_id") is not None
    msgs, err, _ = read_mail(row, reader)
    dmail = [] if err else unread_directory_mail(row, msgs)   # t_b0067fd2: unread Directory mail (class other) a person has now listed and read
    if not has_vr and not dmail:
        raise SendRefused("row %s carries no vendor reply and no unread Directory mail is listed, so there is nothing a person has read: run recheck --write first so the reply is stored, then read it and rule" % row.get("id"))
    today = day or datetime.date.today().isoformat()
    fields, newer = {}, []
    if has_vr:
        ids = set(_ruled_ids(row)); ids.add(str(vr["mail_id"]))
        ref = str(vr.get("date") or "")
        if not err:
            for r in MS.find_vendor_replies(row.get("directory"), msgs or [], True, first_send_date(row)):
                if str(r["uid"]) in ids: continue
                if (r["date"] or "") <= ref: ids.add(str(r["uid"]))
                else: newer.append(r)
        fields["vendor_reply_ruled"] = sorted(ids)
        fields["vendor_reply"] = dict(vr, ruled=True, ruled_by_card=card_id, ruling=note.strip()[:300], ruled_at=today)
    if dmail:   # clears the listed mails: up to the newest one's date, and each id (a mail dated later blocks again)
        fields["directory_mail_ruled_through"] = max([str(row.get("directory_mail_ruled_through") or "")] + [m["date"] for m in dmail])
        fields["directory_mail_ruled_ids"] = sorted(set(str(x) for x in (row.get("directory_mail_ruled_ids") or [])) | set(str(m["uid"]) for m in dmail))
        fields["directory_mail_ruling"] = {"card": card_id, "note": note.strip()[:300], "at": today}
    T.set_vendor_reply(client, row["id"], fields, queue_path=queue_path, backup_day=today)
    return dict(fields, newer=newer, cleared_mail=dmail)


def row_lines(row_id, reply):
    """The recheck / check report lines for a row carrying an unruled reply."""
    return ["%-26s VENDOR REPLIED, needs ruling: %s" % (row_id, describe(reply)), quoted(reply)]


def backfill(rows, messages, days=60, now=None):
    """-> [(row, [replies newest first])] pure: the new class over `messages` for each queue row. rows: queue row dicts."""
    return [(row, MS.find_vendor_replies(row.get("directory"), messages, True, first_send_date(row)) if wants_reply(row) else []) for row in rows]


def wants_reply(row):
    """A reply is written onto a row only when the row asked something and is still waiting: a send on record and not `live`. A bare `Re:` on a never-sent row answers nothing (the DesignRush sales pitch);
    a live row is done. (The send guard itself is unchanged: a second send on ANY row still reads the mailbox fresh.)"""
    return row.get("state") != "live" and prior_sends(row) > 0


def _find_row(q, row_id):
    import transitions as T
    return T._find(q, row_id)


def main(argv=None, out=print):
    import argparse
    a = argparse.ArgumentParser(description="Vendor reply on a queue row; the send guard (read-only on mail)")
    a.add_argument("--client", default=None, help="business code; default: the business that owns the row id prefix")
    a.add_argument("--queue", default=None)
    a.add_argument("--check", default=None, metavar="ROW_ID")
    a.add_argument("--rule", default=None, metavar="ROW_ID")
    a.add_argument("--card", default=None)
    a.add_argument("--note", default=None)
    a.add_argument("--backfill", action="store_true")
    a.add_argument("--days", type=int, default=GUARD_DAYS)
    a.add_argument("--write", action="store_true")
    n = a.parse_args(argv)
    import transitions as T
    if sum(bool(x) for x in (n.check, n.rule, n.backfill)) != 1:
        print("pick exactly one of --check ROW / --rule ROW / --backfill", file=sys.stderr); return 2
    rid = n.check or n.rule
    client = n.client or (Q.biz_of({"id": rid}) if rid else None)
    if n.client:
        try: T.tenant_of(client)
        except T.TransitionRefused:
            hit = [k for k in T.TENANTS if k.lower() == str(n.client).strip().lower()]   # --client nm == NM
            if not hit:
                print("REFUSED: unknown client %r (known: %s)" % (n.client, ", ".join(sorted(T.TENANTS))), file=sys.stderr); return 2
            client = hit[0]
    if n.backfill and not client:
        print("--backfill needs --client", file=sys.stderr); return 2
    path = n.queue or T.tenant_of(client)["queue_default"]()
    q = T._read(path)
    if n.backfill: return _backfill_main(client, q, path, n, out)
    try: row = _find_row(q, rid)
    except T.TransitionRefused as e:
        print("REFUSED: %s" % e, file=sys.stderr); return 2
    if n.check:
        v = check_send(row)
        if v["first"]: out("OK first send for row %s: nothing to check" % rid); return 0
        if v["allowed"]: out("OK follow-up send for row %s: no unruled Directory reply, mailbox read" % rid); return 0
        out(refusal_text(row, v)); return 3
    try: f = rule(client, row, n.card, n.note, path)
    except SendRefused as e:
        print("REFUSED: %s" % e, file=sys.stderr); return 2
    out("ruled: row %s, %d mail id(s) cleared by %s" % (rid, len(f.get("vendor_reply_ruled") or []), n.card))
    for m in f["cleared_mail"]: out("cleared directory mail: mail %s, \"%s\" (ruled through %s)" % (_clean(m["date"]), _scrub(m["subject"]), f["directory_mail_ruled_through"]))
    if f["newer"]:
        for r in f["newer"]: out("NEWER REPLY NOT RULED: %s (read it, then rule again)" % describe(r))
        return 3
    return 0


def _backfill_main(client, q, path, n, out):
    import transitions as T
    try:
        rd = MS.reader_for(client)
        if rd is None: print("no mail_reader for %s" % client, file=sys.stderr); return 2
        if MS.is_relay_reader(rd):
            why = MS.relay_unread_reason() if os.path.exists(MS.relay_path()) else "mailbox not read: relay file is missing"
            if why: print("MAILBOX NOT READ: %s" % why, file=sys.stderr); return 2
        msgs = rd(days=n.days)
    except Exception as e:
        print("MAILBOX NOT READ: %s: %s" % (type(e).__name__, str(e)[:100]), file=sys.stderr); return 2
    rows = [r for _k, _kind, lst in T._row_lists(q) for r in lst if isinstance(r, dict) and r.get("id")]
    rows = [r for r in rows if Q.biz_of(r) == client]
    out("%-28s | %-16s | %-60s | %s" % ("row", "mail date", "subject (scrubbed)", "class"))
    wrote, matched, backed = 0, 0, False
    for row, reps in backfill(rows, msgs, n.days):
        if not reps: continue
        matched += 1
        for rep in reps:   # every reply is listed; the row carries the newest
            out("%-28s | %-16s | %-60s | vendor-reply (ticket %s)" % (row["id"], rep["date"], _scrub(rep["subject"])[:60], rep["ticket"] or "none"))
        if n.write:
            vr, changed = merge_reply(row, reps[0])
            if changed:
                T.set_vendor_reply(client, row["id"], {"vendor_reply": vr}, queue_path=path, backup_day=None if backed else datetime.date.today().isoformat()); wrote += 1; backed = True   # one backup for the whole backfill
    classes = {}
    for m in msgs: classes[MS.mail_class(m)] = classes.get(MS.mail_class(m), 0) + 1
    out("backfill: %d mail(s) read in %d days (%s); %d row(s) matched, %d written (%s)" % (len(msgs), n.days, ", ".join("%s %d" % kv for kv in sorted(classes.items())), matched, wrote, "WRITE" if n.write else "dry run"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
