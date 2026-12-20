import { donutDash } from '../../services/chartPrefs';
import { formatBytes, formatPercent } from './format';

const RADIUS = 40;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

/** One ring: the coloured arc starts at 12 o'clock and grows clockwise. */
function Donut({ label, percent, detail, color }) {
  const { filled, gap } = donutDash(percent, CIRCUMFERENCE);
  return (
    <div className="flex flex-col items-center text-xs min-w-0">
      <div className="relative w-28 h-28">
        <svg viewBox="0 0 100 100" className="w-full h-full -rotate-90" role="img" aria-label={`${label} ${formatPercent(percent)}`}>
          <circle cx="50" cy="50" r={RADIUS} fill="none" strokeWidth="10" className="stroke-slate-200 dark:stroke-slate-700" />
          <circle cx="50" cy="50" r={RADIUS} fill="none" strokeWidth="10" stroke={color}
            strokeLinecap="butt" strokeDasharray={`${filled} ${gap}`} />
        </svg>
        <div className="absolute inset-0 flex items-center justify-center text-sm font-semibold tabular-nums text-slate-800 dark:text-slate-200">
          {Number.isFinite(percent) ? `${Math.round(percent)}%` : '–'}
        </div>
      </div>
      <div className="mt-1 font-semibold text-slate-700 dark:text-slate-300 max-w-full truncate">{label}</div>
      {detail && <div className="text-slate-500 dark:text-slate-400 tabular-nums max-w-full truncate">{detail}</div>}
    </div>
  );
}

/** A donut each for CPU, RAM, swap and every disk, in a grid that fills the card width. */
export default function DonutsView({ cur, memory, swap, disks }) {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(130px,1fr))] gap-4 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 p-4">
      <Donut label="CPU" percent={cur.cpu} color="var(--chart-cpu)" />
      <Donut
        label="RAM"
        percent={cur.mem}
        color="var(--chart-mem)"
        detail={memory?.total ? `${formatBytes(memory.used)} / ${formatBytes(memory.total)}` : null}
      />
      {cur.swap !== null && (
        <Donut
          label="Swap"
          percent={cur.swap}
          color="var(--chart-network)"
          detail={swap?.total ? `${formatBytes(swap.used)} / ${formatBytes(swap.total)}` : null}
        />
      )}
      {disks.map((d, i) => (
        <Donut
          key={`${d.mountpoint}-${i}`}
          label={d.mountpoint}
          percent={d.percent}
          color="var(--chart-disk)"
          detail={`${formatBytes(d.used)} / ${formatBytes(d.total)}`}
        />
      ))}
    </div>
  );
}
