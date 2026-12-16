/**
 * How a listening port's `scope` is shown and sorted.
 *
 * New servers send loopback / address / all_interfaces; old ones sent only
 * localhost / external, so both spellings are understood.
 */

const TONES = {
  loopback: 'safe',
  localhost: 'safe',
  all_interfaces: 'danger',
  external: 'danger',
  address: 'warning',
};

// Lower rank = more exposed, so it sorts first.
const RANKS = {
  all_interfaces: 0,
  external: 0,
  address: 1,
  loopback: 2,
  localhost: 2,
};
const UNKNOWN_RANK = 3;

/** @returns {{label: string, tone: 'safe'|'danger'|'warning'|'neutral'}} */
export function describeScope(scope) {
  if (!scope) return { label: 'unknown', tone: 'neutral' };
  return { label: scope, tone: TONES[scope] ?? 'neutral' };
}

/** @returns {number} sort key, most exposed first */
export function scopeRank(scope) {
  return RANKS[scope] ?? UNKNOWN_RANK;
}
