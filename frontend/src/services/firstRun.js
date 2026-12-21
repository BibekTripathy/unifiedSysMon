/**
 * firstRun.js
 *
 * Small pure helpers for the first-run screens (login, boot, desktop errors).
 * Kept free of React so they are easy to test.
 */

// Same minimum as the backend (main.MIN_PASSWORD_LENGTH).
export const MIN_PASSWORD_LENGTH = 8;

// After this long on the boot screen we tell the user it is a slow start, not a hang.
export const SLOW_START_MS = 10000;

export const SETUP_CODE_HINT =
  'The server prints this code in its console and logs when it first starts. ' +
  'Docker: docker logs system-monitor';

// Where the desktop app writes its logs.
export const DESKTOP_LOG_HINT =
  'Linux: ~/.local/share/unifiedSysMon/logs, Windows: %APPDATA%\\unifiedSysMon\\logs';

// Only the desktop's own machine has a token handed over by the shell.
export const hasInjectedToken = (target) =>
  typeof target?.token === 'string' && target.token !== '';

// Fresh servers report registration_open; older ones do not, so they start in login mode.
export function initialLoginMode(info, target) {
  return info?.registration_open === true && !hasInjectedToken(target) ? 'register' : 'login';
}

// registrationOpen is null while we are still asking the server.
export const canOfferRegistration = (registrationOpen, target) =>
  registrationOpen === true && !hasInjectedToken(target);

// The desktop's own machine has no login, so there is nothing to log out of.
export const canLogOut = (target) => !!target && !hasInjectedToken(target);

export function bootMessage(elapsedMs) {
  return elapsedMs < SLOW_START_MS
    ? 'Starting monitor…'
    : 'Still starting. The first launch can take up to a minute.';
}

// Create the account, then log in so the user lands on the app straight away.
export async function registerAndLogIn(api, targetUrl, { username, password, setupCode }) {
  await api.login(targetUrl, username, password, { register: true, setupCode });
  try {
    return await api.login(targetUrl, username, password, { register: false });
  } catch (err) {
    // The account exists now, so the page should send the user to the login form.
    const failure = new Error(err.message);
    failure.accountCreated = true;
    throw failure;
  }
}
