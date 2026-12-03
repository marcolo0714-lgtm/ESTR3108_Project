from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, value):
    """Atomic checkpoints: interruption never leaves a half-written JSON file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    payload = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    # OneDrive/antivirus can briefly lock either checkpoint during replacement.
    for attempt in range(8):
        try:
            temp.write_text(payload, encoding="utf-8")
            os.replace(temp, path)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(.25 * (attempt + 1))


def config(path="experiment.json"):
    result = read(ROOT / path)
    if not 0 < result["budget_usd"] <= 4:
        raise ValueError("Experiment spending cap must be between $0 and $4; $1 remains reserved.")
    if result["implementation"] not in ("compact_paper_inspired", "upstream_modified"):
        raise ValueError("Unknown experiment implementation")
    return result
