import { useEffect, useState } from 'react';
import { systemAPI, AuthError } from '../services/api';
import { deriveSample, appendSample, isStale } from '../services/metricsHistory';

// History per connection, kept outside React so it survives tab switches and a
// remount of the Stats page. Key: connection signature. Value: { samples, lastRaw, lastT }.
const histories = new Map();

function getHistory(signature) {
  if (!histories.has(signature)) {
    histories.set(signature, { samples: [], lastRaw: null, lastT: null });
  }
  return histories.get(signature);
}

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
        const history = getHistory(signature);
        const t = Date.now();
        // After a long gap a rate would be a meaningless average: start over.
        const prevRaw = isStale(history.lastT, t, pollingInterval) ? null : history.lastRaw;
        const sample = deriveSample(raw, prevRaw, t, history.lastT);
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
    poll();
    const id = pollingInterval ? setInterval(poll, pollingInterval) : null;
    return () => {
      active = false;
      if (id) clearInterval(id);
    };
  }, [signature, pollingInterval]);

  const history = getHistory(signature);
  return { samples: history.samples, latest: history.lastRaw, error, authLost };
}
