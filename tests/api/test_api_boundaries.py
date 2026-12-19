"""Проверки жизненного цикла приложения и граничных входных данных."""

from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import inspect


def test_lifespan_disposes_engine(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = app.state.engine
    dispose = Mock(wraps=engine.dispose)
    monkeypatch.setattr(engine, "dispose", dispose)

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        dispose.assert_not_called()

    dispose.assert_called_once_with()


@pytest.mark.parametrize(
    "moment",
    ["0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"],
)
def test_timestamp_must_fit_utc_range(client: TestClient, moment: str) -> None:
    response = client.post("/systems", json={"employee_id": 1, "code": "ERP", "name": "ERP"})
    assert response.status_code == 201
    system_id = response.json()["id"]

    response = client.post(
        "/windows",
        json={
            "employee_id": 1,
            "system_id": system_id,
            "start_at": moment,
            "end_at": "2026-12-19T12:00:00Z",
        },
    )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert client.get("/windows").json()["total"] == 0


def test_template_notes_removed(app: FastAPI, client: TestClient) -> None:
    assert "notes" not in inspect(app.state.engine).get_table_names()
    assert client.get("/notes").status_code == 404
    assert "/notes" not in client.get("/openapi.json").json()["paths"]


def test_unknown_references_return_404(client: TestClient) -> None:
    window = {
        "employee_id": 1,
        "system_id": 999,
        "start_at": "2026-12-19T10:00:00Z",
        "end_at": "2026-12-19T12:00:00Z",
    }
    missing_system = client.post("/windows", json=window)
    assert missing_system.status_code == 404
    assert missing_system.headers["content-type"].startswith("application/problem+json")

    task = {"employee_id": 1, "window_id": 999, "title": "Работа"}
    missing_window = client.post("/tasks", json=task)
    assert missing_window.status_code == 404
    assert missing_window.headers["content-type"].startswith("application/problem+json")

    # Создаём действительные связи, чтобы проверить именно отсутствующего инженера.
    system = client.post("/systems", json={"employee_id": 1, "code": "ERP", "name": "ERP"})
    assert system.status_code == 201
    window["system_id"] = system.json()["id"]
    created_window = client.post("/windows", json=window)
    assert created_window.status_code == 201
    task["window_id"] = created_window.json()["id"]
    created_task = client.post("/tasks", json=task)
    assert created_task.status_code == 201
    path = f"/tasks/{created_task.json()['id']}"
    missing_engineer = client.put(f"{path}/assignee", json={"employee_id": 1, "engineer_id": 999})
    assert missing_engineer.status_code == 404
    assert missing_engineer.headers["content-type"].startswith("application/problem+json")
    assert client.get(f"{path}?employee_id=1").json() == created_task.json()
    assert client.get(f"{path}/history?employee_id=1").json()["total"] == 0
