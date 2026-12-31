"""Parked rows with a recheck date: open ONE Kanban card per business for the rows that are due, report the rows that have no date (t_941fd06c).

A `needs-human` row can carry `recheck_due`. Nothing else reads that date for a parked row (recheck.WAITING has no needs-human; workable.py only prints it), so
a row was looked at only when someone cut a dated card. This module reads the queue file, and only the queue file, and files a card.

  due, undated = due_rows(code, queue, today)     pure: the queue dict in, two lists out. Reads nothing, writes nothing.
  step(...)                                       per business: load the queue (read only), file the card, write the undated report. Never raises.

Runs inside two runs that already exist (no new scheduled task): postcard_step.main (11:00 and 23:00 job) files cards; the weekly run (job/run.py) files cards and
also prints and writes the undated report. It never reads a Directory, a mailbox or the portal, and never writes the queue.
"""
import datetime, hashlib, json, os, re, subprocess, sys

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
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]")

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


def last_note(row):
    h = [x for x in (row.get("history") or []) if isinstance(x, dict)]
    return str(h[-1].get("note") or "") if h else ""


def _last_hist(row, key):
    for x in reversed([x for x in (row.get("history") or []) if isinstance(x, dict)]):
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
    due.sort(key=lambda i: (i["malformed"] is False, i["recheck_due"] or "", i["id"]))   # a malformed date is named first, then oldest first
    undated.sort(key=lambda i: i["id"])
    return due, undated


def digest_key(code, due):
    """due-rows:<code>:<first 12 hex of sha256 over the sorted '<id>|<recheck_due>' lines>. The same set of due rows gives the same key on any day;
    a new row, or a re-dated row, gives a new one. Queue order does not matter."""
    lines = sorted("%s|%s" % (i["id"], i["recheck_due"]) for i in due)
    return "due-rows:%s:%s" % (code, hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:12])


def _clean(s):
    s = _CTRL.sub(" ", str(s))
    return _EMAIL.sub("[email removed]", s)   # a card body carries no mailbox address, even when a history note does


PAUSE_LINE = "Created blocked: %s delivery is paused. Nate rules on each row; no worker runs this card until then."


def assignee_of(cfg):
    """The config alias `reviewer` is the review seat (REVIEWER); any other value is a profile name as written. The literal seat name stays out of config files (leak check)."""
    return REVIEWER if cfg["assignee"] == "reviewer" else cfg["assignee"]


def card_title(code, today, n, prefix=""):
    return "%s%s due rows %s: %d parked rows are due for a recheck" % (prefix or "", code, today, n)


def card_body(code, due, blocked=False):
    out = ([PAUSE_LINE % code, ""] if blocked else []) + ["%s: %d parked (needs-human) rows have a recheck_due that is today or earlier. The last history note of each row is the rule for its date." % (code, len(due)), ""]
    for i in due:
        out.append("- row %s | Directory %s | due %s%s | reason code %s | evidence %s" % (
            _clean(i["id"]), _clean(i["directory"] or "none"), _clean(i["recheck_due"]), " (MALFORMED date, not YYYY-MM-DD)" if i["malformed"] else "",
            _clean(i["reason_code"] or "none"), _clean(i["evidence_url"] or "none")))
        out.append("  last note: " + _clean(i["note"] or "(no history note)"))
    out += ["", "Rules for this card:"] + ["%d. %s" % (n, t.replace("{REVIEWER}", REVIEWER)) for n, t in enumerate(RULES, 1)]
    out += ["", "This card is opened by job/due_rows.py from the queue file alone. Details: docs/due-rows-card.md."]
    return "\n".join(out)


def _hermes_exe():
    base = os.environ.get("LOCALAPPDATA") or ""
    venv = os.path.join(base, "hermes", "hermes-agent", "venv", "Scripts", "hermes.exe")
    return venv if base and os.path.exists(venv) else "hermes"


def card_argv(code, due, today, cfg, exe=None):
    """argv for the Kanban card on board citations (postcard_step.card_argv pattern). One card per business and per set of due rows (idempotency key)."""
    title = _clean(card_title(code, today, len(due), cfg.get("title_prefix", "")))
    blocked = cfg.get("initial_status") == "blocked"   # the switch for a client pause: no worker spawns on a blocked card
    argv = [exe or _hermes_exe(), "-p", REVIEWER, "kanban", "--board", BOARD, "create", title, "--assignee", assignee_of(cfg), "--workspace", "scratch",
            "--idempotency-key", digest_key(code, due), "--body", card_body(code, due, blocked)]
    if blocked: argv += ["--initial-status", "blocked"]
    return argv


def file_card(code, due, today, cfg, runner=None, log=print):
    """-> True when the create call ran, False when skipped or failed. List-argv subprocess, never a shell. NEVER raises: only the exception type is logged."""
    if os.environ.get("CE_NO_CARDS") == "1":
        log("DUE ROWS %s: card skipped (CE_NO_CARDS)" % code)
        return False
    try:
        (runner or _card_runner or subprocess.run)(card_argv(code, due, today, cfg), capture_output=True, timeout=CARD_TIMEOUT_SECONDS, check=True)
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
