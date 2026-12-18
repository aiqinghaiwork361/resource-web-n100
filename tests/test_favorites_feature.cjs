const assert = require('node:assert/strict');
const test = require('node:test');

global.window = { _csrfToken: 'cached-token' };
require('../static/favorites-feature.js');

test('favorites feature exposes the existing page controller contract', () => {
  const feature = global.FavoritesFeature.create({
    handleFavoriteBlocked: () => false,
    showToast: () => {}
  });
  for (const name of [
    'loadProfileFavorites', 'removeProfileFav', 'getCsrfToken',
    'toggleFavorite', 'toggleWatchlist', 'checkFavoriteStatus',
    'checkWatchlistStatus'
  ]) {
    assert.equal(typeof feature[name], 'function');
  }
});

test('CSRF token helper reuses the cached token without a network request', async () => {
  let called = false;
  global.fetch = async () => { called = true; throw new Error('unexpected network request'); };
  const feature = global.FavoritesFeature.create({
    handleFavoriteBlocked: () => false,
    showToast: () => {}
  });
  assert.equal(await feature.getCsrfToken(), 'cached-token');
  assert.equal(called, false);
});
