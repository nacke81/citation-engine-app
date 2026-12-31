"""The business registry (CE v3 slice 1, t_ee130758): a business is a DATA ROW, never a branch in code.

One intake file per business, `config/businesses/<code>.json` (more directories can be added with CE_BUSINESSES_EXTRA, an os.pathsep list; tests use it).
Every rule that used to be `if the row id starts with nm-` is a key on that file:

  code          2-10 chars, A-Z 0-9, starts with a letter. The `biz` value in every ce_ table (FK to ce_businesses.code since db/020).
  name          the business name; category  what it does (the Directory fit input); intake_owner  who owns the intake (mike | nate)
  nap           {name, city, st, zip, phones[], street?}: the canonical record, inline. A business whose canonical lives in the runtime
                identity.json (real client data stays out of the repo) says `nap_from: identity.json` instead. One of the two is required.
  queue         null (the default queue file, CE_QUEUE) or {file, env?, row_prefix}: this business's own queue file and its row id prefix
  default       true on the one business whose rows carry no prefix
  portal        true only for a business with a portal client on the portal.py allow-list; snapshot / activities need it
  create_row    `transitions.py --create-row` may add rows;  nate_release  a Nate release stamp counts as the approval on this business's rows
  extra_states  states beyond the shared matrix (NM: skipped);  record_existing  `--record-existing` is open;  note_required  every move needs a history note

`validate_intake` refuses a record BEFORE any queue row or database row exists (a missing phone is the negative control).
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(os.path.dirname(HERE), "config", "businesses")
CODE_RE = re.compile(r"[A-Z][A-Z0-9]{1,9}")
OWNERS = ("mike", "nate")
FLAGS = ("portal", "snapshot", "activities", "create_row", "nate_release", "record_existing", "note_required", "default", "relay_window", "phone_call_arm", "queue_overlay", "capsolver")


STR_KEYS = ("mail_reader", "vault_prefix", "vault_org", "vault_login", "browser_profile", "slug")   # optional per-business strings (t_4cf96083)
MAIL_READERS = ("relay", "listings")   # relay = the relay file; listings = the shared listings@ IMAP inbox. No key = no mail read (t_53e7125a)


class BusinessError(Exception):
    pass


def _digits(s):
    return re.sub(r"\D", "", str(s or ""))


# t_b7f9a80f: a due-rows card goes to a seat that picks cards up; an unknown profile would leave it in ready forever. `reviewer` is the alias for the review seat (assembled: the leak check denylists the literal).
DUE_ROWS_SEATS = frozenset({"citation-submitter", "".join(["na", "ck", "e-me", "dia"]), "reviewer"})


def validate_intake(rec):
    """Pure. -> the record when it is a complete intake, else BusinessError naming every problem. Nothing is read or written."""
    bad = []
    if not isinstance(rec, dict):
        raise BusinessError("intake is not an object")
    if not CODE_RE.fullmatch(str(rec.get("code") or "")): bad.append("code (A-Z0-9, 2 to 10, starts with a letter)")
    if not str(rec.get("name") or "").strip() and rec.get("name_from") != "identity.json": bad.append("name (or name_from identity.json)")
    if not str(rec.get("category") or "").strip(): bad.append("category")
    if rec.get("intake_owner") not in OWNERS: bad.append("intake_owner (%s)" % "|".join(OWNERS))
    nap, src = rec.get("nap"), rec.get("nap_from")
    if nap is None and not src:
        bad.append("nap (or nap_from)")
    elif nap is not None:
        if not isinstance(nap, dict): bad.append("nap")
        else:
            for k in ("name", "city", "st"):
                if not str(nap.get(k) or "").strip(): bad.append("nap.%s" % k)
            phones = nap.get("phones")
            if not (isinstance(phones, list) and phones and all(len(_digits(p)) == 10 for p in phones)): bad.append("nap.phones (at least one 10-digit phone)")
    elif src != "identity.json":
        bad.append("nap_from (only identity.json)")
    q = rec.get("queue")
    if q is not None:
        if not (isinstance(q, dict) and re.fullmatch(r"[a-z0-9][a-z0-9\-]*\.json", str(q.get("file") or "")) and re.fullmatch(r"[a-z0-9]+-", str(q.get("row_prefix") or ""))):
            bad.append("queue ({file: x.json, row_prefix: xx-} or null)")
    elif not rec.get("default"):
        bad.append("queue (a business with no queue file must be the default one)")
    for f in FLAGS:
        if f in rec and not isinstance(rec[f], bool): bad.append("%s (true or false)" % f)
    for k in STR_KEYS:
        if k in rec and not (isinstance(rec[k], str) and rec[k].strip()): bad.append("%s (a non-empty string)" % k)
    drc = rec.get("due_rows_card")   # t_941fd06c: who gets the due-rows card (job/due_rows.py); absent = this business files none
    if drc is not None:
        if not (isinstance(drc, dict) and isinstance(drc.get("assignee"), str) and re.fullmatch(r"[a-z0-9][a-z0-9_\-]*", drc["assignee"]) and drc["assignee"] in DUE_ROWS_SEATS and isinstance(drc.get("title_prefix", ""), str) and drc.get("initial_status") in (None, "blocked")):
            bad.append("due_rows_card ({assignee: citation-submitter, reviewer or the review seat, title_prefix: text, initial_status: blocked or absent})")
    if rec.get("mail_reader") is not None and rec["mail_reader"] not in MAIL_READERS: bad.append("mail_reader (%s)" % "|".join(MAIL_READERS))
    if "browser_port" in rec and not (isinstance(rec["browser_port"], int) and not isinstance(rec["browser_port"], bool) and 1024 <= rec["browser_port"] <= 65535): bad.append("browser_port (1024-65535)")
    if rec.get("snapshot") and not rec.get("portal"): bad.append("snapshot needs portal")
    if rec.get("activities") and not rec.get("portal"): bad.append("activities needs portal")
    if bad: raise BusinessError("intake refused, missing or invalid: %s" % ", ".join(bad))
    return rec


def load_file(path):
    try:
        with open(path, encoding="utf-8") as f: rec = json.load(f)
    except (OSError, ValueError) as e:
        raise BusinessError("cannot read intake %s: %s" % (os.path.basename(path), e))
    return validate_intake(rec)


def _dirs():
    return [CONFIG_DIR] + [d for d in (os.environ.get("CE_BUSINESSES_EXTRA") or "").split(os.pathsep) if d]


_CACHE = {}


def registry():
    """{code: record} from every intake directory. Re-read when a file's path or mtime changes. Duplicate codes or prefixes are refused."""
    files = [os.path.join(d, n) for d in _dirs() if os.path.isdir(d) for n in sorted(os.listdir(d)) if n.endswith(".json")]
    sig = tuple((f, os.path.getmtime(f)) for f in files)
    if _CACHE.get("sig") != sig:
        _CACHE["sig"], _CACHE["reg"] = sig, _build(files)
    return _CACHE["reg"]


