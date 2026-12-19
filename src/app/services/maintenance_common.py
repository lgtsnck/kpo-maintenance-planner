"""Общие проверки и запись истории прикладных сценариев."""

from __future__ import annotations

from datetime import datetime

from app.domain.enums import EmployeeRole, TaskStatus
from app.domain.errors import DomainError, ForbiddenError, NotFoundError
from app.domain.maintenance import Employee, StatusHistory
from app.domain.maintenance_ports import RepositoryFactory
from app.domain.task import MaintenanceTask


def required[T](value: T | None, message: str) -> T:
    if value is None:
        raise NotFoundError(message)
    return value


def require_role(repositories: RepositoryFactory, employee_id: int, role: EmployeeRole) -> Employee:
    employee = required(repositories.employees().get(employee_id), "Сотрудник не найден")
    if employee.role is not role:
        raise ForbiddenError(f"Операция доступна только сотруднику с ролью {role}")
    return employee


def require_task(repositories: RepositoryFactory, task_id: int) -> MaintenanceTask:
    return required(repositories.tasks().get(task_id), "Техническая работа не найдена")


def record_transition(
    repositories: RepositoryFactory,
    task: MaintenanceTask,
    previous: TaskStatus,
    employee_id: int,
    at: datetime,
) -> None:
    if task.id is None:
        raise DomainError("История требует идентификатор технической работы")
    # Запись формируется из фактического, а не предполагаемого нового статуса.
    history = StatusHistory(
        task_id=task.id,
        employee_id=employee_id,
        previous_status=previous,
        new_status=task.get_status(),
        changed_at=at,
    )
    repositories.tasks().save(task)
    repositories.history().add(history)
