import assert from 'node:assert/strict'

const { MAX_AGE_MS, deriveSample, appendSample, isStale } = await import(
  '../src/services/metricsHistory.js'
)

assert.equal(MAX_AGE_MS, 60 * 60 * 1000)

const raw = (over = {}) => ({
  cpu: { total: 40 },
  memory: { percent: 50, used: 2000 },
  disk: [{ mountpoint: '/data', percent: 70 }, { mountpoint: '/', percent: 30 }],
  network: { bytes_sent: 1000, bytes_recv: 5000 },
  swap: { total: 1000, used: 100, percent: 10 },
  disk_io: { read_bytes: 1000, write_bytes: 2000 },
  load_avg: [0.1, 0.2, 0.3],
  temperatures: { cpu: 55 },
  sampled_at: 100,
  ...over,
})

// field mapping
{
  const s = deriveSample(raw(), null, 5000, null)
  assert.equal(s.t, 5000)
  assert.equal(s.cpu, 40)
  assert.equal(s.mem, 50)
  assert.equal(s.memUsed, 2000)
  assert.equal(s.swap, 10)
  assert.equal(s.swapUsed, 100)
  assert.deepEqual(s.load, [0.1, 0.2, 0.3])
  assert.deepEqual(s.temps, { cpu: 55 })
}

// cpu given as a plain number
assert.equal(deriveSample(raw({ cpu: 12 }), null, 1, null).cpu, 12)

// "/" is preferred over the first disk; first disk when no "/"; 0 when none
assert.equal(deriveSample(raw(), null, 1, null).disk, 30)
assert.equal(
  deriveSample(raw({ disk: [{ mountpoint: '/a', percent: 11 }, { mountpoint: '/b', percent: 22 }] }), null, 1, null).disk,
  11,
)
assert.equal(deriveSample(raw({ disk: [] }), null, 1, null).disk, 0)

// rates use sampled_at when both samples have it (the client clock is ignored)
{
  const prev = raw({ sampled_at: 100 })
  const cur = raw({
    sampled_at: 102,
    network: { bytes_sent: 3000, bytes_recv: 9000 },
    disk_io: { read_bytes: 5000, write_bytes: 4000 },
  })
  const s = deriveSample(cur, prev, 999999, 0)
  assert.equal(s.netUp, 1000)
  assert.equal(s.netDown, 2000)
  assert.equal(s.diskRead, 2000)
  assert.equal(s.diskWrite, 1000)
}

// fallback to the client clock when sampled_at is missing on either sample
{
  const prev = raw({ sampled_at: undefined })
  const cur = raw({
    network: { bytes_sent: 3000, bytes_recv: 5000 },
    disk_io: { read_bytes: 1000, write_bytes: 2000 },
  })
  const s = deriveSample(cur, prev, 12000, 10000)
  assert.equal(s.netUp, 1000)
  assert.equal(s.netDown, 0)
  assert.equal(s.diskRead, 0)
}

// first sample: no previous raw
{
  const s = deriveSample(raw(), null, 1000, null)
  assert.equal(s.netUp, 0)
  assert.equal(s.netDown, 0)
  assert.equal(s.diskRead, 0)
  assert.equal(s.diskWrite, 0)
}

// non-positive elapsed time
{
  const s = deriveSample(raw({ sampled_at: 100 }), raw({ sampled_at: 100 }), 1, 1)
  assert.equal(s.netUp, 0)
  assert.equal(s.netDown, 0)
  assert.equal(s.diskRead, 0)
}

// old server: no new fields
{
  const old = { cpu: { total: 5 }, memory: { percent: 1, used: 1 }, disk: [], network: { bytes_sent: 0, bytes_recv: 0 } }
  const s = deriveSample(old, old, 2000, 1000)
  assert.equal(s.swap, null)
  assert.equal(s.swapUsed, null)
  assert.equal(s.diskRead, null)
  assert.equal(s.diskWrite, null)
  assert.equal(s.load, null)
  assert.equal(s.temps, null)
}

// disk_io explicitly null
{
  const s = deriveSample(raw({ disk_io: null }), raw(), 2000, 1000)
  assert.equal(s.diskRead, null)
  assert.equal(s.diskWrite, null)
}

// counter reset gives 0, never negative
{
  const prev = raw({ sampled_at: 100, network: { bytes_sent: 9000, bytes_recv: 9000 }, disk_io: { read_bytes: 9000, write_bytes: 9000 } })
  const cur = raw({ sampled_at: 101, network: { bytes_sent: 10, bytes_recv: 10 }, disk_io: { read_bytes: 10, write_bytes: 10 } })
  const s = deriveSample(cur, prev, 2000, 1000)
  assert.equal(s.netUp, 0)
  assert.equal(s.netDown, 0)
  assert.equal(s.diskRead, 0)
  assert.equal(s.diskWrite, 0)
}

// empty temperatures object gives null
assert.equal(deriveSample(raw({ temperatures: {} }), null, 1, null).temps, null)

// appendSample: drops old, keeps boundary, appends, does not mutate
{
  const list = [{ t: 0 }, { t: 100 }, { t: 500 }]
  const snapshot = JSON.stringify(list)
  const out = appendSample(list, { t: 1100 }, 1000)
  assert.deepEqual(out, [{ t: 100 }, { t: 500 }, { t: 1100 }])
  assert.notEqual(out, list)
  assert.equal(JSON.stringify(list), snapshot)
  // boundary: t == sample.t - maxAgeMs is kept
  assert.deepEqual(appendSample([{ t: 100 }], { t: 1100 }, 1000), [{ t: 100 }, { t: 1100 }])
  assert.deepEqual(appendSample([{ t: 99 }], { t: 1100 }, 1000), [{ t: 1100 }])
  assert.deepEqual(appendSample([], { t: 5 }), [{ t: 5 }])
  // default max age is MAX_AGE_MS
  assert.deepEqual(
    appendSample([{ t: 0 }], { t: MAX_AGE_MS }),
    [{ t: 0 }, { t: MAX_AGE_MS }],
  )
  assert.deepEqual(appendSample([{ t: 0 }], { t: MAX_AGE_MS + 1 }), [{ t: MAX_AGE_MS + 1 }])
}

// isStale
assert.equal(isStale(null, 100000, 3000), false)
assert.equal(isStale(0, 100000, 3000), false)
assert.equal(isStale(undefined, 100000, 3000), false)
assert.equal(isStale(1000, 16000, 3000), false) // gap 15000: not greater than the floor
assert.equal(isStale(1000, 16001, 3000), true)
assert.equal(isStale(1000, 1000 + 40000, 10000), false) // 4 x 10000 = 40000
assert.equal(isStale(1000, 1000 + 40001, 10000), true)
assert.equal(isStale(1000, 1000 + 15001, undefined), true) // default 3000 -> floor 15000
assert.equal(isStale(1000, 1000 + 15000, undefined), false)

console.log('metrics-history: ok')
