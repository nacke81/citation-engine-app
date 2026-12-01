"""Portal writer: one footprint_snapshot row per business (SCC, NM), source='citation_engine', from a run's ce_checks rows.

Only two portal clients can ever be written (ALLOWED, in code). The client id comes from the business code here, never from a caller,
and is checked before any network call. The prod service-role key is read in place from the portal repo's .env.prod.local; it is never
copied, printed or logged, and error text is scrubbed of it. No Directory traffic, no portal-seed call, no other table.
"""
import businesses as BZ
import datetime, json, os, re, urllib.error, urllib.parse, urllib.request

PORTAL_ENV_PTR = os.path.expandvars("%LOCALAPPDATA%/citation-engine/portal_env_path.txt")  # one line: path of the portal repo's .env.prod.local (outside this repo)
SOURCE = "citation_engine"  # underscore: the key the prod portal reader uses (Nate 2026-10-19)
ALLOWED = {
    "SCC": "e1fb5abd-8d7f-4d83-8cde-18934d149bb5",  # SCC client (prod lookup by slug, 2026-10-16)
    "NM": "fe3062b5-c956-4358-9e77-840e18be9f85",   # NM client
}
FORBIDDEN = {
    "430b764e-1a44-4246-959f-6b8945bf6a7c",  # Fitness by the Sea
    "7caf0d65-333d-4ba3-b71e-f03aaad5a578",
}


class PortalWriteError(Exception):
    pass


def check_client(client_id):
    """Raise unless client_id is exactly one of the two allow-listed ids. Called before any network call."""
    if client_id in FORBIDDEN:
        raise PortalWriteError("refusing forbidden client id")
    if client_id not in ALLOWED.values():
        raise PortalWriteError("client id is not on the SCC + NM allow-list")
    return client_id


DELIVERABLES_PATH = "deliverables?on_conflict=client_id,source_ref"   # t_25000cbd: the ONE place this table name is written in code (tests/deliverables_helper_test.py scans for any other)


def deliverable_row(fields, now=None):
    """t_25000cbd: the ONE builder of a client-feed `deliverables` row. Always source=citation_engine and approved_at=created time, whatever the caller passed
    (even approved_at=None): the portal hides a citation_engine row with approved_at NULL ("Held from client feed") and nobody approves rows any more."""
    row = dict(fields)
    row["source"] = SOURCE
    row["approved_at"] = now or fields.get("approved_at") or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")   # caller None/empty is replaced; a stamp already built for the row is kept
    return row


def uniform_rows(rows):
    """t_e9ea1429: PostgREST refuses a bulk insert whose objects have different keys (PGRST102, HTTP 400). Give every row the union of the batch's keys
    (missing = None -> null), first-seen order. Applied in write_deliverables, deliverables_request and guard_deliverables: no caller special-cases it."""
    keys = []
    for r in rows:
        for k in r:
            if k not in keys: keys.append(k)
    return [{k: r.get(k) for k in keys} for r in rows]


def write_deliverables(portal, rows, now=None):
    """t_25000cbd: the ONE writer of `deliverables`. Every row goes through deliverable_row; client id checked before any network call."""
    out = uniform_rows([deliverable_row(r, now) for r in rows])
    for r in out: check_client(r.get("client_id"))
    portal.call("POST", DELIVERABLES_PATH, out, prefer="resolution=merge-duplicates,return=minimal")
    return out


def existing_source_refs(portal, client_id, page=1000):
    """t_2211682c: the source_refs this client already has from the citation engine (a read; the backfill plans only what is missing). Lives here so no other module names the table."""
    check_client(client_id)
    refs, off = set(), 0
    while True:
        rows = portal.call("GET", "deliverables?client_id=eq.%s&source=eq.%s&select=source_ref&order=source_ref&limit=%d&offset=%d" % (client_id, SOURCE, page, off), None, "return=representation") or []
        refs |= {r.get("source_ref") for r in rows}
        if len(rows) < page: return refs
        off += page


def deliverables_request(rows, now=None):
    """t_25000cbd: the request write_deliverables would send, for dry runs. Lives here so no other module names DELIVERABLES_PATH."""
    return {"method": "POST", "path": DELIVERABLES_PATH, "body": uniform_rows([deliverable_row(r, now) for r in rows])}


def _table_of(path):
    return urllib.parse.unquote(str(path).split("?")[0]).strip("/").lower()


