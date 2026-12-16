"""Проверки фабрики репозиториев и транзакционного хранилища в памяти."""

from datetime import UTC, datetime

import pytest

from app.adapters.maintenance_memory import InMemoryRepositoryFactory
from app.adapters.maintenance_uow import InMemoryStorage
from app.domain.enums import ApprovalDecision, EmployeeRole, TaskStatus
from app.domain.errors import ConflictError, DomainError, NotFoundError
from app.domain.maintenance import Approval, Employee, ITSystem, MaintenanceWindow, StatusHistory
from app.domain.task import MaintenanceTask


def at(hour: int) -> datetime:
    return datetime(2026, 12, 15, hour, tzinfo=UTC)


def test_factory_creates_related_products_on_one_snapshot() -> None:
    storage = InMemoryStorage()
    with storage.create() as uow:
        factory = uow.repositories
        assert isinstance(factory, InMemoryRepositoryFactory)
        system = factory.systems().add(ITSystem("SYS-01", "ERP"))
        employee = factory.employees().add(Employee("Инженер", EmployeeRole.ENGINEER))
        approver = factory.employees().add(Employee("Согласующий", EmployeeRole.APPROVER))
        assert system.id == employee.id == 1
        assert approver.id == 2
        assert factory.systems().by_code("SYS-01") == system
        assert factory.employees().get(1) == employee
        window = factory.windows().add(MaintenanceWindow(1, at(10), at(12)))
        assert factory.windows().for_system(1) == [window]
        task = factory.tasks().add(MaintenanceTask(1, "Обновление"))
        assert task.id == 1
        task.assign_engineer(employee)
        task.submit_for_approval()
        factory.tasks().save(task)
        decision = factory.approvals().add(Approval(1, 2, ApprovalDecision.APPROVED, at(9)))
        history = factory.history().add(
            StatusHistory(1, 1, TaskStatus.DRAFT, TaskStatus.PENDING_APPROVAL, at(8))
        )
        task.approve()
        factory.tasks().save(task)
        approved_history = factory.history().add(
            StatusHistory(1, 2, TaskStatus.PENDING_APPROVAL, TaskStatus.APPROVED, at(9))
        )
        assert factory.tasks().get(1) is not task
        assert factory.approvals().for_task(1) == [decision]
        assert factory.history().for_task(1) == [history, approved_history]
        uow.commit()
    with storage.create() as uow:
        repos = uow.repositories
        assert repos.systems().get(1) == system
        assert repos.windows().get(1) == window
        restored = repos.tasks().get(1)
        assert restored is not None
        assert restored.get_status() is TaskStatus.APPROVED


def test_exit_without_commit_discards_all_changes() -> None:
    storage = InMemoryStorage()
    with storage.create() as uow:
        uow.repositories.systems().add(ITSystem("SYS-01", "ERP"))
    with storage.create() as uow:
        assert uow.repositories.systems().get(1) is None
        assert uow.repositories.systems().add(ITSystem("SYS-02", "BW")).id == 1
        uow.commit()


def test_exception_discards_uncommitted_changes() -> None:
    storage = InMemoryStorage()
    with pytest.raises(RuntimeError, match="сбой"):
        with storage.create() as uow:
            uow.repositories.systems().add(ITSystem("SYS-01", "ERP"))
            raise RuntimeError("сбой")
    with storage.create() as uow:
        assert uow.repositories.systems().by_code("SYS-01") is None


def test_explicit_rollback_closes_transaction() -> None:
    storage = InMemoryStorage()
    with storage.create() as uow:
        uow.repositories.systems().add(ITSystem("SYS-01", "ERP"))
        uow.rollback()
        with pytest.raises(RuntimeError, match="не активна"):
            uow.commit()
        with pytest.raises(RuntimeError, match="не активна"):
            _ = uow.repositories
    with storage.create() as uow:
        assert uow.repositories.systems().get(1) is None


def test_uow_cannot_be_entered_twice_or_committed_outside_context() -> None:
    storage = InMemoryStorage()
    uow = storage.create()
    with pytest.raises(RuntimeError, match="не активна"):
        uow.commit()
    with uow:
        with pytest.raises(RuntimeError, match="уже открыт"):
            with uow:
                pass
        uow.commit()
    with uow:
        assert uow.repositories.systems().get(1) is None


def test_stale_snapshot_cannot_overwrite_committed_transaction() -> None:
    storage = InMemoryStorage()
    with storage.create() as first, storage.create() as second:
        first.repositories.systems().add(ITSystem("SYS-01", "ERP"))
        second.repositories.systems().add(ITSystem("SYS-02", "BW"))
        first.commit()
        with pytest.raises(ConflictError, match="другой транзакцией"):
            second.commit()
    with storage.create() as uow:
        assert uow.repositories.systems().by_code("SYS-01") is not None
        assert uow.repositories.systems().by_code("SYS-02") is None


def test_mutating_returned_task_does_not_change_storage_without_save() -> None:
    storage = InMemoryStorage()
    with storage.create() as uow:
        repo = uow.repositories.tasks()
        stored = repo.add(MaintenanceTask(1, "Первоначальная работа"))
        stored.rename("Изменение без save")
        uow.commit()
    stored.rename("Изменение вне транзакции")
    with storage.create() as uow:
        loaded = uow.repositories.tasks().get(1)
        assert loaded is not None
        assert loaded.title == "Первоначальная работа"
        loaded.rename("Ещё одно изменение")
        uow.commit()
    with storage.create() as uow:
        loaded = uow.repositories.tasks().get(1)
        assert loaded is not None
        assert loaded.title == "Первоначальная работа"


def test_repository_rejects_existing_id_and_missing_saved_task() -> None:
    storage = InMemoryStorage()
    with storage.create() as uow:
        repo = uow.repositories.tasks()
        with pytest.raises(NotFoundError):
            repo.save(MaintenanceTask(1, "Не сохранена"))
        stored = repo.add(MaintenanceTask(1, "Обновление"))
        with pytest.raises(ConflictError):
            repo.add(stored)
        assert repo.list_page(50, 0).total == 1
        with pytest.raises(NotFoundError):
            repo.save(
                MaintenanceTask.restore(
                    id=100, window_id=1, title="Нет", status=TaskStatus.DRAFT
                )
            )
        with pytest.raises(DomainError):
            repo.list_page(0, 0)


def test_factory_after_commit_cannot_mutate_committed_snapshot() -> None:
    storage = InMemoryStorage()
    with storage.create() as uow:
        repo = uow.repositories.systems()
        repo.add(ITSystem("SYS-01", "ERP"))
        uow.commit()
    # Сохранённая ссылка на старый репозиторий не имеет доступа к опубликованным данным.
    repo.add(ITSystem("SYS-02", "BW"))
    with storage.create() as uow:
        assert uow.repositories.systems().by_code("SYS-02") is None
