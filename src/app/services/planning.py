"""Прикладные сценарии координатора (US-01–US-05)."""

from datetime import datetime

from app.domain.enums import EmployeeRole
from app.domain.errors import ConflictError
from app.domain.maintenance import ITSystem, MaintenanceWindow
from app.domain.maintenance_ports import UnitOfWorkFactory
from app.domain.task import MaintenanceTask
from app.services.maintenance_common import record_transition, require_role, require_task, required


class PlanningService:
    def __init__(self, factory: UnitOfWorkFactory) -> None:
        self._factory = factory

    def register_system(self, employee_id: int, code: str, name: str) -> ITSystem:
        with self._factory.create() as uow:
            repos = uow.repositories
            require_role(repos, employee_id, EmployeeRole.COORDINATOR)
            system = ITSystem(code=code, name=name)
            if repos.systems().by_code(system.code) is not None:
                raise ConflictError("ИТ-система с таким кодом уже зарегистрирована")
            stored = repos.systems().add(system)
            uow.commit()
            return stored

    def plan_window(
        self, employee_id: int, system_id: int, start_at: datetime, end_at: datetime
    ) -> MaintenanceWindow:
        with self._factory.create() as uow:
            repos = uow.repositories
            require_role(repos, employee_id, EmployeeRole.COORDINATOR)
            required(repos.systems().get(system_id), "ИТ-система не найдена")
            window = MaintenanceWindow(system_id=system_id, start_at=start_at, end_at=end_at)
            if any(window.overlaps(other) for other in repos.windows().for_system(system_id)):
                raise ConflictError("Окно пересекается с существующим окном ИТ-системы")
            stored = repos.windows().add(window)
            uow.commit()
            return stored

    def create_task(self, employee_id: int, window_id: int, title: str) -> MaintenanceTask:
        with self._factory.create() as uow:
            repos = uow.repositories
            require_role(repos, employee_id, EmployeeRole.COORDINATOR)
            required(repos.windows().get(window_id), "Окно обслуживания не найдено")
            stored = repos.tasks().add(MaintenanceTask(window_id, title))
            uow.commit()
            return stored

    def rename_task(self, employee_id: int, task_id: int, title: str) -> MaintenanceTask:
        with self._factory.create() as uow:
            repos = uow.repositories
            require_role(repos, employee_id, EmployeeRole.COORDINATOR)
            task = require_task(repos, task_id)
            task.rename(title)
            repos.tasks().save(task)
            uow.commit()
            return task

    def assign_engineer(self, employee_id: int, task_id: int, engineer_id: int) -> MaintenanceTask:
        with self._factory.create() as uow:
            repos = uow.repositories
            require_role(repos, employee_id, EmployeeRole.COORDINATOR)
            task = require_task(repos, task_id)
            engineer = required(repos.employees().get(engineer_id), "Инженер не найден")
            task.assign_engineer(engineer)
            repos.tasks().save(task)
            uow.commit()
            return task

    def submit_for_approval(self, employee_id: int, task_id: int, at: datetime) -> MaintenanceTask:
        with self._factory.create() as uow:
            repos = uow.repositories
            require_role(repos, employee_id, EmployeeRole.COORDINATOR)
            task = require_task(repos, task_id)
            previous = task.get_status()
            task.submit_for_approval()
            record_transition(repos, task, previous, employee_id, at)
            uow.commit()
            return task
