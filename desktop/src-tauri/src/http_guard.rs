//! Checks applied to every request the UI asks `http_request` to make.
//!
//! Users add their own servers by IP or hostname, so we cannot allowlist hosts.
//! Instead we check the *shape* of the request: it must look like a call to the
//! unifiedSysMon API (`/api/...` over http or https), with a known method.

/// Largest response body we will read. The API only returns JSON (process lists,
/// metrics, scan results), which is a few hundred KiB at most, so 10 MiB is generous
/// while still stopping a hostile server from filling memory.
pub const MAX_RESPONSE_BYTES: usize = 10 * 1024 * 1024;

/// Parse the URL and make sure it is an http(s) call to a `/api/` path.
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
    if !parsed.path().starts_with("/api/") {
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
