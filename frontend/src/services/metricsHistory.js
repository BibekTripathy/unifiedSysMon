/**
 * Turns raw /api/metrics readings into small "samples" for the charts.
 * Pure functions only, so they are easy to test and explain.
 */

// How long history is kept (the longest chart window is 1 hour).
export const MAX_AGE_MS = 60 * 60 * 1000;

/** Percent of the disk mounted at "/", else the first disk, else 0. */
function mainDiskPercent(disk) {
  const disks = Array.isArray(disk) ? disk : disk ? [disk] : [];
  const root = disks.find((d) => d.mountpoint === '/') || disks[0];
  return root?.percent ?? 0;
}

/** Seconds between two raw readings. Server clock first (immune to network delay). */
function elapsedSeconds(raw, prevRaw, t, prevT) {
  if (typeof raw.sampled_at === 'number' && typeof prevRaw.sampled_at === 'number') {
    return raw.sampled_at - prevRaw.sampled_at;
  }
  return (t - prevT) / 1000;
}

/** Bytes per second; a counter that went down (reset/reboot) counts as 0. */
function rate(now, before, seconds) {
  return Math.max(0, now - before) / seconds;
}

/**
 * @param raw     the /api/metrics payload
 * @param prevRaw the previous payload, or null (first sample / after a gap)
 * @param t       client time of this sample (ms)
 * @param prevT   client time of the previous sample (ms)
 */
export function deriveSample(raw, prevRaw, t, prevT) {
  const seconds = prevRaw ? elapsedSeconds(raw, prevRaw, t, prevT) : 0;
  const haveRate = seconds > 0;

  const net = raw.network || {};
  const prevNet = prevRaw?.network || {};
  const io = raw.disk_io || null; // old servers omit it, new ones may send null
  const prevIo = prevRaw?.disk_io || null;

  let diskRead = null;
  let diskWrite = null;
  if (io) {
    diskRead = 0;
    diskWrite = 0;
    if (haveRate && prevIo) {
      diskRead = rate(io.read_bytes ?? 0, prevIo.read_bytes ?? 0, seconds);
      diskWrite = rate(io.write_bytes ?? 0, prevIo.write_bytes ?? 0, seconds);
    }
  }

  const temps = raw.temperatures;
  return {
    t,
    cpu: typeof raw.cpu === 'number' ? raw.cpu : (raw.cpu?.total ?? 0),
    mem: raw.memory?.percent ?? 0,
    memUsed: raw.memory?.used ?? 0,
    swap: raw.swap ? raw.swap.percent : null,
    swapUsed: raw.swap ? raw.swap.used : null,
    disk: mainDiskPercent(raw.disk),
    netUp: haveRate ? rate(net.bytes_sent ?? 0, prevNet.bytes_sent ?? 0, seconds) : 0,
    netDown: haveRate ? rate(net.bytes_recv ?? 0, prevNet.bytes_recv ?? 0, seconds) : 0,
    diskRead,
    diskWrite,
    load: Array.isArray(raw.load_avg) ? raw.load_avg : null,
    temps: temps && typeof temps === 'object' && Object.keys(temps).length > 0 ? temps : null,
  };
}

/** New array: samples newer than maxAgeMs, then `sample`. Never changes the input. */
export function appendSample(samples, sample, maxAgeMs = MAX_AGE_MS) {
  const cutoff = sample.t - maxAgeMs;
  return [...samples.filter((s) => s.t >= cutoff), sample];
}

/**
 * True when too much time passed since the last sample (tab asleep, polling paused).
 * Rates across such a gap would be meaningless, so the caller starts over.
 */
export function isStale(prevT, t, pollingInterval) {
  if (!prevT) return false;
  return t - prevT > Math.max(15000, 4 * (pollingInterval || 3000));
}

/**
 * Per-core CPU percents (0-100) from a raw reading, or null when the server sends none
 * (older servers, or an empty list). Bad entries count as 0 so the core count stays right.
 */
export function deriveCores(raw) {
  const list = raw?.cpu && typeof raw.cpu === 'object' ? raw.cpu.per_core : null;
  if (!Array.isArray(list) || list.length === 0) return null;
  return list.map((v) => (typeof v === 'number' && Number.isFinite(v) ? Math.min(100, Math.max(0, v)) : 0));
}
