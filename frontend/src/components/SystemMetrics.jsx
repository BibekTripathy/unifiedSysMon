import { useEffect, useState } from 'react';
import AreaChart from './AreaChart';
import ChartTypeSwitch from './charts/ChartTypeSwitch';
import BarsView from './charts/BarsView';
import DonutsView from './charts/DonutsView';
import CoreHeatmap from './charts/CoreHeatmap';
import { formatBytes, formatPercent, formatRate } from './charts/format';
import { safeStorage } from '../services/storage';
import { CHART_TYPES, loadChartType, saveChartType } from '../services/chartPrefs';

const WINDOWS = [
  { label: '1m', ms: 60 * 1000 },
  { label: '5m', ms: 5 * 60 * 1000 },
  { label: '15m', ms: 15 * 60 * 1000 },
  { label: '1h', ms: 60 * 60 * 1000 },
];

/** Current time, refreshed every few seconds so the chart window keeps sliding. */
function useNow(intervalMs) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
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
    <section className="flex flex-col flex-1 basis-0 min-h-[110px] rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 px-3 py-2">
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
  const [chartType, setChartType] = useState(() => loadChartType(safeStorage()));
  const now = useNow(5000);

  const changeChartType = (type) => {
    setChartType(type);
    saveChartType(safeStorage(), type);
  };

  if (error && !latest) {
    return (
      <div className="h-full rounded-xl bg-red-500/10 border border-red-500/20 p-6 text-red-400 text-sm overflow-auto thin-scroll">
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

  const cur = samples[samples.length - 1];
  const host = latest.host;
  const liveCores = Array.isArray(latest.cpu?.per_core) ? latest.cpu.per_core : [];
  const showWindow = chartType === 'area' || chartType === 'line' || chartType === 'heatmap';
  const showHistory = chartType !== 'bars' && chartType !== 'donuts'; // views with time charts
  const fill = chartType === 'area'; // Line and Heatmap draw plain lines, no shaded area
  const hasSwap = cur.swap !== null;
  const hasDiskIo = cur.diskRead !== null;
  const disks = Array.isArray(latest.disk) ? latest.disk : latest.disk ? [latest.disk] : [];
  const temps = cur.temps ? Object.entries(cur.temps) : [];

  const hostLine = host
    ? [host.os, host.arch, host.cpu_model, host.cpu_count ? `${host.cpu_count} cores` : null].filter(Boolean).join(' · ')
    : null;

  return (
    <div className="h-full min-h-0 rounded-xl bg-white dark:bg-slate-800 shadow-sm border border-slate-200 dark:border-slate-700 p-4 flex flex-col gap-3 overflow-auto thin-scroll">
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
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <ChartTypeSwitch types={CHART_TYPES} value={chartType} onChange={changeChartType} />
        {showWindow && (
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
        )}
      </div>

      {error && <div className="text-xs text-red-400">Latest refresh failed: {error}</div>}

      {chartType === 'bars' && (
        <BarsView cur={cur} cores={liveCores} memory={latest.memory} swap={latest.swap} disks={disks} />
      )}
      {chartType === 'donuts' && (
        <DonutsView cur={cur} memory={latest.memory} swap={latest.swap} disks={disks} />
      )}
      {chartType === 'heatmap' && <CoreHeatmap samples={samples} windowMs={windowMs} now={now} />}

      {showHistory && (
        <>
          {chartType !== 'heatmap' && (
            <ChartPanel
              title="CPU"
              legend={<LegendItem color="var(--chart-cpu)" label="Usage" value={formatPercent(cur.cpu)} />}
            >
              <AreaChart samples={samples} windowMs={windowMs} now={now} fixedMax={100} fill={fill} formatValue={(v) => `${Math.round(v)}%`}
                label="CPU" series={[{ key: 'cpu', label: 'CPU', color: 'var(--chart-cpu)' }]} />
            </ChartPanel>
          )}

          <ChartPanel
            title="Memory"
            legend={
              <>
                <LegendItem color="var(--chart-mem)" label="RAM" value={`${formatPercent(cur.mem)} (${formatBytes(cur.memUsed)})`} />
                {hasSwap && <LegendItem color="var(--chart-network)" label="Swap" value={formatPercent(cur.swap)} />}
              </>
            }
          >
            <AreaChart samples={samples} windowMs={windowMs} now={now} fixedMax={100} fill={fill} formatValue={(v) => `${Math.round(v)}%`} label="Memory"
              series={[
                { key: 'mem', label: 'RAM', color: 'var(--chart-mem)' },
                ...(hasSwap ? [{ key: 'swap', label: 'Swap', color: 'var(--chart-network)' }] : []),
              ]} />
          </ChartPanel>

          <ChartPanel
            title="Network"
            legend={
              <>
                <LegendItem color="var(--chart-network)" label="Up" value={formatRate(cur.netUp ?? 0)} />
                <LegendItem color="var(--chart-cpu)" label="Down" value={formatRate(cur.netDown ?? 0)} />
              </>
            }
          >
            <AreaChart samples={samples} windowMs={windowMs} now={now} bytes fill={fill} formatValue={formatRate} label="Network"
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
                  <LegendItem color="var(--chart-disk)" label="Read" value={formatRate(cur.diskRead ?? 0)} />
                  <LegendItem color="var(--chart-mem)" label="Write" value={formatRate(cur.diskWrite ?? 0)} />
                </>
              }
            >
              <AreaChart samples={samples} windowMs={windowMs} now={now} bytes fill={fill} formatValue={formatRate} label="Disk I/O"
                series={[
                  { key: 'diskRead', label: 'Read', color: 'var(--chart-disk)' },
                  { key: 'diskWrite', label: 'Write', color: 'var(--chart-mem)' },
                ]} />
            </ChartPanel>
          )}
        </>
      )}

      <div className="grid grid-cols-[repeat(auto-fit,minmax(130px,1fr))] gap-2 shrink-0">
        {latest.memory?.total ? (
          <StatTile label="Memory">{formatBytes(latest.memory.used)} / {formatBytes(latest.memory.total)}</StatTile>
        ) : null}
        {latest.swap?.total ? (
          <StatTile label="Swap">{formatBytes(latest.swap.used)} / {formatBytes(latest.swap.total)}</StatTile>
        ) : null}
        {cur.load && <StatTile label="Load average">{cur.load.map((n) => n.toFixed(2)).join('  ')}</StatTile>}
        {temps.map(([name, value]) => (
          <StatTile key={name} label={`Temp ${name}`}>{value.toFixed(1)} °C</StatTile>
        ))}
        {latest.network && (
          <>
            <StatTile label="Sent">{formatBytes(latest.network.bytes_sent)}</StatTile>
            <StatTile label="Received">{formatBytes(latest.network.bytes_recv)}</StatTile>
            <StatTile label="Packets sent">{latest.network.packets_sent ?? 0}</StatTile>
            <StatTile label="Packets received">{latest.network.packets_recv ?? 0}</StatTile>
          </>
        )}
      </div>

      {showHistory && disks.length > 0 && (
        <div className="shrink-0 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 p-3 space-y-2">
          <div className="text-xs text-slate-500 dark:text-slate-400">Disks</div>
          {disks.map((d, i) => (
            <div key={`${d.mountpoint}-${i}`} className="text-xs">
              <div className="flex justify-between gap-2 mb-1">
                <span className="truncate">{d.mountpoint}</span>
                <span className="font-semibold tabular-nums whitespace-nowrap">
                  {formatBytes(d.used)} / {formatBytes(d.total)} ({formatPercent(d.percent)})
                </span>
              </div>
              <div className="h-2 rounded bg-slate-200 dark:bg-slate-700 overflow-hidden">
                <div className="h-full rounded" style={{ width: `${Number.isFinite(d.percent) ? Math.min(d.percent, 100) : 0}%`, backgroundColor: 'var(--chart-disk)' }} />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
