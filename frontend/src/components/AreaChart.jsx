import { useEffect, useRef, useState } from 'react';

const PADDING = { right: 8, top: 8, bottom: 18 };
const CHAR_WIDTH = 6; // approx. width of one 10px label character
const GUTTER_MARGIN = 12;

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

/** A "nice" top value (1, 2 or 5 times a power of ten) that is >= value. */
function niceNumber(value) {
  const power = 10 ** Math.floor(Math.log10(value));
  const n = value / power;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * power;
}

/**
 * Nice top value for the y axis. For byte rates the nice number is chosen in the
 * unit being shown (B, KB, MB...), so the labels read 0 / 0.5 / 1 KB/s, not 0 / 1 / 1.
 */
function niceMax(value, bytes) {
  const v = Math.max(value, 1e-9);
  if (!bytes) return value > 0 ? niceNumber(v) : 1;
  const unit = 1024 ** Math.max(0, Math.floor(Math.log(Math.max(v, 1)) / Math.log(1024)));
  return niceNumber(Math.max(v, 1) / unit) * unit;
}

/** Splits samples into runs without gaps: null/undefined values break the line. */
function segments(samples, key) {
  const runs = [];
  let run = [];
  for (const s of samples) {
    if (s[key] === null || s[key] === undefined) {
      if (run.length) runs.push(run);
      run = [];
    } else {
      run.push(s);
    }
  }
  if (run.length) runs.push(run);
  return runs;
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
 * @param now       right edge of the window (ms); the window is anchored to it
 * @param fixedMax  y axis maximum (e.g. 100 for percent); omit to scale to the data
 * @param fill      false draws lines only (no shaded area)
 * @param bytes     values are bytes/second (picks nice maxima per unit)
 * @param formatValue  (number) => string for axis labels
 */
export default function AreaChart({ samples, series, windowMs, now, fixedMax, bytes = false, formatValue = String, label = '', fill = true }) {
  const [ref, { width, height }] = useElementSize();

  const lastT = samples.length ? samples[samples.length - 1].t : 0;
  const end = Math.max(now ?? 0, lastT); // never cut off the newest sample
  const start = end - windowMs;
  const visible = samples.filter((s) => s.t >= start);

  const allValues = visible.flatMap((s) => series.map((line) => s[line.key] ?? 0));
  const yMax = fixedMax ?? niceMax(Math.max(0, ...allValues), bytes);

  const gridValues = [0, 0.5, 1].map((f) => f * yMax);
  // Left gutter sized from the longest label so none is clipped.
  const left = Math.max(...gridValues.map((v) => formatValue(v).length)) * CHAR_WIDTH + GUTTER_MARGIN;
  const PAD = { ...PADDING, left };

  const plotW = Math.max(0, width - PAD.left - PAD.right);
  const plotH = Math.max(0, height - PAD.top - PAD.bottom);
  const x = (t) => PAD.left + ((t - start) / windowMs) * plotW;
  const y = (v) => PAD.top + plotH - (Math.min(v, yMax) / yMax) * plotH;

  const pathsFor = (points, key) => {
    if (points.length < 2) return null;
    const line = points.map((s, i) => `${i ? 'L' : 'M'}${x(s.t).toFixed(1)} ${y(s[key]).toFixed(1)}`).join(' ');
    const base = PAD.top + plotH;
    const area = `${line} L${x(points[points.length - 1].t).toFixed(1)} ${base} L${x(points[0].t).toFixed(1)} ${base} Z`;
    return { line, area };
  };

  const last = samples[samples.length - 1];
  const ariaLabel = `${label} chart. ${series
    .map((s) => `${s.label}: ${last && last[s.key] != null ? formatValue(last[s.key]) : 'no data'}`)
    .join(', ')}`;
  const ready = width > 0 && height > 0 && visible.length >= 2;

  return (
    <div ref={ref} role="img" aria-label={ariaLabel} className="relative w-full h-full min-h-[70px]">
      {width > 0 && height > 0 && (
        <svg width={width} height={height} className="absolute inset-0 text-slate-500 dark:text-slate-400">
          {gridValues.map((v) => (
            <g key={v}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)}
                stroke="currentColor" strokeOpacity="0.2" strokeDasharray={v === 0 ? undefined : '3 3'} />
              <text x={PAD.left - 6} y={y(v) + 3} textAnchor="end" fontSize="10" fill="currentColor">
                {formatValue(v)}
              </text>
            </g>
          ))}
          {ready && series.map((s) => {
            return (
              <g key={s.key}>
                {segments(visible, s.key).map((run, i) => {
                  const paths = pathsFor(run, s.key);
                  return paths && (
                    <g key={i}>
                      {fill && <path d={paths.area} fill={s.color} fillOpacity="0.15" />}
                      <path d={paths.line} fill="none" stroke={s.color} strokeWidth="2"
                        strokeLinejoin="round" strokeLinecap="round" />
                    </g>
                  );
                })}
              </g>
            );
          })}
          {ready && (
            <>
              <text x={PAD.left} y={height - 4} fontSize="10" fill="currentColor">{formatTime(Math.max(start, visible[0].t))}</text>
              <text x={width - PAD.right} y={height - 4} textAnchor="end" fontSize="10" fill="currentColor">{formatTime(end)}</text>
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
