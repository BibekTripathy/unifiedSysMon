/**
 * The browser's localStorage, or null when the browser blocks it. Merely touching
 * window.localStorage throws in some privacy modes, so every caller goes through here.
 */
export function safeStorage() {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}
