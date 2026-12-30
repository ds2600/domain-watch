"""Syslog-style UTC logging with size-based rotation."""
from __future__ import annotations

import logging
import logging.handlers
import os
import time

LOG_FORMAT = "%(asctime)s %(name)s[%(process)d]: %(levelname)s %(message)s"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def setup_logging(log_dir: str, verbose: int = 0, quiet: bool = False) -> logging.Logger:
    logger = logging.getLogger("domain_expiry_watch")
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)
    formatter.converter = time.gmtime  # force UTC regardless of host TZ

    os.makedirs(log_dir, exist_ok=True)
    file_handler = logging.handlers.RotatingFileHandler(
        os.path.join(log_dir, "domain_expiry_watch.log"),
        maxBytes=1 * 1024 * 1024,
        backupCount=5,
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.DEBUG if verbose >= 1 else logging.INFO)
    logger.addHandler(file_handler)

    if not quiet:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.setLevel(logging.DEBUG if verbose >= 2 else logging.INFO)
        logger.addHandler(console_handler)

    return logger