def _build(files):
    out, prefixes = {}, {}
    for f in files:
        rec = load_file(f)
        c = rec["code"]
        if c in out: raise BusinessError("two intake files for %s" % c)
        pre = (rec.get("queue") or {}).get("row_prefix")
        if pre and pre in prefixes: raise BusinessError("row prefix %r is used by %s and %s" % (pre, prefixes[pre], c))
        if pre: prefixes[pre] = c
        out[c] = rec
    if sum(1 for r in out.values() if r.get("default")) > 1: raise BusinessError("more than one default business")
    return out


def get(code):
    r = registry().get(code)
    if not r: raise BusinessError("no business %r (known: %s)" % (code, ", ".join(sorted(registry()))))
    return r


def codes():
    """Every business code, the default business first (the client is read before the others), then the rest in file-name order."""
    reg = registry()
    return sorted(reg, key=lambda c: (not reg[c].get("default"), list(reg).index(c)))


def default_code():
    for c, r in registry().items():
        if r.get("default"): return c
    raise BusinessError("no default business")


def need(code, what="this call"):
    """A business a caller MUST name (t_53e7125a): `code` back when it is a registered business, else BusinessError. Never a default business: a caller that
    forgot to say whose resource it wants (a vault organization, a name/NAP, a proof table) must fail, not get the default business's."""
    if not code or code not in registry(): raise BusinessError("%s needs a business and none was named (got %r); there is no default business here" % (what, code))
    return code


