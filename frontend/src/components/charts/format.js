// Small text formatters shared by the System Metrics views.

export function formatBytes(bytes) {
  if (!bytes) return '0 B';
  if (bytes < 1) return `${bytes.toFixed(1)} B`;
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  let val = bytes;
  while (val >= 1024 && i < units.length - 1) {
    val /= 1024;
    i++;
  }
  // One decimal for small non-whole values (0.5 KB/s), none for big ones.
  return `${val.toFixed(val >= 10 || Number.isInteger(val) ? 0 : 1)} ${units[i]}`;
}

export function formatRate(bytesPerSecond) {
  return `${formatBytes(bytesPerSecond)}/s`;
}

export function formatPercent(value) {
  return Number.isFinite(value) ? `${value.toFixed(1)}%` : '–';
}
