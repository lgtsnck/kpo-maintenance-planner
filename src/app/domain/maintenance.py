"""Базовые сущности планирования и учёта технических работ."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.domain.enums import ApprovalDecision, EmployeeRole, TaskStatus
from app.domain.errors import DomainError
from app.domain.validation import require_text, to_utc


@dataclass(frozen=True, slots=True)
class ITSystem:
    code: str
    name: str
    id: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "code", require_text(self.code, "Код ИТ-системы"))
        object.__setattr__(self, "name", require_text(self.name, "Наименование ИТ-системы"))


@dataclass(frozen=True, slots=True)
class Employee:
    name: str
    role: EmployeeRole
    id: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", require_text(self.name, "Имя сотрудника"))


@dataclass(frozen=True, slots=True)
class MaintenanceWindow:
    system_id: int
    start_at: datetime
    end_at: datetime
    id: int | None = None

    def __post_init__(self) -> None:
        start = to_utc(self.start_at)
        end = to_utc(self.end_at)
        if end <= start:
            raise DomainError("Окончание окна обслуживания должно быть позже начала")
        object.__setattr__(self, "start_at", start)
        object.__setattr__(self, "end_at", end)

    def contains(self, at: datetime) -> bool:
        """Проверяет принадлежность полуоткрытому интервалу [start, end)."""
        return self.start_at <= to_utc(at) < self.end_at

    def overlaps(self, other: MaintenanceWindow) -> bool:
        """Проверяет пересечение интервалов независимо от ИТ-системы."""
        return self.start_at < other.end_at and other.start_at < self.end_at


@dataclass(frozen=True, slots=True)
class Approval:
    task_id: int
    approver_id: int
    decision: ApprovalDecision
    decided_at: datetime
    reason: str | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        reason = self.reason.strip() if self.reason is not None else None
        if self.decision in (ApprovalDecision.REJECTED, ApprovalDecision.RETURNED) and not reason:
            raise DomainError("Для отклонения или возврата необходимо указать причину")
        object.__setattr__(self, "reason", reason or None)
        object.__setattr__(self, "decided_at", to_utc(self.decided_at))


@dataclass(frozen=True, slots=True)
class StatusHistory:
    task_id: int
    employee_id: int
    previous_status: TaskStatus
    new_status: TaskStatus
    changed_at: datetime
    id: int | None = None

    def __post_init__(self) -> None:
        if self.previous_status == self.new_status:
            raise DomainError("История должна содержать фактическое изменение статуса")
        object.__setattr__(self, "changed_at", to_utc(self.changed_at))
