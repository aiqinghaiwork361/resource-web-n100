(function (root) {
  'use strict';

  function create(dependencies) {
    const { handleFavoriteBlocked, showToast } = dependencies;

// PROFILE FAVORITES
// ============================================================
async function loadProfileFavorites() {
  const container = document.getElementById('profileContent');
  if (!container) return;
  try {
    const r = await fetch('/api/favorites');
    if (r.status === 401 || r.status === 403) { handleFavoriteBlocked(r, await r.json().catch(() => ({}))); return; }
    const d = await r.json();
    const items = d.items || [];
    if (items.length === 0) {
      container.innerHTML = `
        <div class="empty-state">
          <div class="empty-state-icon">◇</div>
          <div>还没有收藏任何资源</div>
          <div style="margin-top:8px;font-size:0.85rem">浏览首页，点击资源卡片上的收藏按钮添加</div>
          <a href="/" class="btn btn-primary" style="margin-top:20px;display:inline-block">去逛逛</a>
        </div>`;
      return;
    }
    const grid = document.createElement('div');
    grid.className = 'card-grid';
    for (const item of items) {
      const card = document.createElement('div');
      card.className = 'card';
      const posterHtml = item.images ? `<img src="${item.images.split(',')[0]}" loading="lazy" decoding="async" onerror="this.parentElement.innerHTML='<div class=\\'card-poster-placeholder\\'>🎬</div>'">` : `<div class="card-poster-placeholder">🎬</div>`;
      const tags = [];
      if (item.type) tags.push(item.type);
      if (item.quality) tags.push(item.quality);
      if (item.year) tags.push(String(item.year));
      const tagHtml = tags.map(t => `<span class="card-tag">${t}</span>`).join('');
      card.innerHTML = `
        <div class="card-poster">${posterHtml}</div>
        <div class="card-body">
          <div class="card-title">${item.title || '无标题'}</div>
          <div class="card-meta">
            ${tagHtml}
            ${item.rating ? `<span class="card-rating">★ ${item.rating}</span>` : ''}
          </div>
          <div class="card-actions">
            <a href="${item.url}" target="_blank" class="btn btn-primary">查看资源</a>
            <button class="btn" onclick="removeProfileFav(${item.resource_id}, this)">取消收藏</button>
          </div>
        </div>`;
      grid.appendChild(card);
    }
    container.innerHTML = '';
    container.appendChild(grid);
  } catch(e) {
    container.innerHTML = `<div class="empty-state">加载失败: ${e.message}</div>`;
  }
}

async function removeProfileFav(rid, btn) {
  try {
    const r = await fetch(`/api/favorites/${rid}`, { method: 'DELETE' });
    const d = await r.json();
    if (d.ok) {
      showToast('已取消收藏');
      const card = btn.closest('.card');
      if (card) card.remove();
      const grid = document.querySelector('#profileContent .card-grid');
      if (grid && grid.children.length === 0) loadProfileFavorites();
    } else {
      showToast(d.error || '操作失败');
    }
  } catch(e) {
    showToast('网络错误');
  }
}

async function getCsrfToken() {
  if (window._csrfToken) return window._csrfToken;
  try {
    const r = await fetch('/api/csrf-token');
    const d = await r.json();
    window._csrfToken = d.csrf_token || '';
  } catch (e) {
    window._csrfToken = '';
  }
  return window._csrfToken;
}

async function toggleFavorite(btn, rid) {
  if (!btn || !rid) return;
  const isFav = btn.classList.contains('is-fav');
  const csrf = await getCsrfToken();
  try {
    let r;
    if (isFav) {
      r = await fetch(`/api/favorites/${rid}`, {
        method: 'DELETE',
        headers: { 'X-CSRF-Token': csrf }
      });
    } else {
      r = await fetch('/api/favorites', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrf
        },
        body: JSON.stringify({ resource_id: rid })
      });
    }
    const d = await r.json().catch(() => ({}));
    if (d.ok || d.success) {
      if (isFav) {
        btn.classList.remove('is-fav');
        btn.innerHTML = '♡';
        btn.title = '收藏';
        showToast('已取消收藏');
      } else {
        btn.classList.add('is-fav');
        btn.innerHTML = '♥';
        btn.title = '取消收藏';
        showToast('已收藏', 'success');
      }
    } else {
      if (handleFavoriteBlocked(r, d)) return;
      showToast(d.error || '操作失败', 'error');
    }
  } catch(e) {
    showToast('网络错误', 'error');
  }
}

async function toggleWatchlist(btn) {
  if (!btn) return;
  const tmdbId = parseInt(btn.getAttribute('data-tmdb-id'), 10);
  const mediaType = btn.getAttribute('data-media-type') || 'movie';
  if (!tmdbId) {
    showToast('无法收藏：缺少 TMDB ID', 'error');
    return;
  }
  const isFav = btn.classList.contains('is-fav');
  const csrf = await getCsrfToken();
  try {
    let r;
    if (isFav) {
      r = await fetch(`/api/watchlist/${tmdbId}?media_type=${encodeURIComponent(mediaType)}`, {
        method: 'DELETE',
        headers: { 'X-CSRF-Token': csrf }
      });
    } else {
      r = await fetch('/api/watchlist', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrf
        },
        body: JSON.stringify({
          tmdb_id: tmdbId,
          media_type: mediaType,
          title: btn.getAttribute('data-title') || '',
          poster: btn.getAttribute('data-poster') || '',
          year: btn.getAttribute('data-year') || '',
          rating: btn.getAttribute('data-rating') || ''
        })
      });
    }
    const d = await r.json().catch(() => ({}));
    if (d.ok || d.success) {
      if (isFav) {
        btn.classList.remove('is-fav');
        btn.textContent = '♡';
        btn.title = '收藏';
        showToast('已取消收藏');
      } else {
        btn.classList.add('is-fav');
        btn.textContent = '♥';
        btn.title = '取消收藏';
        showToast('已收藏', 'success');
      }
    } else if (handleFavoriteBlocked(r, d)) {
      return;
    } else {
      showToast(d.error || '操作失败', 'error');
    }
  } catch (e) {
    showToast('网络错误', 'error');
  }
}

