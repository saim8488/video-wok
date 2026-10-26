"""In-memory per-job progress registry.

Long-running steps report their stage (and a real percentage when one is
knowable — ffmpeg time, Orpheus chunk counts); the frontend polls
GET /api/progress/{job_id} once a second while a request is in flight and
shows the real bar instead of the estimate. Process-local by design: the
backend is a single local process, and progress is ephemeral UI state.
"""
import time

_progress: dict[str, dict] = {}


def report(job_id: str, stage: str, pct: float | None = None, message: str = "") -> None:
    prev = _progress.get(job_id)
    started = prev["started"] if prev and prev["stage"] == stage else time.time()
    _progress[job_id] = {
        "stage":   stage,
        "pct":     None if pct is None else max(0.0, min(100.0, round(pct, 1))),
        "message": message,
        "started": started,
    }


def get(job_id: str) -> dict | None:
    p = _progress.get(job_id)
    if p is None:
        return None
    return {
        "stage":   p["stage"],
        "pct":     p["pct"],
        "message": p["message"],
        "elapsed": round(time.time() - p["started"], 1),
    }


def clear(job_id: str) -> None:
    _progress.pop(job_id, None)
