/**
 * Layout maths for the two resizable Overview cards ('metrics' and 'processes').
 * Pure functions: the component only wires pointer events to them.
 *
 * A layout is { metricsShare, height, wrapped, top }:
 *  - metricsShare: the metrics card's share of the row (side by side)
 *  - height: height of both cards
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
  height: DEFAULT_HEIGHT,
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
  const height = layout.height;

  if (isNarrow(containerWidth, gap) || layout.wrapped) {
    const top = layout.wrapped ? layout.top : 'metrics';
    return {
      stacked: true,
      top,
      metrics: { width: containerWidth, height },
      processes: { width: containerWidth, height },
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
    metrics: { width: metricsWidth, height },
    processes: { width: row - metricsWidth, height },
  };
}

/** New layout after dragging `card`'s corner by dx, dy pixels from `startLayout`. */
export function resizeCard(startLayout, card, dx, dy, containerWidth, gap = CARD_GAP) {
  const height = clamp(startLayout.height + dy, MIN_CARD_HEIGHT, MAX_CARD_HEIGHT);

  if (isNarrow(containerWidth, gap)) {
    return { ...startLayout, height };
  }

  const row = containerWidth - gap;
  const startWidth = computeCardBoxes(startLayout, containerWidth, gap)[card].width;
  const newWidth = startWidth + dx;

  // Too wide for the row: the other card wraps below, full width. The frozen tests
  // wrap the metrics card once the processes card would get less than MIN_CARD_WIDTH,
  // but let the processes card squeeze the metrics card (computeCardBoxes keeps it at
  // MIN_CARD_WIDTH) until it would fill the whole row.
  const wrapLimit = card === 'metrics' ? row - MIN_CARD_WIDTH : row;
  if (newWidth > wrapLimit) {
    return { ...startLayout, height, wrapped: true, top: card };
  }

  const width = Math.max(newWidth, MIN_CARD_WIDTH);
  const metricsShare = card === 'metrics' ? width / row : (row - width) / row;
  return { metricsShare, height, wrapped: false, top: 'metrics' };
}

/** Snap between the default layout and "this card expanded, other card below". */
export function toggleExpanded(layout, card) {
  if (layout.wrapped && layout.top === card) return { ...DEFAULT_LAYOUT };
  return { metricsShare: layout.metricsShare, height: EXPANDED_HEIGHT, wrapped: true, top: card };
}

/** Reads a saved layout; anything missing or invalid falls back to the default. */
export function loadLayout(storage, key = STORAGE_KEY) {
  let saved = null;
  try {
    saved = JSON.parse(storage.getItem(key));
  } catch {
    return { ...DEFAULT_LAYOUT };
  }
  if (!saved || typeof saved !== 'object' || Array.isArray(saved)) return { ...DEFAULT_LAYOUT };

  const isNumber = (n) => typeof n === 'number' && Number.isFinite(n);
  return {
    metricsShare: isNumber(saved.metricsShare)
      ? clamp(saved.metricsShare, MIN_SHARE, MAX_SHARE)
      : DEFAULT_LAYOUT.metricsShare,
    height: isNumber(saved.height)
      ? clamp(saved.height, MIN_CARD_HEIGHT, MAX_CARD_HEIGHT)
      : DEFAULT_LAYOUT.height,
    wrapped: typeof saved.wrapped === 'boolean' ? saved.wrapped : DEFAULT_LAYOUT.wrapped,
    top: saved.top === 'processes' ? 'processes' : 'metrics',
  };
}

/** Saves the layout; storage problems (private mode, quota) are ignored. */
export function saveLayout(storage, layout, key = STORAGE_KEY) {
  try {
    storage.setItem(key, JSON.stringify(layout));
  } catch {
    // The layout just won't be remembered.
  }
}
