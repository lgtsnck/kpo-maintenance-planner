"""Преобразования между реляционными записями и доменными объектами."""

from datetime import UTC, datetime

from app.db.models import (
    ApprovalRow,
    EmployeeRow,
    ITSystemRow,
    MaintenanceTaskRow,
    MaintenanceWindowRow,
    StatusHistoryRow,
)
from app.domain.enums import ApprovalDecision, EmployeeRole, TaskStatus
from app.domain.maintenance import Approval, Employee, ITSystem, MaintenanceWindow, StatusHistory
from app.domain.task import MaintenanceTask


def as_utc(moment: datetime) -> datetime:
    """Восстанавливает UTC при чтении SQLite; нормализует время других СУБД."""
    # Домен переводит даты в UTC до записи. Отсутствие tzinfo в SQLite
    # означает потерю метаданных о часовом поясе, а не локальное время.
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def optional_utc(moment: datetime | None) -> datetime | None:
    return as_utc(moment) if moment is not None else None


def system_from_row(row: ITSystemRow) -> ITSystem:
    return ITSystem(id=row.id, code=row.code, name=row.name)


def system_to_row(system: ITSystem) -> ITSystemRow:
    return ITSystemRow(code=system.code, name=system.name)


def employee_from_row(row: EmployeeRow) -> Employee:
    return Employee(id=row.id, name=row.name, role=EmployeeRole(row.role))


def employee_to_row(employee: Employee) -> EmployeeRow:
    return EmployeeRow(name=employee.name, role=employee.role.value)


def window_from_row(row: MaintenanceWindowRow) -> MaintenanceWindow:
    return MaintenanceWindow(
        id=row.id,
        system_id=row.system_id,
        start_at=as_utc(row.start_at),
        end_at=as_utc(row.end_at),
    )


def window_to_row(window: MaintenanceWindow) -> MaintenanceWindowRow:
    return MaintenanceWindowRow(
        system_id=window.system_id,
        start_at=window.start_at,
        end_at=window.end_at,
    )


def task_from_row(row: MaintenanceTaskRow) -> MaintenanceTask:
    return MaintenanceTask.restore(
        id=row.id,
        window_id=row.window_id,
        title=row.title,
        engineer_id=row.engineer_id,
        status=TaskStatus(row.status),
        started_at=optional_utc(row.started_at),
        finished_at=optional_utc(row.finished_at),
        result_description=row.result_description,
    )


def update_task_row(row: MaintenanceTaskRow, task: MaintenanceTask) -> None:
    """Переносит изменяемое состояние без замены первичного ключа."""
    row.window_id = task.window_id
    row.title = task.title
    row.engineer_id = task.engineer_id
    row.status = task.get_status().value
    row.started_at = task.started_at
    row.finished_at = task.finished_at
    row.result_description = task.result_description


def task_to_row(task: MaintenanceTask) -> MaintenanceTaskRow:
    row = MaintenanceTaskRow()
    update_task_row(row, task)
    return row


def approval_from_row(row: ApprovalRow) -> Approval:
    return Approval(
        id=row.id,
        task_id=row.task_id,
        approver_id=row.approver_id,
        decision=ApprovalDecision(row.decision),
        decided_at=as_utc(row.decided_at),
        reason=row.reason,
    )


def approval_to_row(approval: Approval) -> ApprovalRow:
    return ApprovalRow(
        task_id=approval.task_id,
        approver_id=approval.approver_id,
        decision=approval.decision.value,
        decided_at=approval.decided_at,
        reason=approval.reason,
    )


def history_from_row(row: StatusHistoryRow) -> StatusHistory:
    return StatusHistory(
        id=row.id,
        task_id=row.task_id,
        employee_id=row.employee_id,
        previous_status=TaskStatus(row.previous_status),
        new_status=TaskStatus(row.new_status),
        changed_at=as_utc(row.changed_at),
    )


def history_to_row(history: StatusHistory) -> StatusHistoryRow:
    return StatusHistoryRow(
        task_id=history.task_id,
        employee_id=history.employee_id,
        previous_status=history.previous_status.value,
        new_status=history.new_status.value,
        changed_at=history.changed_at,
    )
