const assert = require('node:assert/strict');
const test = require('node:test');

global.location = { href: '' };
require('../static/admin-api.js');
const api = global.AdminApi.api;

test('GET obtains CSRF token and parses JSON response', async () => {
  const calls = [];
  global.fetch = async (url, options) => {
    calls.push({ url, options });
    if (url === '/api/csrf-token') return { json: async () => ({ csrf_token: 'csrf-1' }) };
    return { status: 200, text: async () => '{"ok":true}' };
  };
  assert.deepEqual(await api('/api/stats'), { ok: true });
  assert.equal(calls[1].options.headers['X-CSRF-Token'], 'csrf-1');
  assert.equal(calls[1].options.method, 'GET');
});

test('mutations attach CSRF token and serialize payload', async () => {
  let request;
  global.fetch = async (url, options) => {
    if (url === '/api/csrf-token') return { json: async () => ({ csrf_token: 'csrf-2' }) };
    request = options;
    return { status: 200, text: async () => '{"ok":true}' };
  };
  await api('/api/admin/settings', 'POST', { name: 'site' });
  assert.equal(request.headers['X-CSRFToken'], 'csrf-2');
  assert.deepEqual(JSON.parse(request.body), { name: 'site' });
});

test('401 response redirects to the public homepage', async () => {
  global.location.href = '';
  global.fetch = async url => url === '/api/csrf-token'
    ? { json: async () => ({ csrf_token: 'csrf-3' }) }
    : { status: 401, text: async () => '' };
  assert.equal(await api('/api/admin/settings'), null);
  assert.equal(global.location.href, '/');
});
