import assert from 'node:assert/strict'

const t = await import('../src/services/displayText.js')

// scope labels
assert.equal(t.scopeDisplayLabel('loopback'), 'This machine only')
assert.equal(t.scopeDisplayLabel('localhost'), 'This machine only')
assert.equal(t.scopeDisplayLabel('address'), 'One network address')
assert.equal(t.scopeDisplayLabel('all_interfaces'), 'All network interfaces (exposed)')
assert.equal(t.scopeDisplayLabel('external'), 'All network interfaces (exposed)')
for (const empty of [null, undefined, '']) assert.equal(t.scopeDisplayLabel(empty), 'Unknown')
assert.equal(t.scopeDisplayLabel('from-a-newer-server'), 'from-a-newer-server')
assert.deepEqual(Object.keys(t.SCOPE_DISPLAY_LABELS).sort(),
  ['address', 'all_interfaces', 'external', 'localhost', 'loopback'])
assert.equal(t.SCOPE_DISPLAY_LABELS.loopback, 'This machine only')

// docker tab state
assert.equal(t.dockerTabState({ docker_available: true }), 'available')
assert.equal(t.dockerTabState({ docker_available: false }), 'unavailable')
assert.equal(t.dockerTabState({}), 'unknown')
assert.equal(t.dockerTabState({ version: '2.2.1' }), 'unknown')
assert.equal(t.dockerTabState(null), 'unknown')
assert.equal(t.dockerTabState(undefined), 'unknown')

assert.equal(t.DOCKER_UNAVAILABLE_TITLE, 'Docker is not available on this server')
assert.ok(t.DOCKER_UNAVAILABLE_HINT.includes('docker-compose.privileged.yml'))
assert.equal(t.DOCKER_NO_CONTAINERS, 'Docker is running but has no containers.')

assert.equal(t.isDockerUnavailableError({ status: 503 }), true)
assert.equal(t.isDockerUnavailableError(Object.assign(new Error('x'), { status: 503 })), true)
assert.equal(t.isDockerUnavailableError({ status: 500 }), false)
assert.equal(t.isDockerUnavailableError({ status: 404 }), false)
assert.equal(t.isDockerUnavailableError(new Error('x')), false)
assert.equal(t.isDockerUnavailableError(null), false)
assert.equal(t.isDockerUnavailableError('503'), false)

// hidden owners
assert.equal(t.hasHiddenOwners([{ process_name: 'nginx', process_user: 'root' }]), false)
assert.equal(t.hasHiddenOwners([{ process_name: 'access_denied' }]), true)
assert.equal(t.hasHiddenOwners([{ process_name: 'unknown' }]), true)
assert.equal(t.hasHiddenOwners([{ process_name: 'a' }, { process_name: 'b', process_user: 'access_denied' }]), true)
assert.equal(t.hasHiddenOwners([{ process_name: 'a', process_user: 'unknown' }]), true)
assert.equal(t.hasHiddenOwners([{ process_name: 'a', username: 'access_denied' }]), true)
assert.equal(t.hasHiddenOwners([{ process_name: 'a', username: 'bob' }]), false)
assert.equal(t.hasHiddenOwners([]), false)
assert.equal(t.hasHiddenOwners(null), false)
assert.equal(t.hasHiddenOwners(undefined), false)
assert.equal(t.HIDDEN_OWNERS_HINT,
  'Some processes belong to other users. Run as administrator to see them.')

// empty network scan message
assert.equal(t.noOpenPortsMessage({ host_count: 5 }), 'No open ports found on 5 hosts.')
assert.equal(t.noOpenPortsMessage({ host_count: 1 }), 'No open ports found on 1 host.')
assert.equal(t.noOpenPortsMessage({ host_count: 254, counts: { open: 0, closed: 9 } }),
  'No open ports found on 254 hosts.')
assert.equal(
  t.noOpenPortsMessage({ counts: { open: 0, closed: 90, filtered: 8, error: 2 } }),
  'No open ports found (100 ports checked).')
assert.equal(t.noOpenPortsMessage({ counts: { closed: 3 } }), 'No open ports found (3 ports checked).')
assert.equal(t.noOpenPortsMessage({}), 'No open ports found (0 ports checked).')

// friendly errors
assert.deepEqual(Object.keys(t.FRIENDLY_ADVICE).sort(), ['403', '404', '429', '502', '503'])
assert.equal(t.FRIENDLY_ADVICE[403], "You don't have permission to do this on that server.")
assert.equal(t.FRIENDLY_ADVICE[404], 'It no longer exists on the server. Refresh and try again.')
assert.equal(t.FRIENDLY_ADVICE[429], 'Too many requests. Wait a minute and try again.')
assert.equal(t.FRIENDLY_ADVICE[502],
  'The server got a bad answer from a service behind it. Try again shortly.')
assert.equal(t.FRIENDLY_ADVICE[503], 'That service is not available on the server right now.')

const withStatus = (status, message) => Object.assign(new Error(message), { status })
for (const status of [403, 404, 429, 502, 503]) {
  const advice = t.FRIENDLY_ADVICE[status]
  assert.equal(t.friendlyError(withStatus(status, 'boom'), 'load processes'),
    `Could not load processes. ${advice} Details: boom`)
  assert.equal(t.friendlyError(withStatus(status, ''), 'load processes'),
    `Could not load processes. ${advice}`)
  assert.equal(t.friendlyError({ status }, 'load processes'),
    `Could not load processes. ${advice}`)
}
assert.equal(t.friendlyError(withStatus(500, 'boom'), 'scan ports'), 'Could not scan ports: boom')
assert.equal(t.friendlyError(withStatus(500, ''), 'scan ports'), 'Could not scan ports.')
assert.equal(t.friendlyError(new Error('Network down'), 'scan ports'), 'Could not scan ports: Network down')
assert.equal(t.friendlyError(new Error(''), 'scan ports'), 'Could not scan ports.')
assert.equal(t.friendlyError({ message: 'plain object' }, 'scan ports'),
  'Could not scan ports: plain object')
assert.equal(t.friendlyError('just text', 'stop the process'), 'Could not stop the process: just text')
assert.equal(t.friendlyError('', 'stop the process'), 'Could not stop the process.')

// normalizeProcess
const filled = t.normalizeProcess({ pid: 1, name: null, username: undefined, status: null,
  cpu_percent: null, memory_percent: undefined })
assert.deepEqual(filled, { pid: 1, name: '', username: '', status: '', cpu_percent: 0, memory_percent: 0 })
assert.deepEqual(t.normalizeProcess({ pid: 2 }),
  { pid: 2, name: '', username: '', status: '', cpu_percent: 0, memory_percent: 0 })
const real = { pid: 3, name: 'bash', username: 'me', status: 'running', cpu_percent: 0, memory_percent: 0 }
assert.deepEqual(t.normalizeProcess(real), real)
assert.equal(t.normalizeProcess({ cpu_percent: 12.5 }).cpu_percent, 12.5)
const input = { pid: 4, name: null, cpu_percent: null, extra: 'keep me' }
const out = t.normalizeProcess(input)
assert.equal(out.extra, 'keep me')
assert.notEqual(out, input)
assert.deepEqual(input, { pid: 4, name: null, cpu_percent: null, extra: 'keep me' })

assert.equal(t.processLimitNote(10), 'Top 10 by CPU')
assert.equal(t.processLimitNote(50), 'Top 50 by CPU')

console.log('error-states: ok')
