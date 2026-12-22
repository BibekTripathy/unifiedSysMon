"""S4: a request body over 1 MiB is refused before it is read into memory."""
import asyncio
import json

import main

LIMIT = 1024 * 1024  # the planned value, written out so the other tests do not depend on it
CHUNK = 64 * 1024
TOO_LARGE = {"detail": "Request body too large"}


def post_chunks(path, chunk_count, content_length=None):
    """
    Call the app as an ASGI server would, handing out the body one chunk at a time.
    Returns (status, parsed JSON body, number of chunks the app asked for).
    """
    headers = [(b"host", b"testserver"), (b"content-type", b"application/json")]
    if content_length is None:
        headers.append((b"transfer-encoding", b"chunked"))
    else:
        headers.append((b"content-length", str(content_length).encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": ("203.0.113.5", 50000),
        "server": ("testserver", 80),
    }
    read = 0
    sent = []

    async def receive():
        nonlocal read
        if read < chunk_count:
            read += 1
            return {"type": "http.request", "body": b"x" * CHUNK, "more_body": read < chunk_count}
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    asyncio.run(main.app(scope, receive, send))

    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return status, json.loads(body), read


def padded_json(size):
    """A valid netscan request of exactly `size` bytes (JSON allows trailing spaces)."""
    start = b'{"targets": "127.0.0.1"}'
    return start + b" " * (size - len(start))


def post_json(client, content):
    return client.post("/api/netscan", content=content,
                       headers={"Content-Type": "application/json"})


def test_limit_is_one_mebibyte():
    assert main.MAX_BODY_BYTES == LIMIT


def test_large_body_is_refused_without_login(client):
    r = post_json(client, padded_json(LIMIT + 1))

    assert r.status_code == 413
    assert r.json() == TOO_LARGE


def test_large_login_form_is_refused(client):
    r = client.post("/api/login", data={"username": "admin", "password": "x" * (LIMIT + 1)})

    assert r.status_code == 413
    assert r.json() == TOO_LARGE


def test_large_body_is_refused_with_login_too(logged_in_client):
    r = post_json(logged_in_client, padded_json(LIMIT + 1))

    assert r.status_code == 413
    assert r.json() == TOO_LARGE


def test_declared_large_body_is_not_read():
    chunks = 48  # 3 MiB

    status, body, read = post_chunks("/api/netscan", chunks, content_length=chunks * CHUNK)

    assert (status, body) == (413, TOO_LARGE)
    assert read <= LIMIT // CHUNK + 1


def test_body_without_content_length_is_cut_off_at_the_limit():
    status, body, read = post_chunks("/api/netscan", 48)

    assert (status, body) == (413, TOO_LARGE)
    # The chunk that crosses the limit is the last one read.
    assert read <= LIMIT // CHUNK + 1


def test_body_of_exactly_the_limit_is_not_refused(client):
    # Not too large, so it goes on to the login check.
    assert post_json(client, padded_json(LIMIT)).status_code == 401


def test_normal_requests_are_unaffected(logged_in_client):
    assert logged_in_client.get("/api/netscan").status_code == 200


def test_small_body_without_content_length_still_works(logged_in_client):
    pieces = iter([b"username=admin&", b"password=correct-horse-1"])

    r = logged_in_client.post("/api/login", content=pieces,
                              headers={"Content-Type": "application/x-www-form-urlencoded"})

    assert r.status_code == 200
    assert r.json()["access_token"]
