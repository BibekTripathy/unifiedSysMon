// authAPI.login sends the setup code only when one is given, so older servers see the same body as before.
import assert from 'node:assert/strict'

const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
}
globalThis.window = globalThis

let captured = null
globalThis.fetch = async (url, options = {}) => {
  captured = { url: String(url), method: options.method, body: String(options.body ?? '') }
  return new Response(JSON.stringify({ access_token: 't', token_type: 'bearer' }), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  })
}

const { authAPI } = await import('../src/services/api.js')
const target = 'http://server.test:8000'

// Register with a code: the body carries it.
await authAPI.login(target, 'alice', 'correct-horse-1', { register: true, setupCode: 'ABCD-EFGH' })
assert.equal(captured.url, `${target}/api/register`)
assert.equal(captured.method, 'POST')
let body = new URLSearchParams(captured.body)
assert.equal(body.get('username'), 'alice')
assert.equal(body.get('password'), 'correct-horse-1')
assert.equal(body.get('setup_code'), 'ABCD-EFGH')

// No code: exactly username and password.
await authAPI.login(target, 'alice', 'correct-horse-1', { register: true })
body = new URLSearchParams(captured.body)
assert.deepEqual([...body.keys()].sort(), ['password', 'username'])

// Empty code is treated as absent.
await authAPI.login(target, 'alice', 'correct-horse-1', { register: true, setupCode: '' })
body = new URLSearchParams(captured.body)
assert.deepEqual([...body.keys()].sort(), ['password', 'username'])

// Plain login is unchanged.
await authAPI.login(target, 'alice', 'correct-horse-1')
assert.equal(captured.url, `${target}/api/login`)
body = new URLSearchParams(captured.body)
assert.deepEqual([...body.keys()].sort(), ['password', 'username'])

console.log('setup-code: ok')
