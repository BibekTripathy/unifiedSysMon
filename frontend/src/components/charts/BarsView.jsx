import { formatBytes, formatPercent, formatRate } from './format';

/** One horizontal bar with a label on the left and a value on the right. */
function Bar({ label, value, percent, color, thin = false }) {
  return (
    <div className="text-xs min-w-0">
      <div className="flex justify-between gap-2 mb-0.5">
        <span className="truncate">{label}</span>
        <span className="font-semibold tabular-nums whitespace-nowrap">{value}</span>
      </div>
      <div className={`${thin ? 'h-1.5' : 'h-2.5'} rounded bg-slate-200 dark:bg-slate-700 overflow-hidden`}>
        <div className="h-full rounded" style={{ width: `${Number.isFinite(percent) ? Math.min(Math.max(percent, 0), 100) : 0}%`, backgroundColor: color }} />
      </div>
    </div>
  );
}

function Panel({ title, children }) {
  return (
    <section className="rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 px-3 py-2">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-2">{title}</h3>
      {children}
    </section>
  );
}

/** Live horizontal bars: CPU (and each core), RAM, swap, disks, plus rates as numbers. */
export default function BarsView({ cur, cores, memory, swap, disks }) {
  return (
    <div className="flex flex-col gap-3">
      <Panel title="CPU">
        <Bar label="Total" value={formatPercent(cur.cpu)} percent={cur.cpu} color="var(--chart-cpu)" />
        {cores.length > 0 && (
          // Columns appear as the card gets wider.
          <div className="grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-x-4 gap-y-1.5 mt-3">
            {cores.map((value, i) => (
              <Bar key={i} thin label={`Core ${i}`} value={formatPercent(value)} percent={value} color="var(--chart-cpu)" />
            ))}
          </div>
        )}
      </Panel>

      <Panel title="Memory">
        <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-x-4 gap-y-2">
          <Bar
            label="RAM"
            value={memory?.total ? `${formatBytes(memory.used)} / ${formatBytes(memory.total)} (${formatPercent(cur.mem)})` : formatPercent(cur.mem)}
            percent={cur.mem}
            color="var(--chart-mem)"
          />
          {cur.swap !== null && (
            <Bar
              label="Swap"
              value={swap?.total ? `${formatBytes(swap.used)} / ${formatBytes(swap.total)} (${formatPercent(cur.swap)})` : formatPercent(cur.swap)}
              percent={cur.swap}
              color="var(--chart-network)"
            />
          )}
        </div>
      </Panel>

      {disks.length > 0 && (
        <Panel title="Disks">
          <div className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-x-4 gap-y-2">
            {disks.map((d, i) => (
              <Bar
                key={`${d.mountpoint}-${i}`}
                label={d.mountpoint}
                value={`${formatBytes(d.used)} / ${formatBytes(d.total)} (${formatPercent(d.percent)})`}
                percent={Number.isFinite(d.percent) ? d.percent : 0}
                color="var(--chart-disk)"
              />
            ))}
          </div>
        </Panel>
      )}

      <Panel title="Throughput">
        <div className="grid grid-cols-[repeat(auto-fit,minmax(130px,1fr))] gap-2 text-xs">
          <Rate label="Network up" value={formatRate(cur.netUp ?? 0)} />
          <Rate label="Network down" value={formatRate(cur.netDown ?? 0)} />
          {cur.diskRead !== null && <Rate label="Disk read" value={formatRate(cur.diskRead ?? 0)} />}
          {cur.diskWrite !== null && <Rate label="Disk write" value={formatRate(cur.diskWrite ?? 0)} />}
        </div>
      </Panel>
    </div>
  );
}

function Rate({ label, value }) {
  return (
    <div>
      <div className="text-slate-500 dark:text-slate-400">{label}</div>
      <div className="font-semibold text-sm tabular-nums text-slate-800 dark:text-slate-200">{value}</div>
    </div>
  );
}
