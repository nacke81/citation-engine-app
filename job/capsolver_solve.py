"""Logged CapSolver solve for hand/CLI use (kanban t_bc10b2d3). Wraps pagekit.solve_captcha, so every call appends one line
{row, kind, ok, cost, note} to the solve log (CE_SOLVE_LOG, default %LOCALAPPDATA%/citation-engine/logs/capsolver-solves.jsonl),
and the per-row 3-call cap applies. Prints one JSON line like capsolver-cli.js: {"ok": true, "solution": {"gRecaptchaResponse": ...}} or {"ok": false, "reason": ...}.
The CapSolver key is never read here (the CLI reads it by name).

  python job/capsolver_solve.py --row create-findcarez --kind recaptcha-v3 --url https://www.findcarez.com/signup --sitekey <key> --page-action register

--row takes ONE of two id namespaces (t_b0067fd2). The id is stripped and lower-cased first; each namespace fails closed (exit 3, one JSON line, no solve, no solve-log line):
  a queue row id      must be a row in a queue file. Found: the reply guard runs and the solve log records the canonical row id. Found in no queue: refused (nearest row id printed when close).
  verify-<uuid>       the key of ONE Verify Now request (the 3-solve cap). Accepted only for a claimed, live request (see verify_claimed): a real, non-empty prompt file, and the --url host must be the Directory host on its line 1 (CE-DIRECTORY-HOST, t_84aee61a) or a subdomain. No reply guard and no mail read: a signup is a
                      first contact, and the Verify lane has its own fence and arm step (docs/mail-paths.md).
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pagekit as PK

# One anchored pattern, full UUID 8-4-4-4-12 hex (fullmatch). NOT verify_bridge.UUID_RE, which is looser than a UUID.
VERIFY_ID_RE = re.compile(r"verify-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")


HARD_MAX_TRIES = 3          # t_84aee61a F1: the per-id solve ceiling. --max-tries may lower it, never raise it.
FUTURE_SLACK_S = 60         # t_84aee61a F2: a prompt file dated more than this far ahead is refused
HOST_LINE_RE = re.compile(r"CE-DIRECTORY-HOST: ([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")   # line 1 of every verify prompt file (verify_send._agent_run writes it)


def normalise(row_id):
    """The id as typed -> the id looked up: stripped, lower case."""
    return str(row_id if row_id is not None else "").strip().lower()


def _queue_paths(row_id, queue_path=None):
    """The queue files to search for a row id: the one file named (tests), else the owner business's file first, then every other business's file. Never a file twice."""
    if queue_path: return [queue_path]
    import buildqueue as Q, businesses as B
    out = []
    for p in [B.queue_path(Q.biz_of({"id": row_id}), Q.QUEUE_PATH)] + [B.queue_path(c, Q.QUEUE_PATH) for c in B.codes()] + [Q.QUEUE_PATH]:
        if p not in out: out.append(p)
    return out


def _nearest(row_id, rows):
    import difflib
    ids = [r.get("id") for r in rows if r.get("id")]
    m = difflib.get_close_matches(row_id, ids, n=1, cutoff=0.8) if row_id else []
    return m[0] if m else None


def verify_claimed(row_id, now=None, url=None):
    """Namespace 2: `verify-<uuid>` is the key of ONE Verify Now request, not a queue row. -> (canonical id or None, why).
    Accepted only when the id is `verify-` plus a full UUID AND verify-prompts/verify-agent-<uuid>.txt exists under sitegate.logs_dir() (verify_send._agent_run writes it right before the
    agent starts, so it marks a claimed request) AND that file is not older than verify_bridge.SWEEP_HARD_CAP_S (after it the bridge has closed the request).
    The path is built from the matched UUID only, never from the typed text."""
    m = VERIFY_ID_RE.fullmatch(row_id)
    if not m: return None, "not a verify request id (verify- plus a full UUID)"
    import sitegate as SG, verify_bridge as VB, time, stat
    path = os.path.join(SG.logs_dir(), "verify-prompts", "verify-agent-%s.txt" % m.group(1))
    now = now if now is not None else time.time()
    try: st = os.stat(path)
    except OSError: return None, "no claimed verify request has this id (no prompt file)"
    # t_84aee61a F2: the file must be a real, non-empty file written now (not a directory, not an empty file, not a file dated in the future so that it never ages out)
    if not stat.S_ISREG(st.st_mode): return None, "the prompt file for verify request %s is not a regular file" % m.group(1)
    if st.st_size <= 0: return None, "the prompt file for verify request %s is empty" % m.group(1)
    if st.st_mtime - now > FUTURE_SLACK_S: return None, "the prompt file for verify request %s is dated in the future" % m.group(1)
    age = now - st.st_mtime
    if age > VB.SWEEP_HARD_CAP_S: return None, "verify request %s is older than %d s: the bridge has closed it, no solve belongs to it" % (m.group(1), VB.SWEEP_HARD_CAP_S)
    # t_84aee61a F7c: the id belongs to ONE Directory. Line 1 of the prompt file names its host; the solve page must be that host or a subdomain of it.
    host = prompt_host(path)
    if not host: return None, "the prompt file for verify request %s names no Directory host" % m.group(1)
    uh = url_host(url)
    if not uh: return None, "no usable --url host to check against the Directory of verify request %s" % m.group(1)
    if not (uh == host or uh.endswith("." + host)):
        return None, "verify request %s belongs to %s, not %s" % (m.group(1), host, uh[:80])
    return "verify-" + m.group(1), None


def prompt_host(path):
    """The Directory host a verify prompt file names: ONLY line 1, exactly `CE-DIRECTORY-HOST: <host>` (verify_send writes it). Else None."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f: first = f.readline(300)
    except OSError: return None
    mt = HOST_LINE_RE.fullmatch(first.strip())
    return mt.group(1).lower() if mt else None


