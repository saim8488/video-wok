"""A small local HTTP server for collecting human ratings.

The server deliberately loads only ``tasks.json`` (rater-visible fields) and the
ratings JSONL file. It never opens the record pickle, the private task index or
reward scores, so hidden data cannot leak through an API response.

It binds to 127.0.0.1 by default. This is a supervised local tool, not an
internet-facing service: there is no authentication and no transport security.

Usage:
    python -m rater_app.server --tasks data/ratings/tasks.json \
        --ratings data/ratings/ratings.jsonl
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import math
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from rater_app.storage import (
    DuplicateRatingError,
    Rating,
    RatingError,
    RatingStore,
    validate_rater_id,
)

MAX_BODY = 64 * 1024

TASK_KEYS = {"task_id", "storyboard_text", "beat_strength", "target_duration",
             "candidates", "proposal"}
CANDIDATE_KEYS = {"index", "caption", "duration", "motion_bucket"}
PROPOSAL_KEYS = {"clip", "start"}


class ServerError(RuntimeError):
    pass


def _reject_extra_keys(obj: dict, allowed: set[str], where: str) -> None:
    extra = sorted(set(obj) - allowed)
    if extra:
        raise ServerError(
            f"{where} contains unexpected key(s) {extra}; tasks.json must contain only "
            "rater-visible fields"
        )


def load_public_tasks(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        raise ServerError(f"tasks file not found: {p}; run python -m rater_app.tasks first")
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ServerError(f"tasks file is not valid JSON: {p}: {e}") from e
    tasks = doc.get("tasks") if isinstance(doc, dict) else None
    if not isinstance(tasks, list) or not tasks:
        raise ServerError(f"tasks file has no non-empty 'tasks' list: {p}")
    seen: set[str] = set()
    for i, task in enumerate(tasks):
        if not isinstance(task, dict) or not isinstance(task.get("task_id"), str):
            raise ServerError(f"tasks[{i}] is not an object with a string task_id")
        _reject_extra_keys(task, TASK_KEYS, f"tasks[{i}]")
        candidates = task.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise ServerError(f"tasks[{i}] has no candidates")
        candidate_indexes: set[int] = set()
        for j, candidate in enumerate(candidates):
            if not isinstance(candidate, dict):
                raise ServerError(f"tasks[{i}].candidates[{j}] is not an object")
            _reject_extra_keys(candidate, CANDIDATE_KEYS, f"tasks[{i}].candidates[{j}]")
            index = candidate.get("index")
            if isinstance(index, bool) or not isinstance(index, int) or index < 0:
                raise ServerError(f"tasks[{i}].candidates[{j}].index is not a valid index")
            candidate_indexes.add(index)
        proposal = task.get("proposal")
        if not isinstance(proposal, dict):
            raise ServerError(f"tasks[{i}].proposal is not an object")
        _reject_extra_keys(proposal, PROPOSAL_KEYS, f"tasks[{i}].proposal")
        clip = proposal.get("clip")
        start = proposal.get("start")
        if clip not in candidate_indexes:
            raise ServerError(f"tasks[{i}].proposal.clip is not a candidate index")
        if (
            isinstance(start, bool)
            or not isinstance(start, (int, float))
            or not math.isfinite(float(start))
            or float(start) < 0
        ):
            raise ServerError(f"tasks[{i}].proposal.start is not a non-negative number")
        if task["task_id"] in seen:
            raise ServerError(f"duplicate task_id: {task['task_id']!r}")
        seen.add(task["task_id"])
    return tasks


def _is_loopback(host: str) -> bool:
    if host in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _make_handler(tasks: list[dict], store: RatingStore, static_file: Path):
    tasks_by_id = {t["task_id"]: t for t in tasks}

    class Handler(BaseHTTPRequestHandler):
        server_version = "video-wok-rater/1.0"

        def _send_json(self, obj: object, status: int = 200) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_error_json(self, status: int, message: str) -> None:
            self._send_json({"ok": False, "error": message}, status)

        def _read_body(self) -> dict:
            raw_length = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_length)
            except ValueError as e:
                raise ValueError("invalid Content-Length") from e
            if length <= 0:
                raise ValueError("request body is empty")
            if length > MAX_BODY:
                raise ValueError(f"request body is larger than {MAX_BODY} bytes")
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as e:
                raise ValueError(f"request body is not valid JSON: {e.msg}") from e
            if not isinstance(data, dict):
                raise ValueError("request body must be a JSON object")
            return data

        def do_GET(self) -> None:  # noqa: N802 (BaseHTTPRequestHandler API)
            parsed = urlparse(self.path)
            path = parsed.path
            if path in {"/", "/index.html"}:
                if not static_file.exists():
                    self._send_error_json(500, f"UI file is missing: {static_file}")
                    return
                body = static_file.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/health":
                self._send_json({"ok": True, "tasks": len(tasks), "ratings": len(store.all())})
                return
            if path == "/api/tasks":
                self._send_json({"ok": True, "tasks": tasks})
                return
            if path == "/api/ratings":
                query = parse_qs(parsed.query)
                values = query.get("rater_id", [])
                if not values:
                    self._send_error_json(400, "rater_id query parameter is required")
                    return
                try:
                    rater_id = validate_rater_id(values[0])
                except RatingError as e:
                    self._send_error_json(400, str(e))
                    return
                self._send_json({
                    "ok": True,
                    "rater_id": rater_id,
                    "ratings": [r.to_dict() for r in store.for_rater(rater_id)],
                })
                return
            if path == "/api/export.csv":
                body = store.csv_text().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header(
                    "Content-Disposition", 'attachment; filename="ratings.csv"'
                )
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            self._send_error_json(404, f"not found: {path}")

        def do_POST(self) -> None:  # noqa: N802 (BaseHTTPRequestHandler API)
            parsed = urlparse(self.path)
            if parsed.path != "/api/ratings":
                self._send_error_json(404, f"not found: {parsed.path}")
                return
            try:
                data = self._read_body()
            except ValueError as e:
                self._send_error_json(400, str(e))
                return

            task_id = data.get("task_id")
            if not isinstance(task_id, str) or task_id not in tasks_by_id:
                self._send_error_json(400, "unknown task_id")
                return
            try:
                rating = Rating.create(
                    task_id=task_id,
                    rater_id=data.get("rater_id"),
                    rating=data.get("rating"),
                    comment=data.get("comment", ""),
                )
            except RatingError as e:
                self._send_error_json(400, str(e))
                return

            try:
                saved = store.add(rating)
            except DuplicateRatingError as e:
                self._send_error_json(409, str(e))
                return
            except RatingError as e:
                self._send_error_json(400, str(e))
                return
            self._send_json({"ok": True, "rating": saved.to_dict()}, 201)

        def log_message(self, fmt: str, *args) -> None:
            sys.stderr.write(f"{self.address_string()} - {fmt % args}\n")

    return Handler


def make_server(
    tasks_path: str | Path,
    ratings_path: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    allow_remote: bool = False,
) -> ThreadingHTTPServer:
    if not _is_loopback(host) and not allow_remote:
        raise ServerError(
            f"refusing to bind non-loopback host {host!r}; pass --allow-remote only "
            "for a supervised, trusted network"
        )
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise ServerError(f"port must be 0-65535, got {port!r}")
    tasks = load_public_tasks(tasks_path)
    store = RatingStore(ratings_path)
    static_file = Path(__file__).with_name("static") / "index.html"
    handler = _make_handler(tasks, store, static_file)
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tasks", default="data/ratings/tasks.json")
    ap.add_argument("--ratings", default="data/ratings/ratings.jsonl")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument(
        "--allow-remote",
        action="store_true",
        help="allow a non-loopback bind; only on a trusted supervised network",
    )
    args = ap.parse_args()

    try:
        server = make_server(
            args.tasks,
            args.ratings,
            host=args.host,
            port=args.port,
            allow_remote=args.allow_remote,
        )
    except (ServerError, OSError) as e:
        raise SystemExit(f"error: {e}") from e

    host, port = server.server_address[:2]
    print(f"rating UI: http://{host}:{port}/")
    print(f"tasks: {args.tasks}")
    print(f"ratings: {args.ratings}")
    print("local, supervised use only; do not expose this server to the internet")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
