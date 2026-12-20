import { useEffect, useRef, useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { safeStorage } from '../services/storage';
import {
  CARD_GAP, DEFAULT_LAYOUT, computeCardBoxes, resizeCard, toggleExpanded, loadLayout, saveLayout,
} from '../services/cardLayout';

const KEY_STEP = 20;
const KEY_STEP_BIG = 80;
const ARROWS = {
  ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
};

/**
 * Two cards that resize from a corner grip. The other card fills what is left of the
 * row; each card keeps its own height. When the other card no longer fits it wraps below.
 * All the maths lives in services/cardLayout.js; this component wires events to it.
 *
 * @param metrics    content of the left card
 * @param processes  content of the right card
 */
export default function ResizableCards({ metrics, processes }) {
  const containerRef = useRef(null);
  const dragRef = useRef(null); // { card, startLayout, startX, startY } while dragging
  const [layout, setLayout] = useState(() => loadLayout(safeStorage()));
  const [containerWidth, setContainerWidth] = useState(0);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return undefined;
    setContainerWidth(el.clientWidth);
    const observer = new ResizeObserver(([entry]) => setContainerWidth(entry.contentRect.width));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const update = (next, { save }) => {
    setLayout(next);
    if (save) saveLayout(safeStorage(), next);
  };

  const onPointerDown = (card) => (e) => {
    e.preventDefault(); // no text selection while dragging
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = { card, startLayout: layout, startX: e.clientX, startY: e.clientY, latest: layout };
  };

  // Ends a drag and saves the last layout the drag produced. Safe to call twice
  // (pointerup, then lostpointercapture).
  const endDrag = () => {
    const drag = dragRef.current;
    if (!drag) return;
    dragRef.current = null;
    saveLayout(safeStorage(), drag.latest);
  };

  const onPointerMove = (e) => {
    const drag = dragRef.current;
    if (!drag) return;
    // No button held: the release was missed (e.g. capture was lost), so stop dragging.
    if (e.buttons === 0) {
      endDrag();
      return;
    }
    const next = resizeCard(drag.startLayout, drag.card, e.clientX - drag.startX, e.clientY - drag.startY, containerWidth);
    drag.latest = next;
    update(next, { save: false });
  };

  const onKeyDown = (card) => (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      update(toggleExpanded(layout, card), { save: true });
    } else if (ARROWS[e.key]) {
      e.preventDefault();
      const step = e.shiftKey ? KEY_STEP_BIG : KEY_STEP;
      const [sx, sy] = ARROWS[e.key];
      // A wrapped card is already full width, so a small step could never un-wrap it.
      // Pressing Left starts from the side-by-side layout (saved share) instead.
      const unwrap = layout.wrapped && sx < 0;
      const start = unwrap ? { ...layout, wrapped: false, top: 'metrics' } : layout;
      update(resizeCard(start, card, sx * step, sy * step, containerWidth), { save: true });
    }
  };

  const boxes = computeCardBoxes(layout, containerWidth, CARD_GAP);
  // The DOM order never changes (moving nodes would make the browser drop pointer
  // capture mid-drag); CSS `order` puts the top card first when stacked.
  const names = ['metrics', 'processes'];
  const content = { metrics, processes };
  const labels = { metrics: 'System Metrics', processes: 'Processes' };

  return (
    <div>
      <div className="flex justify-end mb-2">
        <button
          type="button"
          onClick={() => update({ ...DEFAULT_LAYOUT }, { save: true })}
          className="flex items-center gap-1 text-xs text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200 px-2 py-1 rounded hover:bg-white/50 dark:hover:bg-slate-800/50"
        >
          <RotateCcw size={12} /> Reset layout
        </button>
      </div>

      <div
        ref={containerRef}
        className={`flex ${boxes.stacked ? 'flex-col' : 'flex-row items-start'}`}
        style={{ gap: CARD_GAP }}
      >
        {containerWidth > 0 && names.map((card) => (
          <div
            key={card}
            className="group relative min-w-0 shrink-0"
            style={{ width: boxes[card].width, height: boxes[card].height, order: card === boxes.top ? 0 : 1 }}
          >
            {content[card]}
            <button
              type="button"
              aria-label={`Resize ${labels[card]} card. Arrow keys resize, Enter expands or restores.`}
              title="Drag to resize, double-click to expand or restore"
              onPointerDown={onPointerDown(card)}
              onPointerMove={onPointerMove}
              onPointerUp={endDrag}
              onPointerCancel={endDrag}
              onLostPointerCapture={endDrag}
              onDoubleClick={() => update(toggleExpanded(layout, card), { save: true })}
              onKeyDown={onKeyDown(card)}
              style={{ cursor: 'nwse-resize', touchAction: 'none' }}
              className="absolute bottom-1 right-2.5 w-7 h-7 rounded text-slate-400 dark:text-slate-500 opacity-40 group-hover:opacity-100 focus:opacity-100 hover:text-indigo-500 focus:text-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-400 transition-opacity select-none"
            >
              <svg viewBox="0 0 20 20" className="w-full h-full" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
                <path d="M16 6 L6 16 M16 11 L11 16" />
              </svg>
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
