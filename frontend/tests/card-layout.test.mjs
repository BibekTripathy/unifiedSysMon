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
assert.deepEqual({ ...DEFAULT_LAYOUT }, {
  metricsShare: 0.33, metricsHeight: DEFAULT_HEIGHT, processesHeight: DEFAULT_HEIGHT, wrapped: false, top: 'metrics',
})

// side by side
{
  const b = computeCardBoxes(DEFAULT_LAYOUT, WIDE)
  assert.equal(b.stacked, false)
  assert.equal(b.top, 'metrics')
  assert.equal(b.metrics.width + b.processes.width, ROW)
  assert.equal(b.metrics.width, Math.round(0.33 * ROW))
  assert.equal(b.metrics.height, DEFAULT_HEIGHT)
  assert.equal(b.processes.height, DEFAULT_HEIGHT)
  // each card has its own height, side by side
  const d = computeCardBoxes({ ...DEFAULT_LAYOUT, metricsHeight: 400, processesHeight: 900 }, WIDE)
  assert.equal(d.stacked, false)
  assert.equal(d.metrics.height, 400)
  assert.equal(d.processes.height, 900)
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
  const b3 = computeCardBoxes({ ...DEFAULT_LAYOUT, metricsHeight: 450, processesHeight: 650 }, w)
  assert.equal(b3.metrics.height, 450)
  assert.equal(b3.processes.height, 650)
  assert.equal(computeCardBoxes(DEFAULT_LAYOUT, 2 * MIN_CARD_WIDTH + CARD_GAP).stacked, false)
}
// wrapped
{
  const b = computeCardBoxes({ ...DEFAULT_LAYOUT, wrapped: true, top: 'processes', metricsHeight: 700, processesHeight: 500 }, WIDE)
  assert.equal(b.stacked, true)
  assert.equal(b.top, 'processes')
  assert.equal(b.metrics.width, WIDE)
  assert.equal(b.processes.width, WIDE)
  assert.equal(b.metrics.height, 700)
  assert.equal(b.processes.height, 500)
}

