/**
 * Pure helpers for the per-core CPU heatmap.
 */

/**
 * Groups samples into `columns` equal time slices between startMs (inclusive) and endMs
 * (exclusive). cells[core][column] is the average load of that core in that slice,
 * or null when nothing was measured there.
 */
export function bucketCores(samples, startMs, endMs, columns) {
  if (!(columns > 0) || !(endMs > startMs)) return { cores: 0, cells: [] };

  const inRange = samples.filter(
    (s) => Array.isArray(s.cores) && s.t >= startMs && s.t < endMs,
  );
  const cores = Math.max(0, ...inRange.map((s) => s.cores.length));
  if (cores === 0) return { cores: 0, cells: [] };

  const sums = Array.from({ length: cores }, () => Array.from({ length: columns }, () => 0));
  const counts = Array.from({ length: cores }, () => Array.from({ length: columns }, () => 0));
  for (const s of inRange) {
    const col = Math.min(columns - 1, Math.floor(((s.t - startMs) * columns) / (endMs - startMs)));
    s.cores.forEach((value, core) => {
      sums[core][col] += value;
      counts[core][col] += 1;
    });
  }
  const cells = sums.map((row, core) => row.map((sum, col) => (counts[core][col] ? sum / counts[core][col] : null)));
  return { cores, cells };
}

/** Colour step 0..levels-1 for a percent; -1 when there is no value. */
export function heatLevel(percent, levels = 5) {
  if (typeof percent !== 'number' || Number.isNaN(percent)) return -1;
  const clamped = Math.min(100, Math.max(0, percent));
  return Math.min(levels - 1, Math.floor((clamped * levels) / 100));
}
