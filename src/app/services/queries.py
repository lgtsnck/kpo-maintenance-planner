"""Чтение работ, окон и истории (US-09)."""

from app.domain.enums import EmployeeRole
from app.domain.errors import DomainError
from app.domain.maintenance import Approval, MaintenanceWindow, StatusHistory
from app.domain.maintenance_ports import TaskPage, UnitOfWorkFactory
from app.domain.validation import require_page
from app.services.maintenance_common import require_role, require_task, required


class QueryService:
    def __init__(self, factory: UnitOfWorkFactory) -> None:
        self._factory = factory

    @staticmethod
    def _validate_page(limit: int, offset: int) -> None:
        require_page(
            limit, offset, "Размер страницы должен быть положительным, смещение неотрицательным"
        )

    def list_tasks(self, employee_id: int, limit: int = 50, offset: int = 0) -> TaskPage:
        self._validate_page(limit, offset)
        with self._factory.create() as uow:
            repos = uow.repositories
            employee = required(repos.employees().get(employee_id), "Сотрудник не найден")
            if employee.role is EmployeeRole.ENGINEER:
                return repos.tasks().list_page(limit, offset, engineer_id=employee_id)
            if employee.role is EmployeeRole.COORDINATOR or employee.role is EmployeeRole.APPROVER:
                return repos.tasks().list_page(limit, offset)
            raise DomainError("Неизвестная роль сотрудника")

    def status_history(self, employee_id: int, task_id: int) -> list[StatusHistory]:
        with self._factory.create() as uow:
            repos = uow.repositories
            require_role(repos, employee_id, EmployeeRole.COORDINATOR)
            require_task(repos, task_id)
            return repos.history().for_task(task_id)

    def approval_history(self, employee_id: int, task_id: int) -> list[Approval]:
        with self._factory.create() as uow:
            repos = uow.repositories
            require_role(repos, employee_id, EmployeeRole.COORDINATOR)
            require_task(repos, task_id)
            return repos.approvals().for_task(task_id)

    def list_external_tasks(self, limit: int = 50, offset: int = 0) -> TaskPage:
        """Чтение для потенциального внешнего потребителя API (без аутентификации)."""
        self._validate_page(limit, offset)
        with self._factory.create() as uow:
            return uow.repositories.tasks().list_page(limit, offset)

    def list_windows(self) -> list[MaintenanceWindow]:
        with self._factory.create() as uow:
            return uow.repositories.windows().list_all()
