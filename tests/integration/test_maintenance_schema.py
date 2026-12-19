"""Проверки реляционных ограничений схемы планировщика на SQLite."""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import (
    ApprovalRow,
    EmployeeRow,
    ITSystemRow,
    MaintenanceTaskRow,
    MaintenanceWindowRow,
    StatusHistoryRow,
)
from app.db.session import make_engine


@pytest.fixture
def maintenance_engine(tmp_path: Path) -> Iterator[Engine]:
    engine = make_engine(f"sqlite:///{tmp_path / 'maintenance.db'}")
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def at(hour: int) -> datetime:
    return datetime(2026, 12, 19, hour, tzinfo=UTC)


def test_maintenance_tables_have_foreign_keys(maintenance_engine: Engine) -> None:
    inspector = inspect(maintenance_engine)
    expected = {
        "it_systems": set(),
        "employees": set(),
        "maintenance_windows": {"it_systems"},
        "maintenance_tasks": {"maintenance_windows", "employees"},
        "approvals": {"maintenance_tasks", "employees"},
        "status_history": {"maintenance_tasks", "employees"},
    }
    assert expected.keys() <= set(inspector.get_table_names())
    for table, referenced in expected.items():
        assert {fk["referred_table"] for fk in inspector.get_foreign_keys(table)} == referenced


def test_maintenance_records_persist_between_sessions(maintenance_engine: Engine) -> None:
    with Session(maintenance_engine) as session:
        session.add_all(
            [
                ITSystemRow(id=1, code="ERP", name="Система ERP"),
                EmployeeRow(id=1, name="Инженер", role="ENGINEER"),
                EmployeeRow(id=2, name="Согласующий", role="APPROVER"),
            ]
        )
        session.flush()
        session.add(MaintenanceWindowRow(id=1, system_id=1, start_at=at(10), end_at=at(12)))
        session.flush()
        session.add(
            MaintenanceTaskRow(
                id=1, window_id=1, title="Обновление", engineer_id=1, status="APPROVED"
            )
        )
        session.flush()
        session.add_all(
            [
                ApprovalRow(id=1, task_id=1, approver_id=2, decision="APPROVED", decided_at=at(9)),
                StatusHistoryRow(
                    id=1,
                    task_id=1,
                    employee_id=2,
                    previous_status="PENDING_APPROVAL",
                    new_status="APPROVED",
                    changed_at=at(9),
                ),
            ]
        )
        session.commit()

    with Session(maintenance_engine) as session:
        task = session.get(MaintenanceTaskRow, 1)
        approval = session.get(ApprovalRow, 1)
        history = session.get(StatusHistoryRow, 1)
        assert task is not None and task.engineer_id == 1 and task.status == "APPROVED"
        assert approval is not None and approval.task_id == task.id
        assert history is not None and history.new_status == task.status


def test_system_code_is_unique(maintenance_engine: Engine) -> None:
    with Session(maintenance_engine) as session, pytest.raises(IntegrityError):
        session.add_all(
            [ITSystemRow(code="ERP", name="Первая"), ITSystemRow(code="ERP", name="Вторая")]
        )
        session.flush()


def test_window_requires_existing_system(maintenance_engine: Engine) -> None:
    with Session(maintenance_engine) as session, pytest.raises(IntegrityError):
        session.add(MaintenanceWindowRow(system_id=999, start_at=at(10), end_at=at(12)))
        session.flush()


def test_window_requires_positive_duration(maintenance_engine: Engine) -> None:
    with Session(maintenance_engine) as session:
        system = ITSystemRow(code="ERP", name="Система ERP")
        session.add(system)
        session.flush()
        session.add(MaintenanceWindowRow(system_id=system.id, start_at=at(12), end_at=at(12)))
        with pytest.raises(IntegrityError):
            session.flush()


def test_employee_requires_known_role(maintenance_engine: Engine) -> None:
    with Session(maintenance_engine) as session, pytest.raises(IntegrityError):
        session.add(EmployeeRow(name="Сотрудник", role="UNKNOWN"))
        session.flush()


def test_task_requires_known_status(maintenance_engine: Engine) -> None:
    with Session(maintenance_engine) as session:
        session.add(ITSystemRow(id=1, code="ERP", name="Система ERP"))
        session.flush()
        session.add(MaintenanceWindowRow(id=1, system_id=1, start_at=at(10), end_at=at(12)))
        session.flush()
        session.add(MaintenanceTaskRow(window_id=1, title="Обновление", status="UNKNOWN"))
        with pytest.raises(IntegrityError):
            session.flush()


def test_task_requires_valid_execution_chronology(maintenance_engine: Engine) -> None:
    with Session(maintenance_engine) as session:
        session.add_all(
            [
                ITSystemRow(id=1, code="ERP", name="Система ERP"),
                EmployeeRow(id=1, name="Инженер", role="ENGINEER"),
            ]
        )
        session.flush()
        session.add(MaintenanceWindowRow(id=1, system_id=1, start_at=at(10), end_at=at(12)))
        session.flush()
        session.add(
            MaintenanceTaskRow(
                window_id=1,
                title="Обновление",
                engineer_id=1,
                status="COMPLETED",
                started_at=at(11),
                finished_at=at(10),
                result_description="Готово",
            )
        )
        with pytest.raises(IntegrityError):
            session.flush()


def test_cannot_delete_referenced_system_or_employee(maintenance_engine: Engine) -> None:
    with Session(maintenance_engine) as session:
        system = ITSystemRow(id=1, code="ERP", name="Система ERP")
        engineer = EmployeeRow(id=1, name="Инженер", role="ENGINEER")
        session.add_all([system, engineer])
        session.flush()
        window = MaintenanceWindowRow(id=1, system_id=1, start_at=at(10), end_at=at(12))
        session.add(window)
        session.flush()
        session.add(
            MaintenanceTaskRow(
                id=1, window_id=1, title="Обновление", engineer_id=1, status="DRAFT"
            )
        )
        session.commit()

    with Session(maintenance_engine) as session:
        stored_system = session.get(ITSystemRow, 1)
        assert stored_system is not None
        with pytest.raises(IntegrityError):
            session.delete(stored_system)
            session.flush()

    with Session(maintenance_engine) as session:
        stored_employee = session.get(EmployeeRow, 1)
        assert stored_employee is not None
        with pytest.raises(IntegrityError):
            session.delete(stored_employee)
            session.flush()
