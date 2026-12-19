"""Проверки NFR-02 (benchmark) и NFR-03 (restart) на временной SQLite."""

import argparse
import json
import math
import os
import platform
import socket
import sqlite3
import statistics
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from app.db.seed import seed_demo_employees
from app.db.session import make_engine, make_session_factory
from app.db.uow import SqlAlchemyUnitOfWorkFactory
from app.domain.maintenance import ITSystem, MaintenanceWindow
from app.domain.task import MaintenanceTask

ROOT = Path(__file__).resolve().parents[1]
TASK_COUNT = 1000
PAGE_SIZE = 50
WARMUP = 10
REQUEST_COUNT = 100
P95_LIMIT_MS = 200
STARTUP_TIMEOUT = 30


def initialize_database(directory: Path, task_count: int = 0) -> dict[str, str]:
    # DATABASE_URL всегда указывает на новый временный файл, а не на рабочую БД.
    url = f"sqlite:///{(directory / 'runtime.db').as_posix()}"
    env = {**os.environ, "DATABASE_URL": url}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        check=True,
        timeout=60,
    )
    engine = make_engine(url)
    try:
        factory = make_session_factory(engine)
        seed_demo_employees(factory)
        if task_count:
            with SqlAlchemyUnitOfWorkFactory(factory).create() as uow:
                repositories = uow.repositories
                system = repositories.systems().add(ITSystem("BENCH", "Benchmark"))
                assert system.id is not None
                window = repositories.windows().add(
                    MaintenanceWindow(
                        system.id,
                        datetime(2026, 12, 19, 10, tzinfo=UTC),
                        datetime(2026, 12, 19, 12, tzinfo=UTC),
                    )
                )
                assert window.id is not None
                for number in range(task_count):
                    repositories.tasks().add(MaintenanceTask(window.id, f"Work {number + 1}"))
                uow.commit()
    finally:
        engine.dispose()
    return env


def request(
    port: int,
    path: str,
    *,
    method: str = "GET",
    payload: dict[str, object] | None = None,
    expected: int = 200,
) -> tuple[dict[str, Any], float]:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    started = time.perf_counter()
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        data = response.read()
        elapsed_ms = (time.perf_counter() - started) * 1000
    finally:
        connection.close()
    if response.status != expected:
        raise RuntimeError(f"{method} {path}: HTTP {response.status}, body={data[:500]!r}")
    return json.loads(data), elapsed_ms


def wait_ready(process: subprocess.Popen[bytes], port: int) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Uvicorn exited with code {process.returncode}")
        try:
            health, _ = request(port, "/health")
            if health == {"status": "ok", "database": "ok"}:
                return
        except (OSError, HTTPException):
            time.sleep(0.1)
    raise RuntimeError("Uvicorn startup timed out")


@contextmanager
def run_server(env: dict[str, str], directory: Path) -> Iterator[tuple[int, int]]:
    # Выбираем свободный локальный порт, не используем общедоступный интерфейс.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.api.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--no-access-log",
    ]
    log_path = directory / "uvicorn.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            wait_ready(process, port)
            yield port, process.pid
        except Exception:
            log.flush()
            print(log_path.read_text(encoding="utf-8", errors="replace"), file=sys.stderr)
            raise
        finally:
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        check=True,
                        capture_output=True,
                        timeout=10,
                    )
                else:
                    process.kill()

            process.wait(timeout=10)


