"""Транзакции в памяти: снимок, явное подтверждение и откат."""

from __future__ import annotations

from copy import deepcopy
from threading import Lock
from types import TracebackType
from typing import Self

from app.adapters.maintenance_memory import InMemoryRepositoryFactory, MaintenanceData
from app.domain.errors import ConflictError
from app.domain.maintenance_ports import RepositoryFactory, UnitOfWork


class InMemoryStorage:
    """Владелец подтверждённых данных и фабрика Unit of Work."""

    def __init__(self) -> None:
        self._data = MaintenanceData()
        self._version = 0
        self._lock = Lock()

    def create(self) -> UnitOfWork:
        return InMemoryUnitOfWork(self)

    def _snapshot(self) -> tuple[MaintenanceData, int]:
        with self._lock:
            return deepcopy(self._data), self._version

    def _publish(self, data: MaintenanceData, version: int) -> None:
        with self._lock:
            if version != self._version:
                raise ConflictError("Данные изменились другой транзакцией")
            # Копирование до замены: при ошибке старые данные остаются доступными.
            self._data = deepcopy(data)
            self._version += 1


class InMemoryUnitOfWork:
    """Работает с изолированной копией, а не с подтверждёнными данными."""

    def __init__(self, storage: InMemoryStorage) -> None:
        self._storage = storage
        self._working: MaintenanceData | None = None
        self._factory: RepositoryFactory | None = None
        self._version = 0
        self._entered = False

    def __enter__(self) -> Self:
        if self._entered:
            raise RuntimeError("Unit of Work уже открыт")
        self._working, self._version = self._storage._snapshot()
        self._factory = InMemoryRepositoryFactory(self._working)
        self._entered = True
        return self

    @property
    def repositories(self) -> RepositoryFactory:
        if self._factory is None:
            raise RuntimeError("Транзакция не активна")
        return self._factory

    def commit(self) -> None:
        if self._working is None:
            raise RuntimeError("Транзакция не активна")
        self._storage._publish(self._working, self._version)
        self._discard()

    def _discard(self) -> None:
        self._working = None
        self._factory = None

    def rollback(self) -> None:
        self._discard()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.rollback()
        self._entered = False
