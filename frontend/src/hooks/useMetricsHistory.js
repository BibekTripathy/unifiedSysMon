import { useEffect, useState } from 'react';
import { systemAPI, AuthError } from '../services/api';
import { deriveSample, deriveCores, appendSample, isStale, MAX_AGE_MS } from '../services/metricsHistory';

// History per connection, kept outside React so it survives tab switches and a
// remount of the Stats page. Key: connection signature. Value: { samples, lastRaw, lastT }.
const histories = new Map();

// Only the poll creates entries; reading during render must not change the Map.
function ensureHistory(signature) {
  if (!histories.has(signature)) {
    histories.set(signature, { samples: [], lastRaw: null, lastT: null });
  }
  return histories.get(signature);
}

const NO_HISTORY = { samples: [], lastRaw: null, lastT: null };
const RATE_FIELDS = ['netUp', 'netDown', 'diskRead', 'diskWrite'];

/**
 * Polls /api/metrics and builds the chart history for the selected machine.
 * Called from the Stats page so history keeps growing on the other tabs too.
 * @returns {{ samples: object[], latest: object|null, error: string|null, authLost: boolean }}
 */
export function useMetricsHistory(signature, pollingInterval) {
  const [, setVersion] = useState(0); // bumped to re-render after the store changes
  const [error, setError] = useState(null);
  const [authLost, setAuthLost] = useState(false);

  useEffect(() => {
    let active = true;

    const poll = async () => {
      try {
        const raw = await systemAPI.getMetrics();
        if (!active) return;
        const history = ensureHistory(signature);
        const t = Date.now();
        const stale = isStale(history.lastT, t, pollingInterval);
        // Server timestamps on both readings give an exact rate even after a long gap
        // (a hidden tab is polled about once a minute). Without them, a rate across a
        // gap would be a meaningless average, so it is left out (null = gap in the chart).
        const exact = typeof raw.sampled_at === 'number' && typeof history.lastRaw?.sampled_at === 'number';
        const gap = stale && !exact;
        const sample = deriveSample(raw, gap ? null : history.lastRaw, t, history.lastT);
        sample.cores = deriveCores(raw);
        if (gap) for (const field of RATE_FIELDS) sample[field] = null;
        history.samples = appendSample(history.samples, sample);
        history.lastRaw = raw;
        history.lastT = t;
        setError(null);
        setVersion((v) => v + 1);
      } catch (e) {
        if (!active) return;
        if (e instanceof AuthError) setAuthLost(true);
        else setError(e.message);
      }
    };

    setAuthLost(false);
    setError(null);
    poll();
    const id = pollingInterval ? setInterval(poll, pollingInterval) : null;
    return () => {
      active = false;
      if (id) clearInterval(id);
    };
  }, [signature, pollingInterval]);

  const history = histories.get(signature) || NO_HISTORY;
  // Drop samples that aged out while this connection was not being polled.
  const cutoff = Date.now() - MAX_AGE_MS;
  const samples = history.samples.filter((s) => s.t >= cutoff);
  return { samples, latest: history.lastRaw, error, authLost };
}
