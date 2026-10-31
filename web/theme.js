/* Apply before styles load to avoid flashing the other theme on startup. */
(() => {
  'use strict';
  const system = matchMedia('(prefers-color-scheme: dark)');
  let preference = null;
  try {
    const saved = localStorage.getItem('edge_theme');
    if (saved === 'light' || saved === 'dark') preference = saved;
  } catch (_) { /* Private/restricted storage: the theme still works in this tab. */ }

  function apply() {
    const dark = preference ? preference === 'dark' : system.matches;
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    const button = document.getElementById('theme-toggle');
    if (button) {
      const label = dark ? '라이트 모드로 전환' : '다크 모드로 전환';
      button.textContent = dark ? '☀' : '☾';
      button.setAttribute('aria-pressed', String(dark));
      button.setAttribute('aria-label', label);
      button.setAttribute('title', label);
    }
  }

  apply();
  system.addEventListener('change', () => { if (!preference) apply(); });
  document.addEventListener('DOMContentLoaded', () => {
    apply();
    document.getElementById('theme-toggle').addEventListener('click', () => {
      preference = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem('edge_theme', preference); } catch (_) { /* In-memory choice remains usable. */ }
      apply();
    });
  }, { once: true });
})();