def url_host(url):
    """The lower-case host of an http(s) URL, else None. userinfo and port are not part of it."""
    from urllib.parse import urlsplit
    try: u = urlsplit(str(url or "").strip())
    except ValueError: return None
    if u.scheme.lower() not in ("http", "https"): return None
    try: h = (u.hostname or "").lower().rstrip(".")
    except ValueError: return None
    return h if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", h) else None


def send_refusal(row_id, queue_path=None, reader=None, err=None, now=None, url=None):
    """The send guard for a hand form (t_827a0998 round 2; t_b0067fd2). The 12/22 chamberofcommerce fix form went through THIS entrypoint, not build_runner --live.
    -> (canonical id, None) when the solve may go on, else (None, refusal text).
      queue row id: found -> the reply guard (a first send is allowed and never reads mail; a second+ send over an unruled reply, unread Directory mail or an unread mailbox is refused).
                    Found in no queue, or no queue file -> REFUSED, with the nearest row id when one is close (a wrong id is a real event: the 12/22 solve was logged as nm-create-hub-biz, the row is nm-create-hub).
      verify-<uuid>: see verify_claimed; no reply guard, no mail read.
    A queue file that exists but cannot be read is refused (fail closed)."""
    import transitions as T, vendor_reply as VR
    rid = normalise(row_id)
    if rid.startswith("verify-"):
        cid, why = verify_claimed(rid, now, url)
        return (cid, None) if cid else (None, "REFUSED: unknown id %r: %s" % (rid[:80], why))
    rows, hit, unreadable = [], None, []
    for path in _queue_paths(rid, queue_path):
        if not os.path.exists(path): continue
        try:
            with open(path, encoding="utf-8") as f: q = json.load(f)
            lst = [r for _k, _kind, l in T._row_lists(q) for r in l if isinstance(r, dict)]
        except Exception as e:
            unreadable.append(type(e).__name__); continue
        rows += lst
        hit = hit or next((r for r in lst if rid and r.get("id") == rid), None)
    if hit is None and unreadable:
        return None, "REFUSED: the queue file cannot be read (%s), so the send record for row %s is unknown" % (unreadable[0], rid[:80])
    if hit is None:
        near = _nearest(rid, rows)
        return None, "REFUSED: unknown row id %r: it is in no queue, so no send record can be checked%s" % (rid[:80], ("; nearest row id: %s" % near) if near else "")
    try: VR.require_send_allowed(hit, reader=reader)
    except VR.SendRefused as e: return None, str(e)
    return hit["id"], None


def main(argv=None, runner=None, log_path=None, out=None, queue_path=None, reader=None):
    out = out or sys.stdout
    a = argparse.ArgumentParser(description="CapSolver solve with an automatic solve-log line")
    a.add_argument("--row", required=True)
    a.add_argument("--kind", required=True, choices=["recaptcha-v2", "recaptcha-v3", "turnstile", "image"])
    a.add_argument("--url", required=True)
    a.add_argument("--sitekey")
    a.add_argument("--page-action", help="reCAPTCHA v3 action (sent as pageAction)")
    a.add_argument("--extra", help="extra JSON object for the CLI (e.g. image body)")
    a.add_argument("--max-tries", type=int, default=3)
    ns = a.parse_args(argv)
    if ns.max_tries > HARD_MAX_TRIES:   # t_84aee61a F1: a ceiling, not a default. Refused before any queue read, mail read or solve.
        print(json.dumps({"ok": False, "reason": "REFUSED: --max-tries %d is above the hard cap of %d solves per id; it may only lower the cap" % (ns.max_tries, HARD_MAX_TRIES)}), file=out); return 3
    row_id, why = send_refusal(ns.row, queue_path, reader, url=ns.url)   # before any solve: no CapSolver call, no solve-log line, no try counted
    if why:
        print(json.dumps({"ok": False, "reason": why[:600]}), file=out); return 3
    extra = json.loads(ns.extra) if ns.extra else {}
    if ns.page_action:
        if ns.kind != "recaptcha-v3": print(json.dumps({"ok": False, "reason": "--page-action is for recaptcha-v3 only"}), file=out); return 2
        extra["pageAction"] = ns.page_action
    try:
        tok = PK.solve_captcha(row_id, {"type": ns.kind, "sitekey": ns.sitekey}, ns.url, runner=runner, log_path=log_path,
                               max_tries=ns.max_tries, extra=extra or None)
    except (PK.CaptchaError, ValueError) as e:
        print(json.dumps({"ok": False, "reason": str(e)[:200]}), file=out)
        return 2
    print(json.dumps({"ok": True, "solution": {"token": tok, "gRecaptchaResponse": tok} if ns.kind != "image" else {"token": tok}}), file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
