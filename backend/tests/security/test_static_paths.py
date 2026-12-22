"""S1: the text of a request must never reach a file system call (Windows opens \\\\host\\share)."""
import os

import pytest

from conftest import ASSET_MARKER, INDEX_MARKER

SUSPICIOUS = ("evil", "win.ini")


@pytest.fixture
def seen_paths(monkeypatch):
    """
    Records every path given to realpath, isfile and stat, then calls the original.
    Suspicious paths are recorded but not passed on, so that a failing run on Windows
    never really connects to a host called "evil".
    """
    seen = []

    def spy(original, stand_in):
        def wrapper(path, *args, **kwargs):
            text = str(path)
            seen.append(text)
            if any(word in text for word in SUSPICIOUS):
                return stand_in(path)
            return original(path, *args, **kwargs)

        return wrapper

    def not_found(path):
        raise FileNotFoundError(path)

    monkeypatch.setattr(os.path, "realpath", spy(os.path.realpath, lambda path: path))
    monkeypatch.setattr(os.path, "isfile", spy(os.path.isfile, lambda path: False))
    monkeypatch.setattr(os, "stat", spy(os.stat, not_found))
    return seen


@pytest.mark.parametrize(
    "url",
    [
        "/%5C%5Cevil%5Cshare%5Ca",   # \\evil\share\a
        "/%2F%2Fevil/share/a",       # //evil/share/a
        "/C:%5CWindows%5Cwin.ini",   # C:\Windows\win.ini
    ],
)
def test_request_text_never_reaches_the_file_system(client, seen_paths, url):
    response = client.get(url)

    assert response.status_code == 200
    assert INDEX_MARKER in response.text
    touched = [path for path in seen_paths if any(word in path for word in SUSPICIOUS)]
    assert touched == []


@pytest.mark.parametrize(
    "url, marker",
    [
        ("/", INDEX_MARKER),
        ("/index.html", INDEX_MARKER),
        ("/favicon.txt", "FAVICON-IN-DIST"),
        ("/assets/app.js", ASSET_MARKER),
    ],
)
def test_built_files_are_still_served(client, url, marker):
    response = client.get(url)

    assert response.status_code == 200
    assert marker in response.text