// resizeCard: height changes only the resized card
{
  const m = resizeCard(DEFAULT_LAYOUT, 'metrics', 0, 100, WIDE)
  assert.equal(m.metricsHeight, DEFAULT_HEIGHT + 100)
  assert.equal(m.processesHeight, DEFAULT_HEIGHT)
  const p = resizeCard(DEFAULT_LAYOUT, 'processes', 0, 100, WIDE)
  assert.equal(p.processesHeight, DEFAULT_HEIGHT + 100)
  assert.equal(p.metricsHeight, DEFAULT_HEIGHT)
  const custom = { ...DEFAULT_LAYOUT, metricsHeight: 400, processesHeight: 900 }
  const mc = resizeCard(custom, 'metrics', 0, 50, WIDE)
  assert.equal(mc.metricsHeight, 450)
  assert.equal(mc.processesHeight, 900)
  assert.equal(resizeCard(DEFAULT_LAYOUT, 'metrics', 0, -5000, WIDE).metricsHeight, MIN_CARD_HEIGHT)
  assert.equal(resizeCard(DEFAULT_LAYOUT, 'metrics', 0, 99999, WIDE).metricsHeight, MAX_CARD_HEIGHT)
  assert.equal(resizeCard(DEFAULT_LAYOUT, 'processes', 0, -5000, WIDE).processesHeight, MIN_CARD_HEIGHT)
  assert.equal(resizeCard(DEFAULT_LAYOUT, 'processes', 0, 99999, WIDE).processesHeight, MAX_CARD_HEIGHT)
  assert.equal(resizeCard(DEFAULT_LAYOUT, 'metrics', 0, -5000, WIDE).processesHeight, DEFAULT_HEIGHT)
  assert.equal(resizeCard(DEFAULT_LAYOUT, 'processes', 0, 99999, WIDE).metricsHeight, DEFAULT_HEIGHT)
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
// processes wider (staying below the wrap limit): metrics share shrinks
{
  const start = computeCardBoxes(DEFAULT_LAYOUT, WIDE)
  const dx = ROW - MIN_CARD_WIDTH - start.processes.width - 50
  assert.ok(dx > 0)
  const next = resizeCard(DEFAULT_LAYOUT, 'processes', dx, 0, WIDE)
  assert.equal(next.wrapped, false)
  assert.equal(next.top, 'metrics')
  assert.ok(next.metricsShare < DEFAULT_LAYOUT.metricsShare)
  const b = computeCardBoxes(next, WIDE)
  assert.ok(b.processes.width > start.processes.width)
  assert.ok(b.metrics.width < start.metrics.width)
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
// processes: same wrap rule as metrics
{
  const start = computeCardBoxes(DEFAULT_LAYOUT, WIDE)
  const dx = ROW - MIN_CARD_WIDTH - start.processes.width + 1
  const next = resizeCard(DEFAULT_LAYOUT, 'processes', dx, 0, WIDE)
  assert.equal(next.wrapped, true)
  assert.equal(next.top, 'processes')
  assert.equal(next.metricsShare, DEFAULT_LAYOUT.metricsShare)
  const exact = resizeCard(DEFAULT_LAYOUT, 'processes', dx - 1, 0, WIDE)
  assert.equal(exact.wrapped, false)
  assert.equal(exact.top, 'metrics')
}
// from wrapped, dragging back left unwraps
{
  const wrapped = { ...DEFAULT_LAYOUT, wrapped: true, top: 'metrics', metricsHeight: 600, processesHeight: 450 }
  const next = resizeCard(wrapped, 'metrics', -600, 0, WIDE)
  assert.equal(next.wrapped, false)
  assert.equal(next.top, 'metrics')
  assert.equal(next.metricsHeight, 600)
  assert.equal(next.processesHeight, 450)
  const b = computeCardBoxes(next, WIDE)
  assert.equal(b.stacked, false)
  assert.ok(Math.abs(b.metrics.width - (WIDE - 600)) <= 1)
}
// narrow container: only height changes
{
  const w = 2 * MIN_CARD_WIDTH
  const next = resizeCard(DEFAULT_LAYOUT, 'processes', 500, 40, w)
  assert.equal(next.processesHeight, DEFAULT_HEIGHT + 40)
  assert.equal(next.metricsHeight, DEFAULT_HEIGHT)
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
  assert.equal(JSON.stringify(DEFAULT_LAYOUT), JSON.stringify({
    metricsShare: 0.33, metricsHeight: DEFAULT_HEIGHT, processesHeight: DEFAULT_HEIGHT, wrapped: false, top: 'metrics',
  }))
}

// toggleExpanded
{
  const exp = toggleExpanded(DEFAULT_LAYOUT, 'processes')
  assert.deepEqual(exp, {
    metricsShare: DEFAULT_LAYOUT.metricsShare,
    metricsHeight: DEFAULT_HEIGHT,
    processesHeight: EXPANDED_HEIGHT,
    wrapped: true,
    top: 'processes',
  })
  const back = toggleExpanded(exp, 'processes')
  assert.deepEqual(back, { ...DEFAULT_LAYOUT })
  assert.notEqual(back, DEFAULT_LAYOUT)
  // a different card while another is expanded: expand that one
  const other = toggleExpanded(exp, 'metrics')
  assert.equal(other.wrapped, true)
  assert.equal(other.top, 'metrics')
  assert.equal(other.metricsHeight, EXPANDED_HEIGHT)
  assert.equal(other.processesHeight, DEFAULT_HEIGHT)
  // expanding keeps the other card's own height
  const odd = toggleExpanded({ ...DEFAULT_LAYOUT, metricsHeight: 400, processesHeight: 700 }, 'metrics')
  assert.equal(odd.metricsHeight, EXPANDED_HEIGHT)
  assert.equal(odd.processesHeight, 700)
  assert.equal(odd.metricsShare, DEFAULT_LAYOUT.metricsShare)
  assert.deepEqual(toggleExpanded(odd, 'metrics'), { ...DEFAULT_LAYOUT })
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
  const wrongTypes = JSON.stringify({ metricsShare: 'a', metricsHeight: 'b', processesHeight: 'c', height: 'd', wrapped: 'yes', top: 5 })
  assert.deepEqual(loadLayout(fakeStorage({ [STORAGE_KEY]: wrongTypes })), { ...DEFAULT_LAYOUT })
  assert.deepEqual(loadLayout(fakeStorage({ [STORAGE_KEY]: 'null' })), { ...DEFAULT_LAYOUT })
  assert.deepEqual(loadLayout(fakeStorage({ [STORAGE_KEY]: '[1,2]' })), { ...DEFAULT_LAYOUT })

  const clamped = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 5, metricsHeight: 99999, processesHeight: 1, wrapped: true, top: 'processes' }),
  }))
  assert.equal(clamped.metricsShare, 0.9)
  assert.equal(clamped.metricsHeight, MAX_CARD_HEIGHT)
  assert.equal(clamped.processesHeight, MIN_CARD_HEIGHT)
  assert.equal(clamped.wrapped, true)
  assert.equal(clamped.top, 'processes')
  const low = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 0, metricsHeight: 1, processesHeight: 99999, wrapped: false, top: 'metrics' }),
  }))
  assert.equal(low.metricsShare, 0.1)
  assert.equal(low.metricsHeight, MIN_CARD_HEIGHT)
  assert.equal(low.processesHeight, MAX_CARD_HEIGHT)
  const unknownTop = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 0.4, metricsHeight: 600, processesHeight: 600, wrapped: true, top: 'bogus' }),
  }))
  assert.equal(unknownTop.top, 'metrics')
  assert.equal(unknownTop.metricsShare, 0.4)
  // a missing or invalid per-card height falls back for that card only
  const partial = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 0.4, metricsHeight: 700, wrapped: false, top: 'metrics' }),
  }))
  assert.equal(partial.metricsHeight, 700)
  assert.equal(partial.processesHeight, DEFAULT_HEIGHT)
  const invalid = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 0.4, metricsHeight: 'x', processesHeight: 650, wrapped: false, top: 'metrics' }),
  }))
  assert.equal(invalid.metricsHeight, DEFAULT_HEIGHT)
  assert.equal(invalid.processesHeight, 650)
  // migration from the single-height layout
  const old = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 0.4, height: 700, wrapped: false, top: 'metrics' }),
  }))
  assert.deepEqual(old, { metricsShare: 0.4, metricsHeight: 700, processesHeight: 700, wrapped: false, top: 'metrics' })
  const oldBig = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 0.4, height: 99999, wrapped: false, top: 'metrics' }),
  }))
  assert.equal(oldBig.metricsHeight, MAX_CARD_HEIGHT)
  assert.equal(oldBig.processesHeight, MAX_CARD_HEIGHT)
  const oldSmall = loadLayout(fakeStorage({
    [STORAGE_KEY]: JSON.stringify({ metricsShare: 0.4, height: 5, wrapped: false, top: 'metrics' }),
  }))
  assert.equal(oldSmall.metricsHeight, MIN_CARD_HEIGHT)
  assert.equal(oldSmall.processesHeight, MIN_CARD_HEIGHT)
  // custom key
  const s = fakeStorage({
    other: JSON.stringify({ metricsShare: 0.5, metricsHeight: 700, processesHeight: 650, wrapped: false, top: 'metrics' }),
  })
  assert.equal(loadLayout(s, 'other').metricsHeight, 700)
  assert.equal(loadLayout(s, 'other').processesHeight, 650)
  assert.equal(loadLayout(s).metricsHeight, DEFAULT_HEIGHT)
}

// saveLayout
{
  const s = fakeStorage()
  const layout = { metricsShare: 0.45, metricsHeight: 640, processesHeight: 480, wrapped: true, top: 'processes' }
  saveLayout(s, layout)
  assert.ok(s.m.has(STORAGE_KEY))
  assert.deepEqual(loadLayout(s), layout)
  saveLayout(s, layout, 'k2')
  assert.ok(s.m.has('k2'))
  assert.doesNotThrow(() => saveLayout(throwingStorage, layout))
  assert.doesNotThrow(() => saveLayout(null, layout))
}

console.log('card-layout: ok')
