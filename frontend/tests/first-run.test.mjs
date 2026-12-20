// First-run helpers (firstRun.js) and the desktop "backend did not start" error path.
import assert from 'node:assert/strict'

const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
}
globalThis.window = globalThis

// Fake desktop shell: the test decides what 'local_backend' does.
let backendBehaviour = () => Promise.reject('The local monitoring service did not start in time.')
globalThis.__TAURI__ = {
  core: {
    invoke: (cmd) => {
      assert.equal(cmd, 'local_backend')
      return backendBehaviour()
    },
  },
}

const {
  MIN_PASSWORD_LENGTH,
  SLOW_START_MS,
  SETUP_CODE_HINT,
  DESKTOP_LOG_HINT,
  hasInjectedToken,
  initialLoginMode,
  canOfferRegistration,
  canLogOut,
  bootMessage,
  registerAndLogIn,
} = await import('../src/services/firstRun.js')
const { getLocalBackendError } = await import('../src/services/runtime.js')
const { initConnections, getTargets } = await import('../src/services/connections.js')

const localTarget = () => getTargets().find((t) => t.id === 'local')

// ---- Constants -------------------------------------------------------------
assert.equal(MIN_PASSWORD_LENGTH, 8)
assert.equal(SLOW_START_MS, 10000)
assert.ok(SETUP_CODE_HINT.includes('console'))
assert.ok(SETUP_CODE_HINT.includes('docker logs system-monitor'))
assert.ok(DESKTOP_LOG_HINT.includes('unifiedSysMon'))

// ---- hasInjectedToken: only a non-empty string counts ----------------------
assert.equal(hasInjectedToken({ token: 'tok' }), true)
assert.equal(hasInjectedToken({ token: '' }), false)
assert.equal(hasInjectedToken({ token: null }), false)
assert.equal(hasInjectedToken({}), false)
assert.equal(hasInjectedToken(null), false)
assert.equal(hasInjectedToken(undefined), false)

// ---- initialLoginMode ------------------------------------------------------
const remote = { id: 'r1', kind: 'remote', token: null }
const desktopLocal = { id: 'local', kind: 'local', token: 'tok' }
assert.equal(initialLoginMode(null, remote), 'login')
assert.equal(initialLoginMode(undefined, remote), 'login')
assert.equal(initialLoginMode({}, remote), 'login') // older server: no field
assert.equal(initialLoginMode({ registration_open: false }, remote), 'login')
assert.equal(initialLoginMode({ registration_open: true }, remote), 'register')
assert.equal(initialLoginMode({ registration_open: true }, desktopLocal), 'login')

// ---- canOfferRegistration --------------------------------------------------
assert.equal(canOfferRegistration(true, remote), true)
assert.equal(canOfferRegistration(false, remote), false)
assert.equal(canOfferRegistration(null, remote), false) // still loading
assert.equal(canOfferRegistration(true, desktopLocal), false)

// ---- canLogOut -------------------------------------------------------------
assert.equal(canLogOut(null), false)
assert.equal(canLogOut(undefined), false)
assert.equal(canLogOut(desktopLocal), false)
assert.equal(canLogOut(remote), true)

// ---- bootMessage -----------------------------------------------------------
const quick = 'Starting monitor…'
const slow = 'Still starting. The first launch can take up to a minute.'
assert.equal(bootMessage(0), quick)
assert.equal(bootMessage(SLOW_START_MS - 1), quick)
assert.equal(bootMessage(SLOW_START_MS), slow)

// ---- registerAndLogIn ------------------------------------------------------
function fakeApi(failOnCall) {
  const calls = []
  return {
    calls,
    login: async (...args) => {
      calls.push(args)
      if (failOnCall === calls.length) throw new Error(`call ${calls.length} failed`)
      return { access_token: `token-${calls.length}` }
    },
  }
}
const url = 'http://server.test:8000'

// Happy path: register, then log in; the second result is returned.
let api = fakeApi(0)
let result = await registerAndLogIn(api, url, { username: 'alice', password: 'correct-horse-1', setupCode: 'ABCD-EFGH' })
assert.deepEqual(api.calls, [
  [url, 'alice', 'correct-horse-1', { register: true, setupCode: 'ABCD-EFGH' }],
  [url, 'alice', 'correct-horse-1', { register: false }],
])
assert.deepEqual(result, { access_token: 'token-2' })

// No setup code given: passed through as undefined.
api = fakeApi(0)
await registerAndLogIn(api, url, { username: 'alice', password: 'correct-horse-1' })
assert.equal(api.calls[0][3].register, true)
assert.equal(api.calls[0][3].setupCode, undefined)

// First call fails: the error propagates and no login is attempted.
api = fakeApi(1)
await assert.rejects(
  registerAndLogIn(api, url, { username: 'alice', password: 'correct-horse-1' }),
  (err) => err.message === 'call 1 failed' && err.accountCreated !== true,
)
assert.equal(api.calls.length, 1)

// Second call fails: same message, but we say the account exists.
api = fakeApi(2)
await assert.rejects(
  registerAndLogIn(api, url, { username: 'alice', password: 'correct-horse-1' }),
  (err) => err instanceof Error && err.message === 'call 2 failed' && err.accountCreated === true,
)
assert.equal(api.calls.length, 2)

// ---- Desktop: backend did not start ---------------------------------------
// A rejected string becomes the target's error.
await initConnections()
assert.equal(localTarget().available, false)
assert.equal(localTarget().error, 'The local monitoring service did not start in time.')
assert.equal(getLocalBackendError(), 'The local monitoring service did not start in time.')

// An Error object gives its message.
backendBehaviour = () => Promise.reject(new Error('boom'))
await initConnections()
assert.equal(localTarget().available, false)
assert.equal(localTarget().error, 'boom')
assert.equal(getLocalBackendError(), 'boom')

// "Try again": initConnections() asks the shell again and the target recovers.
backendBehaviour = () => Promise.resolve({ url: 'http://127.0.0.1:43210', token: 'tok123' })
await initConnections()
assert.equal(localTarget().available, true)
assert.equal(localTarget().error, null)
assert.equal(localTarget().url, 'http://127.0.0.1:43210')
assert.equal(localTarget().token, 'tok123')
assert.equal(getLocalBackendError(), null)

console.log('first-run tests passed')
