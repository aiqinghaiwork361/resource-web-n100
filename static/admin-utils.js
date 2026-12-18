(function (root) {
  'use strict';

  const esc = value => {
    if (!value) return '';
    const node = document.createElement('div');
    node.textContent = String(value);
    return node.innerHTML;
  };

  const fmtN = value => Number(value || 0).toLocaleString();

  const sourceColors = Object.freeze({
    quark: '#e4a853', aliyun: '#58a6ff', baidu: '#3fb950',
    xunlei: '#f85149', tianyi: '#bc8cff', '115': '#ff7b72',
    uc: '#79c0ff', pikpak: '#d2a8ff', guangya: '#2dd4bf',
    magnet: '#c084fc', thunder: '#22d3ee', '123': '#fb923c',
    yidong: '#4ade80'
  });

  const getSourceColor = source => sourceColors[source] || 'var(--text-muted)';
  root.AdminUtils = Object.freeze({ esc, fmtN, getSourceColor });
})(globalThis);
