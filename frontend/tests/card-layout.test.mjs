import assert from 'node:assert/strict'

const L = await import('../src/services/cardLayout.js')
const {
  MIN_CARD_WIDTH, MIN_CARD_HEIGHT, MAX_CARD_HEIGHT, DEFAULT_HEIGHT, EXPANDED_HEIGHT,
  CARD_GAP, STORAGE_KEY, DEFAULT_LAYOUT,
  computeCardBoxes, resizeCard, toggleExpanded, loadLayout, saveLayout,
} = L

const WIDE = 1200
const ROW = WIDE - CARD_GAP

const fakeStorage = (initial) => {
  const m = new Map(initial ? Object.entries(initial) : [])
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), m }
}
const throwingStorage = {
  getItem() { throw new Error('denied') },
  setItem() { throw new Error('quota') },
}

// constants and default
assert.equal(MIN_CARD_WIDTH, 320)
assert.equal(MIN_CARD_HEIGHT, 320)
assert.equal(MAX_CARD_HEIGHT, 2000)
assert.equal(DEFAULT_HEIGHT, 560)
assert.equal(EXPANDED_HEIGHT, 820)
assert.equal(CARD_GAP, 24)
assert.equal(STORAGE_KEY, 'unifiedsysmon.overviewLayout.v1')
assert.deepEqual({ ...DEFAULT_LAYOUT }, { metricsShare: 0.33, height: DEFAULT_HEIGHT, wrapped: false, top: 'metrics' })

// side by side
{
  const b = computeCardBoxes(DEFAULT_LAYOUT, WIDE)
  assert.equal(b.stacked, false)
  assert.equal(b.top, 'metrics')
  assert.equal(b.metrics.width + b.processes.width, ROW)
  assert.equal(b.metrics.width, Math.round(0.33 * ROW))
  assert.equal(b.metrics.height, DEFAULT_HEIGHT)
  assert.equal(b.processes.height, DEFAULT_HEIGHT)
}
// clamps to the minimum width on either side
{
  const small = computeCardBoxes({ ...DEFAULT_LAYOUT, metricsShare: 0.1 }, 700)
  assert.equal(small.metrics.width, MIN_CARD_WIDTH)
  const big = computeCardBoxes({ ...DEFAULT_LAYOUT, metricsShare: 0.9 }, 700)
  assert.equal(big.processes.width, MIN_CARD_WIDTH)
  assert.equal(big.metrics.width + big.processes.width, 700 - CARD_GAP)
}
// narrow container: stacked, metrics on top unless wrapped
{
  const w = 2 * MIN_CARD_WIDTH + CARD_GAP - 1
  const b = computeCardBoxes(DEFAULT_LAYOUT, w)
  assert.equal(b.stacked, true)
  assert.equal(b.top, 'metrics')
  assert.equal(b.metrics.width, w)
  assert.equal(b.processes.width, w)
  const b2 = computeCardBoxes({ ...DEFAULT_LAYOUT, wrapped: true, top: 'processes' }, w)
  assert.equal(b2.stacked, true)
  assert.equal(b2.top, 'processes')
  assert.equal(computeCardBoxes(DEFAULT_LAYOUT, 2 * MIN_CARD_WIDTH + CARD_GAP).stacked, false)
}
// wrapped
{
  const b = computeCardBoxes({ ...DEFAULT_LAYOUT, wrapped: true, top: 'processes', height: 700 }, WIDE)
  assert.equal(b.stacked, true)
  assert.equal(b.top, 'processes')
  assert.equal(b.metrics.width, WIDE)
  assert.equal(b.processes.width, WIDE)
  assert.equal(b.metrics.height, 700)
  assert.equal(b.processes.height, 700)
}

