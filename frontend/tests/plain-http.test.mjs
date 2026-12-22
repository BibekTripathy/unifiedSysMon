// S22: services/plainHttp.js says whether a password sent to an address can be read on the way.
import assert from 'node:assert/strict'

const { sendsPasswordInClear } = await import('../src/services/plainHttp.js')

const inClear = [
  'http://example.com',
  'http://example.com:8000/api/login',
  'HTTP://EXAMPLE.COM',
  'Http://monitor.local:8000',
  'http://10.0.0.5:8000',
  'http://192.168.1.5:8000',
  'http://128.0.0.1',
  'http://0.0.0.0:8000',
  'http://[2001:db8::1]:8000',
  'http://[fe80::1]',
  'http://[::2]:8000',
  // Names that only look like this computer.
  'http://localhost.example.com',
  'http://notlocalhost:8000',
  'http://127.evil.com',
  'http://127.0.0.1.evil.com:8000',
  'http://localhost@evil.example',
  'http://127.0.0.1:8000@evil.example',
]

const protectedOrLocal = [
  // Encrypted.
  'https://example.com',
  'HTTPS://EXAMPLE.COM',
  'https://192.168.1.5:8000',
  'https://[2001:db8::1]',
  // Never leaves this computer.
  'http://localhost',
  'http://localhost:8000',
  'HTTP://LocalHost:8000',
  'http://127.0.0.1:8000/api',
  'http://127.1.2.3',
  'http://127.255.255.254:43123',
  'http://[::1]',
  'http://[::1]:8000',
  'http://[0:0:0:0:0:0:0:1]:8000',
]

const notAnHttpAddress = [
  '',
  undefined,
  null,
  'null', // the origin of a page that has none
  'not a url',
  'http://',
  '/api/login',
  'example.com',
  'localhost:8000',
  'ftp://example.com',
  'file:///index.html',
  'tauri://localhost',
]

for (const url of inClear) {
  assert.equal(sendsPasswordInClear(url), true, `${url} should warn`)
}
for (const url of [...protectedOrLocal, ...notAnHttpAddress]) {
  assert.equal(sendsPasswordInClear(url), false, `${url} should not warn`)
}

console.log('plain-http tests passed')
