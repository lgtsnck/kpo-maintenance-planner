"""Репозитории в памяти. Все продукты фабрики используют один снимок данных."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Protocol

from app.domain.errors import ConflictError, NotFoundError
from app.domain.maintenance import Approval, Employee, ITSystem, MaintenanceWindow, StatusHistory
from app.domain.maintenance_ports import (
    ApprovalRepository,
    EmployeeRepository,
    HistoryRepository,
    Page,
    SystemRepository,
    TaskPage,
    TaskRepository,
    WindowRepository,
)
from app.domain.task import MaintenanceTask
from app.domain.validation import require_page


class Identified(Protocol):
    @property
    def id(self) -> int | None: ...


@dataclass(slots=True)
class TableData[T: Identified]:
    items: dict[int, T] = field(default_factory=dict)
    next_id: int = 1


@dataclass(slots=True)
class MaintenanceData:
    systems: TableData[ITSystem] = field(default_factory=TableData)
    employees: TableData[Employee] = field(default_factory=TableData)
    windows: TableData[MaintenanceWindow] = field(default_factory=TableData)
    tasks: TableData[MaintenanceTask] = field(default_factory=TableData)
    approvals: TableData[Approval] = field(default_factory=TableData)
    history: TableData[StatusHistory] = field(default_factory=TableData)


class MemoryRepository[T: Identified]:
    """Общие операции с идентификаторами и отделёнными экземплярами сущностей."""

    def __init__(self, data: TableData[T], with_id: Callable[[T, int], T]) -> None:
        self._data = data
        self._with_id = with_id

    def add(self, entity: T) -> T:
        if entity.id is not None:
            raise ConflictError("Новая запись не должна иметь идентификатор")
        stored = self._with_id(entity, self._data.next_id)
        self._data.items[self._data.next_id] = deepcopy(stored)
        self._data.next_id += 1
        return stored

    def get(self, entity_id: int) -> T | None:
        return deepcopy(self._data.items.get(entity_id))

    def _all(self) -> list[T]:
        return [deepcopy(self._data.items[key]) for key in sorted(self._data.items)]


def _paginate[T](items: list[T], limit: int, offset: int) -> Page[T]:
    require_page(limit, offset, "Некорректные параметры пагинации")
    return Page(tuple(items[offset : offset + limit]), len(items), limit, offset)


class InMemorySystemRepository(MemoryRepository[ITSystem]):
    def __init__(self, data: TableData[ITSystem]) -> None:
        super().__init__(data, lambda entity, key: replace(entity, id=key))

    def by_code(self, code: str) -> ITSystem | None:
        return next((system for system in self._all() if system.code == code), None)


class InMemoryEmployeeRepository(MemoryRepository[Employee]):
    def __init__(self, data: TableData[Employee]) -> None:
        super().__init__(data, lambda entity, key: replace(entity, id=key))


class InMemoryWindowRepository(MemoryRepository[MaintenanceWindow]):
    def __init__(self, data: TableData[MaintenanceWindow]) -> None:
        super().__init__(data, lambda entity, key: replace(entity, id=key))

    def for_system(self, system_id: int) -> list[MaintenanceWindow]:
        return [window for window in self._all() if window.system_id == system_id]

    def list_all(self) -> list[MaintenanceWindow]:
        return self._all()

    def list_page(self, limit: int, offset: int) -> Page[MaintenanceWindow]:
        return _paginate(self._all(), limit, offset)


class InMemoryTaskRepository(MemoryRepository[MaintenanceTask]):
    def __init__(self, data: TableData[MaintenanceTask]) -> None:
        super().__init__(data, MaintenanceTask.with_id)

    def save(self, task: MaintenanceTask) -> None:
        if task.id is None or task.id not in self._data.items:
            raise NotFoundError("Сохраняемая техническая работа не найдена")
        self._data.items[task.id] = deepcopy(task)

    def list_page(self, limit: int, offset: int, engineer_id: int | None = None) -> TaskPage:
        require_page(limit, offset, "Некорректные параметры пагинации")
        items = [
            task for task in self._all() if engineer_id is None or task.engineer_id == engineer_id
        ]
        return TaskPage(tuple(items[offset : offset + limit]), len(items), limit, offset)


class InMemoryApprovalRepository(MemoryRepository[Approval]):
    def __init__(self, data: TableData[Approval]) -> None:
        super().__init__(data, lambda entity, key: replace(entity, id=key))

    def for_task(self, task_id: int) -> list[Approval]:
        return [approval for approval in self._all() if approval.task_id == task_id]

    def for_task_page(self, task_id: int, limit: int, offset: int) -> Page[Approval]:
        return _paginate(self.for_task(task_id), limit, offset)


class InMemoryHistoryRepository(MemoryRepository[StatusHistory]):
    def __init__(self, data: TableData[StatusHistory]) -> None:
        super().__init__(data, lambda entity, key: replace(entity, id=key))

    def for_task(self, task_id: int) -> list[StatusHistory]:
        return [history for history in self._all() if history.task_id == task_id]

    def for_task_page(self, task_id: int, limit: int, offset: int) -> Page[StatusHistory]:
        return _paginate(self.for_task(task_id), limit, offset)


class InMemoryRepositoryFactory:
    """Создаёт совместимые репозитории в рамках одного снимка данных."""

    def __init__(self, data: MaintenanceData) -> None:
        self._data = data

    def systems(self) -> SystemRepository:
        return InMemorySystemRepository(self._data.systems)

    def employees(self) -> EmployeeRepository:
        return InMemoryEmployeeRepository(self._data.employees)

    def windows(self) -> WindowRepository:
        return InMemoryWindowRepository(self._data.windows)

    def tasks(self) -> TaskRepository:
        return InMemoryTaskRepository(self._data.tasks)

    def approvals(self) -> ApprovalRepository:
        return InMemoryApprovalRepository(self._data.approvals)

    def history(self) -> HistoryRepository:
        return InMemoryHistoryRepository(self._data.history)
