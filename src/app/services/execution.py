"""Начало и завершение технических работ (US-07–US-08)."""

from datetime import datetime

from app.domain.enums import EmployeeRole
from app.domain.maintenance_ports import UnitOfWorkFactory
from app.domain.task import MaintenanceTask
from app.services.maintenance_common import record_transition, require_role, require_task, required


class ExecutionService:
    def __init__(self, factory: UnitOfWorkFactory) -> None:
        self._factory = factory

    def start(self, employee_id: int, task_id: int, at: datetime) -> MaintenanceTask:
        with self._factory.create() as uow:
            repos = uow.repositories
            engineer = require_role(repos, employee_id, EmployeeRole.ENGINEER)
            task = require_task(repos, task_id)
            window = required(repos.windows().get(task.window_id), "Окно обслуживания не найдено")
            previous = task.get_status()
            task.start(engineer, window, at)
            record_transition(repos, task, previous, employee_id, at)
            uow.commit()
            return task

    def finish(
        self, employee_id: int, task_id: int, success: bool, description: str, at: datetime
    ) -> MaintenanceTask:
        with self._factory.create() as uow:
            repos = uow.repositories
            engineer = require_role(repos, employee_id, EmployeeRole.ENGINEER)
            task = require_task(repos, task_id)
            previous = task.get_status()
            task.finish(engineer, success, description, at)
            record_transition(repos, task, previous, employee_id, at)
            uow.commit()
            return task
