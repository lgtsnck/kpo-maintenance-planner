"""Проверка новых сценариев чтения независимо от СУБД."""

from datetime import UTC, datetime

import pytest

from app.adapters.maintenance_uow import InMemoryStorage
from app.domain.enums import ApprovalDecision, EmployeeRole, TaskStatus
from app.domain.errors import DomainError, ForbiddenError
from app.domain.maintenance import Employee
from app.services.facade import MaintenanceFacade, create_maintenance_facade


def at(hour: int) -> datetime:
    return datetime(2026, 12, 19, hour, tzinfo=UTC)


@pytest.fixture
def planner() -> MaintenanceFacade:
    storage = InMemoryStorage()
    with storage.create() as uow:
        repo = uow.repositories.employees()
        for name, role in (
            ("Координатор", EmployeeRole.COORDINATOR),
            ("Согласующий", EmployeeRole.APPROVER),
            ("Инженер 1", EmployeeRole.ENGINEER),
            ("Инженер 2", EmployeeRole.ENGINEER),
        ):
            repo.add(Employee(name, role))
        uow.commit()
    facade = create_maintenance_facade(storage)
    facade.register_system(1, "ERP", "Система ERP")
    facade.plan_window(1, 1, at(10), at(12))
    facade.plan_window(1, 1, at(12), at(14))
    facade.create_task(1, 1, "Обновление")
    return facade


def test_card_respects_engineer_assignment(planner: MaintenanceFacade) -> None:
    assert planner.get_task(1, 1).id == 1
    assert planner.get_task(2, 1).id == 1
    with pytest.raises(ForbiddenError):
        planner.get_task(3, 1)
    planner.assign_engineer(1, 1, 3)
    assert planner.get_task(3, 1).id == 1
    with pytest.raises(ForbiddenError):
        planner.get_task(4, 1)


def test_window_and_history_pages(planner: MaintenanceFacade) -> None:
    windows = planner.list_windows_page(1, 1)
    assert (windows.total, windows.limit, windows.offset) == (2, 1, 1)
    assert [item.id for item in windows.items] == [2]
    assert planner.list_windows_page(1, 2).items == ()
    planner.assign_engineer(1, 1, 3)
    planner.submit_for_approval(1, 1, at(8))
    planner.decide(2, 1, ApprovalDecision.RETURNED, at(9), "Уточнить")
    planner.submit_for_approval(1, 1, at(9))
    planner.decide(2, 1, ApprovalDecision.APPROVED, at(10))
    approvals = planner.approval_history_page(1, 1, 1, 1)
    assert approvals.total == 2
    assert [item.decision for item in approvals.items] == [ApprovalDecision.APPROVED]
    history = planner.status_history_page(1, 1, 1, 3)
    assert history.total == 4
    assert [item.new_status for item in history.items] == [TaskStatus.APPROVED]
    with pytest.raises(ForbiddenError):
        planner.status_history_page(3, 1)
    with pytest.raises(DomainError):
        planner.list_windows_page(0, 0)
