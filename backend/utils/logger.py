import copy
import logging
from logging.handlers import RotatingFileHandler
import sys

import uvicorn.config

import settings

LOG_FILE = settings.LOG_DIR / "unifiedsysmon.log"
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"


def uvicorn_log_config() -> dict:
    """Uvicorn's default log config with a timestamp in front of every line.

    Uvicorn's own lines carry no time, which makes the console hard to read
    after the fact. Returns a new dict on every call; uvicorn's is left alone.
    """
    config = copy.deepcopy(uvicorn.config.LOGGING_CONFIG)
    config["formatters"]["default"]["fmt"] = "%(asctime)s %(levelprefix)s %(message)s"
    config["formatters"]["access"]["fmt"] = (
        '%(asctime)s %(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s'
    )
    for name in ("default", "access"):
        config["formatters"][name]["datefmt"] = TIMESTAMP_FORMAT
    return config


def setup_logger():
    logger = logging.getLogger("PortGuardian")
    logger.setLevel(logging.DEBUG)

    if logger.hasHandlers():
        logger.handlers.clear()

    console_handler = logging.StreamHandler(sys.stdout)
    console_format = logging.Formatter(
        "%(asctime)s %(levelname)s: %(message)s", datefmt=TIMESTAMP_FORMAT
    )
    console_handler.setFormatter(console_format)
    console_handler.setLevel(logging.WARNING)

    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_format = logging.Formatter(
        "%(asctime)s | %(name)s | %(levelname)s | %(message)s",
        datefmt=TIMESTAMP_FORMAT,
    )
    file_handler.setFormatter(file_format)
    file_handler.setLevel(logging.DEBUG)

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)

    return logger


logger = setup_logger()


def test_logger():
    logger.debug("Debug message (only in file)")
    logger.info("Info message")
    logger.warning("Warning message (seen in console)")
    logger.error("Error message")
    try:
        x = 1 / 0
    except Exception as e:
        logger.error(f"Operation failed: {e}", exc_info=True)


if __name__ == "__main__":
    test_logger()

