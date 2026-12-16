/**
 * Turn the `detail` field of an API error into text a person can read.
 *
 * FastAPI sends a plain string for our own errors, but a list of
 * `{loc, msg}` objects for validation errors. Showing that list directly
 * gives "[object Object]", so each item becomes "<field>: <message>".
 *
 * @param {unknown} detail  the `detail` value from the response body
 * @param {string} fallback text to use when detail is empty or an unknown shape
 * @returns {string}
 */
export function formatErrorDetail(detail, fallback) {
  if (typeof detail === 'string' && detail) return detail;

  if (Array.isArray(detail)) {
    const parts = detail
      .filter((item) => item && typeof item.msg === 'string')
      .map((item) => {
        // The last element of loc is the field name; earlier ones are "body"/"query".
        const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : undefined;
        return field === undefined ? item.msg : `${field}: ${item.msg}`;
      });
    return parts.length ? parts.join('; ') : fallback;
  }

  if (detail && typeof detail === 'object' && typeof detail.msg === 'string') return detail.msg;

  return fallback;
}
