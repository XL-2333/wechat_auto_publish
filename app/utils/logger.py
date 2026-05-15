from __future__ import annotations

import json
import logging
import re
from typing import Any


SENSITIVE_KEYS = {
    "access_token",
    "app_secret",
    "secret",
    "token",
}


def redact_sensitive(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "***REDACTED***" if key.lower() in SENSITIVE_KEYS else redact_sensitive(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    if isinstance(value, str):
        value = re.sub(r"(access_token=)[^&\s]+", r"\1***REDACTED***", value, flags=re.IGNORECASE)
        value = re.sub(r"(secret=)[^&\s]+", r"\1***REDACTED***", value, flags=re.IGNORECASE)
    return value


def safe_json_summary(value: Any, max_length: int = 4000) -> str:
    redacted = redact_sensitive(value)
    try:
        summary = json.dumps(redacted, ensure_ascii=False, default=str)
    except TypeError:
        summary = str(redacted)
    if len(summary) > max_length:
        return summary[: max_length - 3] + "..."
    return summary


class SensitiveDataFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_sensitive(str(record.msg))
        if record.args:
            record.args = tuple(redact_sensitive(arg) for arg in record.args)
        return True


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    logging.getLogger().addFilter(SensitiveDataFilter())
