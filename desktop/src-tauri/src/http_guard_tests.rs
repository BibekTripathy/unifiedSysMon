use crate::http_guard::{check_method, check_target, MAX_RESPONSE_BYTES};

// ---- check_target: allowed URLs ----

#[test]
fn allows_loopback_api_url() {
    let url = check_target("http://127.0.0.1:43123/api/info").unwrap();
    assert_eq!(url.host_str(), Some("127.0.0.1"));
}

#[test]
fn allows_lan_address_with_port() {
    let url = check_target("http://192.168.1.5:8000/api/metrics").unwrap();
    assert_eq!(url.host_str(), Some("192.168.1.5"));
}

#[test]
fn allows_https_hostname_without_port() {
    let url = check_target("https://monitor.example.com/api/login").unwrap();
    assert_eq!(url.host_str(), Some("monitor.example.com"));
}

#[test]
fn allows_ipv6_loopback() {
    let url = check_target("http://[::1]:8000/api/scan").unwrap();
    assert_eq!(url.path(), "/api/scan");
}

#[test]
fn allows_query_string() {
    let url = check_target("http://host:8000/api/processes?limit=50").unwrap();
    assert_eq!(url.query(), Some("limit=50"));
}

#[test]
fn allows_nested_path_with_query() {
    assert!(check_target("http://host:8000/api/netscan/abc?include=all").is_ok());
}

// ---- check_target: rejected URLs ----

#[test]
fn rejects_file_scheme() {
    assert!(check_target("file:///etc/passwd").is_err());
}

#[test]
fn rejects_ftp_scheme() {
    assert!(check_target("ftp://host/api/x").is_err());
}

#[test]
fn rejects_javascript_scheme() {
    assert!(check_target("javascript:alert(1)").is_err());
}

#[test]
fn rejects_root_path() {
    assert!(check_target("http://host:8000/").is_err());
}

#[test]
fn rejects_path_that_only_starts_with_api_letters() {
    assert!(check_target("http://host:8000/apix").is_err());
}

#[test]
fn rejects_api_not_at_start_of_path() {
    assert!(check_target("http://host:8000/other/api/x").is_err());
}

#[test]
fn rejects_username_and_password() {
    assert!(check_target("http://user:pass@host:8000/api/info").is_err());
}

#[test]
fn rejects_username_only() {
    assert!(check_target("http://user@host:8000/api/info").is_err());
}

#[test]
fn rejects_text_that_is_not_a_url() {
    assert!(check_target("not a url").is_err());
}

#[test]
fn rejects_empty_string() {
    assert!(check_target("").is_err());
}

#[test]
fn rejects_relative_url() {
    assert!(check_target("/api/info").is_err());
}

// ---- check_method ----

#[test]
fn allows_get() {
    assert_eq!(check_method("GET").unwrap(), reqwest::Method::GET);
}

#[test]
fn allows_post() {
    assert_eq!(check_method("POST").unwrap(), reqwest::Method::POST);
}

#[test]
fn allows_delete() {
    assert_eq!(check_method("DELETE").unwrap(), reqwest::Method::DELETE);
}

#[test]
fn rejects_put() {
    assert!(check_method("PUT").is_err());
}

#[test]
fn rejects_patch() {
    assert!(check_method("PATCH").is_err());
}

#[test]
fn rejects_trace() {
    assert!(check_method("TRACE").is_err());
}

#[test]
fn rejects_connect() {
    assert!(check_method("CONNECT").is_err());
}

#[test]
fn rejects_lowercase_get() {
    assert!(check_method("get").is_err());
}

#[test]
fn rejects_empty_method() {
    assert!(check_method("").is_err());
}

// ---- MAX_RESPONSE_BYTES ----

#[test]
fn response_limit_is_at_least_one_mebibyte() {
    assert!(MAX_RESPONSE_BYTES >= 1024 * 1024);
}

#[test]
fn response_limit_is_at_most_sixty_four_mebibytes() {
    assert!(MAX_RESPONSE_BYTES <= 64 * 1024 * 1024);
}
