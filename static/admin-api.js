(function (root) {
  'use strict';

  async function api(u, m = 'GET', d = null) {
    const csrf = await (await fetch('/api/csrf-token')).json();
    const token = csrf.csrf_token || '';
    const options = {
      method: m,
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': token,
        'X-CSRFToken': token
      }
    };
    if (d !== null && d !== undefined) {
      options.body = JSON.stringify(d);
    } else if (m === 'POST' || m === 'PUT' || m === 'DELETE') {
      options.body = JSON.stringify({ csrf_token: token });
    }
    const response = await fetch(u, options);
    if (response.status === 401) {
      root.location.href = '/';
      return null;
    }
    const raw = await response.text();
    try {
      return JSON.parse(raw);
    } catch (error) {
      return { ok: false, error: raw };
    }
  }

  root.AdminApi = Object.freeze({ api });
})(globalThis);
