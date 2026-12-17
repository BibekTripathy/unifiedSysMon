"""Tests for the timestamped uvicorn log config (utils.logger.uvicorn_log_config)."""
import copy
import logging
import logging.config
import re
import time

import pytest
import uvicorn.config
from uvicorn.logging import AccessFormatter, DefaultFormatter

import utils.logger

DATEFMT = "%Y-%m-%d %H:%M:%S"
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


def _record(msg, args=None, created=1_700_000_000.0, name="uvicorn.access"):
    """Build a LogRecord with a fixed creation time."""
    record = logging.LogRecord(name, logging.INFO, __file__, 1, msg, args, None)
    record.created = created
    return record


def _expected_stamp(record):
    return time.strftime(DATEFMT, time.localtime(record.created))


@pytest.fixture
def restore_uvicorn_loggers():
    """Put the uvicorn loggers back as they were after a test applies the config."""
    saved = {}
    for name in UVICORN_LOGGERS:
        lg = logging.getLogger(name)
        saved[name] = (list(lg.handlers), lg.level, lg.propagate)
    yield
    for name, (handlers, level, propagate) in saved.items():
        lg = logging.getLogger(name)
        lg.handlers = handlers
        lg.setLevel(level)
        lg.propagate = propagate


def test_returns_a_dict():
    """The function returns a plain dict."""
    assert isinstance(utils.logger.uvicorn_log_config(), dict)


def test_formatter_fmt_starts_with_asctime_and_keeps_uvicorn_fields():
    """Both formatters put %(asctime)s first and keep uvicorn's original fields."""
    formatters = utils.logger.uvicorn_log_config()["formatters"]
    assert formatters["default"]["fmt"] == "%(asctime)s %(levelprefix)s %(message)s"
    assert formatters["access"]["fmt"] == (
        '%(asctime)s %(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s'
    )


def test_formatters_use_the_date_format():
    """Both formatters use the Y-m-d H:M:S date format."""
    formatters = utils.logger.uvicorn_log_config()["formatters"]
    assert formatters["default"]["datefmt"] == DATEFMT
    assert formatters["access"]["datefmt"] == DATEFMT


def test_keeps_uvicorn_loggers_and_handlers():
    """The same loggers and handlers as uvicorn's default config are present."""
    config = utils.logger.uvicorn_log_config()
    default = uvicorn.config.LOGGING_CONFIG
    for name in UVICORN_LOGGERS:
        assert name in config["loggers"]
        assert config["loggers"][name] == default["loggers"][name]
    for name in ("default", "access"):
        assert config["handlers"][name] == default["handlers"][name]
    assert config["version"] == default["version"]


def test_each_call_returns_an_independent_dict():
    """Mutating one result does not affect the next call."""
    first = utils.logger.uvicorn_log_config()
    expected = copy.deepcopy(first)
    first["formatters"]["default"]["fmt"] = "changed"
    first["formatters"].pop("access")
    first["loggers"]["uvicorn"]["level"] = "DEBUG"
    assert utils.logger.uvicorn_log_config() == expected


def test_does_not_change_uvicorn_logging_config():
    """Calling and mutating the result leaves uvicorn.config.LOGGING_CONFIG alone."""
    before = copy.deepcopy(uvicorn.config.LOGGING_CONFIG)
    config = utils.logger.uvicorn_log_config()
    config["formatters"]["default"]["fmt"] = "changed"
    config["handlers"]["access"]["stream"] = "changed"
    assert uvicorn.config.LOGGING_CONFIG == before


def test_access_line_starts_with_timestamp():
    """An access log line shows the timestamp, then uvicorn's usual line."""
    access = utils.logger.uvicorn_log_config()["formatters"]["access"]
    formatter = AccessFormatter(fmt=access["fmt"], datefmt=access["datefmt"], use_colors=False)
    record = _record("%s - '%s %s HTTP/%s' %d",
                     ("127.0.0.1:58004", "GET", "/api/info", "1.1", 200))
    line = formatter.format(record)
    assert re.match(
        r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} INFO: +127\.0\.0\.1:58004 - "GET /api/info HTTP/1\.1" 200',
        line,
    )
    assert line.startswith(_expected_stamp(record) + " ")


def test_default_line_starts_with_timestamp():
    """A plain message line shows the timestamp, then the level prefix and message."""
    default = utils.logger.uvicorn_log_config()["formatters"]["default"]
    formatter = DefaultFormatter(fmt=default["fmt"], datefmt=default["datefmt"], use_colors=False)
    record = _record("Application startup complete.", name="uvicorn.error")
    line = formatter.format(record)
    assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} INFO: +Application startup complete\.$", line)
    assert line.startswith(_expected_stamp(record) + " ")


def test_dict_config_accepts_the_result(restore_uvicorn_loggers):
    """logging.config.dictConfig accepts the config and keeps the uvicorn loggers."""
    logging.config.dictConfig(utils.logger.uvicorn_log_config())
    assert logging.getLogger("uvicorn").handlers
    assert logging.getLogger("uvicorn.access").handlers
    assert logging.getLogger("uvicorn.access").propagate is False
