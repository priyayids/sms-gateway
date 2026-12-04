"""Long exports (up to a year of alarm files) run in a background thread; the page polls their progress.

Jobs live in memory only: one process serves the console, and a finished file is fetched once, right away.
"""

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

KEEP_S = 15 * 60  # forget a job (and its file) this long after it finished
MAX_RUNNING = 2  # each holds a year of rows in memory while it runs


class Cancelled(Exception):
    pass


@dataclass
class Job:
    owner: str
    filename: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    state: str = "running"  # running, done, error, cancelled
    percent: float = 0.0
    step: str = "Starting"
    error: str = ""
    data: bytes = b""
    cancel: bool = False
    finished_at: float | None = None

    def report(self, percent: float, step: str) -> None:
        """Called by the work as it goes; stops it when the user pressed Cancel."""
        if self.cancel:
            raise Cancelled
        self.percent, self.step = min(max(percent, 0.0), 100.0), step

    def public(self) -> dict:
        return {"id": self.id, "state": self.state, "percent": round(self.percent, 1), "step": self.step, "error": self.error}


_jobs: dict[str, Job] = {}
_lock = threading.Lock()


def start(owner: str, filename: str, work: Callable[[Job], bytes]) -> Job:
    """Run `work(job)` in a thread; it returns the file's bytes and calls job.report() along the way."""
    _forget_old()
    with _lock:
        if sum(j.state == "running" for j in _jobs.values()) >= MAX_RUNNING:
            raise RuntimeError("Two exports are already running. Wait for one to finish.")
        job = Job(owner, filename)
        _jobs[job.id] = job

    def run() -> None:
        try:
            job.data = work(job)
            job.percent, job.step, job.state = 100.0, "Done", "done"
        except Cancelled:
            job.state, job.step = "cancelled", "Cancelled"
        except Exception as e:  # shown to the user; the console keeps running
            job.state, job.error = "error", f"{type(e).__name__}: {e}"
        finally:
            job.finished_at = time.monotonic()

    threading.Thread(target=run, name=f"export-{job.id[:8]}", daemon=True).start()
    return job


def get(job_id: str, owner: str) -> Job | None:
    job = _jobs.get(job_id)
    return job if job and job.owner == owner else None


def take(job_id: str, owner: str) -> Job | None:
    """The finished job, removed so its file is freed once downloaded."""
    with _lock:
        job = get(job_id, owner)
        if job and job.state == "done":
            return _jobs.pop(job_id)
    return None


def _forget_old() -> None:
    now = time.monotonic()
    with _lock:
        for k in [k for k, j in _jobs.items() if j.finished_at and now - j.finished_at > KEEP_S]:
            del _jobs[k]
