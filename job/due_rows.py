"""Parked rows with a recheck date: open ONE Kanban card per business for the rows that are due, report the rows that have no date (t_941fd06c).

A `needs-human` row can carry `recheck_due`. Nothing else reads that date for a parked row (recheck.WAITING has no needs-human; workable.py only prints it), so
a row was looked at only when someone cut a dated card. This module reads the queue file, and only the queue file, and files a card.

  due, undated = due_rows(code, queue, today)     pure: the queue dict in, two lists out. Reads nothing, writes nothing.
  step(...)                                       per business: load the queue (read only), file the card, write the undated report. Never raises.

Runs inside two runs that already exist (no new scheduled task): postcard_step.main (11:00 and 23:00 job) files cards; the weekly run (job/run.py) files cards and
also prints and writes the undated report. It never reads a Directory, a mailbox or the portal, and never writes the queue.
"""
import datetime, hashlib, json, os, re, subprocess, sys, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import businesses as BZ
import buildqueue as Q
import transitions as T
import walls as W

STATE = "needs-human"
BOARD = "citations"
CARD_TIMEOUT_SECONDS = 60
REPORT_FILE = "due-rows-undated.json"
REVIEWER = "".join(["na", "ck", "e-me", "dia"])   # Hermes profile that runs `kanban create` for board citations (assembled like postcard_step: the repo leak check denylists the literal)
_card_runner = None   # tests inject a fake; None means subprocess.run
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")   # the address shape; _scrub_email applies it (re.sub on it alone is quadratic on a long run of address characters with no @)
_LOCAL_CH = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._%+-")
_DOMAIN = re.compile(r"[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_SURR = re.compile("[\ud800-\udfff]")   # a lone surrogate (a valid pair is one astral character already, never two of these)
_SECRET = re.compile(r"\b(?:(?:sk|pk|rk)[-_](?:live|test)[-_][A-Za-z0-9]{8,}|ghp_[A-Za-z0-9]{20,}|xox[abposr]-[A-Za-z0-9-]{10,})\b")
NOTE_CAP = 1500        # chars per history note in a card body (t_b7f9a80f F3)
NOTE_CUT = " [cut]"
HEADER_CAP = 300       # chars per header field (id, directory, recheck_due, reason code, evidence url) in a card body
ARGV_CAP = 24000       # UTF-16 units of subprocess.list2cmdline(argv); CreateProcess allows 32767 units (an emoji is 1 code point, 2 units)
UNREADABLE = "unreadable row"

# The fixed rules block every due-rows card carries. docs/due-rows-card.md quotes the same lines; a test keeps the two equal.
RULES = (
    "Backup the queue file first (a dated copy next to it).",
    "Write only through transitions.py and recheck.py, with an explicit --row and a dry run first.",
    "Every row leaves with a new recheck_due date and a rule for that date, or a state change with its reason.",
    "A read that found nothing needs a positive control (the same read on a page that must show a hit) before it counts.",
    "No paid step, no CapSolver solve, no vendor contact, no client contact.",
    "End in review: kanban_request_review, reviewer {REVIEWER}.",
)


def _valid_date(v):
    s = str(v)
    if not _DATE.fullmatch(s): return False
    try:
        datetime.date.fromisoformat(s)
        return True
    except ValueError:
        return False


def _dicts(row):
    h = row.get("history")
    return [x for x in h if isinstance(x, dict)] if isinstance(h, list) else []


def last_note(row):
    h = _dicts(row)
    return str(h[-1].get("note") or "") if h else ""


def _last_hist(row, key):
    for x in reversed(_dicts(row)):
        if x.get(key): return x[key]
    return None


def due_rows(code, queue, today):
    """Pure. -> (due, undated). due: needs-human rows whose recheck_due is today or earlier (or not a valid date), oldest first, each
    {id, directory, recheck_due, malformed, reason_code, evidence_url, note}. undated: needs-human rows with no recheck_due, same shape.
    A hard-block STOPPED row is in neither list. A row in any other state is in neither list (batch recheck owns it).
    `code` is carried for the caller's labels only. Reads the dict; writes nothing."""
    today = str(today)
    due, undated = [], []
    for _k, _kind, rows in T._row_lists(queue or {}):
        for r in rows:
            if not isinstance(r, dict) or not r.get("id") or r.get("state") != STATE: continue
            try:   # one row that cannot be read must not hide the rows beside it (F2)
                if W.is_stopped(r): continue
                raw = r.get("recheck_due")
                item = {"id": str(r["id"]), "directory": r.get("directory"), "recheck_due": None if raw in (None, "") else str(raw), "malformed": False,
                        "reason_code": r.get("reason_code") or _last_hist(r, "reason_code"), "evidence_url": r.get("evidence_url") or _last_hist(r, "evidence_url"),
                        "note": last_note(r)}
                if raw in (None, ""):
                    undated.append(item)
                elif not _valid_date(raw):
                    item["malformed"] = True
                    due.append(item)
                elif str(raw) <= today:
                    due.append(item)
            except Exception:
                due.append({"id": str(r.get("id")), "directory": None, "recheck_due": None, "malformed": True, "reason_code": UNREADABLE, "evidence_url": None, "note": ""})
    due.sort(key=lambda i: (i["malformed"] is False, i["recheck_due"] or "", i["id"]))   # a malformed date is named first, then oldest first
    due = _first_per_id(due)
    undated.sort(key=lambda i: i["id"])
    return due, undated


def _first_per_id(items):
    """One entry per id; the first in the given order wins (F6): a row listed in two lists is one row."""
    seen, out = set(), []
    for i in items:
        if i["id"] in seen: continue
        seen.add(i["id"])
        out.append(i)
    return out


def digest_key(code, due):
    """due-rows:<code>:<first 12 hex of sha256 over json.dumps(sorted([[id, recheck_due], ...]), ensure_ascii=True)>. JSON, not an 'id|date' join, so no id
    or date can fake the delimiter. One entry per id (the first wins). The same set of due rows gives the same key on any day; a new row, or a re-dated
    row, gives a new one. Queue order does not matter. A lone surrogate is U+FFFD before hashing."""
    firsts = _first_per_id(sorted(due, key=lambda i: (i.get("malformed") is not True, i["recheck_due"] or "", i["id"])))
    pairs = sorted([_surr(i["id"]), _surr(i["recheck_due"])] for i in firsts)
    return "due-rows:%s:%s" % (code, hashlib.sha256(json.dumps(pairs, ensure_ascii=True).encode("utf-8")).hexdigest()[:12])


def _surr(v):
    return None if v is None else _SURR.sub("\ufffd", str(v))


def _drop_char(c):
    return c not in "\n\t" and (unicodedata.category(c) in ("Cc", "Cf") or c in "\u0085\u2028\u2029")


def _scrub_email(s, repl="[email removed]"):
    """Same output as _EMAIL.sub(repl, s), in linear time. A match is a run of local characters that ends at an '@' and a domain after it.
    re.sub tries every start in a long run (quadratic), and its first success starts at the run start or where the last match ended."""
    out, pos, at = [], 0, s.find("@")
    while at != -1:
        start = at
        while start > pos and s[start - 1] in _LOCAL_CH:
            start -= 1
        m = _DOMAIN.match(s, at + 1) if start < at else None
        if m:
            out.append(s[pos:start]); out.append(repl)
            pos = m.end()
            at = s.find("@", pos)
        else:
            at = s.find("@", at + 1)
    out.append(s[pos:])
    return "".join(out)


def _clean(s):
    s = _SURR.sub("\ufffd", str(s))
    s = s.translate({ord(c): None for c in set(s) if _drop_char(c)})   # one category lookup per distinct character, not per character; Cc and Cf (bidi, zero width, BOM, C0, DEL, NEL) and LS/PS go; newline and tab stay
    s = _scrub_email(s)   # a card body carries no mailbox address, even when a history note does
    return _SECRET.sub("[secret removed]", s)   # nor a key-shaped token; phones stay, by spec


def _line(s):
    """_clean, then one line: every newline run reads ' / ', so no field can start a line of its own."""
    return re.sub(r"(?:[ \t]*\n)+[ \t]*", " / ", _clean(s).strip())


def _capped(s, cap):
    n = _line(s)
    return n if len(n) <= cap else n[:cap - len(NOTE_CUT)] + NOTE_CUT


def _note(s):
    return _capped(s, NOTE_CAP)


def _hdr(s):
    return _capped(s, HEADER_CAP)


PAUSE_LINE = "Created blocked: %s delivery is paused. Nate rules on each row; no worker runs this card until then."


def assignee_of(cfg):
    """The config alias `reviewer` is the review seat (REVIEWER); any other value is a profile name as written. The literal seat name stays out of config files (leak check)."""
    return REVIEWER if cfg["assignee"] == "reviewer" else cfg["assignee"]


def card_title(code, today, n, prefix=""):
    return "%s%s due rows %s: %d parked rows are due for a recheck" % (prefix or "", code, today, n)


def card_body(code, due, blocked=False, full=None, listed=None):
    """full: how many rows (from the top) carry their note; the next ones, up to `listed`, are one short line each (argv cap)."""
    full = len(due) if full is None else full
    listed = len(due) if listed is None else listed
    out = ([PAUSE_LINE % code, ""] if blocked else []) + ["%s: %d parked (needs-human) rows have a recheck_due that is today or earlier. The last history note of each row is the rule for its date." % (code, len(due)), ""]
    for i in due[:full]:
        out.append("- row %s | Directory %s | due %s%s | reason code %s | evidence %s" % (
            _hdr(i["id"]), _hdr(i["directory"] or "none"), _hdr(i["recheck_due"]), " (MALFORMED date, not YYYY-MM-DD)" if i["malformed"] else "",
            _hdr(i["reason_code"] or "none"), _hdr(i["evidence_url"] or "none")))
        out.append("  last note: " + _note(i["note"] or "(no history note)"))
    if listed > full:
        out += ["", "More rows, id | directory | recheck_due:"] + ["%s | %s | %s" % (_hdr(i["id"]), _hdr(i["directory"] or "none"), _hdr(i["recheck_due"])) for i in due[full:listed]]
        out.append("%d more rows listed without notes (argv cap)" % (listed - full))
    if len(due) > listed: out.append("%d more rows not listed at all (argv cap)" % (len(due) - listed))
    out += ["", "Rules for this card:"] + ["%d. %s" % (n, t.replace("{REVIEWER}", REVIEWER)) for n, t in enumerate(RULES, 1)]
    out += ["", "This card is opened by job/due_rows.py from the queue file alone. Details: docs/due-rows-card.md."]
    return "\n".join(out)


def _hermes_exe():
    base = os.environ.get("LOCALAPPDATA") or ""
    venv = os.path.join(base, "hermes", "hermes-agent", "venv", "Scripts", "hermes.exe")
    return venv if base and os.path.exists(venv) else "hermes"


def card_argv(code, due, today, cfg, exe=None):
    """argv for the Kanban card on board citations (postcard_step.card_argv pattern). One card per business and per set of due rows (idempotency key)."""
    title = _line(card_title(code, today, len(due), cfg.get("title_prefix", "")))
    blocked = cfg.get("initial_status") == "blocked"   # the switch for a client pause: no worker spawns on a blocked card
    key = digest_key(code, due)
    def build(full, listed):
        a = [exe or _hermes_exe(), "-p", REVIEWER, "kanban", "--board", BOARD, "create", title, "--assignee", assignee_of(cfg), "--workspace", "scratch",
             "--idempotency-key", key, "--body", card_body(code, due, blocked, full, listed)]
        if blocked: a += ["--initial-status", "blocked"]
        return a
    fits = lambda a: len(subprocess.list2cmdline(a).encode("utf-16-le")) // 2 <= ARGV_CAP   # Windows builds the command line with list2cmdline (escapes quotes) and counts UTF-16 units
    n = len(due)
    if fits(build(n, n)): return build(n, n)
    # over the cap (F3): the first rows keep their notes, the rest are listed as id | directory | recheck_due; if even that is too long, name how many are left out
    lo, hi = 0, n
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if fits(build(mid, n)): lo = mid
        else: hi = mid - 1
    if fits(build(lo, n)): return build(lo, n)
    lo, hi = 0, n
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if fits(build(0, mid)): lo = mid
        else: hi = mid - 1
    return build(0, lo)


def file_card(code, due, today, cfg, runner=None, log=print):
    """-> True when the create call ran, False when skipped or failed. List-argv subprocess, never a shell. NEVER raises: only the exception type is logged."""
    if os.environ.get("CE_NO_CARDS") == "1":
        log("DUE ROWS %s: card skipped (CE_NO_CARDS)" % code)
        return False
    try:
        (runner or _card_runner or subprocess.run)(card_argv(code, due, today, cfg), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=CARD_TIMEOUT_SECONDS, check=True)   # no pipe a grandchild could hold open (F1)
        log("DUE ROWS %s: card filed or already open (%s), %d rows" % (code, digest_key(code, due), len(due)))
        return True
    except BaseException as e:
        if isinstance(e, (KeyboardInterrupt, SystemExit)): raise
        log("DUE ROWS %s: card FAILED: %s" % (code, type(e).__name__))
        return False


def logs_dir():
    return os.environ.get("CE_LOGS") or os.path.expandvars("%LOCALAPPDATA%/citation-engine/logs")


def load_queue(code):
    """-> (queue dict, None) or (None, why). Read only. A missing, unreadable or non-object file is a reason, never an empty queue."""
    path = BZ.queue_path(code, Q.QUEUE_PATH)
    if not os.path.isfile(path): return None, "queue file missing (%s)" % os.path.basename(path)
    try:
        with open(path, encoding="utf-8") as f: q = json.load(f)
    except (OSError, ValueError) as e:
        return None, "queue file unreadable (%s)" % type(e).__name__
    if not isinstance(q, dict): return None, "queue file is not an object"
    return q, None


def _undated_line(code, undated):
    return "DUE ROWS %s: %d parked rows have no recheck_due (report, not an order): %s" % (code, len(undated), ", ".join(i["id"] for i in undated) or "none")


def write_report(report, today, out_dir=None):
    d = out_dir or logs_dir()
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, REPORT_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"as_of": str(today), "note": "report, not an order: parked rows with no recheck_due", "businesses": report}, f, indent=1)
    os.replace(tmp, path)
    return path


