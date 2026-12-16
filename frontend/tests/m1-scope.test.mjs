import assert from 'node:assert/strict'

const { describeScope, scopeRank } = await import('../src/services/scope.js')

assert.deepEqual(describeScope('loopback'), { label: 'loopback', tone: 'safe' })
assert.deepEqual(describeScope('localhost'), { label: 'localhost', tone: 'safe' })
assert.deepEqual(describeScope('all_interfaces'), { label: 'all_interfaces', tone: 'danger' })
assert.deepEqual(describeScope('external'), { label: 'external', tone: 'danger' })
assert.deepEqual(describeScope('address'), { label: 'address', tone: 'warning' })
assert.deepEqual(describeScope('something-else'), { label: 'something-else', tone: 'neutral' })
assert.deepEqual(describeScope(undefined), { label: 'unknown', tone: 'neutral' })
assert.deepEqual(describeScope(null), { label: 'unknown', tone: 'neutral' })

const r = scopeRank
assert.equal(r('all_interfaces'), r('external'))
assert.equal(r('loopback'), r('localhost'))
assert.ok(r('all_interfaces') < r('address'))
assert.ok(r('address') < r('loopback'))
assert.ok(r('loopback') < r('mystery'))
assert.equal(r('mystery'), r(undefined))

const sorted = ['loopback', 'address', 'weird', 'all_interfaces', 'localhost', 'external']
  .sort((a, b) => scopeRank(a) - scopeRank(b))
assert.deepEqual(sorted.slice(0, 2).sort(), ['all_interfaces', 'external'])
assert.equal(sorted[2], 'address')
assert.deepEqual(sorted.slice(3, 5).sort(), ['localhost', 'loopback'])
assert.equal(sorted[5], 'weird')

console.log('m1-scope: ok')
