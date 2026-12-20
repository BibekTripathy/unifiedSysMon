import assert from 'node:assert/strict'

const { deriveCores } = await import('../src/services/metricsHistory.js')
const { bucketCores, heatLevel } = await import('../src/services/heatmap.js')
const P = await import('../src/services/chartPrefs.js')
const { CHART_TYPES, DEFAULT_CHART_TYPE, CHART_TYPE_KEY, loadChartType, saveChartType, donutDash } = P

// deriveCores
{
  assert.deepEqual(deriveCores({ cpu: { per_core: [10, 20.5, 99] } }), [10, 20.5, 99])
  assert.deepEqual(deriveCores({ cpu: { per_core: [-5, 150, 0, 100] } }), [0, 100, 0, 100])
  assert.deepEqual(deriveCores({ cpu: { per_core: [10, 'x', null, undefined, NaN, 30] } }), [10, 0, 0, 0, 0, 30])
  assert.equal(deriveCores({}), null)
  assert.equal(deriveCores({ cpu: 12 }), null)
  assert.equal(deriveCores({ cpu: null }), null)
  assert.equal(deriveCores({ cpu: {} }), null)
  assert.equal(deriveCores({ cpu: { per_core: 'abc' } }), null)
  assert.equal(deriveCores({ cpu: { per_core: { 0: 1 } } }), null)
  assert.equal(deriveCores({ cpu: { per_core: [] } }), null)
}

// bucketCores
{
  // window 1000..2000, 4 columns of 250 ms
  const s = (t, cores) => (cores === undefined ? { t } : { t, cores })
  const r = bucketCores([
    s(1000, [10, 20]), // exactly startMs -> col 0
    s(1999, [30, 40]), // just before endMs -> col 3
    s(2000, [99, 99]), // endMs -> ignored
    s(999, [99, 99]), // before startMs -> ignored
  ], 1000, 2000, 4)
  assert.equal(r.cores, 2)
  assert.equal(r.cells.length, 2)
  assert.equal(r.cells[0].length, 4)
  assert.equal(r.cells[0][0], 10)
  assert.equal(r.cells[1][0], 20)
  assert.equal(r.cells[0][1], null)
  assert.equal(r.cells[0][2], null)
  assert.equal(r.cells[1][2], null)
  assert.equal(r.cells[0][3], 30)
  assert.equal(r.cells[1][3], 40)

  // averaging within a column, and column boundaries
  const a = bucketCores([
    s(1000, [10, 0]), s(1100, [30, 100]), // col 0
    s(1250, [50, 50]), // col 1 (boundary)
  ], 1000, 2000, 4)
  assert.equal(a.cells[0][0], 20)
  assert.equal(a.cells[1][0], 50)
  assert.equal(a.cells[0][1], 50)
  assert.equal(a.cells[0][2], null)

  // cores is the max length; missing cores stay null
  const m = bucketCores([s(1000, [10]), s(1500, [10, 20, 30])], 1000, 2000, 2)
  assert.equal(m.cores, 3)
  assert.equal(m.cells.length, 3)
  assert.equal(m.cells[0][0], 10)
  assert.equal(m.cells[1][0], null)
  assert.equal(m.cells[2][0], null)
  assert.equal(m.cells[1][1], 20)
  assert.equal(m.cells[2][1], 30)

  // samples without cores are ignored
  const n = bucketCores([s(1000), s(1100, null), s(1200, [5, 6])], 1000, 2000, 2)
  assert.equal(n.cores, 2)
  assert.equal(n.cells[0][0], 5)
  assert.equal(n.cells[1][0], 6)
  const none = bucketCores([s(1000), s(1500, null)], 1000, 2000, 2)
  assert.deepEqual(none, { cores: 0, cells: [] })

  // empty input, bad window
  assert.deepEqual(bucketCores([], 1000, 2000, 4), { cores: 0, cells: [] })
  assert.deepEqual(bucketCores([s(1000, [1])], 1000, 2000, 0), { cores: 0, cells: [] })
  assert.deepEqual(bucketCores([s(1000, [1])], 1000, 2000, -3), { cores: 0, cells: [] })
  assert.deepEqual(bucketCores([s(1000, [1])], 2000, 2000, 4), { cores: 0, cells: [] })
  assert.deepEqual(bucketCores([s(1000, [1])], 3000, 2000, 4), { cores: 0, cells: [] })
}

// heatLevel
{
  assert.equal(heatLevel(0), 0)
  assert.equal(heatLevel(100), 4)
  assert.equal(heatLevel(19.9), 0)
  assert.equal(heatLevel(20), 1)
  assert.equal(heatLevel(39.9), 1)
  assert.equal(heatLevel(40), 2)
  assert.equal(heatLevel(99.9), 4)
  assert.equal(heatLevel(-50), 0)
  assert.equal(heatLevel(500), 4)
  assert.equal(heatLevel(100, 10), 9)
  assert.equal(heatLevel(50, 10), 5)
  assert.equal(heatLevel(49.9, 10), 4)
  assert.equal(heatLevel(100, 2), 1)
  assert.equal(heatLevel(49, 2), 0)
  assert.equal(heatLevel(50, 2), 1)
  assert.equal(heatLevel(null), -1)
  assert.equal(heatLevel(undefined), -1)
  assert.equal(heatLevel(NaN), -1)
  assert.equal(heatLevel(null, 10), -1)
}

// chartPrefs
{
  assert.deepEqual([...CHART_TYPES], ['area', 'line', 'bars', 'donuts', 'heatmap'])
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
  saveChartType(s, 'heatmap', 'k2')
  assert.equal(s.m.get('k2'), 'heatmap')
  assert.equal(loadChartType(s, 'k2'), 'heatmap')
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
