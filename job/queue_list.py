"""Load a business's ordered Directory list as queue rows through the ONE contract (CE v3 slice 1, t_ee130758). Queue rows only.

  python job/queue_list.py --list config/queue_lists/nm-slice-1.json [--queue PATH] [--spares] [--write]

Every row goes through `transitions.create_row(<business>, ...)`: the same function SCC-style tenants use, with the business's own queue file, row prefix and
backup rule read from its intake file. Dry run unless --write. A Directory the business does not fit (or has no fit data for) is skipped with its reason code (CE v3 slice 2). Idempotent: a Directory that already has a row (any list, any state) is left alone, so
running it over the live queue while the submitter waves write their own rows changes 0 rows. Never reads or writes a portal, a Directory or a login;
the Directory database is touched only when it is on (CE_DIRECTORIES_WRITE != 0): ce_directories gets a row for a domain new to the Catalog, nothing else.
"""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import businesses as B
import transitions as T
import fit as FIT   # CE v3 slice 2: category fit (data); a Directory the business does not fit is skipped here and refused again by create_row


def entries(spec, spares=False):
    rows = list(spec.get("rows") or [])
    if spares: rows += sorted(spec.get("spares") or [], key=lambda r: r.get("order", 0))
    return rows


def load(spec, *, queue_path=None, write=False, spares=False, today=None, directories=None):
    """-> {"business", "queue", "added": [domains], "skipped": [(domain, reason)], "dry_run"}. Raises TransitionRefused only for a bad list or business."""
    biz = spec.get("business")
    B.get(biz)   # a business with no intake file is refused here
    existing = _existing(queue_path or T.tenant_of(biz)["queue_default"]())
    out = {"business": biz, "queue": queue_path or T.tenant_of(biz)["queue_default"](), "added": [], "skipped": [], "dry_run": not write}
    for e in entries(spec, spares):
        d = e["domain"]
        if d in existing:
            out["skipped"].append((d, "already has a queue row")); continue
        fv, fcode, fbasis = FIT.fit_verdict(d, biz)   # unknown fit is NOT a fit: no row, and the reason is on the report
        if fv != "fit":
            out["skipped"].append((d, "%s: %s" % (fcode, fbasis))); continue
        if e.get("only_if"):
            out["skipped"].append((d, "conditional: %s" % e["only_if"])); continue
        T.create_row(biz, d, e["kind"], queue_path=out["queue"], today=today, dry_run=not write, directories=directories,
                     note="slice-1 list wave %s%s" % (e.get("wave", "spare"), "; read the price page first" if e.get("cost_read_first") else ""))
        out["added"].append(d); existing.add(d)
    return out


def _existing(path):
    q = T._read(path)
    return {r.get("directory") for _k, _kd, rows in T._row_lists(q) for r in rows}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--list", required=True)
    ap.add_argument("--queue", default=None)
    ap.add_argument("--spares", action="store_true", help="also load the ordered spares (they count only after their price read)")
    ap.add_argument("--write", action="store_true")
    n = ap.parse_args(argv)
    with open(n.list, encoding="utf-8") as f: spec = json.load(f)
    try: res = load(spec, queue_path=n.queue, write=n.write, spares=n.spares)
    except (T.TransitionRefused, B.BusinessError) as e:
        print("REFUSED: %s" % e); return 1
    print(json.dumps(res, indent=2)); return 0


if __name__ == "__main__":
    sys.exit(main())
