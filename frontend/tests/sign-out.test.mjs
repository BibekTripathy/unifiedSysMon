// S5: services/session.js ends a session on the server as well as in the browser.
import assert from 'node:assert/strict'

const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
}
globalThis.window = globalThis

// Every request made, however it was made, and how the fake server answers it.
const requests = []
let answer
const serverAnswers = (status, body) => {
  answer = async () => new Response(body, { status })
}
const serverIsGone = () => {
  answer = async () => {
    throw new TypeError('fetch failed')
  }
}
globalThis.fetch = (url, init = {}) => {
  requests.push({ url: String(url), method: init.method, headers: new Headers(init.headers) })
  return answer()
}

const c = await import('../src/services/connections.js')
const { signOut } = await import('../src/services/session.js')

const savedTokens = () => JSON.parse(store.get('ps.tokens.v1') || '{}')
const assertLogout = (request, url, token) => {
  assert.equal(request.url, `${url}/api/logout`)
  assert.equal(request.method, 'POST')
  assert.equal(request.headers.get('authorization'), `Bearer ${token}`)
}

const a = c.addRemote({ label: 'a', url: '10.0.0.5:8000' })
const b = c.addRemote({ label: 'b', url: 'https://mon.example.test' })
c.setToken(a.id, 'jwt-a')
c.setToken(b.id, 'jwt-b')
assert.equal(c.getActiveId(), b.id)

// ---- Forgets at once, then tells the server ---------------------------------
let release
answer = () => new Promise((resolve) => { release = resolve })
// `a` is not the active target: its own address and token must be used.
const pending = signOut(a.id)
assert.ok(pending instanceof Promise)
assert.equal(c.getToken(a.id), null, 'forgotten before the server has answered')
assert.equal(savedTokens()[a.id], undefined)
// Give an implementation that awaits something first the chance to send.
await new Promise((resolve) => setTimeout(resolve, 0))
assert.equal(requests.length, 1)
assertLogout(requests[0], 'http://10.0.0.5:8000', 'jwt-a')
release(new Response('{"msg":"Logged out"}', { status: 200 }))
await pending

// Only that session is touched.
assert.equal(c.getToken(b.id), 'jwt-b')
assert.equal(c.getTargets().length, 2)
assert.equal(c.getActiveId(), b.id)

// ---- Never throws ------------------------------------------------------------
const trouble = {
  'server gone': serverIsGone,
  'older server, 404': () => serverAnswers(404, '{"detail":"Not Found"}'),
  'older server, 405': () => serverAnswers(405, '{"detail":"Method Not Allowed"}'),
  'token already refused': () => serverAnswers(401, '{"detail":"Could not validate credentials"}'),
  'server error, not JSON': () => serverAnswers(500, '<html>oops</html>'),
}
for (const [name, arrange] of Object.entries(trouble)) {
  requests.length = 0
  c.setToken(a.id, 'jwt-old')
  arrange()
  await assert.doesNotReject(signOut(a.id), name)
  assert.equal(c.getToken(a.id), null, name)
  assert.equal(requests.length, 1, name)
  assertLogout(requests[0], 'http://10.0.0.5:8000', 'jwt-old')
}

// ---- No token: nothing to do -------------------------------------------------
serverAnswers(200, '{"msg":"Logged out"}')
requests.length = 0
await signOut(a.id)
await signOut('no-such-target')
assert.equal(requests.length, 0)

// ---- Desktop: requests go through the shell ----------------------------------
globalThis.__TAURI__ = {
  core: {
    invoke: async (cmd, args) => {
      if (cmd === 'local_backend') return { url: 'http://127.0.0.1:43210', token: 'injected' }
      assert.equal(cmd, 'http_request')
      const { url, method, headers } = args.req
      requests.push({ url, method, headers: new Headers(headers) })
      return { status: 200, body: '{"msg":"Logged out"}' }
    },
  },
}
await c.initConnections()

// The desktop's own token belongs to the shell: it is not a session to end.
requests.length = 0
await signOut(c.LOCAL_ID)
assert.equal(requests.length, 0)
assert.equal(c.getToken(c.LOCAL_ID), 'injected')

// A saved server is signed out as usual.
await signOut(b.id)
assert.equal(c.getToken(b.id), null)
assert.equal(requests.length, 1)
assertLogout(requests[0], 'https://mon.example.test', 'jwt-b')

console.log('sign-out tests passed')