// resizeCard: height
{
  assert.equal(resizeCard(DEFAULT_LAYOUT, 'metrics', 0, 100, WIDE).height, DEFAULT_HEIGHT + 100)
  assert.equal(resizeCard(DEFAULT_LAYOUT, 'metrics', 0, -5000, WIDE).height, MIN_CARD_HEIGHT)
  assert.equal(resizeCard(DEFAULT_LAYOUT, 'metrics', 0, 99999, WIDE).height, MAX_CARD_HEIGHT)
}
// metrics wider: share grows, processes shrinks
{
  const start = computeCardBoxes(DEFAULT_LAYOUT, WIDE)
  const next = resizeCard(DEFAULT_LAYOUT, 'metrics', 100, 0, WIDE)
  assert.equal(next.wrapped, false)
  assert.ok(next.metricsShare > DEFAULT_LAYOUT.metricsShare)
  const b = computeCardBoxes(next, WIDE)
  assert.ok(b.metrics.width > start.metrics.width)
  assert.ok(b.processes.width < start.processes.width)
  assert.ok(Math.abs(b.metrics.width - (start.metrics.width + 100)) <= 1)
}
// processes wider: metrics share shrinks
{
  const next = resizeCard(DEFAULT_LAYOUT, 'processes', 100, 0, WIDE)
  assert.equal(next.wrapped, false)
  assert.ok(next.metricsShare < DEFAULT_LAYOUT.metricsShare)
  const start = computeCardBoxes(DEFAULT_LAYOUT, WIDE)
  const b = computeCardBoxes(next, WIDE)
  assert.ok(b.processes.width > start.processes.width)
}
// shrinking is clamped to the minimum width
{
  const next = resizeCard(DEFAULT_LAYOUT, 'metrics', -5000, 0, WIDE)
  assert.equal(next.wrapped, false)
  assert.equal(computeCardBoxes(next, WIDE).metrics.width, MIN_CARD_WIDTH)
}
// pushing past row - MIN_CARD_WIDTH wraps, resized card on top, share unchanged
{
  const start = computeCardBoxes(DEFAULT_LAYOUT, WIDE)
  const dx = ROW - MIN_CARD_WIDTH - start.metrics.width + 1
  const next = resizeCard(DEFAULT_LAYOUT, 'metrics', dx, 0, WIDE)
  assert.equal(next.wrapped, true)
  assert.equal(next.top, 'metrics')
  assert.equal(next.metricsShare, DEFAULT_LAYOUT.metricsShare)
  const p = resizeCard(DEFAULT_LAYOUT, 'processes', 5000, 0, WIDE)
  assert.equal(p.wrapped, true)
  assert.equal(p.top, 'processes')
}
// exactly row - MIN_CARD_WIDTH does not wrap
{
  const start = computeCardBoxes(DEFAULT_LAYOUT, WIDE)
  const dx = ROW - MIN_CARD_WIDTH - start.metrics.width
  assert.equal(resizeCard(DEFAULT_LAYOUT, 'metrics', dx, 0, WIDE).wrapped, false)
}
// from wrapped, dragging back left unwraps
{
  const wrapped = { ...DEFAULT_LAYOUT, wrapped: true, top: 'metrics', height: 600 }
  const next = resizeCard(wrapped, 'metrics', -600, 0, WIDE)
  assert.equal(next.wrapped, false)
  assert.equal(next.top, 'metrics')
  assert.equal(next.height, 600)
  const b = computeCardBoxes(next, WIDE)
  assert.equal(b.stacked, false)
  assert.ok(Math.abs(b.metrics.width - (WIDE - 600)) <= 1)
}
// narrow container: only height changes
{
  const w = 2 * MIN_CARD_WIDTH
  const next = resizeCard(DEFAULT_LAYOUT, 'processes', 500, 40, w)
  assert.equal(next.height, DEFAULT_HEIGHT + 40)
  assert.equal(next.metricsShare, DEFAULT_LAYOUT.metricsShare)
  assert.equal(next.wrapped, false)
  assert.equal(next.top, 'metrics')
}
// does not mutate the start layout
{
  const start = { ...DEFAULT_LAYOUT }
  const copy = JSON.stringify(start)
  resizeCard(start, 'metrics', 9999, 9999, WIDE)
  resizeCard(start, 'processes', -9999, -9999, WIDE)
  assert.equal(JSON.stringify(start), copy)
  assert.equal(JSON.stringify(DEFAULT_LAYOUT), JSON.stringify({ metricsShare: 0.33, height: DEFAULT_HEIGHT, wrapped: false, top: 'metrics' }))
}

