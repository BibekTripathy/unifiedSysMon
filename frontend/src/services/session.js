/**
 * session.js
 *
 * Ending a login. Forgetting the token in the browser is not enough: a copy of it
 * would keep working for up to a week, so the server is told to refuse it too.
 */

import { getTargets, getToken, clearToken } from './connections';
import { hasInjectedToken } from './firstRun';
import { httpJson } from './transport';

export async function signOut(id) {
  const target = getTargets().find((t) => t.id === id);
  // The desktop's own token belongs to the shell; it is not a login to end.
  if (!target || hasInjectedToken(target)) return;
  const token = getToken(id);
  if (!token) return;

  // Forget it first, so signing out works even if the server never answers. Everything
  // above and here runs before the first await, so a caller may remove the target next.
  clearToken(id);
  try {
    await httpJson(`${target.url}/api/logout`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    });
  } catch {
    // Server unreachable: nothing more we can do. Older servers answer 404 or 405,
    // which does not throw.
  }
}