def read_page(port: int, index: int) -> float:
    offset = (index % (TASK_COUNT // PAGE_SIZE)) * PAGE_SIZE
    path = f"/tasks?employee_id=1&limit={PAGE_SIZE}&offset={offset}"
    page, elapsed_ms = request(port, path)
    assert (page["total"], page["limit"], page["offset"]) == (TASK_COUNT, PAGE_SIZE, offset)
    assert len(page["items"]) == PAGE_SIZE
    assert [item["id"] for item in page["items"]] == list(range(offset + 1, offset + PAGE_SIZE + 1))
    return elapsed_ms


def benchmark(directory: Path) -> None:
    env = initialize_database(directory, TASK_COUNT)
    with run_server(env, directory) as (port, _):
        for index in range(WARMUP):
            read_page(port, index)
        measurements = [read_page(port, index) for index in range(REQUEST_COUNT)]
    ordered = sorted(measurements)
    p95 = ordered[math.ceil(0.95 * len(ordered)) - 1]
    print(f"OS: {platform.platform()}")
    print(f"CPU: {platform.processor() or platform.machine()}; logical CPUs: {os.cpu_count()}")
    print(f"Python: {platform.python_version()}; SQLite: {sqlite3.sqlite_version}")
    print("Endpoint: GET /tasks?employee_id=1&limit=50&offset=<page>")
    print(f"Tasks: {TASK_COUNT}; page size: {PAGE_SIZE}; warmup: {WARMUP}")
    print(f"Sequential HTTP requests: {REQUEST_COUNT}; successful: {len(measurements)}")
    print(f"Min: {ordered[0]:.3f} ms; mean: {statistics.mean(measurements):.3f} ms")
    print(f"P95 (nearest rank): {p95:.3f} ms; max: {ordered[-1]:.3f} ms")
    print(f"NFR-02 (p95 <= {P95_LIMIT_MS} ms): {'PASS' if p95 <= P95_LIMIT_MS else 'FAIL'}")
    if p95 > P95_LIMIT_MS:
        raise SystemExit(1)


def create_completed_task(port: int) -> int:
    system, _ = request(
        port,
        "/systems",
        method="POST",
        payload={"employee_id": 1, "code": "ERP", "name": "ERP"},
        expected=201,
    )
    window, _ = request(
        port,
        "/windows",
        method="POST",
        expected=201,
        payload={
            "employee_id": 1,
            "system_id": system["id"],
            "start_at": "2026-12-19T10:00:00Z",
            "end_at": "2026-12-19T12:00:00Z",
        },
    )
    task, _ = request(
        port,
        "/tasks",
        method="POST",
        expected=201,
        payload={"employee_id": 1, "window_id": window["id"], "title": "Restart check"},
    )
    path = f"/tasks/{task['id']}"
    request(
        port,
        f"{path}/assignee",
        method="PUT",
        payload={"employee_id": 1, "engineer_id": 3},
    )
    operations = [
        ("submission", {"employee_id": 1, "at": "2026-12-19T08:00:00Z"}),
        ("approvals", {"employee_id": 2, "at": "2026-12-19T09:00:00Z", "decision": "APPROVED"}),
        ("start", {"employee_id": 3, "at": "2026-12-19T10:30:00Z"}),
        (
            "finish",
            {
                "employee_id": 3,
                "at": "2026-12-19T11:00:00Z",
                "success": True,
                "description": "Completed",
            },
        ),
    ]
    for operation, payload in operations:
        task, _ = request(port, f"{path}/{operation}", method="POST", payload=payload)
    assert task["status"] == "COMPLETED"
    return task["id"]


def snapshot(port: int, task_id: int) -> dict[str, dict[str, Any]]:
    path = f"/tasks/{task_id}"
    return {
        "task": request(port, f"{path}?employee_id=1")[0],
        "approvals": request(port, f"{path}/approvals?employee_id=1")[0],
        "history": request(port, f"{path}/history?employee_id=1")[0],
    }


def restart(directory: Path) -> None:
    env = initialize_database(directory)
    with run_server(env, directory) as (port, first_pid):
        task_id = create_completed_task(port)
        before = snapshot(port, task_id)
        assert before["task"]["status"] == "COMPLETED"
        assert before["approvals"]["total"] == 1
        assert [item["new_status"] for item in before["history"]["items"]] == [
            "PENDING_APPROVAL",
            "APPROVED",
            "IN_PROGRESS",
            "COMPLETED",
        ]
    print(f"Stopped first Uvicorn process (PID {first_pid}) after committed writes.")
    with run_server(env, directory) as (port, second_pid):
        after = snapshot(port, task_id)
    print(f"Started second Uvicorn process (PID {second_pid}) against the same SQLite file.")
    assert after == before, "Persisted task, approvals or status history changed after restart"
    print("Compared: 1 task, 1 approval, 4 status transitions; lost records: 0.")
    print("NFR-03: PASS")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["benchmark", "restart"])
    args = parser.parse_args()
    with TemporaryDirectory(prefix="maintenance-runtime-") as directory:
        if args.mode == "benchmark":
            benchmark(Path(directory))
        else:
            restart(Path(directory))


if __name__ == "__main__":
    main()