def guard_deliverables(method, path, body):
    """t_25000cbd: the transport-level invariant. Any non-GET aimed at `deliverables` must be a POST to exactly DELIVERABLES_PATH; every row is
    rebuilt through deliverable_row (approved_at + source forced). Anything else (PATCH, DELETE, another on_conflict, a non-list body) is refused
    before the opener runs. Returns the body to send."""
    if str(method).upper() == "GET" or _table_of(path) != "deliverables": return body
    if str(method).upper() != "POST" or path != DELIVERABLES_PATH:
        raise PortalWriteError("deliverables accepts only POST %s (got %s %s)" % (DELIVERABLES_PATH, method, str(path).split("?")[0]))
    if not isinstance(body, list) or not all(isinstance(r, dict) for r in body):
        raise PortalWriteError("deliverables body must be a list of rows")
    out = uniform_rows([deliverable_row(r) for r in body])
    for r in out: check_client(r.get("client_id"))
    return out


def client_for(biz):
    if biz not in ALLOWED:
        raise PortalWriteError("business %r is not on the SCC + NM allow-list" % (biz,))
    return check_client(ALLOWED[biz])


def _issues(diffs):
    out = []
    for d in diffs or []:
        f = "website" if d.get("field") == "site" else d.get("field")
        if f and f not in out: out.append(f)
    return out


def _status(c):
    r = c["result"]
    if r == "found": return "nap"
    if r == "absent": return "undiscovered"
    if r == "couldnt_check": return "blocked" if str(c.get("note") or "").split(":")[0] == "blocked" else "unavailable"   # 'blocked' or 'blocked: <kind>' (walls.is_blocked_note)
    return "unavailable"  # unsearchable


STATE = {"found": "live", "absent": "absent"}  # everything else -> couldnt_check




def _errors(diffs):
    out = []
    for d in diffs or []:
        f = "website" if d.get("field") == "site" else d.get("field")
        if f: out.append({"field": f, "live": d.get("live"), "right": d.get("canonical")})
    return out


def build_payload(checks, captured_day=""):
    """checks: ce_checks-shaped dicts for ONE business. Found = Correct + With NAP errors.
    Unchecked rows carry napConsistent None (never False). pctFound is over checked rows only (found + notFound).
    A found row's url is a listing permalink or None with urlKind 'search' (never a search, category or guessed-slug URL)."""
    import listing
    dirs = []
    for c in sorted(checks, key=lambda x: x["directory"]):
        isf = c["result"] == "found"
        errs = _errors(c.get("diffs")) if isf else []
        issues = _issues(c.get("diffs")) if isf else []
        url, kind = None, None
        if isf:
            if c.get("url") and listing.is_permalink(c["directory"], c["url"]): url, kind = c["url"], "listing"
            else: kind = "search"
        reason, text = listing.reason_for(c["directory"], c["result"], c.get("note"))
        cl = (c.get("_claim") or {}) if isf else {}
        dirs.append({
            "name": c["directory"], "state": STATE.get(c["result"], "couldnt_check"), "stateDate": captured_day,
            "domain": c["directory"], "authority": None, "permalinkUnverified": bool(isf and c.get("_permalink_unverified")),
            "napConsistent": (not issues) if isf else None,
            "url": url, "urlKind": kind,
            "issues": issues, "napErrors": errs, "status": _status(c), "httpStatus": None, "method": c.get("method") if isf else None,
            "reason": reason, "reasonText": text,
            "claim_status": cl.get("claim_status", "unknown"), "claim_evidence": cl.get("claim_evidence"),   # extra fields; portal rendering ignores them for now
        })
    # t_f6267312: the scan totals (found / correct / couldntCheck / checked / directoriesChecked) were frozen at the last scan and went stale
    # against the queue overlay. They are no longer written; `summary` is recounted from `directories` here and again after every overlay.
    import snapshot as SN
    return SN.finalize({"keyScore": None, "keyScoreMax": 100, "directories": dirs})


def load_portal_env(path=None):
    path = path or os.environ.get("CE_PORTAL_ENV") or (open(PORTAL_ENV_PTR, encoding="utf-8").read().strip() if os.path.exists(PORTAL_ENV_PTR) else "")
    if not path: raise PortalWriteError("portal env path not configured")
    E = {}
    for l in open(path, encoding="utf-8"):
        m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$", l)
        if m: E[m.group(1)] = m.group(2).strip("\"'")
    url, key = E.get("NEXT_PUBLIC_SUPABASE_URL"), E.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key: raise PortalWriteError("portal env missing url or key")
    if "127.0.0.1" in url or "localhost" in url: raise PortalWriteError("refusing: portal env resolves to local")
    return url, key


