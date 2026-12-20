import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, ArrowDown, ArrowUp, Loader2, Play, Square, TriangleAlert } from 'lucide-react';
import '../index.css';
import TargetSwitcher from '../components/TargetSwitcher';
import { useConnections } from '../hooks/useConnections';
import { netscanAPI, AuthError } from '../services/api';
import { progressPercent, sortResults } from '../services/netscan';
import { noOpenPortsMessage } from '../services/displayText';

const POLL_MS = 1000;
const MAX_POLL_RETRIES = 5; // failed polls in a row before we give up on the job
const MAX_ROWS = 1000; // rendering every probe of a /24 on each poll would freeze the page
const COLUMNS = [
  { key: 'host', label: 'Host' },
  { key: 'port', label: 'Port' },
  { key: 'state', label: 'State' },
  { key: 'latency_ms', label: 'Latency' },
  { key: 'service', label: 'Service' },
  { key: 'banner', label: 'Banner' },
];
const STATE_LABELS = { running: 'Running', completed: 'Completed', cancelled: 'Cancelled', failed: 'Failed' };
const STATE_COLOURS = {
  open: 'text-emerald-600 dark:text-emerald-400',
  closed: 'text-slate-500 dark:text-slate-400',
  filtered: 'text-amber-600 dark:text-amber-400',
  error: 'text-red-600 dark:text-red-400',
};

const inputClass =
  'w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-700 text-sm';

/**
 * Turn an API failure into a message that says what the user can do about it.
 * `starting` is true only for the start call: there a 404 or 405 means an old server
 * (2.2.1 and before answer POST /api/netscan with 405 through their catch-all route).
 * Anywhere else a 404 just means this scan is gone.
 */
function describeError(err, starting = false) {
  if (starting && (err.status === 404 || err.status === 405)) {
    return 'This server does not support network scans. Update the server to a newer version.';
  }
  if (!starting && err.status === 404) {
    return 'This scan no longer exists on the server (it may have restarted or the scan was removed).';
  }
  if (err.status === 403) {
    // The server's detail already says why (link-local, or public targets not allowed).
    return err.message || 'The server refused to scan this target.';
  }
  if (err.status === 429) {
    // The server's detail says which limit was hit (yours or the server's); older servers send a generic one.
    return err.message || 'Too many scans are running. Wait for one to finish or cancel one, then try again.';
  }
  return err.message || 'The request failed.';
}

