//! S15: the proxy only reaches this app's own endpoint names.

use crate::http_guard::check_target;

const NAMES: [&str; 9] = [
    "info", "login", "logout", "register", "scan", "metrics", "processes", "docker", "netscan",
];

fn assert_refused(path: &str) {
    let url = format!("http://host:8000{path}");
    assert!(check_target(&url).is_err(), "should be refused: {url}");
}

#[test]
fn allows_each_endpoint_name() {
    for name in NAMES {
        let url = format!("http://host:8000/api/{name}");
        assert!(check_target(&url).is_ok(), "should be allowed: {url}");
    }
}

#[test]
fn allows_paths_below_each_endpoint_name() {
    for name in NAMES {
        let url = format!("https://host/api/{name}/abc/def?x=1");
        assert!(check_target(&url).is_ok(), "should be allowed: {url}");
    }
}

#[test]
fn allows_the_paths_the_ui_uses() {
    for path in [
        "/api/processes?limit=50",
        "/api/processes/1234/kill",
        "/api/docker/containers",
        "/api/docker/containers/abc123/control",
        "/api/docker/containers/abc123/logs?tail=100",
        "/api/netscan/job-1?include=all",
    ] {
        let url = format!("http://[::1]:8000{path}");
        assert!(check_target(&url).is_ok(), "should be allowed: {url}");
    }
}

#[test]
fn rejects_other_products_apis() {
    assert_refused("/api/v1/secrets");
    assert_refused("/api/v1");
    assert_refused("/api/admin/settings");
    assert_refused("/api/datasources");
}

#[test]
fn rejects_bare_api() {
    assert_refused("/api/");
    assert_refused("/api/?info");
    assert_refused("/api//info");
}

#[test]
fn rejects_names_that_only_start_like_an_endpoint() {
    assert_refused("/api/information");
    assert_refused("/api/logins");
    assert_refused("/api/scan.json");
    assert_refused("/api/docker-hub/x");
}

#[test]
fn rejects_dot_segments_that_leave_the_endpoint() {
    assert_refused("/api/info/../v1");
    assert_refused("/api/info/%2e%2e/v1");
    assert_refused("/api/netscan/../../v1/secrets");
}

#[test]
fn rejects_encoded_slashes_in_the_name() {
    assert_refused("/api/info%2F..%2Fv1");
}

#[test]
fn still_refuses_bad_schemes_and_credentials() {
    assert!(check_target("file:///api/info").is_err());
    assert!(check_target("ftp://host/api/info").is_err());
    assert!(check_target("http://user:pass@host/api/info").is_err());
}