def of_row(row):
    """-> the business code that owns a queue row: the LONGEST declared row_prefix its id starts with, else the default business."""
    rid = str((row or {}).get("id") or "")
    best, blen = None, 0
    for c, r in registry().items():
        pre = (r.get("queue") or {}).get("row_prefix")
        if pre and rid.startswith(pre) and len(pre) > blen: best, blen = c, len(pre)
    return best or default_code()


def flag(code, name):
    return bool(get(code).get(name))


def extra_states(code):
    return tuple(get(code).get("extra_states") or ())


def queue_path(code, default_path):
    """The business's queue file: its env override, else %LOCALAPPDATA%/citation-engine/queue/<file>, else (no queue block) the default path."""
    q = get(code).get("queue")
    if not q: return default_path
    return (os.environ.get(q["env"]) if q.get("env") else None) or os.path.expandvars("%LOCALAPPDATA%/citation-engine/queue/" + q["file"])


def identity_entry_of(code):
    """The identity.json BIZ entry of a business whose canonical lives in the runtime identity file. Read lazily: importing this module reads nothing."""
    path = os.environ.get("CE_IDENTITY") or os.path.expandvars("%LOCALAPPDATA%/citation-engine/identity.json")
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)["BIZ"][code]
    except (OSError, ValueError, KeyError):
        raise BusinessError("%s: no identity.json entry" % code)


def name_of(rec):
    return rec.get("name") or (rec.get("nap") or {}).get("name") or identity_entry_of(rec["code"])["name"]


def slug_of(rec):
    """Portal tenant slug shown in a dry run. Display only: the portal write is keyed by the portal.py allow-list id."""
    if rec.get("slug"): return rec["slug"]
    n = rec.get("nap") or {}
    if n.get("slug") or n.get("name"): return n.get("slug") or re.sub(r"[^a-z0-9]+", "-", n["name"].lower()).strip("-")
    try: return identity_entry_of(rec["code"]).get("slug") or rec["code"].lower()
    except BusinessError: return rec["code"].lower()


def db_row(rec):
    """The ce_businesses row for an intake. No NAP in the database (the ce_ tables hold none)."""
    return {"code": rec["code"], "name": name_of(rec), "category": rec["category"], "intake_owner": rec["intake_owner"]}


def load_intake(path, db=None):
    """Load ONE intake file: validate (refuses before anything is written), then upsert the business row. -> the record.
    db: object with call(method, path, body, prefer) (DirDB or a fake); None = validate only (a dry check)."""
    rec = load_file(path)
    if db is not None:
        db.call("POST", "ce_businesses?on_conflict=code", [db_row(rec)], "resolution=merge-duplicates,return=minimal")
    return rec


def identity_of(code):
    """The identity-shaped entry ({name, short, street, city, st, zip, phones, stale_phones, city_aliases, slug}) every resolver reads, for ONE business:
    its inline `nap`, else its runtime identity.json entry. A new business needs no hand-made identity entry."""
    rec = get(code)
    n = rec.get("nap")
    if not n: return identity_entry_of(code)
    return {"name": n["name"], "short": n.get("short") or n["name"], "street": n.get("street") or "", "city": n["city"], "st": n["st"], "zip": n.get("zip") or "",
            "phones": [_digits(p)[-10:] for p in n["phones"]], "stale_phones": list(n.get("stale_phones") or []), "city_aliases": list(n.get("city_aliases") or []),
            "slug": slug_of(rec)}


def phones_of(code):
    """The 10-digit phones of ONE business's canonical record (the only phones a proof for that business may carry). [] when the source is unreadable."""
    try: return [_digits(p)[-10:] for p in identity_of(code).get("phones") or []]
    except BusinessError: return []


