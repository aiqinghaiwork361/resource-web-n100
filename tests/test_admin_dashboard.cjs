const assert = require('node:assert/strict');
const test = require('node:test');

require('../static/admin-dashboard.js');

test('dashboard module exposes injected feature functions', () => {
  const noop = () => {};
  const dashboard = global.AdminDashboard.create({
    api: async () => ({}),
    fmtN: value => String(value),
    show: noop,
    esc: value => String(value),
    getSourceColor: () => '#000'
  });
  for (const name of ['loadDashboard', 'renderGrowth', 'renderTrendChart', 'renderPieList']) {
    assert.equal(typeof dashboard[name], 'function');
  }
});
