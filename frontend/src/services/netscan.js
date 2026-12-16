/**
 * Pure helpers for the Network scan page. No browser or Vite imports, so node can test them.
 */

/** Share of probes finished, 0-100, rounded down. 0 when the value is missing or total is 0. */
export function progressPercent(progress) {
  const done = Number(progress?.done);
  const total = Number(progress?.total);
  if (!total || total <= 0 || !Number.isFinite(done)) return 0;
  return Math.max(0, Math.min(100, Math.floor((done / total) * 100)));
}

/** Expand an IPv6 address to eight numbers, or null if it is not one we understand. */
function ipv6Groups(address) {
  let text = address.split('%')[0]; // drop a zone id such as fe80::1%eth0
  // An embedded IPv4 tail (::ffff:1.2.3.4) counts as two groups.
  const tail = text.match(/(\d+)\.(\d+)\.(\d+)\.(\d+)$/);
  if (tail) {
    const [a, b, c, d] = tail.slice(1).map(Number);
    text = text.slice(0, tail.index) + ((a << 8) | b).toString(16) + ':' + ((c << 8) | d).toString(16);
  }
  const halves = text.split('::');
  if (halves.length > 2) return null;
  const head = halves[0] ? halves[0].split(':') : [];
  const rest = halves.length === 2 && halves[1] ? halves[1].split(':') : [];
  const missing = 8 - head.length - rest.length;
  if (halves.length === 1 ? missing !== 0 : missing < 0) return null;
  const groups = [...head, ...Array(halves.length === 2 ? missing : 0).fill('0'), ...rest].map((g) => parseInt(g, 16));
  return groups.some(Number.isNaN) ? null : groups;
}

/** Sort key for an address: IPv4 first (family 0), then IPv6, each compared number by number. */
function addressKey(address) {
  const text = String(address ?? '');
  if (/^\d+\.\d+\.\d+\.\d+$/.test(text)) return [0, ...text.split('.').map(Number)];
  const groups = text.includes(':') ? ipv6Groups(text) : null;
  if (groups) return [1, ...groups];
  return null; // a hostname or something odd: sorts after every address
}

function compareAddresses(a, b) {
  const ka = addressKey(a);
  const kb = addressKey(b);
  if (!ka || !kb) {
    if (ka) return -1;
    if (kb) return 1;
    return String(a ?? '').localeCompare(String(b ?? ''));
  }
  for (let i = 0; i < Math.max(ka.length, kb.length); i += 1) {
    const diff = (ka[i] ?? 0) - (kb[i] ?? 0);
    if (diff !== 0) return diff;
  }
  return 0;
}

const NUMERIC_KEYS = new Set(['port', 'latency_ms']);

/**
 * Return a new array sorted by `key`. `host` sorts by address, `port` and `latency_ms`
 * numerically (missing values last in both directions), anything else as text.
 */
export function sortResults(results, key, direction = 'asc') {
  const sign = direction === 'desc' ? -1 : 1;
  const copy = [...(results ?? [])];

  if (NUMERIC_KEYS.has(key)) {
    const missing = (v) => v === null || v === undefined || Number.isNaN(Number(v));
    return copy.sort((a, b) => {
      const ma = missing(a[key]);
      const mb = missing(b[key]);
      if (ma || mb) return ma === mb ? 0 : ma ? 1 : -1; // not flipped by direction
      return sign * (Number(a[key]) - Number(b[key]));
    });
  }

  if (key === 'host') return copy.sort((a, b) => sign * compareAddresses(a.host, b.host));

  return copy.sort((a, b) => sign * String(a[key] ?? '').localeCompare(String(b[key] ?? '')));
}
