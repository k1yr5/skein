"""Simple polling watcher: re-index on an interval and print one stats line per cycle."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Callable, Optional, Sequence

from .errors import SkeinError
from .indexer import format_watch_line, index_repo


def watch_repo(
    root: Optional[str | Path] = None,
    *,
    interval: float = 5.0,
    once: bool = False,
    exclude: Optional[Sequence[str]] = None,
    db_path: Optional[str] = None,
    json_output: bool = False,
    emit: Optional[Callable[[str], None]] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Poll the repo forever (or once). Content hashes make unchanged polls cheap."""
    if interval <= 0:
        raise SkeinError("--interval must be greater than zero.")
    emit_fn = emit or (lambda line: print(line, flush=True))
    root_path = Path(root or ".").expanduser().resolve()
    try:
        while True:
            result = index_repo(root_path, exclude=exclude, db_path=db_path)
            if json_output:
                emit_fn(json.dumps(result, ensure_ascii=False))
            else:
                emit_fn(format_watch_line(result))
            if once:
                return 0
            sleep(interval)
    except KeyboardInterrupt:
        if not json_output:
            emit_fn("watch stopped.")
        return 0
