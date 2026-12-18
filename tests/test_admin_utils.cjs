const assert = require('node:assert/strict');
const test = require('node:test');

global.document = {
  createElement() {
    return {
      _text: '',
      set textContent(value) { this._text = String(value); },
      get innerHTML() {
        return this._text.replaceAll('&', '&amp;').replaceAll('<', '&lt;')
          .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;');
      }
    };
  }
};

require('../static/admin-utils.js');
const { esc, fmtN, getSourceColor } = global.AdminUtils;

test('esc encodes HTML metacharacters', () => {
  assert.equal(esc('<img src=x onerror=1>'), '&lt;img src=x onerror=1&gt;');
  assert.equal(esc(''), '');
});
test('fmtN formats numeric values and nullish input', () => {
  assert.equal(fmtN(12000), '12,000');
  assert.equal(fmtN(null), '0');
});
test('getSourceColor returns known and fallback colors', () => {
  assert.equal(getSourceColor('quark'), '#e4a853');
  assert.equal(getSourceColor('unknown'), 'var(--text-muted)');
});
