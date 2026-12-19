"""Техническая работа: контекст паттерна State."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.domain.enums import EmployeeRole, TaskStatus
from app.domain.errors import DomainError, ForbiddenError
from app.domain.maintenance import Employee, MaintenanceWindow
from app.domain.task_states import DraftState, MaintenanceTaskState, state_for_status
from app.domain.validation import require_text, to_utc


@dataclass(frozen=True, slots=True)
class TaskCompletion:
    """Исходные параметры завершения работы, проверяемые текущим состоянием."""

    success: bool
    description: str
    at: datetime


@dataclass(slots=True, init=False, eq=False)
class MaintenanceTask:
    """Изменяемая сущность с контролируемыми бизнес-операциями."""

    _id: int | None
    _window_id: int
    _title: str
    _engineer_id: int | None
    _state: MaintenanceTaskState
    _started_at: datetime | None
    _finished_at: datetime | None
    _result_description: str | None

    def __init__(self, window_id: int, title: str) -> None:
        self._id = None
        self._window_id = window_id
        self._title = require_text(title, "Наименование технической работы")
        self._engineer_id = None
        self._state = DraftState()
        self._started_at = None
        self._finished_at = None
        self._result_description = None

    @classmethod
    def restore(
        cls,
        *,
        id: int,
        window_id: int,
        title: str,
        status: TaskStatus,
        engineer_id: int | None = None,
        started_at: datetime | None = None,
        finished_at: datetime | None = None,
        result_description: str | None = None,
    ) -> MaintenanceTask:
        """Восстанавливает сохранённую работу без повторного выполнения переходов."""
        task = cls(window_id, title)
        task._id = id
        task._engineer_id = engineer_id
        task._state = state_for_status(status)
        task._started_at = to_utc(started_at) if started_at is not None else None
        task._finished_at = to_utc(finished_at) if finished_at is not None else None
        task._result_description = (
            require_text(result_description, "Описание результата")
            if result_description is not None
            else None
        )
        task._validate_restored_data()
        return task

    def with_id(self, new_id: int) -> MaintenanceTask:
        """Создаёт отдельный экземпляр работы с указанным идентификатором."""
        return MaintenanceTask.restore(
            id=new_id,
            window_id=self.window_id,
            title=self.title,
            status=self.get_status(),
            engineer_id=self.engineer_id,
            started_at=self.started_at,
            finished_at=self.finished_at,
            result_description=self.result_description,
        )

    def _validate_restored_data(self) -> None:
        status = self.get_status()
        if status is not TaskStatus.DRAFT and self.engineer_id is None:
            raise DomainError("Для данного статуса требуется назначенный инженер")
        self._validate_execution_fields(status)
        self._validate_execution_chronology()

    def _validate_execution_fields(self, status: TaskStatus) -> None:
        has_started = status in (TaskStatus.IN_PROGRESS, TaskStatus.COMPLETED, TaskStatus.FAILED)
        if has_started != (self.started_at is not None):
            raise DomainError("Время начала не соответствует статусу работы")
        has_finished = status in (TaskStatus.COMPLETED, TaskStatus.FAILED)
        if has_finished != (self.finished_at is not None):
            raise DomainError("Время окончания не соответствует статусу работы")
        if has_finished != (self.result_description is not None):
            raise DomainError("Описание результата не соответствует статусу работы")

    def _validate_execution_chronology(self) -> None:
        if (
            self.started_at is not None
            and self.finished_at is not None
            and self.finished_at < self.started_at
        ):
            raise DomainError("Окончание работы не может предшествовать её началу")

    @property
    def id(self) -> int | None:
        return self._id

    @property
    def window_id(self) -> int:
        return self._window_id

    @property
    def title(self) -> str:
        return self._title

    @property
    def engineer_id(self) -> int | None:
        return self._engineer_id

    @property
    def started_at(self) -> datetime | None:
        return self._started_at

    @property
    def finished_at(self) -> datetime | None:
        return self._finished_at

    @property
    def result_description(self) -> str | None:
        return self._result_description

    def get_status(self) -> TaskStatus:
        return self._state.get_status()

    def rename(self, title: str) -> None:
        self._state.rename(self, title)

    def assign_engineer(self, engineer: Employee) -> None:
        self._state.assign_engineer(self, engineer)

    def submit_for_approval(self) -> None:
        self._state.submit_for_approval(self)

    def approve(self) -> None:
        self._state.approve(self)

    def reject(self, reason: str) -> None:
        self._state.reject(self, reason)

    def return_for_revision(self, reason: str) -> None:
        self._state.return_for_revision(self, reason)

    def start(self, engineer: Employee, window: MaintenanceWindow, at: datetime) -> None:
        self._state.start(self, engineer, window, at)

    def finish(self, engineer: Employee, success: bool, description: str, at: datetime) -> None:
        completion = TaskCompletion(success=success, description=description, at=at)
        self._state.finish(self, engineer, completion)

    def _transition_to(self, state: MaintenanceTaskState) -> None:
        self._state = state

    def _require_assigned_engineer(self, engineer: Employee) -> None:
        if (
            engineer.role is not EmployeeRole.ENGINEER
            or engineer.id is None
            or engineer.id != self.engineer_id
        ):
            raise ForbiddenError("Выполнять работу может только назначенный инженер")