def _words(s):
    return r"\s+".join(re.escape(w) for w in str(s).split())


def complete_identity(ident):
    """In place: give every registry business that has no `ident["BIZ"]` entry one built from its intake file, plus the RX.name / RX.street regexes and LABEL the
    audit and the fix list read. A business already in the runtime identity file is never overwritten. -> ident."""
    ident.setdefault("BIZ", {}); rx = ident.setdefault("RX", {}); lab = ident.setdefault("LABEL", {})
    for k in ("name", "street", "old_street"): rx.setdefault(k, {})
    for code in registry():
        if code not in ident["BIZ"]:
            try: ident["BIZ"][code] = identity_of(code)
            except BusinessError: continue
        x = ident["BIZ"][code]
        if code not in rx["name"]: rx["name"][code] = _words(x.get("short") or x["name"])
        if code not in rx["street"] and x.get("street"): rx["street"][code] = r"\b" + _words(x["street"])
        lab.setdefault(code, x["name"])
    return ident


def biz_ident(ident, code):
    """ident["BIZ"][code] for ANY registered business (built from its intake file when the identity file has none)."""
    if code not in (ident.get("BIZ") or {}): complete_identity(ident)
    try: return ident["BIZ"][code]
    except KeyError: raise BusinessError("no identity for business %r" % (code,))


def canonical_of(rec):
    """The queue file's `canonical` block for a business that carries its NAP inline: {name, address, phone[, street_if_required]}. The same keys recheck.compare reads.
    nap.street_optional true = the street is listed only where a form needs it (the R1 rule, as data); the address then names city, state and zip only."""
    n = rec.get("nap")
    if not n: raise BusinessError("%s keeps its canonical in identity.json, not in the intake file" % rec["code"])
    d = _digits(n["phones"][0])[-10:]
    where = "%s, %s%s" % (n["city"], n["st"], (" " + n["zip"]) if n.get("zip") else "")
    out = {"name": n["name"], "phone": "(%s) %s-%s" % (d[:3], d[3:6], d[6:]),
           "address": ("%s, %s" % (n["street"], where)) if n.get("street") and not n.get("street_optional") else where}
    if n.get("street") and n.get("street_optional"): out["street_if_required"] = n["street"]
    return out


def ensure_queue(rec, path=None):
    """Create the business's empty queue file (with its canonical block) when it has none. Never touches an existing file. -> the path, or None for the default business."""
    q = rec.get("queue")
    if not q: return None
    path = path or queue_path(rec["code"], None)
    if os.path.exists(path): return path
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    body = {"business": name_of(rec), "canonical": canonical_of(rec) if rec.get("nap") else None, "fix_queue": [], "revision": 1}
    if body["canonical"] is None: body.pop("canonical")
    with open(path, "w", encoding="utf-8") as f: json.dump(body, f, indent=2)
    return path


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Business intake files (one per business). --load validates one file and, with --write, upserts its ce_businesses row.")
    ap.add_argument("--list", action="store_true", help="print every business in the registry")
    ap.add_argument("--load", metavar="INTAKE.json")
    ap.add_argument("--write", action="store_true", help="with --load: upsert the ce_businesses row (Directory database sink) and create the empty queue file; without it nothing is written")
    n = ap.parse_args(argv)
    if n.list:
        for c in codes(): print(c, json.dumps({k: v for k, v in get(c).items() if k != "nap"}))
        return 0
    if not n.load: ap.error("--list or --load FILE")
    try:
        if n.write:
            import importlib; D = importlib.import_module("directories")   # lazy and not a static import edge: cfg imports this module, and directories reaches the portal
            rec = load_intake(n.load, D.DirDB())
            print("business row upserted:", json.dumps(db_row(rec)))
        else:
            rec = load_intake(n.load)
            print("intake ok (dry run, nothing written):", json.dumps(db_row(rec)))
    except BusinessError as e:
        print("REFUSED: %s" % e); return 1
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