function NetworkScan() {
  const navigate = useNavigate();
  const { active, signature } = useConnections();

  const [targets, setTargets] = useState('');
  const [portMode, setPortMode] = useState('top100');
  const [customPorts, setCustomPorts] = useState('22,80,443,8000-8100');
  const [concurrency, setConcurrency] = useState(200);
  const [timeoutMs, setTimeoutMs] = useState(800);
  const [banner, setBanner] = useState(false);
  const [showAll, setShowAll] = useState(false);

  const [jobId, setJobId] = useState(null);
  const [job, setJob] = useState(null);
  const [error, setError] = useState('');
  const [warning, setWarning] = useState('');
  const [starting, setStarting] = useState(false);
  const [sort, setSort] = useState({ key: 'host', direction: 'asc' });

  // The poll loop reads the latest "show all" choice without restarting.
  const showAllRef = useRef(showAll);
  useEffect(() => {
    showAllRef.current = showAll;
  }, [showAll]);

  // Switching machines drops the old machine's job: its id means nothing on the new one.
  useEffect(() => {
    setJobId(null);
    setJob(null);
    setError('');
    setWarning('');
  }, [signature]);

  const running = job?.state === 'running' || (jobId !== null && job === null);

  // Poll once a second while the job runs; the cleanup stops it on unmount or a new job.
  useEffect(() => {
    if (!jobId) return undefined;
    let stopped = false;
    let timer = null;

    let failures = 0;

    const poll = async () => {
      try {
        let data = await netscanAPI.get(jobId, false);
        // The full list (up to 65 536 rows) is fetched once, after the scan has ended.
        if (data.state !== 'running' && showAllRef.current) data = await netscanAPI.get(jobId, true);
        if (stopped) return;
        failures = 0;
        setWarning('');
        setJob(data);
        if (data.state === 'running') timer = setTimeout(poll, POLL_MS);
      } catch (err) {
        if (stopped) return;
        if (err instanceof AuthError) {
          navigate('/login');
          return;
        }
        if (err.status === 404) {
          setError(describeError(err));
          setJobId(null);
          return;
        }
        // Network errors and 5xx may be brief: keep the scan and try again with a growing delay.
        failures += 1;
        if (failures > MAX_POLL_RETRIES) {
          setWarning('');
          setError(`Lost contact with the server (${err.message}). The scan may still be running there; the last results are shown.`);
          setJobId(null);
          return;
        }
        setWarning(`Could not refresh the scan (${err.message}). Retrying (${failures} of ${MAX_POLL_RETRIES})…`);
        timer = setTimeout(poll, POLL_MS * 2 ** failures);
      }
    };
    poll();

    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [jobId, navigate]);

  // Ask again straight away when "show all" is toggled on a finished scan.
  useEffect(() => {
    // While running only open results exist; the poll loop fetches the rest once it ends.
    if (!jobId || !job || job.state === 'running') return;
    netscanAPI.get(jobId, showAll).then(setJob).catch((err) => {
      if (err instanceof AuthError) navigate('/login');
      else setError(describeError(err));
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showAll]);

  const start = async (event) => {
    event.preventDefault();
    setError('');
    setWarning('');
    setStarting(true);
    try {
      const created = await netscanAPI.start({
        targets: targets.trim(),
        ports: portMode === 'custom' ? customPorts.trim() : portMode,
        concurrency: Number(concurrency),
        timeout_ms: Number(timeoutMs),
        banner,
      });
      setJob(null);
      setJobId(created.id);
    } catch (err) {
      if (err instanceof AuthError) {
        navigate('/login');
        return;
      }
      setError(describeError(err, true));
    } finally {
      setStarting(false);
    }
  };

  const cancel = useCallback(async () => {
    if (!jobId) return;
    try {
      // The state turns to "cancelled" shortly after; the running poll loop picks that up.
      setJob(await netscanAPI.cancel(jobId));
    } catch (err) {
      if (err instanceof AuthError) {
        navigate('/login');
        return;
      }
      setError(describeError(err));
      if (err.status === 404) setJobId(null);
    }
  }, [jobId, navigate]);

  const toggleSort = (key) =>
    setSort((s) => ({ key, direction: s.key === key && s.direction === 'asc' ? 'desc' : 'asc' }));

  const sorted = sortResults(job?.results ?? [], sort.key, sort.direction);
  const results = sorted.slice(0, MAX_ROWS);

  // Text for an empty table: say how much was checked once a scan has finished.
  let emptyText = 'No results to show.';
  if (running) emptyText = 'No open ports found yet.';
  else if (job?.state === 'completed' && !showAll) emptyText = noOpenPortsMessage(job);
  const percent = progressPercent(job?.progress);
  const counts = job?.counts ?? {};

  return (
    <div className="min-h-screen p-4 md:p-8 bg-[#87CEEB] dark:bg-[#040d1a] text-black dark:text-white">
      <header className="flex items-center justify-between mb-6 bg-slate-100 dark:bg-slate-800 p-4 rounded-xl shadow-sm border border-slate-200 dark:border-slate-700 gap-4">
        <div className="flex items-center gap-4">
          <button
            onClick={() => navigate('/home')}
            className="p-2 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-full transition-colors text-slate-500 dark:text-slate-400"
            title="Back to Home"
          >
            <ArrowLeft size={20} />
          </button>
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-800 dark:text-slate-200">Network Scan</h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">Scans run from {active?.label}</p>
          </div>
        </div>
        <TargetSwitcher />
      </header>

      <div
        role="note"
        className="mb-6 flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200 p-4 text-sm"
      >
        <TriangleAlert size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
        <p>
          <strong>Experimental:</strong> the network scanner is for experimental purposes only. Please use it
          only on your own networks.
        </p>
      </div>

      <form
        onSubmit={start}
        className="bg-white dark:bg-slate-800 p-5 rounded-xl border border-slate-200 dark:border-slate-700 shadow-sm grid gap-4 md:grid-cols-2"
      >
        <label className="md:col-span-2 text-sm font-medium">
          Targets
          <input
            className={`${inputClass} mt-1`}
            value={targets}
            onChange={(e) => setTargets(e.target.value)}
            placeholder="192.168.1.0/24, 10.0.0.5, printer.local"
            required
          />
          <span className="block text-xs font-normal text-slate-500 dark:text-slate-400 mt-1">
            IP addresses, CIDR ranges (up to 256 hosts) or host names, separated by commas or spaces.
          </span>
        </label>

        <label className="text-sm font-medium">
          Ports
          <select className={`${inputClass} mt-1`} value={portMode} onChange={(e) => setPortMode(e.target.value)}>
            <option value="top100">Top 100 ports</option>
            <option value="custom">Custom</option>
          </select>
        </label>

        {portMode === 'custom' ? (
          <label className="text-sm font-medium">
            Custom ports
            <input
              className={`${inputClass} mt-1`}
              value={customPorts}
              onChange={(e) => setCustomPorts(e.target.value)}
              placeholder="22,80,443,8000-8100"
              required
            />
          </label>
        ) : (
          <div />
        )}

        <label className="text-sm font-medium">
          Concurrency (1-500)
          <input
            type="number"
            min={1}
            max={500}
            className={`${inputClass} mt-1`}
            value={concurrency}
            onChange={(e) => setConcurrency(e.target.value)}
          />
        </label>

        <label className="text-sm font-medium">
          Timeout in ms (50-5000)
          <input
            type="number"
            min={50}
            max={5000}
            className={`${inputClass} mt-1`}
            value={timeoutMs}
            onChange={(e) => setTimeoutMs(e.target.value)}
          />
        </label>

        <label className="flex items-center gap-2 text-sm font-medium">
          <input type="checkbox" checked={banner} onChange={(e) => setBanner(e.target.checked)} />
          Grab banners from open ports
        </label>

        <div className="flex items-center gap-3 md:justify-end">
          {running && (
            <button
              type="button"
              onClick={cancel}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-sm font-medium"
            >
              <Square size={16} /> Cancel scan
            </button>
          )}
          <button
            type="submit"
            disabled={starting || running}
            className="flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-sm font-medium"
          >
            {starting ? <Loader2 size={16} className="animate-spin" /> : <Play size={16} />} Start scan
          </button>
        </div>
      </form>

      {error && (
        <div role="alert" className="mt-4 p-4 rounded-lg bg-red-50 dark:bg-red-900/30 border border-red-200 dark:border-red-800 text-sm text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {warning && (
        <div role="status" className="mt-4 p-4 rounded-lg bg-amber-50 dark:bg-amber-900/30 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
          {warning}
        </div>
      )}

      {(job || jobId) && (
        <section className="mt-6 bg-white dark:bg-slate-800 p-5 rounded-xl border border-slate-200 dark:border-slate-700 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2 text-sm">
            <span className="font-medium flex items-center gap-2">
              {running && <Loader2 size={14} className="animate-spin" />}
              {job ? STATE_LABELS[job.state] ?? job.state : 'Starting…'}
              {job?.progress && (
                <span className="text-slate-500 dark:text-slate-400 font-normal">
                  {job.progress.done} of {job.progress.total} probes
                </span>
              )}
            </span>
            <span className="text-slate-600 dark:text-slate-300">
              {['open', 'closed', 'filtered', 'error'].map((name) => `${counts[name] ?? 0} ${name}`).join(' · ')}
            </span>
          </div>
          <div
            className="h-2 rounded-full bg-slate-200 dark:bg-slate-700 overflow-hidden"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
          >
            <div className="h-full bg-indigo-500 transition-all" style={{ width: `${percent}%` }} />
          </div>

          <label className="flex items-center gap-2 text-sm mt-4">
            <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
            Show closed, filtered and error results too
          </label>
          {showAll && running && (
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              Other states appear when the scan ends; only open ports are listed until then.
            </p>
          )}
          {job?.state === 'failed' && job.error && (
            <p role="alert" className="text-sm text-red-600 dark:text-red-400 mt-3">Scan failed: {job.error}</p>
          )}
          {sorted.length > MAX_ROWS && (
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              Showing {MAX_ROWS} of {sorted.length} results.
            </p>
          )}

          <div className="overflow-x-auto mt-3">
            <table className="w-full text-sm text-left">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-700 text-slate-500 dark:text-slate-400">
                  {COLUMNS.map((col) => (
                    <th key={col.key} className="py-2 pr-4">
                      <button type="button" onClick={() => toggleSort(col.key)} className="flex items-center gap-1 font-medium">
                        {col.label}
                        {sort.key === col.key &&
                          (sort.direction === 'asc' ? <ArrowUp size={12} /> : <ArrowDown size={12} />)}
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {results.length === 0 && (
                  <tr>
                    <td colSpan={COLUMNS.length} className="py-4 text-slate-500 dark:text-slate-400">
                      {emptyText}
                    </td>
                  </tr>
                )}
                {results.map((r) => (
                  <tr key={`${r.host}:${r.port}`} className="border-b border-slate-100 dark:border-slate-700/50">
                    <td className="py-1.5 pr-4 font-mono">{r.host}</td>
                    <td className="py-1.5 pr-4 font-mono">{r.port}</td>
                    <td className={`py-1.5 pr-4 ${STATE_COLOURS[r.state] ?? ''}`}>{r.state}</td>
                    <td className="py-1.5 pr-4">{typeof r.latency_ms === 'number' ? `${r.latency_ms.toFixed(1)} ms` : '-'}</td>
                    <td className="py-1.5 pr-4">{r.service ?? '-'}</td>
                    <td className="py-1.5 pr-4 font-mono break-all">{r.banner ?? '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}

export default NetworkScan;
