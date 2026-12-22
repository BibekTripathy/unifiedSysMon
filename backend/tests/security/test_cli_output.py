"""S9: names taken from other processes cannot inject markup or escape codes into the CLI."""
import importlib
import io
import re

import pytest
from rich.console import Console

import portScanner
from modules import monitor

# Rich's own colour codes; they are removed before looking for escapes that came from data.
COLOUR = re.compile(r"\x1b\[[0-9;]*m")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")

MARKUP_NAME = "[/x]"
ESCAPE_PAYLOADS = [
    "\x1b]0;pwned\x07name",  # set the window title
    "a\x1b[2Jb",             # clear the screen
    "a\x9b2Jb",              # the same with the one-byte C1 introducer
    "a\x7fb",                # DEL
]


def safe_text(value):
    return importlib.import_module("modules.display").safe_text(value)


def port(name="sshd", **extra):
    entry = {
        "protocol": "TCP", "port": 8080, "ip": "127.0.0.1", "scope": "loopback",
        "service_guess": "Web", "process_name": name, "username": "tester",
        "pid": 42, "exe_path": "/bin/x", "status": "running",
    }
    entry.update(extra)
    return entry


@pytest.fixture
def output(monkeypatch):
    """Replaces the CLI console; returns a function giving everything printed."""
    stream = io.StringIO()
    monkeypatch.setattr(portScanner, "console",
                        Console(file=stream, force_terminal=True, width=200))
    return stream.getvalue


def render(renderable):
    stream = io.StringIO()
    Console(file=stream, force_terminal=True, width=200).print(renderable, highlight=False)
    return stream.getvalue()


def assert_no_data_escapes(text):
    rest = COLOUR.sub("", text)
    assert "\x1b" not in rest, repr(rest)
    for bad in ("\x07", "\x9b", "\x7f"):
        assert bad not in rest, repr(rest)


# safe_text

@pytest.mark.parametrize("value", ["[/x]", "[bold]x[/bold]", "[link=http://a.invalid]x[/link]"])
def test_safe_text_escapes_markup(value):
    assert value in COLOUR.sub("", render(safe_text(value)))


def test_safe_text_removes_every_control_character():
    controls = "".join(map(chr, [*range(0x20), 0x7f, *range(0x80, 0xa0)]))
    assert safe_text(f"a{controls}b") == "ab"


def test_safe_text_keeps_ordinary_text():
    assert safe_text("python3 (worker) é") == "python3 (worker) é"


def test_safe_text_turns_any_value_into_text():
    assert safe_text(8080) == "8080"
    assert isinstance(safe_text(None), str)


# render_table

@pytest.mark.parametrize("detailed", [False, True])
def test_render_table_prints_markup_name_literally(output, detailed):
    portScanner.render_table([port(MARKUP_NAME)], detailed=detailed)
    assert MARKUP_NAME in COLOUR.sub("", output())


@pytest.mark.parametrize("detailed", [False, True])
@pytest.mark.parametrize("payload", ESCAPE_PAYLOADS)
def test_render_table_drops_escapes_in_name(output, detailed, payload):
    portScanner.render_table([port(payload)], detailed=detailed)
    assert_no_data_escapes(output())


@pytest.mark.parametrize("field", ["username", "exe_path"])
def test_render_table_drops_escapes_in_other_fields(output, field):
    portScanner.render_table([port(**{field: "\x1b]0;pwned\x07name"})], detailed=True)
    assert_no_data_escapes(output())


@pytest.mark.parametrize("detailed", [False, True])
def test_render_table_still_shows_ordinary_values(output, detailed):
    portScanner.render_table([port("sshd")], detailed=detailed)
    text = COLOUR.sub("", output())
    for value in ("sshd", "8080", "127.0.0.1", "loopback", "tester"):
        assert value in text


# print_diff_report

def changed(old, new):
    return {"protocol": "TCP", "ip": "127.0.0.1", "port": 8080,
            "old_process": old, "new_process": new}


@pytest.mark.parametrize("report", [
    ([port(MARKUP_NAME)], [], []),
    ([], [port(MARKUP_NAME)], []),
    ([], [], [changed(MARKUP_NAME, "new")]),
    ([], [], [changed("old", MARKUP_NAME)]),
], ids=["added", "removed", "changed-old", "changed-new"])
def test_diff_report_prints_markup_name_literally(output, report):
    portScanner.print_diff_report(*report)
    assert MARKUP_NAME in COLOUR.sub("", output())


@pytest.mark.parametrize("payload", ESCAPE_PAYLOADS)
def test_diff_report_drops_escapes(output, payload):
    portScanner.print_diff_report([port(payload)], [port(payload)], [changed(payload, payload)])
    assert_no_data_escapes(output())


# monitor

def test_monitor_table_prints_markup_name_literally():
    assert MARKUP_NAME in COLOUR.sub("", render(monitor.generate_table([port(MARKUP_NAME)])))


@pytest.mark.parametrize("payload", ESCAPE_PAYLOADS)
def test_monitor_table_drops_escapes(payload):
    assert_no_data_escapes(render(monitor.generate_table([port(payload, username=payload)])))


def test_describe_changes_lines_have_no_control_characters():
    name = "\x1b[2J\x1b]0;t\x07a\r\nb\x9b\x7f"
    lines = monitor.describe_changes([port(name)], [port(name)], [changed(name, name)])
    assert len(lines) == 3
    for line in lines:
        assert not CONTROL.search(line), repr(line)


def test_describe_changes_still_names_the_process():
    lines = monitor.describe_changes([port("sshd")], [], [])
    assert "sshd" in lines[0] and "127.0.0.1:8080/TCP" in lines[0]
