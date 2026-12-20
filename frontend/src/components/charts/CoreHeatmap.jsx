import { memo } from 'react';
import { bucketCores, heatLevel } from '../../services/heatmap';
import useElementSize from './useElementSize';

const LEVELS = 5;
const MAX_COLUMNS = 60;
const MIN_CELL_PX = 6;
const LABEL_WIDTH = 28; // px for the "C0" labels
// Colour of each step, light mode then dark mode; level 0 is a visible tint so idle cores still show. Written out in full so Tailwind sees the names.
const LEVEL_CLASSES = [
  'bg-emerald-100 dark:bg-emerald-950',
  'bg-emerald-300 dark:bg-emerald-800',
  'bg-lime-400 dark:bg-lime-600',
  'bg-amber-400 dark:bg-amber-500',
  'bg-red-500 dark:bg-red-500',
];

function formatTime(ms) {
  return new Date(ms).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

/** Row label shown only every few rows, so thin rows (many cores) do not overlap labels. */
function showLabel(core, cores, every) {
  if (core === 0 || core === cores - 1) return true;
  return core % every === 0 && cores - 1 - core >= every;
}

// memo: the page re-renders every few seconds, but the cells only change with new samples.
const HeatGrid = memo(function HeatGrid({ cells, columns, cores }) {
  const rowHeight = cores > 16 ? 8 : 12;
  const every = Math.ceil(12 / (rowHeight + 1)); // labels at least 12 px apart
  return (
    <div role="img" aria-label={`Heatmap of CPU load for ${cores} cores`} className="flex flex-col gap-px">
      {cells.map((row, core) => (
        <div key={core} className="flex items-center gap-1" style={{ height: rowHeight }}>
          <span className="text-[9px] leading-none text-right text-slate-500 dark:text-slate-400 shrink-0" style={{ width: LABEL_WIDTH - 4 }}>
            {showLabel(core, cores, every) ? `C${core}` : ''}
          </span>
          <div className="flex-1 h-full grid gap-px" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
            {row.map((value, col) => {
              const level = heatLevel(value, LEVELS);
              return (
                <div
                  key={col}
                  title={level >= 0 ? `Core ${core}: ${value.toFixed(0)}%` : undefined}
                  className={level >= 0 ? LEVEL_CLASSES[level] : ''}
                />
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
});

/** Per-core CPU load over the selected window: one row per core, one column per time slice. */
export default function CoreHeatmap({ samples, windowMs, now }) {
  const [ref, { width }] = useElementSize();

  const lastT = samples.length ? samples[samples.length - 1].t : 0;
  const end = Math.max(now ?? 0, lastT + 1); // end is exclusive, so keep the newest sample inside
  const start = end - windowMs;

  // Fewer columns on a narrow card so cells stay readable.
  const columns = Math.max(6, Math.min(MAX_COLUMNS, Math.floor((width - LABEL_WIDTH) / MIN_CELL_PX)));
  const { cores, cells } = bucketCores(samples, start, end, columns);

  return (
    <section className="rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 px-3 py-2">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">CPU per core</h3>
        <div className="flex items-center gap-1 text-[10px] text-slate-500 dark:text-slate-400" aria-hidden="true">
          0%
          {LEVEL_CLASSES.map((cls, i) => <span key={i} className={`w-3 h-3 rounded-sm ${cls}`} />)}
          100%
        </div>
      </div>
      <div ref={ref}>
        {cores === 0 ? (
          <div className="py-6 text-center text-xs text-slate-500 dark:text-slate-400">
            No per-core data yet. This server may not report per-core load, or history is still collecting.
          </div>
        ) : (
          <>
            <HeatGrid cells={cells} columns={columns} cores={cores} />
            <div className="flex justify-between mt-1 text-[10px] text-slate-500 dark:text-slate-400" style={{ paddingLeft: LABEL_WIDTH }}>
              <span>{formatTime(start)}</span>
              <span>{formatTime(end)}</span>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