class Portal:
    """PostgREST client for footprint_snapshot only."""
    def __init__(self, url, key, opener=None):
        self.url, self._key, self._open = url.rstrip("/"), key, opener or (lambda req: urllib.request.urlopen(req, timeout=30))

    def _scrub(self, s): return str(s).replace(self._key, "***")

    def call(self, method, path, body=None, prefer=None):
        body = guard_deliverables(method, path, body)   # t_25000cbd: the transport choke point, before any request is built
        h = {"apikey": self._key, "Authorization": "Bearer " + self._key, "Content-Type": "application/json"}
        if prefer: h["Prefer"] = prefer
        req = urllib.request.Request(self.url + "/rest/v1/" + path, method=method, headers=h, data=json.dumps(body).encode() if body is not None else None)
        try:
            with self._open(req) as r:
                t = r.read(); return json.loads(t) if t else None
        except urllib.error.HTTPError as e:
            raise PortalWriteError(self._scrub("portal %s %s failed: %s: %s%s" % (method, path.split("?")[0], type(e).__name__, e, self._pg_detail(e))))
        except Exception as e:
            raise PortalWriteError(self._scrub("portal %s %s failed: %s: %s" % (method, path.split("?")[0], type(e).__name__, e)))

    def _pg_detail(self, e):
        """t_e9ea1429: the PostgREST `code` and `message` from an error response body, allowlisted and capped. Never the request body or headers."""
        try:
            d = json.loads(e.read(4096).decode("utf-8", "replace"))
            code, msg = str(d.get("code") or "")[:40], str(d.get("message") or "")[:200]
        except Exception:
            return ""
        return (" [code=%s message=%s]" % (code, msg)) if (code or msg) else ""

    def latest_snapshot(self, client_id):
        check_client(client_id)
        rows = self.call("GET", "footprint_snapshot?select=client_id,source,captured_day,payload&client_id=eq.%s&source=eq.%s&order=captured_day.desc&limit=1" % (client_id, SOURCE))
        return rows[0] if rows else None

    def upsert_snapshot(self, client_id, captured_day, payload):
        check_client(client_id)
        self.call("POST", "footprint_snapshot?on_conflict=client_id,source,captured_day",
                  [{"client_id": client_id, "source": SOURCE, "captured_day": captured_day, "payload": payload}],
                  prefer="resolution=merge-duplicates,return=minimal")
        rows = self.call("GET", "footprint_snapshot?select=client_id,source,captured_day,payload&client_id=eq.%s&source=eq.%s&captured_day=eq.%s" % (client_id, SOURCE, captured_day))
        if not rows or rows[0]["payload"].get("summary") != payload.get("summary"):
            raise PortalWriteError("portal readback did not match what was written")
        return rows[0]


def count_proof(rows, proof_by_dir=None):
    """t_9d36198a: {domain: proof} the count basis uses. `proof_by_dir` (injected, tests) replaces the prod read; None reads ce_directory_status
    (read-only GET) and, when that sink is off (CE_DIRECTORIES_WRITE=0), uses only the queue rows' own proof. A failed read raises
    PortalWriteError('proof read failed: ...'), which refuses the SCC write: never publish an unproven number. portal_publish logs PORTAL WRITE FAILED with this text."""
    import transitions as T
    if proof_by_dir is None:
        try: proof_by_dir = T.db_proof_by_directory(client=BZ.default_code())   # t_53e7125a: the SCC-only portal pull names its business
        except Exception as e: raise PortalWriteError("proof read failed: %s: %s" % (type(e).__name__, e))
    proof = {}
    for r in rows or []:
        if r.get("state") == "live" and r.get("directory") and isinstance(r.get("proof"), dict): proof[r["directory"]] = r["proof"]
    for k, v in (proof_by_dir or {}).items():
        if not T.proof_problems(v): proof[k] = v
    return proof


def _apply_count_basis(p, rows, proof_by_dir=None):
    import snapshot as SN, transitions as T
    return SN.apply_count_basis(p, count_proof(rows, proof_by_dir), T.proof_problems)


def write_run(checks, captured_day, portal=None, queue_rows=None, authority=None, proof_by_dir=None):
    """Write both businesses. Validates every id BEFORE the first network call. Returns {biz: readback summary}."""
    by = {b: [c for c in checks if c["biz"] == b] for b in ALLOWED}
    for b in {c["biz"] for c in checks}:
        client_for(b) if b != "FAKE" else None
    ids = {b: client_for(b) for b in ALLOWED}
    for b, cs in by.items():
        if not cs: raise PortalWriteError("no checks for %s; refusing a partial portal write" % b)
    portal = portal or Portal(*load_portal_env())
    out = {}
    for b, cs in by.items():
        p = build_payload(cs, captured_day)
        if BZ.flag(b, "queue_overlay"):  # fix/create queue state is shown for a business whose intake file says queue_overlay
            import buildqueue
            qrows = queue_rows if queue_rows is not None else buildqueue.load_all_rows()
            p = buildqueue.overlay_directories(p, qrows, captured_day)
            p = _apply_count_basis(p, qrows, proof_by_dir)
        import snapshot as SN
        p = SN.apply_authority(p, authority)   # t_295208a6: Moz DA only (da_source='moz'), else null
        row = portal.upsert_snapshot(ids[b], captured_day, p)
        out[b] = {"client_id": row["client_id"], "source": row["source"], "captured_day": row["captured_day"],
                  "summary": p["summary"]}
    return out
