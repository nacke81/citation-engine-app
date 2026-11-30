"""Relabel queue-row cost from the Catalog, and stamp build_action on create rows (kanban t_c2310ea2). See plans/2026-11-30-ce-v3-cost-and-build-action.md.

Unknown cost is not free. For every row NOT yet built, cost = Catalog cost (free | paid | unknown). Rows already built (live, submitted, created-unlisted,
pending-verify) keep their label and state: never demoted. A row whose kind is create and has no build_action gets build_action `create`.
Touches only `cost` and `build_action`. Dry run by default; --write backs the file up as <file>.bak-<card> first (once), then writes atomically.
Reads the Catalog (GET only). No Directory traffic, no portal call, no ledger write.

Usage: python job/relabel_cost.py --queue PATH [--write] [--card t_c2310ea2]
"""
import argparse, copy, json, os, re, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildqueue as Q  # noqa: E402

BUILT = ("live", "submitted", "created-unlisted", "pending-verify")


def is_create(r):
    """A create row: kind create, or (older rows with no kind) an id of the form [prefix-]create-<label> as create_row writes it. No business in the rule."""
    return r.get("kind") == "create" or (r.get("kind") is None and re.search(r"(^|-)create-", str(r.get("id") or "")) is not None)


def _rows(q):
    cq = q.get("create_queue")
    cq_rows = cq.get("rows") if isinstance(cq, dict) else (cq if isinstance(cq, list) else [])
    return list(q.get("fix_queue") or []) + list(q.get("create_rows") or []) + list(cq_rows or [])


def relabel(queue, catalog):
    """Pure. catalog: {domain: cost value}. -> (new_queue, changes[{id, directory, state, field, old, new}], kept_built[{id, directory, state, cost, catalog_label}])."""
    q = copy.deepcopy(queue)
    changes, kept = [], []
    for r in _rows(q):
        want = Q.cost_label(catalog.get(r.get("directory")))
        if r.get("state") in BUILT:
            if r.get("cost") != want: kept.append({"id": r.get("id"), "directory": r.get("directory"), "state": r.get("state"), "cost": r.get("cost"), "catalog_label": want})
        elif r.get("cost") != want:
            changes.append({"id": r.get("id"), "directory": r.get("directory"), "state": r.get("state"), "field": "cost", "old": r.get("cost"), "new": want})
            r["cost"] = want
        if is_create(r) and "build_action" not in r and any(r is x for x in (q.get("fix_queue") or [])):   # a create row sitting in fix_queue: the list says fix, the row must say create
            changes.append({"id": r.get("id"), "directory": r.get("directory"), "state": r.get("state"), "field": "build_action", "old": None, "new": "create"})
            r["build_action"] = "create"
    return q, changes, kept


def run(path, catalog, card, write=False):
    with open(path, encoding="utf-8", newline="") as f:
        raw = f.read()
    q = json.loads(raw)
    new, changes, kept = relabel(q, catalog)
    out = {"queue": path, "rows": len(_rows(q)), "changes": changes, "kept_built": kept, "backup": None, "written": False}
    if write and changes:
        bak = "%s.bak-%s" % (path, card)
        if os.path.exists(bak): raise Q.QueueError("backup %s already exists; refusing to overwrite it" % bak)
        shutil.copy2(path, bak); out["backup"] = bak
        crlf = "\r\n" in raw
        text = json.dumps(new, indent=2) + "\n"   # the writers' own format (indent 2, ascii escapes), so the diff vs the .bak is only the changed fields
        if crlf: text = text.replace("\n", "\r\n")
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f: f.write(text)
        os.replace(tmp, path); out["written"] = True
    return out


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--queue", required=True); a.add_argument("--write", action="store_true"); a.add_argument("--card", default="t_c2310ea2")
    n = a.parse_args(argv)
    import directories as D
    db = D.DirDB()
    cat = {r["domain"]: r.get("cost") for r in db.call("GET", "ce_directories?select=domain,cost&limit=5000", None, "return=representation")}
    print(json.dumps(run(n.queue, cat, n.card, n.write), indent=1))


if __name__ == "__main__":
    main()
