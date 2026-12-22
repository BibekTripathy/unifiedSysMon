// Says whether a password sent to an address can be read on the way there.

// The URL parser has already lower-cased the host and written IP addresses in their
// usual form, so simple comparisons are enough.
// Names ending in .localhost are this computer too (tauri.localhost in the desktop app).
const isLoopback = (host) =>
  /(^|\.)localhost$/.test(host) || host === '[::1]' || /^127\.\d+\.\d+\.\d+$/.test(host);

/** True for plain http to another computer. False for anything that is not a URL. */
export function sendsPasswordInClear(url) {
  try {
    const { protocol, hostname } = new URL(url);
    return protocol === 'http:' && !isLoopback(hostname);
  } catch {
    return false;
  }
}
