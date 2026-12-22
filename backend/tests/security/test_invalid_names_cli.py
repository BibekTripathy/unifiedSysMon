"""S9 follow-up: a name that is not valid UTF-8 must not stop the CLI from printing."""
import io

import pytest
from rich.console import Console

import portScanner
from modules import display, monitor

BAD = "bad\udcffname"
FIXED = "bad?name"


@pytest.mark.parametrize("function", ["safe_text", "strip_controls"])
def test_bad_characters_become_question_marks(function):
    convert = getattr(display, function)
    assert convert(BAD) == FIXED
    assert convert("a\udcff\udcfe\ud800b") == "a???b"


@pytest.mark.parametrize("function", ["safe_text", "strip_controls"])
def test_ordinary_text_is_unchanged(function):
    assert getattr(display, function)("é 日本 😀 ?") == "é 日本 😀 ?"


class Utf8Output:
    """A console on a stream that, like a real pipe or file, only takes valid UTF-8."""

    def __init__(self):
        self.raw = io.BytesIO()
        self.stream = io.TextIOWrapper(self.raw, encoding="utf-8", errors="strict")
        self.console = Console(file=self.stream, width=200)

    def text(self):
        self.stream.flush()
        return self.raw.getvalue().decode("utf-8")


@pytest.fixture
def output(monkeypatch):
    out = Utf8Output()
    monkeypatch.setattr(portScanner, "console", out.console)
    return out


def port(**fields):
    entry = {
        "protocol": "TCP", "port": 8080, "ip": "127.0.0.1", "scope": "loopback",
        "service_guess": "Web", "process_name": "sshd", "username": "tester",
        "pid": 42, "exe_path": "/bin/x", "status": "running",
    }
    entry.update(fields)
    return entry


@pytest.mark.parametrize("field, detailed", [
    ("process_name", False), ("process_name", True), ("username", False), ("exe_path", True),
])
def test_render_table(output, field, detailed):
    portScanner.render_table([port(**{field: BAD})], detailed=detailed)
    assert FIXED in output.text()


def changed(old, new):
    return {"protocol": "TCP", "ip": "127.0.0.1", "port": 8080,
            "old_process": old, "new_process": new}


@pytest.mark.parametrize("report", [
    ([port(process_name=BAD)], [], []),
    ([], [port(process_name=BAD)], []),
    ([], [], [changed(BAD, "new")]),
    ([], [], [changed("old", BAD)]),
], ids=["added", "removed", "changed-old", "changed-new"])
def test_print_diff_report(output, report):
    portScanner.print_diff_report(*report)
    assert FIXED in output.text()


@pytest.mark.parametrize("field", ["process_name", "username"])
def test_monitor_table(field):
    out = Utf8Output()
    out.console.print(monitor.generate_table([port(**{field: BAD})]))
    assert FIXED in out.text()


def test_ordinary_name_still_prints(output):
    portScanner.render_table([port(process_name="café")])
    assert "café" in output.text()
