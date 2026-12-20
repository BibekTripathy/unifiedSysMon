// Plain-words text for empty and error states. No imports, so plain node can load it.

// Raw scope values from the server -> words a person understands.
export const SCOPE_DISPLAY_LABELS = {
  loopback: 'This machine only',
  localhost: 'This machine only',
  address: 'One network address',
  all_interfaces: 'All network interfaces (exposed)',
  external: 'All network interfaces (exposed)',
};

export function scopeDisplayLabel(scope) {
  if (!scope) return 'Unknown';
  // A value from a newer server still shows as it is.
  return SCOPE_DISPLAY_LABELS[scope] || scope;
}

// 'unknown' covers older servers that do not send docker_available.
export function dockerTabState(info) {
  if (!info) return 'unknown';
  if (info.docker_available === true) return 'available';
  if (info.docker_available === false) return 'unavailable';
  return 'unknown';
}

export const DOCKER_UNAVAILABLE_TITLE = 'Docker is not available on this server';
export const DOCKER_UNAVAILABLE_HINT =
  'The default setup does not give the app access to Docker. ' +
  'Start it with docker-compose.privileged.yml to turn Docker on.';
export const DOCKER_NO_CONTAINERS = 'Docker is running but has no containers.';

// /api/docker/* answers 503 when Docker cannot be reached.
export function isDockerUnavailableError(err) {
  return Boolean(err) && typeof err === 'object' && err.status === 503;
}

const HIDDEN_VALUES = ['access_denied', 'unknown'];

export function hasHiddenOwners(ports) {
  if (!Array.isArray(ports)) return false;
  return ports.some((row) => {
    if (!row || typeof row !== 'object') return false;
    const user = row.process_user || row.username;
    return HIDDEN_VALUES.includes(row.process_name) || HIDDEN_VALUES.includes(user);
  });
}

export const HIDDEN_OWNERS_HINT =
  'Some processes belong to other users. Run as administrator to see them.';

// host_count is missing on older servers, so fall back to the ports checked.
export function noOpenPortsMessage(job) {
  if (typeof job.host_count === 'number') {
    const noun = job.host_count === 1 ? 'host' : 'hosts';
    return `No open ports found on ${job.host_count} ${noun}.`;
  }
  const counts = job.counts || {};
  const checked = ['open', 'closed', 'filtered', 'error']
    .reduce((sum, key) => sum + (counts[key] || 0), 0);
  return `No open ports found (${checked} ports checked).`;
}

export const FRIENDLY_ADVICE = {
  403: "You don't have permission to do this on that server.",
  404: 'It no longer exists on the server. Refresh and try again.',
  429: 'Too many requests. Wait a minute and try again.',
  502: 'The server got a bad answer from a service behind it. Try again shortly.',
  503: 'That service is not available on the server right now.',
};

function errorMessage(err) {
  if (typeof err === 'string') return err;
  if (err && typeof err.message === 'string') return err.message;
  return '';
}

// action is a short phrase such as 'load processes'.
export function friendlyError(err, action) {
  const message = errorMessage(err);
  const advice = err && typeof err === 'object' ? FRIENDLY_ADVICE[err.status] : undefined;
  if (advice) {
    return `Could not ${action}. ${advice}${message ? ` Details: ${message}` : ''}`;
  }
  return message ? `Could not ${action}: ${message}` : `Could not ${action}.`;
}

// The backend can send null for fields it could not read; give them safe values.
export function normalizeProcess(p) {
  const row = { ...p };
  for (const key of ['name', 'username', 'status']) {
    if (row[key] == null) row[key] = '';
  }
  for (const key of ['cpu_percent', 'memory_percent']) {
    if (row[key] == null) row[key] = 0;
  }
  return row;
}

export function processLimitNote(limit) {
  return `Top ${limit} by CPU`;
}
