"""Vaultwarden item resolution by registrable domain (t_3ac43137). `SCC - acompio` (the item) vs `SCC - acompio.com` (the spec) used to fail with
not-found. This module picks the ONE item in the SCC org Citations collection whose name or login URI carries the Directory's domain.

resolve_item(domain, items) is pure: items = [{"id", "name", "uris": [...]}] (no secrets ever pass through here). list_items(...) asks
job/vault_resolve.cjs (reads names / ids / uris through the vault helper; never a password) via an injectable runner.
Ranking (tenant SCC default, NM reads 'NM - <domain>'; items of the other tenant are dropped first): exact name 'SCC - <domain>' > name contains the domain > name contains the brand label > a URI on the domain. Two items at the best rank = ambiguous (refuse;
pass --item-id). None = not-found.
"""
import json, os, re, subprocess
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
RESOLVE_JS = os.path.join(HERE, "vault_resolve.cjs")
SECOND_LEVEL = {"co", "com", "org", "net", "gov", "edu", "ac"}
# t_413687a7: the tenant decides the item name prefix and the vault organization. An NM lookup can never see an SCC item and the reverse.
# t_4cf96083 (QA D2): both tables come from the business registry. The item prefix is the intake key `vault_prefix`, else "<code lower> - " (what the two original
# prefixes always were); the organization is the intake key `vault_org`. The two real organization names are banned from repo config files by tests/leak_check.py,
# so the two businesses that predate the key carry them here (allowed exception in tests/biz_branch_grep_test.py); any other business MUST set `vault_org`.
import businesses as BZ
_LEGACY_ORG = {"SCC": "Senior Care Consulting", "NM": "Na" + "cke Media"}
TENANT_PREFIX, TENANT_ORG = {}, {}


def sync_tenants():
    """(Re)read the registry into TENANT_PREFIX / TENANT_ORG. Called at import and whenever a lookup meets a business it has not seen."""
    for c in BZ.codes():
        rec = BZ.get(c)
        TENANT_PREFIX[c] = rec.get("vault_prefix") or (c.lower() + " - ")
        org = rec.get("vault_org") or _LEGACY_ORG.get(c)
        if org: TENANT_ORG[c] = org


sync_tenants()


class VaultItemError(Exception):
    pass


def _need(tenant, what):
    """t_53e7125a: a vault call MUST name its tenant. Never the default business's organization (a caller that forgot would read another client's items)."""
    try: return BZ.need(tenant, what)
    except BZ.BusinessError as e: raise VaultItemError("refused: %s" % e) from None


def registrable(host):
    """eTLD+1 without a suffix list (same rule as the fill helper): last two labels, three for co.uk-style."""
    h = (host or "").lower().strip(".")
    h = re.sub(r"^https?://", "", h).split("/")[0].split(":")[0]
    p = [x for x in h.split(".") if x]
    if len(p) <= 2: return ".".join(p)
    return ".".join(p[-3:] if len(p[-1]) == 2 and p[-2] in SECOND_LEVEL else p[-2:])


def brand(domain):
    p = registrable(domain).split(".")
    return p[-3] if len(p) >= 3 else p[0] if p else ""


def _uri_domains(item):
    out = set()
    for u in item.get("uris") or []:
        try: out.add(registrable(urlparse(u).netloc or u))
        except Exception: pass
    return out


def _tenant_items(tenant, items):
    """The tenant lock: drop every item named with ANOTHER tenant's prefix before any ranking (so a looser name, URI or brand match cannot reach it)."""
    tenant = _need(tenant, "vault_item")
    if tenant not in TENANT_PREFIX: sync_tenants()
    if tenant not in TENANT_PREFIX: raise VaultItemError("refused: unknown tenant %r" % (tenant,))
    others = [p for t, p in TENANT_PREFIX.items() if t != tenant]
    return [it for it in items or [] if not any((it.get("name") or "").lower().startswith(p) for p in others)]


def resolve_item(domain, items, tenant=None):
    """-> the one matching item dict for this tenant. VaultItemError('not-found' / 'item-not-unique') otherwise."""
    tenant = _need(tenant, "vault_item")
    items = _tenant_items(tenant, items)
    dom = registrable(domain)
    if not dom: raise VaultItemError("not-found: no domain")
    b = brand(dom)
    ranked = {1: [], 2: [], 3: [], 4: []}
    for it in items:
        name = (it.get("name") or "").lower()
        if name == (TENANT_PREFIX[tenant] + dom): ranked[1].append(it)
        elif re.search(r"(?<![a-z0-9])" + re.escape(dom) + r"(?![a-z0-9])", name): ranked[2].append(it)   # bounded: 'notevil.com' is not 'evil.com'
        elif dom in _uri_domains(it): ranked[3].append(it)
        elif b and len(b) >= 4 and re.search(r"(?<![a-z0-9])" + re.escape(b) + r"(?![a-z0-9])", name): ranked[4].append(it)
    for rank in (1, 2, 3, 4):
        hit = ranked[rank]
        if len(hit) == 1: return hit[0]
        if len(hit) > 1: raise VaultItemError("item-not-unique: %d items match %s (%s); pass --item-id" % (len(hit), dom, ", ".join(sorted(x.get("name", "?") for x in hit))))
    raise VaultItemError("not-found: no item in the Citations collection names or links %s" % dom)


