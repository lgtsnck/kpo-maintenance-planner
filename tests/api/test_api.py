"""Интеграционные тесты HTTP API на временной SQLite-базе."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.seed import seed_demo_employees

COORDINATOR = 1
APPROVER = 2
ENGINEER = 3
OTHER_ENGINEER = 4


def at(hour: int, minute: int = 0) -> str:
    return f"2026-12-19T{hour:02}:{minute:02}:00Z"


def assert_problem(response: Any, code: int) -> None:
    assert response.status_code == code, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    data = response.json()
    assert data["status"] == code
    assert data["type"] == "about:blank"
    assert data["instance"].startswith("/")
    assert data["title"] and data["detail"]


def register_system(client: TestClient) -> int:
    response = client.post(
        "/systems", json={"employee_id": COORDINATOR, "code": " ERP ", "name": " Система ERP "}
    )
    assert response.status_code == 201, response.text
    assert response.json()["code"] == "ERP"
    assert response.json()["name"] == "Система ERP"
    return response.json()["id"]


def plan_window(client: TestClient, system_id: int) -> int:
    response = client.post(
        "/windows",
        json={
            "employee_id": COORDINATOR,
            "system_id": system_id,
            "start_at": at(10),
            "end_at": at(12),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def create_task(client: TestClient, window_id: int, title: str = "Обновление") -> int:
    response = client.post(
        "/tasks", json={"employee_id": COORDINATOR, "window_id": window_id, "title": title}
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "DRAFT"
    return response.json()["id"]


def assign_task(client: TestClient, task_id: int, engineer_id: int = ENGINEER) -> None:
    response = client.put(
        f"/tasks/{task_id}/assignee", json={"employee_id": COORDINATOR, "engineer_id": engineer_id}
    )
    assert response.status_code == 200, response.text
    assert response.json()["engineer_id"] == engineer_id


def command(
    client: TestClient, task_id: int, operation: str, payload: dict[str, object]
) -> dict[str, Any]:
    response = client.post(f"/tasks/{task_id}/{operation}", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_demo_seed_is_idempotent(app: FastAPI) -> None:
    first = seed_demo_employees(app.state.session_factory)
    second = seed_demo_employees(app.state.session_factory)
    assert first == second
    assert [employee.id for employee in first] == [1, 2, 3, 4]


def test_full_task_lifecycle_and_paginated_histories(client: TestClient) -> None:
    window_id = plan_window(client, register_system(client))
    task_id = create_task(client, window_id)
    renamed = client.patch(
        f"/tasks/{task_id}", json={"employee_id": COORDINATOR, "title": " Обновление ERP "}
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Обновление ERP"
    assign_task(client, task_id)
    assert (
        command(client, task_id, "submission", {"employee_id": COORDINATOR, "at": at(8)})["status"]
        == "PENDING_APPROVAL"
    )
    assert (
        command(
            client,
            task_id,
            "approvals",
            {
                "employee_id": APPROVER,
                "decision": "RETURNED",
                "at": at(8, 15),
                "reason": "Уточнить",
            },
        )["status"]
        == "DRAFT"
    )
    command(client, task_id, "submission", {"employee_id": COORDINATOR, "at": at(8, 30)})
    assert (
        command(
            client,
            task_id,
            "approvals",
            {"employee_id": APPROVER, "decision": "APPROVED", "at": at(9)},
        )["status"]
        == "APPROVED"
    )
    assert (
        command(
            client, task_id, "start", {"employee_id": ENGINEER, "at": "2026-12-19T14:30:00+04:00"}
        )["status"]
        == "IN_PROGRESS"
    )
    completed = command(
        client,
        task_id,
        "finish",
        {"employee_id": ENGINEER, "at": at(11), "success": True, "description": " Готово "},
    )
    assert completed["status"] == "COMPLETED"
    assert completed["started_at"] == at(10, 30)
    assert completed["finished_at"] == at(11)
    assert completed["result_description"] == "Готово"
    assert client.get(f"/tasks/{task_id}?employee_id=3").json() == completed
    path = f"/tasks/{task_id}"
    approvals = client.get(f"{path}/approvals?employee_id=1&limit=1&offset=1").json()
    assert (approvals["total"], approvals["limit"], approvals["offset"]) == (2, 1, 1)
    assert [item["decision"] for item in approvals["items"]] == ["APPROVED"]
    history = client.get(f"{path}/history?employee_id=1&limit=50").json()
    assert history["total"] == 6
    assert [item["new_status"] for item in history["items"]] == [
        "PENDING_APPROVAL",
        "DRAFT",
        "PENDING_APPROVAL",
        "APPROVED",
        "IN_PROGRESS",
        "COMPLETED",
    ]
    assert client.get(f"{path}/history?employee_id=1&limit=1&offset=6").json() == {
        "total": 6,
        "limit": 1,
        "offset": 6,
        "items": [],
    }


def test_task_card_and_history_permissions(client: TestClient) -> None:
    task_id = create_task(client, plan_window(client, register_system(client)))
    path = f"/tasks/{task_id}"
    assert client.get(f"{path}?employee_id=1").status_code == 200
    assert client.get(f"{path}?employee_id=2").status_code == 200
    assert_problem(client.get(f"{path}?employee_id=3"), 403)
    assign_task(client, task_id)
    assert client.get(f"{path}?employee_id=3").status_code == 200
    assert_problem(client.get(f"{path}?employee_id=4"), 403)
    assert_problem(client.get(f"{path}/history?employee_id=3"), 403)
    assert_problem(client.get(f"{path}/approvals?employee_id=2"), 403)
    assert_problem(client.get(f"{path}?employee_id=999"), 404)
    assert_problem(client.get("/tasks/999?employee_id=1"), 404)


def test_pagination_filters_engineer_before_count(client: TestClient) -> None:
    window_id = plan_window(client, register_system(client))
    ids = [create_task(client, window_id, f"Работа {number}") for number in range(5)]
    for number, task_id in enumerate(ids):
        assign_task(client, task_id, ENGINEER if number % 2 == 0 else OTHER_ENGINEER)
    page = client.get("/tasks?employee_id=3&limit=1&offset=1").json()
    assert (page["total"], page["limit"], page["offset"]) == (3, 1, 1)
    assert [item["id"] for item in page["items"]] == [ids[2]]
    external = client.get("/external/tasks?limit=2&offset=1").json()
    assert external["total"] == 5
    assert [item["id"] for item in external["items"]] == ids[1:3]
    windows = client.get("/windows?limit=1&offset=0").json()
    assert windows["total"] == 1 and len(windows["items"]) == 1


def test_domain_conflicts_and_no_history_for_rejected_transition(client: TestClient) -> None:
    system_id = register_system(client)
    window_id = plan_window(client, system_id)
    task_id = create_task(client, window_id)
    duplicate = client.post("/systems", json={"employee_id": 1, "code": "ERP", "name": "Дубликат"})
    assert_problem(duplicate, 409)
    overlap = client.post(
        "/windows",
        json={"employee_id": 1, "system_id": system_id, "start_at": at(11), "end_at": at(13)},
    )
    assert_problem(overlap, 409)
    forbidden = client.post("/tasks", json={"employee_id": 3, "window_id": 1, "title": "Нет"})
    assert_problem(forbidden, 403)
    response = client.post(f"/tasks/{task_id}/submission", json={"employee_id": 1, "at": at(8)})
    assert_problem(response, 422)
    assert client.get(f"/tasks/{task_id}/history?employee_id=1").json()["items"] == []
    assign_task(client, task_id)
    response = client.post(f"/tasks/{task_id}/start", json={"employee_id": 3, "at": at(10)})
    assert_problem(response, 409)


@pytest.mark.parametrize("employee_id", [False, "1", 0, -1, 2**63])
def test_strict_body_identifier(client: TestClient, employee_id: object) -> None:
    assert_problem(
        client.post(
            "/systems", json={"employee_id": employee_id, "code": "ERP", "name": "Система"}
        ),
        422,
    )


@pytest.mark.parametrize("value", ["2026-12-19T10:00:00", 1_798_000_000, True, "bad"])
def test_date_time_requires_rfc3339_timezone(client: TestClient, value: object) -> None:
    assert_problem(
        client.post(
            "/windows", json={"employee_id": 1, "system_id": 1, "start_at": value, "end_at": at(12)}
        ),
        422,
    )


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", f"offset={2**63}"])
def test_query_pagination_validation(client: TestClient, query: str) -> None:
    assert_problem(client.get(f"/external/tasks?{query}"), 422)


def test_extra_fields_blank_and_malformed_body(client: TestClient) -> None:
    assert_problem(
        client.post(
            "/systems", json={"employee_id": 1, "code": "ERP", "name": "Система", "extra": True}
        ),
        422,
    )
    assert_problem(
        client.post("/systems", json={"employee_id": 1, "code": " ", "name": "ERP"}), 422
    )
    assert_problem(
        client.post("/systems", content="{", headers={"Content-Type": "application/json"}), 400
    )


def test_missing_route_and_method_problem(client: TestClient) -> None:
    assert_problem(client.get("/unknown"), 404)
    response = client.delete("/windows")
    assert_problem(response, 405)
    assert "allow" in response.headers
    assert_problem(client.get(f"/tasks/{2**63}?employee_id=1"), 422)


def test_openapi_contains_problem_schema_and_no_notes(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    assert "/notes" not in paths
    assert "/tasks/{task_id}" in paths
    validation = paths["/systems"]["post"]["responses"]["422"]["content"]
    assert "application/problem+json" in validation
    assert "application/json" not in validation
    forbidden = paths["/tasks/{task_id}"]["get"]["responses"]["403"]["content"]
    assert "application/problem+json" in forbidden


@pytest.mark.parametrize("value", [1, "true", None])
def test_finish_requires_strict_boolean(client: TestClient, value: object) -> None:
    assert_problem(
        client.post(
            "/tasks/1/finish",
            json={"employee_id": 3, "at": at(11), "success": value, "description": "Готово"},
        ),
        422,
    )
