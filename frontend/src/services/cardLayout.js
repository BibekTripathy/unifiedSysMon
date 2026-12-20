/**
 * Layout maths for the two resizable Overview cards ('metrics' and 'processes').
 * Pure functions: the component only wires pointer events to them.
 *
 * A layout is { metricsShare, metricsHeight, processesHeight, wrapped, top }:
 *  - metricsShare: the metrics card's share of the row (side by side)
 *  - metricsHeight, processesHeight: each card has its own height; only widths are linked
 *  - wrapped: cards are stacked at full width; `top` is the card shown first
 */

export const MIN_CARD_WIDTH = 320;
export const MIN_CARD_HEIGHT = 320;
export const MAX_CARD_HEIGHT = 2000;
export const DEFAULT_HEIGHT = 560;
export const EXPANDED_HEIGHT = 820;
export const CARD_GAP = 24;
export const STORAGE_KEY = 'unifiedsysmon.overviewLayout.v1';

export const DEFAULT_LAYOUT = Object.freeze({
  metricsShare: 0.33,
  metricsHeight: DEFAULT_HEIGHT,
  processesHeight: DEFAULT_HEIGHT,
  wrapped: false,
  top: 'metrics',
});

const MIN_SHARE = 0.1;
const MAX_SHARE = 0.9;

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

/** Too narrow to fit two cards side by side. */
function isNarrow(containerWidth, gap) {
  return containerWidth < 2 * MIN_CARD_WIDTH + gap;
}

export function computeCardBoxes(layout, containerWidth, gap = CARD_GAP) {
  const heights = { metrics: layout.metricsHeight, processes: layout.processesHeight };

  if (isNarrow(containerWidth, gap) || layout.wrapped) {
    const top = layout.wrapped ? layout.top : 'metrics';
    return {
      stacked: true,
      top,
      metrics: { width: containerWidth, height: heights.metrics },
      processes: { width: containerWidth, height: heights.processes },
    };
  }

  const row = containerWidth - gap;
  const metricsWidth = clamp(
    Math.round(layout.metricsShare * row),
    MIN_CARD_WIDTH,
    row - MIN_CARD_WIDTH,
  );
  return {
    stacked: false,
    top: 'metrics',
    metrics: { width: metricsWidth, height: heights.metrics },
    processes: { width: row - metricsWidth, height: heights.processes },
  };
}

/** New layout after dragging `card`'s corner by dx, dy pixels from `startLayout`. */
export function resizeCard(startLayout, card, dx, dy, containerWidth, gap = CARD_GAP) {
  // Only the dragged card's height changes.
  const heightKey = card === 'metrics' ? 'metricsHeight' : 'processesHeight';
  const height = clamp(startLayout[heightKey] + dy, MIN_CARD_HEIGHT, MAX_CARD_HEIGHT);

  if (isNarrow(containerWidth, gap)) {
    return { ...startLayout, [heightKey]: height };
  }

  const row = containerWidth - gap;
  const startWidth = computeCardBoxes(startLayout, containerWidth, gap)[card].width;
  const newWidth = startWidth + dx;

  // Too wide for the row: the other card would get less than MIN_CARD_WIDTH, so it
  // wraps below at full width. Same rule for both cards.
  if (newWidth > row - MIN_CARD_WIDTH) {
    // Already stacked: keep the order, or the cards would swap while only the height changes.
    const top = startLayout.wrapped ? startLayout.top : card;
    return { ...startLayout, [heightKey]: height, wrapped: true, top };
  }

  const width = Math.max(newWidth, MIN_CARD_WIDTH);
  const metricsShare = card === 'metrics' ? width / row : (row - width) / row;
  return { ...startLayout, [heightKey]: height, metricsShare, wrapped: false, top: 'metrics' };
}

/** Snap between the default layout and "this card expanded, other card below". */
export function toggleExpanded(layout, card) {
  if (layout.wrapped && layout.top === card) return { ...DEFAULT_LAYOUT };
  const heightKey = card === 'metrics' ? 'metricsHeight' : 'processesHeight';
  const next = { ...layout, [heightKey]: EXPANDED_HEIGHT, wrapped: true, top: card };
  // If the other card was the expanded one, it goes back to the default height.
  const otherKey = card === 'metrics' ? 'processesHeight' : 'metricsHeight';
  if (layout.wrapped && layout[otherKey] === EXPANDED_HEIGHT) next[otherKey] = DEFAULT_HEIGHT;
  return next;
}

/** Reads a saved layout; anything missing or invalid falls back to the default. */
export function loadLayout(storage, key = STORAGE_KEY) {
  let saved = null;
  try {
    saved = JSON.parse(storage?.getItem(key));
  } catch {
    return { ...DEFAULT_LAYOUT };
  }
  if (!saved || typeof saved !== 'object' || Array.isArray(saved)) return { ...DEFAULT_LAYOUT };

  const isNumber = (n) => typeof n === 'number' && Number.isFinite(n);
  // Older saves had one `height` for both cards: use it for each card that has none.
  const heightOf = (own) => {
    const value = isNumber(own) ? own : saved.height;
    return isNumber(value) ? clamp(value, MIN_CARD_HEIGHT, MAX_CARD_HEIGHT) : DEFAULT_HEIGHT;
  };
  return {
    metricsShare: isNumber(saved.metricsShare)
      ? clamp(saved.metricsShare, MIN_SHARE, MAX_SHARE)
      : DEFAULT_LAYOUT.metricsShare,
    metricsHeight: heightOf(saved.metricsHeight),
    processesHeight: heightOf(saved.processesHeight),
    wrapped: typeof saved.wrapped === 'boolean' ? saved.wrapped : DEFAULT_LAYOUT.wrapped,
    top: saved.top === 'processes' ? 'processes' : 'metrics',
  };
}

/** Saves the layout; storage problems (private mode, quota) are ignored. */
export function saveLayout(storage, layout, key = STORAGE_KEY) {
  try {
    storage?.setItem(key, JSON.stringify(layout));
  } catch {
    // The layout just won't be remembered.
  }
}
