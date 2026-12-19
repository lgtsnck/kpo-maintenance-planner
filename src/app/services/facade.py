"""Фасад прикладных сценариев для HTTP API и тестовых клиентов."""

from datetime import datetime

from app.domain.enums import ApprovalDecision
from app.domain.maintenance import Approval, ITSystem, MaintenanceWindow, StatusHistory
from app.domain.maintenance_ports import Page, TaskPage, UnitOfWorkFactory
from app.domain.task import MaintenanceTask
from app.services.approval import ApprovalService
from app.services.execution import ExecutionService
from app.services.planning import PlanningService
from app.services.queries import QueryService


class MaintenanceFacade:
    def __init__(
        self,
        planning: PlanningService,
        approval: ApprovalService,
        execution: ExecutionService,
        queries: QueryService,
    ) -> None:
        self._planning = planning
        self._approval = approval
        self._execution = execution
        self._queries = queries

    def register_system(self, employee_id: int, code: str, name: str) -> ITSystem:
        return self._planning.register_system(employee_id, code, name)

    def plan_window(
        self, employee_id: int, system_id: int, start_at: datetime, end_at: datetime
    ) -> MaintenanceWindow:
        return self._planning.plan_window(employee_id, system_id, start_at, end_at)

    def create_task(self, employee_id: int, window_id: int, title: str) -> MaintenanceTask:
        return self._planning.create_task(employee_id, window_id, title)

    def rename_task(self, employee_id: int, task_id: int, title: str) -> MaintenanceTask:
        return self._planning.rename_task(employee_id, task_id, title)

    def assign_engineer(self, employee_id: int, task_id: int, engineer_id: int) -> MaintenanceTask:
        return self._planning.assign_engineer(employee_id, task_id, engineer_id)

    def submit_for_approval(self, employee_id: int, task_id: int, at: datetime) -> MaintenanceTask:
        return self._planning.submit_for_approval(employee_id, task_id, at)

    def decide(
        self,
        employee_id: int,
        task_id: int,
        decision: ApprovalDecision,
        at: datetime,
        reason: str | None = None,
    ) -> MaintenanceTask:
        return self._approval.decide(employee_id, task_id, decision, at, reason)

    def start(self, employee_id: int, task_id: int, at: datetime) -> MaintenanceTask:
        return self._execution.start(employee_id, task_id, at)

    def finish(
        self, employee_id: int, task_id: int, success: bool, description: str, at: datetime
    ) -> MaintenanceTask:
        return self._execution.finish(employee_id, task_id, success, description, at)

    def list_tasks(self, employee_id: int, limit: int = 50, offset: int = 0) -> TaskPage:
        return self._queries.list_tasks(employee_id, limit, offset)

    def get_task(self, employee_id: int, task_id: int) -> MaintenanceTask:
        return self._queries.get_task(employee_id, task_id)

    def status_history(self, employee_id: int, task_id: int) -> list[StatusHistory]:
        return self._queries.status_history(employee_id, task_id)

    def approval_history(self, employee_id: int, task_id: int) -> list[Approval]:
        return self._queries.approval_history(employee_id, task_id)

    def list_external_tasks(self, limit: int = 50, offset: int = 0) -> TaskPage:
        return self._queries.list_external_tasks(limit, offset)

    def list_windows(self) -> list[MaintenanceWindow]:
        return self._queries.list_windows()

    def list_windows_page(self, limit: int = 50, offset: int = 0) -> Page[MaintenanceWindow]:
        return self._queries.list_windows_page(limit, offset)

    def status_history_page(
        self, employee_id: int, task_id: int, limit: int = 50, offset: int = 0
    ) -> Page[StatusHistory]:
        return self._queries.status_history_page(employee_id, task_id, limit, offset)

    def approval_history_page(
        self, employee_id: int, task_id: int, limit: int = 50, offset: int = 0
    ) -> Page[Approval]:
        return self._queries.approval_history_page(employee_id, task_id, limit, offset)


def create_maintenance_facade(factory: UnitOfWorkFactory) -> MaintenanceFacade:
    """Сборка прикладных сервисов с выбранной фабрикой транзакций."""
    return MaintenanceFacade(
        PlanningService(factory),
        ApprovalService(factory),
        ExecutionService(factory),
        QueryService(factory),
    )
