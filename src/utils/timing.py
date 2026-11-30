"""Lightweight perf_counter timing diagnostics for backend operations."""

from __future__ import annotations

import sys
import time
from contextlib import contextmanager
from typing import Generator

PERF_LOG_PATH = "perf.log"


@contextmanager
def time_op(operation_name: str) -> Generator[None, None, None]:
    """Measure elapsed milliseconds for a backend operation and print/log timing."""
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        msg = f"[PERF] {operation_name} took {elapsed_ms:.2f} ms"
        print(msg, file=sys.stdout, flush=True)
        try:
            with open(PERF_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(f"{msg}\n")
        except Exception:
            # Safe non-blocking fallback for read-only Workers environments
            pass
