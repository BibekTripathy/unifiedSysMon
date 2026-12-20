import { useState } from 'react';
import AreaChart from './AreaChart';

const WINDOWS = [
  { label: '1m', ms: 60 * 1000 },
  { label: '5m', ms: 5 * 60 * 1000 },
  { label: '15m', ms: 15 * 60 * 1000 },
  { label: '1h', ms: 60 * 60 * 1000 },
];

function formatBytes(bytes) {
  if (!bytes) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  let val = bytes;
  while (val >= 1024 && i < units.length - 1) {
    val /= 1024;
    i++;
  }
  return `${val.toFixed(val >= 10 || i === 0 ? 0 : 1)} ${units[i]}`;
}

function formatRate(bytesPerSecond) {
  return `${formatBytes(bytesPerSecond)}/s`;
}

function formatPercent(value) {
  return `${(value ?? 0).toFixed(1)}%`;
}

function formatUptime(seconds) {
  if (!seconds) return '0s';
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return d ? `${d}d ${h}h ${m}m` : `${h}h ${m}m`;
}

/** A titled chart that grows with the card (flex-1) but never gets too small. */
function ChartPanel({ title, legend, children }) {
  return (
    <section className="flex flex-col flex-1 min-h-[150px] rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">{title}</h3>
        <div className="flex flex-wrap gap-3 text-xs text-slate-600 dark:text-slate-300">{legend}</div>
      </div>
      <div className="flex-1 min-h-0">{children}</div>
    </section>
  );
}

function LegendItem({ color, label, value }) {
  return (
    <span className="flex items-center gap-1">
      <span className="w-2 h-2 rounded-full" style={{ backgroundColor: color }} />
      {label}
      {value !== undefined && <span className="font-semibold tabular-nums">{value}</span>}
    </span>
  );
}

function StatTile({ label, children }) {
  return (
    <div className="rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 px-3 py-2 text-xs">
      <div className="text-slate-500 dark:text-slate-400 mb-0.5">{label}</div>
      <div className="font-semibold text-slate-800 dark:text-slate-200 tabular-nums">{children}</div>
    </div>
  );
}

/**
 * Live charts for the selected machine. The samples come from useMetricsHistory
 * (called by the Stats page), so this component does no polling itself.
 * Fields that older servers do not send are simply not shown.
 */
