//! Checks applied to every request the UI asks `http_request` to make.
//!
//! Users add their own servers by IP or hostname, so we cannot allowlist hosts.
//! Instead we check the *shape* of the request: it must be a call to one of the
//! unifiedSysMon endpoints (`/api/<name>` over http or https), with a known method.

/// Largest response body we will read. The API only returns JSON (process lists,
/// metrics, scan results), which is a few hundred KiB at most, so 10 MiB is generous
/// while still stopping a hostile server from filling memory.
pub const MAX_RESPONSE_BYTES: usize = 10 * 1024 * 1024;

/// The word after `/api/` in every endpoint of the backend. Other products also serve
/// `/api/...`, so the prefix alone is not enough. A new endpoint must be added here.
const ENDPOINTS: [&str; 9] = [
    "info",
    "login",
    "logout",
    "register",
    "scan",
    "metrics",
    "processes",
    "docker",
    "netscan",
];

/// Parse the URL and make sure it is an http(s) call to one of our endpoints.
pub fn check_target(url: &str) -> Result<reqwest::Url, String> {
    let refuse =
        || "Only http(s) requests to a unifiedSysMon /api/ address are allowed.".to_string();

    let parsed = reqwest::Url::parse(url).map_err(|_| refuse())?;

    if parsed.scheme() != "http" && parsed.scheme() != "https" {
        return Err(refuse());
    }
    if parsed.host_str().is_none() {
        return Err(refuse());
    }
    // `http://user:pass@host/` can hide the real host from a reader; refuse it.
    if !parsed.username().is_empty() || parsed.password().is_some() {
        return Err(refuse());
    }
    // An encoded `/` or `\` is left as it is by the parser, but a server or proxy that
    // decodes it would see a different path from the one checked here.
    let path = parsed.path().to_ascii_lowercase();
    if path.contains("%2f") || path.contains("%5c") {
        return Err(refuse());
    }
    // The parser has already resolved `..` (also written `%2e%2e`), so this is the
    // path that will really be requested.
    let endpoint = parsed
        .path()
        .strip_prefix("/api/")
        .and_then(|rest| rest.split('/').next());
    if !endpoint.is_some_and(|name| ENDPOINTS.contains(&name)) {
        return Err(refuse());
    }
    Ok(parsed)
}

/// The UI only ever uses these three methods.
pub fn check_method(method: &str) -> Result<reqwest::Method, String> {
    match method {
        "GET" => Ok(reqwest::Method::GET),
        "POST" => Ok(reqwest::Method::POST),
        "DELETE" => Ok(reqwest::Method::DELETE),
        _ => Err("Unsupported HTTP method".to_string()),
    }
}
