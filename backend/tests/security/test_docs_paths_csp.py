"""S13 follow-up: only /docs and /redoc themselves go without a Content-Security-Policy."""
import pytest

from conftest import INDEX_MARKER


@pytest.mark.parametrize("path", ["/docs", "/redoc"])
def test_documentation_pages_have_no_csp(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "content-security-policy" not in r.headers


@pytest.mark.parametrize("path", ["/docsx", "/docs/x", "/redoc/x", "/redocx"])
def test_paths_that_only_start_like_documentation_have_the_csp(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert INDEX_MARKER in r.text  # this is the app's page, not the documentation
    policy = client.get("/").headers["content-security-policy"]
    assert r.headers.get("content-security-policy") == policy