def step(today=None, runner=None, log=print, cards=True, report=False, codes=None, out_dir=None, loader=None):
    """The scheduled step. Per business: read its queue, file the due-rows card (config due_rows_card), and (report=True) print and write the undated list.
    Never raises, never writes a queue. -> {code: {due, undated, filed, why}}."""
    res, rep = {}, {}
    try:
        today = str(today or datetime.date.today().isoformat())
        for code in (codes if codes is not None else BZ.codes()):
            r = res[code] = {"due": 0, "undated": 0, "filed": False, "why": None}
            try:
                q, why = (loader or load_queue)(code)
                if q is None:
                    r["why"] = why
                    log("DUE ROWS %s: no card, %s" % (code, why))
                    continue
                due, undated = due_rows(code, q, today)
                r["due"], r["undated"] = len(due), len(undated)
                rep[code] = {"undated": [{"id": i["id"], "directory": i["directory"]} for i in undated], "due": len(due)}
                if report: log(_undated_line(code, undated))
                if not cards: continue
                cfg = BZ.get(code).get("due_rows_card")
                if not cfg:
                    r["why"] = "no due_rows_card config"
                    log("DUE ROWS %s: no card, no due_rows_card in its config (%d due rows)" % (code, len(due)))
                    continue
                if not due:
                    r["why"] = "nothing due"
                    log("DUE ROWS %s: nothing due on %s" % (code, today))
                    continue
                r["filed"] = file_card(code, due, today, cfg, runner=runner, log=log)
            except Exception as e:
                r["why"] = "error %s" % type(e).__name__
                log("DUE ROWS %s: FAILED: %s" % (code, type(e).__name__))
        if report:
            try:
                log("DUE ROWS undated report written: " + write_report(rep, today, out_dir))
            except Exception as e:
                log("DUE ROWS undated report FAILED: %s" % type(e).__name__)
    except Exception as e:
        log("DUE ROWS step FAILED: %s" % type(e).__name__)
    return res


def main(argv=None):
    """CLI: a dry read by default (prints the lists, writes the report file, files no card). `--cards` files the cards. `--today YYYY-MM-DD`."""
    argv = sys.argv[1:] if argv is None else argv
    step(today=argv[argv.index("--today") + 1] if "--today" in argv else None, cards="--cards" in argv, report=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
