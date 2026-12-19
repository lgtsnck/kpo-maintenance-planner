"""Состояния технической работы и правила выполнения операций (State)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import TYPE_CHECKING

from app.domain.enums import EmployeeRole, TaskStatus
from app.domain.errors import ConflictError, DomainError
from app.domain.validation import require_text, to_utc

if TYPE_CHECKING:
    from app.domain.maintenance import Employee, MaintenanceWindow
    from app.domain.task import MaintenanceTask, TaskCompletion


class MaintenanceTaskState(ABC):
    """По умолчанию операции запрещены. Состояния разрешают нужные операции."""

    @abstractmethod
    def get_status(self) -> TaskStatus: ...

    def _forbidden(self, operation: str) -> ConflictError:
        return ConflictError(f"{operation}: операция недопустима в статусе {self.get_status()}")

    def rename(self, task: MaintenanceTask, title: str) -> None:
        raise self._forbidden("Изменение наименования")

    def assign_engineer(self, task: MaintenanceTask, engineer: Employee) -> None:
        raise self._forbidden("Назначение инженера")

    def submit_for_approval(self, task: MaintenanceTask) -> None:
        raise self._forbidden("Направление на согласование")

    def approve(self, task: MaintenanceTask) -> None:
        raise self._forbidden("Согласование")

    def reject(self, task: MaintenanceTask, reason: str) -> None:
        raise self._forbidden("Отклонение")

    def return_for_revision(self, task: MaintenanceTask, reason: str) -> None:
        raise self._forbidden("Возврат на доработку")

    def start(
        self, task: MaintenanceTask, engineer: Employee, window: MaintenanceWindow, at: datetime
    ) -> None:
        raise self._forbidden("Начало выполнения")

    def finish(
        self, task: MaintenanceTask, engineer: Employee, completion: TaskCompletion
    ) -> None:
        raise self._forbidden("Фиксация результата")


class DraftState(MaintenanceTaskState):
    def get_status(self) -> TaskStatus:
        return TaskStatus.DRAFT

    def rename(self, task: MaintenanceTask, title: str) -> None:
        task._title = require_text(title, "Наименование технической работы")

    def assign_engineer(self, task: MaintenanceTask, engineer: Employee) -> None:
        if engineer.role is not EmployeeRole.ENGINEER:
            raise DomainError("Исполнителем может быть только инженер")
        if engineer.id is None:
            raise DomainError("Инженер должен иметь идентификатор")
        task._engineer_id = engineer.id

    def submit_for_approval(self, task: MaintenanceTask) -> None:
        if task.engineer_id is None:
            raise DomainError("Перед согласованием необходимо назначить инженера")
        task._transition_to(PendingApprovalState())


class PendingApprovalState(MaintenanceTaskState):
    def get_status(self) -> TaskStatus:
        return TaskStatus.PENDING_APPROVAL

    def approve(self, task: MaintenanceTask) -> None:
        task._transition_to(ApprovedState())

    def reject(self, task: MaintenanceTask, reason: str) -> None:
        require_text(reason, "Причина отклонения")
        task._transition_to(TerminalState(TaskStatus.REJECTED))

    def return_for_revision(self, task: MaintenanceTask, reason: str) -> None:
        require_text(reason, "Причина возврата на доработку")
        task._transition_to(DraftState())


class ApprovedState(MaintenanceTaskState):
    def get_status(self) -> TaskStatus:
        return TaskStatus.APPROVED

    def start(
        self, task: MaintenanceTask, engineer: Employee, window: MaintenanceWindow, at: datetime
    ) -> None:
        task._require_assigned_engineer(engineer)
        if window.id != task.window_id:
            raise DomainError("Передано окно обслуживания другой работы")
        started_at = to_utc(at)
        if not window.contains(started_at):
            raise DomainError("Начало выполнения допускается только в пределах окна обслуживания")
        task._started_at = started_at
        task._transition_to(InProgressState())


class InProgressState(MaintenanceTaskState):
    def get_status(self) -> TaskStatus:
        return TaskStatus.IN_PROGRESS

    def finish(
        self, task: MaintenanceTask, engineer: Employee, completion: TaskCompletion
    ) -> None:
        task._require_assigned_engineer(engineer)
        result = require_text(completion.description, "Описание результата")
        finished_at = to_utc(completion.at)
        if task.started_at is None or finished_at < task.started_at:
            raise DomainError("Окончание работы не может предшествовать её началу")
        status = TaskStatus.COMPLETED if completion.success else TaskStatus.FAILED
        task._finished_at = finished_at
        task._result_description = result
        task._transition_to(TerminalState(status))


class TerminalState(MaintenanceTaskState):
    """Общее поведение для трёх конечных статусов."""

    def __init__(self, status: TaskStatus) -> None:
        if not isinstance(status, TaskStatus) or status not in (
            TaskStatus.REJECTED, TaskStatus.COMPLETED, TaskStatus.FAILED
        ):
            raise DomainError("Статус не является конечным")
        self._status = status

    def get_status(self) -> TaskStatus:
        return self._status


def state_for_status(status: TaskStatus) -> MaintenanceTaskState:
    """Восстанавливает объект состояния по значению из хранилища."""
    if status is TaskStatus.DRAFT:
        return DraftState()
    if status is TaskStatus.PENDING_APPROVAL:
        return PendingApprovalState()
    if status is TaskStatus.APPROVED:
        return ApprovedState()
    if status is TaskStatus.IN_PROGRESS:
        return InProgressState()
    return TerminalState(status)