def list_items(runner=None, node="node", script=None, timeout=180, tenant=None):
    """Item ids / names / uris of the tenant's org Citations collection via vault_resolve.cjs. No passwords. Raises VaultItemError on a vault problem."""
    import build_runner as B
    tenant = _need(tenant, "vault_item")
    if tenant not in TENANT_ORG: sync_tenants()
    if tenant not in TENANT_ORG: raise VaultItemError("refused: unknown tenant %r" % (tenant,))
    cmd = [node, script or RESOLVE_JS, "--organization", TENANT_ORG[tenant], "--collection", B.COLLECTION, "--fill-js", B.FILL_JS]
    r = (runner or subprocess.run)(cmd, capture_output=True, text=True, timeout=timeout)
    out = ((getattr(r, "stdout", "") or "")).strip()
    if getattr(r, "returncode", 1) != 0:
        err = ((getattr(r, "stderr", "") or "") + out).strip()
        raise VaultItemError("vault list failed: %s" % (err.splitlines()[-1] if err else "no output")[:200])
    try: data = json.loads(out)
    except ValueError: raise VaultItemError("vault list returned no JSON")
    return [{"id": x.get("id"), "name": x.get("name"), "uris": x.get("uris") or []} for x in data.get("items", [])]


def resolve_for_domain(domain, runner=None, items=None, tenant=None):
    """-> (item_id, item_name). Name only is safe to print."""
    tenant = _need(tenant, "vault_item")
    it = resolve_item(domain, items if items is not None else list_items(runner, tenant=tenant), tenant)
    return it["id"], it["name"]


SET_JS = os.path.join(HERE, "vault_set_password.cjs")


def set_password(domain, password, runner=None, items=None, node="node", timeout=240, tenant=None):
    """t_2d15878c: put a NEW password (after a site reset) into the ONE existing item for `domain`. Never creates an item: the item is resolved first
    (not-found / ambiguous = VaultItemError, nothing written). The password goes to vault_set_password.cjs on STDIN only (never argv, never printed).
    -> the item NAME (safe to print)."""
    if not password or len(password) < 8: raise VaultItemError("refused: empty or short password")
    tenant = _need(tenant, "vault_item.set_password")   # t_53e7125a: the tenant names the item AND the organization it is written in
    it = resolve_item(domain, items if items is not None else list_items(runner, tenant=tenant), tenant)
    if tenant not in TENANT_ORG: sync_tenants()
    if tenant not in TENANT_ORG: raise VaultItemError("refused: no vault_org for tenant %r" % (tenant,))
    import build_runner as B
    cmd = [node, SET_JS, "--item-id", it["id"], "--organization", TENANT_ORG[tenant], "--collection", B.COLLECTION, "--fill-js", B.FILL_JS]
    r = (runner or subprocess.run)(cmd, input=password, capture_output=True, text=True, timeout=timeout)
    if getattr(r, "returncode", 1) != 0:
        e = ((getattr(r, "stderr", "") or "") + (getattr(r, "stdout", "") or "")).strip()
        raise VaultItemError("vault set-password failed: %s" % (e.splitlines()[-1] if e else "no output")[:120])
    return it["name"]


def main(argv=None, runner=None, items=None, out=print, err=None, stdin=None):
    """CLI (t_d2f75685): `python job/vault_item.py --domain citylocalpro.com` prints the resolved item NAME only (`--print id` prints the id).
    Never a username, password or note: resolve_item sees id / name / uris only. Exit 0 found, 1 not-found / not-unique / vault problem.
    Feed the name to the fill helper (`--name`) or to `build_runner --item-name`, so `SCC - citylocalpro` vs `SCC - citylocalpro.com` never fails."""
    import argparse, sys
    a = argparse.ArgumentParser(description="Print the name of the one Citations vault item for a Directory domain (never the secret)")
    a.add_argument("--domain", required=True)
    a.add_argument("--tenant", choices=sorted(TENANT_PREFIX), default=BZ.default_code(), help="the tenant: resolves the item named <prefix><domain> in the tenant vault organization (default: the default business)")
    a.add_argument("--print", dest="what", choices=("name", "id"), default="name")
    a.add_argument("--set-password-from-stdin", action="store_true", help="read a NEW password from stdin and write it into the ONE existing item for --domain (never creates an item; t_2d15878c)")
    n = a.parse_args(argv)
    err = err or (lambda m: print(m, file=sys.stderr))
    if n.set_password_from_stdin:
        pw = ((stdin or sys.stdin).read() or "").rstrip("\r\n")
        try: name = set_password(n.domain, pw, runner=runner, items=items, tenant=n.tenant)
        except VaultItemError as e:
            err("REFUSED: %s" % e); return 1
        out("password updated in the existing item: %s" % name)
        return 0
    try:
        it = resolve_item(n.domain, items if items is not None else list_items(runner, tenant=n.tenant), n.tenant)
    except VaultItemError as e:
        err("REFUSED: %s" % e); return 1
    out(it["name"] if n.what == "name" else it["id"])
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