// toggleExpanded
{
  const exp = toggleExpanded(DEFAULT_LAYOUT, 'processes')
  assert.deepEqual(exp, { metricsShare: DEFAULT_LAYOUT.metricsShare, height: EXPANDED_HEIGHT, wrapped: true, top: 'processes' })
  const back = toggleExpanded(exp, 'processes')
  assert.deepEqual(back, { ...DEFAULT_LAYOUT })
  assert.notEqual(back, DEFAULT_LAYOUT)
  // a different card while another is expanded: expand that one
  const other = toggleExpanded(exp, 'metrics')
  assert.equal(other.wrapped, true)
  assert.equal(other.top, 'metrics')
  assert.equal(other.height, EXPANDED_HEIGHT)
  // keeps a custom share
  assert.equal(toggleExpanded({ ...DEFAULT_LAYOUT, metricsShare: 0.5 }, 'metrics').metricsShare, 0.5)
}

// loadLayout
{
  assert.deepEqual(loadLayout(fakeStorage()), { ...DEFAULT_LAYOUT })
  assert.deepEqual(loadLayout(fakeStorage({ [STORAGE_KEY]: '{not json' })), { ...DEFAULT_LAYOUT })
  assert.deepEqual(loadLayout(null), { ...DEFAULT_LAYOUT })
  assert.deepEqual(loadLayout(throwingStorage), { ...DEFAULT_LAYOUT })
  assert.notEqual(loadLayout(null), DEFAULT_LAYOUT)
  const wrongTypes = JSON.stringify({ metricsShare: 'a', height: 'b', wrapped: 'yes', top: 5 })
  assert.deepEqual(loadLayout(fakeStorage({ [STORAGE_KEY]: wrongTypes })), { ...DEFAULT_LAYOUT })
  assert.deepEqual(loadLayout(fakeStorage({ [STORAGE_KEY]: 'null' })), { ...DEFAULT_LAYOUT })
  assert.deepEqual(loadLayout(fakeStorage({ [STORAGE_KEY]: '[1,2]' })), { ...DEFAULT_LAYOUT })

  const clamped = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 5, height: 99999, wrapped: true, top: 'processes' }),
  }))
  assert.equal(clamped.metricsShare, 0.9)
  assert.equal(clamped.height, MAX_CARD_HEIGHT)
  assert.equal(clamped.wrapped, true)
  assert.equal(clamped.top, 'processes')
  const low = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 0, height: 1, wrapped: false, top: 'metrics' }),
  }))
  assert.equal(low.metricsShare, 0.1)
  assert.equal(low.height, MIN_CARD_HEIGHT)
  const unknownTop = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 0.4, height: 600, wrapped: true, top: 'bogus' }),
  }))
  assert.equal(unknownTop.top, 'metrics')
  assert.equal(unknownTop.metricsShare, 0.4)
  // custom key
  const s = fakeStorage({ other: JSON.stringify({ metricsShare: 0.5, height: 700, wrapped: false, top: 'metrics' }) })
  assert.equal(loadLayout(s, 'other').height, 700)
  assert.equal(loadLayout(s).height, DEFAULT_HEIGHT)
}

// saveLayout
{
  const s = fakeStorage()
  const layout = { metricsShare: 0.45, height: 640, wrapped: true, top: 'processes' }
  saveLayout(s, layout)
  assert.ok(s.m.has(STORAGE_KEY))
  assert.deepEqual(loadLayout(s), layout)
  saveLayout(s, layout, 'k2')
  assert.ok(s.m.has('k2'))
  assert.doesNotThrow(() => saveLayout(throwingStorage, layout))
  assert.doesNotThrow(() => saveLayout(null, layout))
}

console.log('card-layout: ok')
