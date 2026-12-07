"""Atomically replace a complete UTF-8 result file."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time

# On Windows, os.replace fails with PermissionError while any process (a reader, indexer or antivirus scan) holds the
# destination open. Retry briefly instead of failing a long unattended run; other errors are raised at once.
REPLACE_ATTEMPTS = 20
REPLACE_WAIT_S = 0.05


def replace(source, destination):
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(REPLACE_WAIT_S * (attempt + 1))


def sha(path):
    """SHA-256 of a file."""
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as target:
            temporary = Path(target.name)
            target.write(text)
        replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_json(path, value):
    write_text(path, json.dumps(value, indent=2, allow_nan=False) + "\n")


def write_jsonl(path, records):
    write_text(path, "".join(json.dumps(record, allow_nan=False) + "\n" for record in records))
