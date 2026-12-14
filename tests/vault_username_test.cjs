'use strict';
// t_d1358319: the verify identity check reads the username even when the vault item has no password; scope/origin/deletion checks stay.
const test = require('node:test');
const assert = require('node:assert/strict');
const H = require('./fixtures/submitter-secure-fill/vaultwarden-cli-fill.js');
const { readUsername } = require('../job/vault_username.cjs');

const ORG = { id: 'o1', name: 'SCC' }, COL = { id: 'c1', name: 'Citations', organizationId: 'o1' };
const USER = 'listings@seniorcaresolutions.co';
function item(over = {}) {
  return { id: 'i1', type: 1, name: 'SCC - alignable.com', organizationId: 'o1', collectionIds: ['c1'], deletedDate: null,
    login: { username: USER, password: '', uris: [{ uri: 'https://www.alignable.com/' }] }, ...over };
}
function fakeBw(full, list = [full]) {
  return args => {
    const k = args.slice(0, 2).join(' ');
    if (k === 'list organizations') return JSON.stringify([ORG]);
    if (k === 'list collections') return JSON.stringify([COL]);
    if (k === 'list items') return JSON.stringify(list);
    if (k === 'get item') return JSON.stringify(full);
    throw new Error('unexpected ' + k);
  };
}
const OPT = { organization: 'SCC', collection: 'Citations', name: 'SCC - alignable.com', url: 'https://www.alignable.com/onboarding/verify' };
const reason = fn => { try { fn(); } catch (e) { return e.message; } return null; };

test('empty password -> username returned (the fill-path readItem still refuses it)', () => {
  const bw = fakeBw(item());
  assert.equal(readUsername(H, bw, OPT), USER);
  assert.equal(reason(() => H.readItem(bw, OPT)), 'invalid-item');
});
test('missing password field -> username returned', () => {
  const it = item(); delete it.login.password;
  assert.equal(readUsername(H, fakeBw(it), OPT), USER);
});
test('item with a password still works', () => {
  const it = item(); it.login.password = 'x';
  assert.equal(readUsername(H, fakeBw(it), OPT), USER);
});
test('origin mismatch refuses', () => {
  assert.equal(reason(() => readUsername(H, fakeBw(item()), { ...OPT, url: 'https://evil.example/' })), 'item-origin-mismatch');
});
test('deleted item refuses (not-found)', () => {
  const it = item({ deletedDate: '2026-01-01' });
  assert.equal(reason(() => readUsername(H, fakeBw(it), OPT)), 'not-found');
});
test('wrong collection refuses (not-found)', () => {
  const it = item({ collectionIds: ['other'] });
  assert.equal(reason(() => readUsername(H, fakeBw(it), OPT)), 'not-found');
});
test('wrong name refuses; two same-name items refuse', () => {
  assert.equal(reason(() => readUsername(H, fakeBw(item()), { ...OPT, name: 'NM - alignable.com' })), 'not-found');
  const a = item(), b = item({ id: 'i2' });
  assert.equal(reason(() => readUsername(H, fakeBw(a, [a, b]), OPT)), 'item-not-unique');
});