async function checkFavoriteStatus(rids) {
  if (!rids.length) return;
  try {
    const r = await fetch('/api/favorites');
    if (r.status === 401 || r.status === 403) return;
    const d = await r.json();
    if (!d.items) return;
    const favIds = new Set(d.items.map(it => it.resource_id));
    document.querySelectorAll('.fav-btn').forEach(btn => {
      const id = parseInt(btn.getAttribute('data-id'), 10);
      if (favIds.has(id)) {
        btn.classList.add('is-fav');
        btn.innerHTML = '♥';
        btn.title = '取消收藏';
      }
    });
  } catch(e) {}
}

async function checkWatchlistStatus() {
  const buttons = document.querySelectorAll('.poster-fav-btn[data-tmdb-id]');
  if (!buttons.length) return;
  try {
    const r = await fetch('/api/watchlist');
    if (r.status === 401 || r.status === 403) return;
    const d = await r.json();
    if (!d.items) return;
    const keys = new Set(d.items.map(it => `${it.tmdb_id}:${it.media_type || 'movie'}`));
    buttons.forEach(btn => {
      const key = `${btn.getAttribute('data-tmdb-id')}:${btn.getAttribute('data-media-type') || 'movie'}`;
      if (keys.has(key)) {
        btn.classList.add('is-fav');
        btn.textContent = '♥';
        btn.title = '取消收藏';
      }
    });
  } catch (e) {}
}


// ============================================================

    return {
      loadProfileFavorites,
      removeProfileFav,
      getCsrfToken,
      toggleFavorite,
      toggleWatchlist,
      checkFavoriteStatus,
      checkWatchlistStatus
    };
  }

  root.FavoritesFeature = Object.freeze({ create });
})(globalThis);
