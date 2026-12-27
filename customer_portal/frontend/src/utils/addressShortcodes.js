export const DEFAULT_ADDRESS_SHORTCODES = {
  KT: 'TEHSIL KAMALIA DISTRICT TOBA TEK SINGH',
};

export function normalizeShortcodes(raw) {
  const merged = { ...DEFAULT_ADDRESS_SHORTCODES };
  Object.entries(raw || {}).forEach(([code, address]) => {
    const key = String(code || '').trim().toUpperCase();
    const value = String(address || '').trim().toUpperCase();
    if (key && value) merged[key] = value;
  });
  return merged;
}

function lastToken(value) {
  const text = String(value || '').replace(/\s+$/, '');
  const parts = text.split(/\s+/);
  return parts.length ? parts[parts.length - 1] : '';
}

export function matchAddressShortcode(value, shortcodes) {
  const token = lastToken(value).replace(/,+$/, '').toUpperCase();
  if (!token) return null;
  const codes = shortcodes || {};
  if (codes[token]) {
    return { code: token, address: String(codes[token]).toUpperCase(), exact: true };
  }
  const prefixes = Object.keys(codes).filter((code) => code.startsWith(token) && code !== token);
  if (prefixes.length === 1) {
    return { code: prefixes[0], address: String(codes[prefixes[0]]).toUpperCase(), exact: false };
  }
  return null;
}

export function expandAddressShortcode(value, shortcodes, key) {
  const content = String(value || '');
  const text = content.trim();
  if (!text) return null;
  const words = text.split(/\s+/);
  const lastRaw = words[words.length - 1].toUpperCase();
  const lastWord = lastRaw.replace(/,+$/, '');
  const expansion = (shortcodes || {})[lastWord];
  if (!expansion) return null;

  const prefix = words.slice(0, -1).join(' ');
  let next = prefix ? `${prefix} ${String(expansion).toUpperCase()}` : String(expansion).toUpperCase();
  if (lastRaw.endsWith(',')) next += ',';
  if (key === ' ') next += ' ';
  if (key === ',') {
    if (!next.endsWith(',')) next += ',';
    next += ' ';
  }
  return next;
}
