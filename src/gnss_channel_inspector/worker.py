"""Processing in separate worker processes.

The counting is pure Python. Run in a thread of the GUI process, it competes
with the window for Python's global interpreter lock and freezes it, so files
are processed in worker processes instead (several in parallel). Workers
report progress through a queue; results come back through futures.

This module must stay importable without Qt or matplotlib.
"""

from __future__ import annotations

import multiprocessing
import os
from concurrent.futures import Future, ProcessPoolExecutor

from gnss_channel_inspector.observations import process_observation_file
from gnss_channel_inspector.signals import TrackedSignalsCancelled

DONE, FAILED, CANCELED = "Done", "Error", "Canceled"

_queue = None
_cancel = None


def _init_worker(queue, cancelEvent) -> None:
    global _queue, _cancel
    _queue = queue
    _cancel = cancelEvent


def process_file(row: int, path: str):
    """Process one file in a worker. Returns (row, status, result or error)."""
    if _cancel is not None and _cancel.is_set():
        return row, CANCELED, None
    if _queue is not None:
        _queue.put(("started", row, 0))

    def progress(value: int) -> None:
        if _queue is not None:
            _queue.put(("progress", row, value))

    try:
        result = process_observation_file(path, progress, _cancel)
    except TrackedSignalsCancelled:
        return row, CANCELED, None
    except Exception as ex:  # reported in the file list
        return row, FAILED, str(ex) or type(ex).__name__
    return row, DONE, result


def default_worker_count(files: int) -> int:
    """One worker per file, at most (CPU cores - 1) and at most 4, at least 1.

    Each worker keeps one file's result in memory until it is sent back.
    """
    cores = os.cpu_count() or 2
    return max(1, min(files, cores - 1, 4))


class ProcessRunner:
    """Runs jobs in a pool of worker processes (spawned, so it works the same
    on Windows, Linux and macOS)."""

    def __init__(self, jobs: list[tuple[int, str]], workers: int | None = None) -> None:
        context = multiprocessing.get_context("spawn")
        self.queue = context.Queue()
        self.cancelEvent = context.Event()
        self.executor = ProcessPoolExecutor(
            max_workers=workers or default_worker_count(len(jobs)),
            mp_context=context,
            initializer=_init_worker,
            initargs=(self.queue, self.cancelEvent),
        )
        self.futures: dict[int, Future] = {
            row: self.executor.submit(process_file, row, path)
            for row, path in jobs
        }

    def messages(self) -> list[tuple[str, int, int]]:
        """Progress messages received so far (non-blocking)."""
        out = []
        while True:
            try:
                out.append(self.queue.get_nowait())
            except Exception:  # queue.Empty, or closed
                return out

    def finished(self) -> list[tuple[int, str, object]]:
        """(row, status, payload) of jobs that finished since the last call."""
        out = []
        for row, future in list(self.futures.items()):
            if not future.done():
                continue
            del self.futures[row]
            if future.cancelled():
                out.append((row, CANCELED, None))
                continue
            try:
                out.append(future.result())
            except Exception as ex:  # e.g. a worker process died
                out.append((row, FAILED, str(ex) or type(ex).__name__))
        return out

    @property
    def running(self) -> bool:
        return bool(self.futures)

    def cancel(self) -> None:
        self.cancelEvent.set()
        for future in self.futures.values():
            future.cancel()

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
        try:
            self.queue.close()
        except Exception:
            pass
