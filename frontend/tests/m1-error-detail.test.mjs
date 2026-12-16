import assert from 'node:assert/strict'

const { formatErrorDetail } = await import('../src/services/errorDetail.js')

assert.equal(formatErrorDetail('Plain message', 'fb'), 'Plain message')

assert.equal(
  formatErrorDetail([{ loc: ['body', 'password'], msg: 'too short' }], 'fb'),
  'password: too short',
)
assert.equal(
  formatErrorDetail(
    [
      { loc: ['body', 'username'], msg: 'field required' },
      { loc: ['query', 'limit'], msg: 'must be at most 500' },
    ],
    'fb',
  ),
  'username: field required; limit: must be at most 500',
)
assert.equal(formatErrorDetail({ msg: 'object message' }, 'fb'), 'object message')

for (const bad of [null, undefined, '', [], {}, 42, true, { other: 1 }]) {
  assert.equal(formatErrorDetail(bad, 'fallback'), 'fallback', `fallback for ${JSON.stringify(bad)}`)
}

console.log('m1-error-detail: ok')
