"""Atomically replace a complete UTF-8 result file."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as target:
            temporary = Path(target.name)
            target.write(text)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_json(path, value):
    write_text(path, json.dumps(value, indent=2, allow_nan=False) + "\n")


def write_jsonl(path, records):
    write_text(path, "".join(json.dumps(record, allow_nan=False) + "\n" for record in records))
