import { useEffect, useRef, useState } from 'react';

const PADDING = { left: 40, right: 8, top: 8, bottom: 18 };

/** Size of an element, kept up to date when the card around it is resized. */
function useElementSize() {
  const ref = useRef(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(([entry]) => {
      setSize({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, size];
}

/** A "nice" top value for the y axis (1, 2, 5 times a power of ten). */
function niceMax(value) {
  if (!(value > 0)) return 1;
  const power = 10 ** Math.floor(Math.log10(value));
  const n = value / power;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * power;
}

function formatTime(ms) {
  return new Date(ms).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

/**
 * Dependency-free SVG area chart that fills its parent (width and height).
 *
 * @param samples   array of sample objects with a `t` (ms) field
 * @param series    [{ key, label, color }], values read from sample[key] (null = no data)
 * @param windowMs  show only the last windowMs milliseconds
 * @param fixedMax  y axis maximum (e.g. 100 for percent); omit to scale to the data
 * @param formatValue  (number) => string for axis labels
 */
export default function AreaChart({ samples, series, windowMs, fixedMax, formatValue = String }) {
  const [ref, { width, height }] = useElementSize();

  const end = samples.length ? samples[samples.length - 1].t : 0;
  const start = end - windowMs;
  const visible = samples.filter((s) => s.t >= start);

  const allValues = visible.flatMap((s) => series.map((line) => s[line.key] ?? 0));
  const yMax = fixedMax ?? niceMax(Math.max(0, ...allValues));

  const plotW = Math.max(0, width - PADDING.left - PADDING.right);
  const plotH = Math.max(0, height - PADDING.top - PADDING.bottom);
  const x = (t) => PADDING.left + ((t - start) / windowMs) * plotW;
  const y = (v) => PADDING.top + plotH - (Math.min(v, yMax) / yMax) * plotH;

  const lineFor = (key) => {
    const points = visible.filter((s) => s[key] !== null && s[key] !== undefined);
    if (points.length < 2) return null;
    const line = points.map((s, i) => `${i ? 'L' : 'M'}${x(s.t).toFixed(1)} ${y(s[key]).toFixed(1)}`).join(' ');
    const base = PADDING.top + plotH;
    const area = `${line} L${x(points[points.length - 1].t).toFixed(1)} ${base} L${x(points[0].t).toFixed(1)} ${base} Z`;
    return { line, area };
  };

  const gridValues = [0, 0.5, 1].map((f) => f * yMax);
  const ready = width > 0 && height > 0 && visible.length >= 2;

  return (
    <div ref={ref} className="relative w-full h-full min-h-[90px]">
      {width > 0 && height > 0 && (
        <svg width={width} height={height} className="absolute inset-0 text-slate-500 dark:text-slate-400">
          {gridValues.map((v) => (
            <g key={v}>
              <line x1={PADDING.left} x2={width - PADDING.right} y1={y(v)} y2={y(v)}
                stroke="currentColor" strokeOpacity="0.2" strokeDasharray={v === 0 ? undefined : '3 3'} />
              <text x={PADDING.left - 6} y={y(v) + 3} textAnchor="end" fontSize="10" fill="currentColor">
                {formatValue(v)}
              </text>
            </g>
          ))}
          {ready && series.map((s) => {
            const paths = lineFor(s.key);
            return paths && (
              <g key={s.key}>
                <path d={paths.area} fill={s.color} fillOpacity="0.15" />
                <path d={paths.line} fill="none" stroke={s.color} strokeWidth="2"
                  strokeLinejoin="round" strokeLinecap="round" />
              </g>
            );
          })}
          {ready && (
            <>
              <text x={PADDING.left} y={height - 4} fontSize="10" fill="currentColor">{formatTime(Math.max(start, visible[0].t))}</text>
              <text x={width - PADDING.right} y={height - 4} textAnchor="end" fontSize="10" fill="currentColor">{formatTime(end)}</text>
            </>
          )}
        </svg>
      )}
      {!ready && (
        <div className="absolute inset-0 flex items-center justify-center text-xs text-slate-500 dark:text-slate-400">
          Collecting data...
        </div>
      )}
    </div>
  );
}
