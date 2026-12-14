'use strict';
// Print the LOGIN USERNAME of one Citations-collection item as JSON {"username": "..."} for job/verify_send.py (t_218b03ef).
// The username is the login email (not a secret). Username-only (t_d1358319): the verify path never fills a password, so an item with
// NO saved password (account set up via "email me a secure link") is valid here. The fill helper's readItem requires a password (the
// fill-for-signin paths keep that), so this file does its own read with the SAME scope, type, collection, name and deletion checks and
// the same origin (scheme + registrable domain) check, using the helper's resolveScope and siteKey. The password is never printed.
// Usage: node vault_username.cjs --fill-js <vaultwarden-cli-fill.js> --organization <org> --collection <col> --name <item> --url <signin url>
const path = require('node:path');
function arg(name) { const i = process.argv.indexOf(name); return i > -1 ? process.argv[i + 1] : undefined; }
function fail(H, ok, code) { if (!ok) throw new H.SafeError(code); }
function parse(H, text) { try { return JSON.parse(text); } catch { throw new H.SafeError('invalid-json'); } }
// H = the fill helper module, bw = its unlocked bw runner. Returns the username string ('' when the item has none).
function readUsername(H, bw, options) {
  const { org, collection } = H.resolveScope(bw, options);
  const belongs = e => e.type === 1 && e.organizationId === org.id && e.collectionIds?.includes(collection.id) && e.name === options.name && !e.deletedDate;
  const found = parse(H, bw(['list', 'items', '--organizationid', org.id, '--collectionid', collection.id])).filter(belongs);
  fail(H, found.length > 0, 'not-found');
  fail(H, found.length === 1, 'item-not-unique');
  const full = parse(H, bw(['get', 'item', found[0].id]));
  fail(H, belongs(full) && full.id === found[0].id && full.login && typeof full.login === 'object', 'invalid-item');
  const pageSite = H.siteKey(options.url);
  fail(H, pageSite && full.login.uris?.some(e => { try { return H.siteKey(e.uri) === pageSite; } catch { return false; } }), 'item-origin-mismatch');
  return typeof full.login.username === 'string' ? full.login.username : '';
}
module.exports = { readUsername };
if (require.main === module) (async () => {
  try {
    const fillJs = arg('--fill-js'), organization = arg('--organization'), collection = arg('--collection'), name = arg('--name'), url = arg('--url');
    if (!fillJs || !organization || !collection || !name || !url) throw new Error('missing-options');
    const H = require(path.resolve(fillJs));
    const username = await H.withVault(process.env, async bw => readUsername(H, bw, { organization, collection, name, url }));
    console.log(JSON.stringify({ username }));
  } catch (error) {
    console.error(`username=failed reason=${error && error.message ? String(error.message).replace(/[^a-z0-9 _-]/gi, '').slice(0, 60) : 'operation-failed'}`);
    process.exitCode = 1;
  }
})();
