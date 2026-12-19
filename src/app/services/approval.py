"""Принятие решения и атомарное сохранение истории (US-06)."""

from collections.abc import Callable
from datetime import datetime

from app.domain.enums import ApprovalDecision, EmployeeRole
from app.domain.errors import DomainError
from app.domain.maintenance import Approval
from app.domain.maintenance_ports import UnitOfWorkFactory
from app.domain.task import MaintenanceTask
from app.services.maintenance_common import record_transition, require_role, require_task


class ApprovalService:
    def __init__(self, factory: UnitOfWorkFactory) -> None:
        self._factory = factory

    def decide(
        self,
        employee_id: int,
        task_id: int,
        decision: ApprovalDecision,
        at: datetime,
        reason: str | None = None,
    ) -> MaintenanceTask:
        with self._factory.create() as uow:
            repos = uow.repositories
            require_role(repos, employee_id, EmployeeRole.APPROVER)
            task = require_task(repos, task_id)
            previous = task.get_status()
            if not isinstance(decision, ApprovalDecision):
                raise DomainError("Неизвестное решение согласующего")
            approval = Approval(task_id, employee_id, decision, at, reason)
            self._apply_decision(task, approval)
            repos.approvals().add(approval)
            record_transition(repos, task, previous, employee_id, at)
            uow.commit()
            return task

    @staticmethod
    def _apply_decision(task: MaintenanceTask, approval: Approval) -> None:
        handlers: dict[ApprovalDecision, Callable[[], None]] = {
            ApprovalDecision.APPROVED: task.approve,
            ApprovalDecision.REJECTED: lambda: task.reject(approval.reason or ""),
            ApprovalDecision.RETURNED: lambda: task.return_for_revision(approval.reason or ""),
        }
        handlers[approval.decision]()
