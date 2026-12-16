import assert from 'node:assert/strict'

const { networkRate } = await import('../src/services/rates.js')

const s = (sent, recv, extra = {}) => ({ network: { bytes_sent: sent, bytes_recv: recv }, ...extra })

// sampled_at (seconds) is preferred when both samples carry it
assert.equal(
  networkRate(s(0, 0, { sampled_at: 100 }), s(1000, 1000, { sampled_at: 102 })),
  1000,
)
// the server clock wins over the client clock
assert.equal(
  networkRate(
    s(0, 0, { sampled_at: 100, received_at: 0 }),
    s(500, 500, { sampled_at: 101, received_at: 10000 }),
  ),
  1000,
)
// fallback to received_at (milliseconds)
assert.equal(
  networkRate(s(0, 0, { received_at: 1000 }), s(2000, 2000, { received_at: 3000 })),
  2000,
)
// sampled_at present on only one sample: fall back to received_at
assert.equal(
  networkRate(s(0, 0, { received_at: 0 }), s(1000, 0, { sampled_at: 5, received_at: 1000 })),
  1000,
)
// unknown or non-positive elapsed time
assert.equal(networkRate(s(0, 0), s(1000, 1000)), 0)
assert.equal(networkRate(s(0, 0, { sampled_at: 5 }), s(1000, 1000, { sampled_at: 5 })), 0)
assert.equal(networkRate(s(0, 0, { sampled_at: 6 }), s(1000, 1000, { sampled_at: 5 })), 0)
assert.equal(networkRate(s(0, 0, { received_at: 5000 }), s(1000, 1000, { received_at: 4000 })), 0)
// counter reset counts as 0
assert.equal(
  networkRate(s(5000, 5000, { sampled_at: 0 }), s(100, 100, { sampled_at: 1 })),
  0,
)
// one direction reset, the other not
assert.equal(
  networkRate(s(5000, 0, { sampled_at: 0 }), s(100, 400, { sampled_at: 2 })),
  200,
)

console.log('m1-rates: ok')
