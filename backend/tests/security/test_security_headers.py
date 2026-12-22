"""S13: security headers on every response, and a CSP on the frontend pages."""
import pytest

import main

ALWAYS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
}
PAGES = ["/", "/servers"]  # the index and a client-side route

# path -> status an anonymous GET gets
RESPONSES = {
    "/": 200,
    "/servers": 200,
    "/assets/app.js": 200,
    "/api/info": 200,
    "/api/metrics": 401,
    "/api/does-not-exist": 404,
}


def assert_common_headers(response):
    for name, value in ALWAYS.items():
        assert response.headers.get(name) == value, name


@pytest.mark.parametrize("path, status", RESPONSES.items())
def test_common_headers(client, path, status):
    r = client.get(path)
    assert r.status_code == status
    assert_common_headers(r)


@pytest.mark.parametrize("path", [p for p in RESPONSES if p.startswith("/api/")])
def test_api_responses_are_not_cached(client, path):
    assert client.get(path).headers.get("cache-control") == "no-store"


def test_an_unexpected_error_has_the_headers_too(client, monkeypatch):
    def broken(db):
        raise RuntimeError("boom")

    monkeypatch.setattr(main, "count_users", broken)
    r = client.get("/api/info")
    assert r.status_code == 500
    assert_common_headers(r)
    assert r.headers.get("cache-control") == "no-store"


def csp(client, path):
    """The page's policy as {directive: [sources]}."""
    header = client.get(path).headers.get("content-security-policy")
    assert header, "no Content-Security-Policy"
    directives = {}
    for part in header.split(";"):
        words = part.split()
        if words:
            name = words[0].lower()
            assert name not in directives, f"{name} given twice"
            directives[name] = words[1:]
    return directives


@pytest.mark.parametrize("path", PAGES)
@pytest.mark.parametrize("directive, sources", [
    ("default-src", ["'self'"]),
    ("script-src", ["'self'"]),
    ("object-src", ["'none'"]),
    ("frame-ancestors", ["'none'"]),
])
def test_csp_strict_directives(client, path, directive, sources):
    assert csp(client, path).get(directive) == sources


@pytest.mark.parametrize("path", PAGES)
def test_csp_lets_the_ui_call_other_servers(client, path):
    connect = csp(client, path).get("connect-src", [])
    assert "http:" in connect and "https:" in connect


@pytest.mark.parametrize("path", PAGES)
def test_csp_allows_google_fonts(client, path):
    policy = csp(client, path)
    assert "https://fonts.googleapis.com" in policy.get("style-src", [])
    assert "https://fonts.gstatic.com" in policy.get("font-src", [])


@pytest.mark.parametrize("path", PAGES)
def test_csp_has_no_unsafe_sources(client, path):
    words = [w for sources in csp(client, path).values() for w in sources]
    assert "'unsafe-inline'" not in words
    assert "'unsafe-eval'" not in words


@pytest.mark.parametrize("path", ["/docs", "/redoc"])
def test_api_docs_have_no_csp(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "content-security-policy" not in r.headers


@pytest.mark.parametrize("path", ["/docs", "/redoc"])
def test_api_docs_have_the_common_headers(client, path):
    assert_common_headers(client.get(path))
