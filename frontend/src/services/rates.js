/**
 * Network throughput from two metric samples.
 *
 * Samples look like `{ network: { bytes_sent, bytes_recv }, sampled_at?, received_at? }`.
 * Polling is never exactly on time, so dividing by the polling interval gives wrong
 * rates. We use the real elapsed time instead.
 */

/** Seconds between two samples, or 0 when it cannot be known. */
function elapsedSeconds(prev, curr) {
  // The server clock is best: it is not affected by network delay.
  if (typeof prev.sampled_at === 'number' && typeof curr.sampled_at === 'number') {
    return curr.sampled_at - prev.sampled_at;
  }
  // Older servers: fall back to the time the client received each sample (ms).
  if (typeof prev.received_at === 'number' && typeof curr.received_at === 'number') {
    return (curr.received_at - prev.received_at) / 1000;
  }
  return 0;
}

/**
 * @param {object} prev earlier sample
 * @param {object} curr later sample
 * @returns {number} bytes per second (sent + received), 0 if unknown
 */
export function networkRate(prev, curr) {
  const seconds = elapsedSeconds(prev, curr);
  if (!(seconds > 0)) return 0;

  const a = prev.network || {};
  const b = curr.network || {};
  // A negative delta means the counter was reset (reboot), so count it as 0.
  const sent = Math.max(0, (b.bytes_sent ?? 0) - (a.bytes_sent ?? 0));
  const recv = Math.max(0, (b.bytes_recv ?? 0) - (a.bytes_recv ?? 0));
  return (sent + recv) / seconds;
}
