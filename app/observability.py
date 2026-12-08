"""Phase 7: one JSON line per run, with personal details masked."""

import json
from datetime import datetime

from . import config
from .guardrails import mask_pii


def log_run(**record) -> None:
    record = {"time": datetime.now().isoformat(timespec="seconds"), **record}
    line = mask_pii(json.dumps(record, ensure_ascii=False, default=str))
    try:
        config.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with config.LOG_FILE.open("a", encoding="utf-8") as file:
            file.write(line + "\n")
    except OSError:
        pass  # logging must never break a chat
