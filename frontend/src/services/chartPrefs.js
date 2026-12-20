/**
 * Which chart type the System Metrics card shows, remembered between visits.
 * Storage is passed in (localStorage in the app) so these stay easy to test.
 */

export const CHART_TYPES = ['area', 'line', 'bars', 'donuts', 'heatmap'];
export const DEFAULT_CHART_TYPE = 'area';
export const CHART_TYPE_KEY = 'unifiedsysmon.chartType.v1';

export function loadChartType(storage, key = CHART_TYPE_KEY) {
  try {
    const value = storage?.getItem(key);
    return CHART_TYPES.includes(value) ? value : DEFAULT_CHART_TYPE;
  } catch {
    return DEFAULT_CHART_TYPE; // storage blocked
  }
}

export function saveChartType(storage, type, key = CHART_TYPE_KEY) {
  if (!CHART_TYPES.includes(type)) return;
  try {
    storage?.setItem(key, type);
  } catch {
    // storage full or blocked: the choice just is not remembered
  }
}

/** Length of the filled arc and of the gap for a donut ring of the given circumference. */
export function donutDash(percent, circumference) {
  const p = typeof percent === 'number' && !Number.isNaN(percent) ? Math.min(100, Math.max(0, percent)) : 0;
  const filled = (p / 100) * circumference;
  return { filled, gap: circumference - filled };
}
