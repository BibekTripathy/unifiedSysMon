import pytest

from conftest import ASSET_MARKER, INDEX_MARKER, SECRET_MARKER


def test_index_served_at_root(client):
    r = client.get("/")
    assert r.status_code == 200
    assert INDEX_MARKER in r.text


def test_client_side_route_gets_index_shell(client):
    r = client.get("/some/spa/route")
    assert r.status_code == 200
    assert INDEX_MARKER in r.text


def test_file_inside_dist_is_served(client):
    r = client.get("/favicon.txt")
    assert r.status_code == 200
    assert "FAVICON-IN-DIST" in r.text


def test_assets_mount_serves_file(client):
    r = client.get("/assets/app.js")
    assert r.status_code == 200
    assert ASSET_MARKER in r.text


@pytest.mark.parametrize(
    "path",
    [
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/..%2fsecret.txt",
        "/%2e%2e%2fsecret.txt",
        "/%2e%2e/%2e%2e/secret.txt",
        "/foo/..%2f..%2fsecret.txt",
        "/%2e%2e%5csecret.txt",
        "/..%252fsecret.txt",
    ],
)
def test_traversal_never_serves_outside_file(client, path):
    r = client.get(path)
    assert SECRET_MARKER not in r.text
    assert r.status_code == 200
    assert INDEX_MARKER in r.text


def test_unknown_api_path_is_404(client):
    assert client.get("/api/does-not-exist").status_code == 404
