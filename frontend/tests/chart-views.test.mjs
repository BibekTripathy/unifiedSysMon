import assert from 'node:assert/strict'

const P = await import('../src/services/chartPrefs.js')
const { CHART_TYPES, DEFAULT_CHART_TYPE, CHART_TYPE_KEY, loadChartType, saveChartType, donutDash } = P

// chartPrefs
{
  assert.deepEqual([...CHART_TYPES], ['area', 'line', 'bars', 'donuts'])
  assert.equal(DEFAULT_CHART_TYPE, 'area')
  assert.equal(CHART_TYPE_KEY, 'unifiedsysmon.chartType.v1')

  const fake = (initial) => {
    const m = new Map(initial ? Object.entries(initial) : [])
    return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), m }
  }
  const throwing = {
    getItem() { throw new Error('denied') },
    setItem() { throw new Error('quota') },
  }

  assert.equal(loadChartType(fake()), 'area')
  for (const t of CHART_TYPES) {
    assert.equal(loadChartType(fake({ [CHART_TYPE_KEY]: t })), t)
  }
  assert.equal(loadChartType(fake({ [CHART_TYPE_KEY]: 'pie' })), 'area')
  assert.equal(loadChartType(fake({ [CHART_TYPE_KEY]: '' })), 'area')
  assert.equal(loadChartType(fake({ [CHART_TYPE_KEY]: '"bars"' })), 'area')
  assert.equal(loadChartType(null), 'area')
  assert.equal(loadChartType(undefined), 'area')
  assert.equal(loadChartType(throwing), 'area')
  assert.equal(loadChartType(fake({ other: 'line' }), 'other'), 'line')
  assert.equal(loadChartType(fake({ other: 'line' })), 'area')

  const s = fake()
  saveChartType(s, 'bars')
  assert.equal(s.m.get(CHART_TYPE_KEY), 'bars')
  assert.equal(loadChartType(s), 'bars')
  saveChartType(s, 'pie')
  assert.equal(s.m.get(CHART_TYPE_KEY), 'bars')
  saveChartType(s, undefined)
  assert.equal(s.m.get(CHART_TYPE_KEY), 'bars')
  saveChartType(s, 'donuts', 'k2')
  assert.equal(s.m.get('k2'), 'donuts')
  assert.equal(loadChartType(s, 'k2'), 'donuts')
  // heatmap was removed: a saved value no longer loads, and it is never written
  assert.equal(loadChartType(fake({ [CHART_TYPE_KEY]: 'heatmap' })), 'area')
  saveChartType(s, 'heatmap')
  assert.equal(s.m.get(CHART_TYPE_KEY), 'bars')
  const h = fake()
  saveChartType(h, 'heatmap')
  assert.equal(h.m.has(CHART_TYPE_KEY), false)
  assert.doesNotThrow(() => saveChartType(null, 'line'))
  assert.doesNotThrow(() => saveChartType(throwing, 'line'))
  for (const t of CHART_TYPES) {
    const r = fake()
    saveChartType(r, t)
    assert.equal(loadChartType(r), t)
  }
}

// donutDash
{
  const C = 100
  assert.deepEqual(donutDash(0, C), { filled: 0, gap: 100 })
  assert.deepEqual(donutDash(50, C), { filled: 50, gap: 50 })
  assert.deepEqual(donutDash(100, C), { filled: 100, gap: 0 })
  assert.deepEqual(donutDash(-10, C), { filled: 0, gap: 100 })
  assert.deepEqual(donutDash(150, C), { filled: 100, gap: 0 })
  for (const bad of [null, undefined, NaN]) {
    const d = donutDash(bad, C)
    assert.equal(d.filled, 0)
    assert.equal(d.gap, C)
  }
  const circ = 2 * Math.PI * 40
  for (const pct of [0, 12.5, 33, 50, 99.9, 100, 150, -3]) {
    const d = donutDash(pct, circ)
    assert.ok(Math.abs(d.filled + d.gap - circ) < 1e-9)
    assert.ok(d.filled >= 0 && d.filled <= circ)
  }
  const q = donutDash(25, circ)
  assert.ok(Math.abs(q.filled - circ / 4) < 1e-9)
}

console.log('chart-views: ok')
