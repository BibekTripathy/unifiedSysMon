//! S15 follow-up: an encoded slash or backslash in the path is refused, because a server
//! or proxy that decodes it would see a different path from the one checked here.

use crate::http_guard::check_target;

fn assert_refused(path: &str) {
    let url = format!("http://host:8000{path}");
    assert!(check_target(&url).is_err(), "should be refused: {url}");
}

fn assert_allowed(path: &str) {
    let url = format!("http://host:8000{path}");
    assert!(check_target(&url).is_ok(), "should be allowed: {url}");
}

#[test]
fn rejects_encoded_slash() {
    assert_refused("/api/info/..%2F..%2Fadmin");
    assert_refused("/api/info/..%2f..%2fadmin");
    assert_refused("/api/info/%2F");
    assert_refused("/api/docker/containers/a%2Fb/logs");
}

#[test]
fn rejects_encoded_backslash() {
    assert_refused("/api/info/..%5C..%5Cadmin");
    assert_refused("/api/info/..%5c..%5cadmin");
    assert_refused("/api/netscan/abc%5C");
}

#[test]
fn allows_encoded_slashes_in_the_query() {
    assert_allowed("/api/processes?q=%2F..%2f");
    assert_allowed("/api/netscan/abc?q=%5C..%5c");
}

#[test]
fn allows_normal_paths() {
    assert_allowed("/api/info");
    assert_allowed("/api/docker/abc/logs");
    assert_allowed("/api/netscan/job%201");
}