export default function SystemMetrics({ samples, latest, error }) {
  const [windowMs, setWindowMs] = useState(WINDOWS[1].ms);
  const [showCores, setShowCores] = useState(false);

  if (error && !latest) {
    return (
      <div className="h-full rounded-xl bg-red-500/10 border border-red-500/20 p-6 text-red-400 text-sm overflow-auto">
        Failed to load metrics: {error}
      </div>
    );
  }

  if (!latest || samples.length === 0) {
    return (
      <div className="h-full rounded-xl bg-white dark:bg-slate-800 shadow-sm border border-slate-200 dark:border-slate-700 p-6 animate-pulse">
        <div className="h-4 rounded w-1/3 mb-6 bg-slate-200 dark:bg-slate-700" />
        <div className="h-24 rounded bg-slate-200 dark:bg-slate-700" />
      </div>
    );
  }

  const now = samples[samples.length - 1];
  const host = latest.host;
  const cores = Array.isArray(latest.cpu?.per_core) ? latest.cpu.per_core : [];
  const hasSwap = now.swap !== null;
  const hasDiskIo = now.diskRead !== null;
  const temps = now.temps ? Object.entries(now.temps) : [];

  const hostLine = host
    ? [host.os, host.arch, host.cpu_model, host.cpu_count ? `${host.cpu_count} cores` : null].filter(Boolean).join(' · ')
    : null;

  return (
    <div className="h-full min-h-0 rounded-xl bg-white dark:bg-slate-800 shadow-sm border border-slate-200 dark:border-slate-700 p-4 flex flex-col gap-3 overflow-auto">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            System Metrics
          </h2>
          {host?.hostname && (
            <div className="text-sm font-semibold text-slate-800 dark:text-slate-200 truncate">{host.hostname}</div>
          )}
          {hostLine && <div className="text-xs text-slate-500 dark:text-slate-400">{hostLine}</div>}
          {latest.uptime ? (
            <div className="text-xs text-slate-500 dark:text-slate-400">Uptime {formatUptime(latest.uptime)}</div>
          ) : null}
        </div>
        <div className="flex items-center gap-3">
          {cores.length > 0 && (
            <label className="flex items-center gap-1 text-xs text-slate-600 dark:text-slate-400">
              <input type="checkbox" checked={showCores} onChange={(e) => setShowCores(e.target.checked)} />
              Per-core
            </label>
          )}
          <div className="flex rounded-lg border border-slate-200 dark:border-slate-600 overflow-hidden" role="group" aria-label="Time window">
            {WINDOWS.map((w) => (
              <button
                key={w.label}
                type="button"
                onClick={() => setWindowMs(w.ms)}
                className={`px-2 py-1 text-xs ${
                  windowMs === w.ms
                    ? 'bg-indigo-500 text-white'
                    : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
                }`}
              >
                {w.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {error && <div className="text-xs text-red-400">Latest refresh failed: {error}</div>}

      <ChartPanel
        title="CPU"
        legend={<LegendItem color="var(--chart-cpu)" label="Usage" value={formatPercent(now.cpu)} />}
      >
        <AreaChart samples={samples} windowMs={windowMs} fixedMax={100} formatValue={(v) => `${Math.round(v)}%`}
          series={[{ key: 'cpu', label: 'CPU', color: 'var(--chart-cpu)' }]} />
      </ChartPanel>

      {showCores && cores.length > 0 && (
        <div className="grid grid-cols-2 gap-x-4 gap-y-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 p-3">
          {cores.map((value, i) => (
            <div key={i} className="text-xs">
              <div className="flex justify-between mb-1">
                <span>Core {i}</span>
                <span className="font-semibold">{formatPercent(value)}</span>
              </div>
              <div className="h-2 rounded bg-slate-200 dark:bg-slate-700 overflow-hidden">
                <div className="h-full rounded" style={{ width: `${Math.min(value, 100)}%`, backgroundColor: 'var(--chart-cpu)' }} />
              </div>
            </div>
          ))}
        </div>
      )}

      <ChartPanel
        title="Memory"
        legend={
          <>
            <LegendItem color="var(--chart-mem)" label="RAM" value={`${formatPercent(now.mem)} (${formatBytes(now.memUsed)})`} />
            {hasSwap && <LegendItem color="var(--chart-network)" label="Swap" value={formatPercent(now.swap)} />}
          </>
        }
      >
        <AreaChart samples={samples} windowMs={windowMs} fixedMax={100} formatValue={(v) => `${Math.round(v)}%`}
          series={[
            { key: 'mem', label: 'RAM', color: 'var(--chart-mem)' },
            ...(hasSwap ? [{ key: 'swap', label: 'Swap', color: 'var(--chart-network)' }] : []),
          ]} />
      </ChartPanel>

      <ChartPanel
        title="Network"
        legend={
          <>
            <LegendItem color="var(--chart-network)" label="Up" value={formatRate(now.netUp)} />
            <LegendItem color="var(--chart-cpu)" label="Down" value={formatRate(now.netDown)} />
          </>
        }
      >
        <AreaChart samples={samples} windowMs={windowMs} formatValue={formatRate}
          series={[
            { key: 'netUp', label: 'Up', color: 'var(--chart-network)' },
            { key: 'netDown', label: 'Down', color: 'var(--chart-cpu)' },
          ]} />
      </ChartPanel>

      {hasDiskIo && (
        <ChartPanel
          title="Disk I/O"
          legend={
            <>
              <LegendItem color="var(--chart-disk)" label="Read" value={formatRate(now.diskRead)} />
              <LegendItem color="var(--chart-mem)" label="Write" value={formatRate(now.diskWrite)} />
            </>
          }
        >
          <AreaChart samples={samples} windowMs={windowMs} formatValue={formatRate}
            series={[
              { key: 'diskRead', label: 'Read', color: 'var(--chart-disk)' },
              { key: 'diskWrite', label: 'Write', color: 'var(--chart-mem)' },
            ]} />
        </ChartPanel>
      )}

      <div className="grid grid-cols-[repeat(auto-fit,minmax(120px,1fr))] gap-2">
        <StatTile label="Disk used">{formatPercent(now.disk)}</StatTile>
        {now.load && <StatTile label="Load average">{now.load.map((n) => n.toFixed(2)).join('  ')}</StatTile>}
        {temps.map(([name, value]) => (
          <StatTile key={name} label={`Temp ${name}`}>{value.toFixed(1)} °C</StatTile>
        ))}
      </div>
    </div>
  );
}
