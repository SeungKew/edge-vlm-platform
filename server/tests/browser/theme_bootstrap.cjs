/* Theme behavior only: no server, browser packages or operational storage. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('web/theme.js', 'utf8');

function boot({ saved = null, dark = false, blocked = false } = {}) {
  const listeners = {}, attributes = {}, values = new Map(saved === null ? [] : [['edge_theme', saved]]);
  const button = { textContent: '', setAttribute: (key, value) => attributes[key] = value,
    addEventListener: (event, callback) => listeners[event] = callback };
  const media = { matches: dark, addEventListener: (event, callback) => listeners.media = callback };
  const root = { dataset: {} };
  const document = { documentElement: root, readyState: 'loading',
    getElementById: () => button, addEventListener: (event, callback) => listeners.ready = callback };
  vm.runInNewContext(source, { document, matchMedia: () => media,
    localStorage: { getItem: key => { if (blocked) throw Error('blocked'); return values.get(key); },
      setItem: (key, value) => { if (blocked) throw Error('blocked'); values.set(key, value); } } });
  assert.equal(root.dataset.theme, saved === 'light' || saved === 'dark' ? saved : dark ? 'dark' : 'light');
  listeners.ready();
  return { root, attributes, values, toggle: () => listeners.click(),
    system: value => { media.matches = value; listeners.media(); } };
}

const auto = boot();
auto.system(true); assert.equal(auto.root.dataset.theme, 'dark');
auto.system(false); assert.equal(auto.root.dataset.theme, 'light');
auto.toggle(); assert.equal(auto.root.dataset.theme, 'dark');
assert.equal(auto.attributes['aria-pressed'], 'true');
assert.equal(auto.values.get('edge_theme'), 'dark');
auto.system(false); assert.equal(auto.root.dataset.theme, 'dark');
const restored = boot({ saved: auto.values.get('edge_theme') });
assert.equal(restored.root.dataset.theme, 'dark');
restored.toggle(); assert.equal(restored.values.get('edge_theme'), 'light');
boot({ saved: 'light', dark: true });
boot({ saved: 'invalid', dark: true });
const unavailable = boot({ blocked: true, dark: true });
unavailable.toggle(); assert.equal(unavailable.root.dataset.theme, 'light');
console.log('PASS: early bootstrap, system changes, manual override, persistence, invalid/blocked storage');
