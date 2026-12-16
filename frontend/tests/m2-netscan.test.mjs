import assert from 'node:assert/strict'

const { progressPercent, sortResults } = await import('../src/services/netscan.js')

// progressPercent: 0-100, rounded down, 0 when total is 0 or value missing
assert.equal(progressPercent({ done: 0, total: 0 }), 0)
assert.equal(progressPercent({ done: 5, total: 0 }), 0)
assert.equal(progressPercent(undefined), 0)
assert.equal(progressPercent(null), 0)
assert.equal(progressPercent({}), 0)
assert.equal(progressPercent({ done: 0, total: 10 }), 0)
assert.equal(progressPercent({ done: 1, total: 3 }), 33)
assert.equal(progressPercent({ done: 2, total: 3 }), 66)
assert.equal(progressPercent({ done: 999, total: 1000 }), 99)
assert.equal(progressPercent({ done: 10, total: 10 }), 100)

const r = (host, port, latency_ms, service = null, state = 'open') =>
  ({ host, port, latency_ms, service, state, banner: null })

// host: numeric, IPv4 before IPv6
const hosts = [r('10.0.0.10', 1, 1), r('::1', 1, 1), r('10.0.0.9', 1, 1), r('9.255.0.1', 1, 1), r('fd00::2', 1, 1)]
assert.deepEqual(sortResults(hosts, 'host', 'asc').map((x) => x.host),
  ['9.255.0.1', '10.0.0.9', '10.0.0.10', '::1', 'fd00::2'])
assert.deepEqual(sortResults(hosts, 'host', 'desc').map((x) => x.host),
  ['fd00::2', '::1', '10.0.0.10', '10.0.0.9', '9.255.0.1'])

// new array, input untouched
const input = [r('10.0.0.2', 80, 1), r('10.0.0.1', 22, 2)]
const copy = JSON.parse(JSON.stringify(input))
const out = sortResults(input, 'port', 'asc')
assert.notEqual(out, input)
assert.deepEqual(input, copy)
assert.deepEqual(out.map((x) => x.port), [22, 80])

// port: numeric (not string) order
const ports = [r('a', 100, 1), r('a', 20, 1), r('a', 3, 1)]
assert.deepEqual(sortResults(ports, 'port', 'asc').map((x) => x.port), [3, 20, 100])
assert.deepEqual(sortResults(ports, 'port', 'desc').map((x) => x.port), [100, 20, 3])

// latency_ms: numeric, null last in both directions
const lat = [r('a', 1, 10.5), r('b', 2, null), r('c', 3, 2), r('d', 4, 100)]
assert.deepEqual(sortResults(lat, 'latency_ms', 'asc').map((x) => x.host), ['c', 'a', 'd', 'b'])
assert.deepEqual(sortResults(lat, 'latency_ms', 'desc').map((x) => x.host), ['d', 'a', 'c', 'b'])

// other keys: strings
const svc = [r('a', 1, 1, 'SSH'), r('b', 2, 1, 'HTTP'), r('c', 3, 1, 'FTP')]
assert.deepEqual(sortResults(svc, 'service', 'asc').map((x) => x.service), ['FTP', 'HTTP', 'SSH'])
assert.deepEqual(sortResults(svc, 'service', 'desc').map((x) => x.service), ['SSH', 'HTTP', 'FTP'])

assert.deepEqual(sortResults([], 'host', 'asc'), [])
console.log('m2-netscan ok')
