"""Прикладные сценарии, права участников, история и атомарность изменений."""

from datetime import UTC, datetime

import pytest

from app.adapters.maintenance_memory import InMemoryHistoryRepository
from app.adapters.maintenance_uow import InMemoryStorage
from app.domain.enums import ApprovalDecision, EmployeeRole, TaskStatus
from app.domain.errors import ConflictError, DomainError, NotFoundError
from app.domain.maintenance import Employee, StatusHistory
from app.services.facade import MaintenanceFacade, create_maintenance_facade

COORDINATOR = 1
APPROVER = 2
ENGINEER = 3
OTHER_ENGINEER = 4


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 15, hour, minute, tzinfo=UTC)


@pytest.fixture
def storage() -> InMemoryStorage:
    result = InMemoryStorage()
    with result.create() as uow:
        repo = uow.repositories.employees()
        for name, role in (
            ("Координатор", EmployeeRole.COORDINATOR),
            ("Согласующий", EmployeeRole.APPROVER),
            ("Инженер 1", EmployeeRole.ENGINEER),
            ("Инженер 2", EmployeeRole.ENGINEER),
        ):
            repo.add(Employee(name, role))
        uow.commit()
    return result


@pytest.fixture
def planner(storage: InMemoryStorage) -> MaintenanceFacade:
    result = create_maintenance_facade(storage)
    result.register_system(COORDINATOR, "SYS-01", "ERP")
    result.plan_window(COORDINATOR, 1, at(10), at(12))
    return result


def pending_task(planner: MaintenanceFacade) -> int:
    task = planner.create_task(COORDINATOR, 1, "Обновление")
    assert task.id is not None
    planner.assign_engineer(COORDINATOR, task.id, ENGINEER)
    planner.submit_for_approval(COORDINATOR, task.id, at(8))
    return task.id


def approved_task(planner: MaintenanceFacade) -> int:
    task_id = pending_task(planner)
    planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    return task_id


def test_system_registration_and_duplicate_code(planner: MaintenanceFacade) -> None:
    system = planner.register_system(COORDINATOR, " SYS-02 ", " BW ")
    assert (system.id, system.code, system.name) == (2, "SYS-02", "BW")
    with pytest.raises(ConflictError):
        planner.register_system(COORDINATOR, "SYS-02", "Дубликат")
    assert planner.register_system(COORDINATOR, "SYS-03", "PI").id == 3


def test_windows_same_system_conflict_but_adjacent_and_other_system_allowed(
    planner: MaintenanceFacade,
) -> None:
    with pytest.raises(ConflictError):
        planner.plan_window(COORDINATOR, 1, at(11), at(13))
    adjacent = planner.plan_window(COORDINATOR, 1, at(12), at(14))
    assert adjacent.id == 2
    second_system = planner.register_system(COORDINATOR, "SYS-02", "BW")
    assert second_system.id is not None
    other = planner.plan_window(COORDINATOR, second_system.id, at(10), at(12))
    assert other.id == 3
    assert len(planner.list_windows()) == 3


def test_missing_system_and_invalid_window_are_rejected(planner: MaintenanceFacade) -> None:
    with pytest.raises(NotFoundError):
        planner.plan_window(COORDINATOR, 999, at(10), at(12))
    with pytest.raises(DomainError):
        planner.plan_window(COORDINATOR, 1, at(10), at(10))
    assert len(planner.list_windows()) == 1


def test_task_creation_rename_parallel_assignment_and_initial_history(
    planner: MaintenanceFacade,
) -> None:
    first = planner.create_task(COORDINATOR, 1, "Обновление")
    second = planner.create_task(COORDINATOR, 1, "Проверка")
    assert first.id == 1 and second.id == 2
    assert first.get_status() is TaskStatus.DRAFT
    assert planner.status_history(COORDINATOR, 1) == []
    renamed = planner.rename_task(COORDINATOR, 1, " Обновление БД ")
    assert renamed.title == "Обновление БД"
    planner.assign_engineer(COORDINATOR, 1, ENGINEER)
    planner.assign_engineer(COORDINATOR, 2, ENGINEER)
    assert [task.id for task in planner.list_tasks(ENGINEER).items] == [1, 2]
    assert planner.status_history(COORDINATOR, 1) == []


def test_task_missing_window_employee_and_task(planner: MaintenanceFacade) -> None:
    with pytest.raises(NotFoundError):
        planner.create_task(COORDINATOR, 999, "Обновление")
    with pytest.raises(NotFoundError):
        planner.create_task(999, 1, "Обновление")
    with pytest.raises(NotFoundError):
        planner.rename_task(COORDINATOR, 999, "Название")
    planner.create_task(COORDINATOR, 1, "Обновление")
    with pytest.raises(NotFoundError):
        planner.assign_engineer(COORDINATOR, 1, 999)
    with pytest.raises(DomainError):
        planner.assign_engineer(COORDINATOR, 1, APPROVER)
    with pytest.raises(DomainError):
        planner.submit_for_approval(COORDINATOR, 1, at(8))
    stored = planner.list_tasks(COORDINATOR).items[0]
    assert stored.get_status() is TaskStatus.DRAFT
    assert stored.engineer_id is None
    assert planner.status_history(COORDINATOR, 1) == []


@pytest.mark.parametrize("actor", [APPROVER, ENGINEER])
def test_noncoordinator_cannot_plan(planner: MaintenanceFacade, actor: int) -> None:
    with pytest.raises(DomainError):
        planner.register_system(actor, "SYS-02", "BW")
    with pytest.raises(DomainError):
        planner.plan_window(actor, 1, at(12), at(14))
    with pytest.raises(DomainError):
        planner.create_task(actor, 1, "Обновление")
    assert planner.list_tasks(COORDINATOR).total == 0


def test_revision_and_execution_record_complete_history(planner: MaintenanceFacade) -> None:
    task_id = pending_task(planner)
    returned = planner.decide(
        APPROVER, task_id, ApprovalDecision.RETURNED, at(8, 30), " Уточнить план "
    )
    assert returned.get_status() is TaskStatus.DRAFT
    assert returned.engineer_id == ENGINEER
    planner.rename_task(COORDINATOR, task_id, "Обновление с резервной копией")
    planner.assign_engineer(COORDINATOR, task_id, OTHER_ENGINEER)
    planner.submit_for_approval(COORDINATOR, task_id, at(8, 45))
    planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    planner.start(OTHER_ENGINEER, task_id, at(10))
    finished = planner.finish(OTHER_ENGINEER, task_id, True, "Готово", at(13))
    assert finished.get_status() is TaskStatus.COMPLETED
    assert finished.started_at == at(10) and finished.finished_at == at(13)
    assert finished.result_description == "Готово"
    decisions = planner.approval_history(COORDINATOR, task_id)
    assert [(d.decision, d.reason, d.approver_id, d.decided_at) for d in decisions] == [
        (ApprovalDecision.RETURNED, "Уточнить план", APPROVER, at(8, 30)),
        (ApprovalDecision.APPROVED, None, APPROVER, at(9)),
    ]
    history = planner.status_history(COORDINATOR, task_id)
    assert [(h.previous_status, h.new_status, h.employee_id, h.changed_at) for h in history] == [
        (TaskStatus.DRAFT, TaskStatus.PENDING_APPROVAL, COORDINATOR, at(8)),
        (TaskStatus.PENDING_APPROVAL, TaskStatus.DRAFT, APPROVER, at(8, 30)),
        (TaskStatus.DRAFT, TaskStatus.PENDING_APPROVAL, COORDINATOR, at(8, 45)),
        (TaskStatus.PENDING_APPROVAL, TaskStatus.APPROVED, APPROVER, at(9)),
        (TaskStatus.APPROVED, TaskStatus.IN_PROGRESS, OTHER_ENGINEER, at(10)),
        (TaskStatus.IN_PROGRESS, TaskStatus.COMPLETED, OTHER_ENGINEER, at(13)),
    ]


@pytest.mark.parametrize("decision", [ApprovalDecision.RETURNED, ApprovalDecision.REJECTED])
def test_negative_decision_requires_reason_and_does_not_create_records(
    planner: MaintenanceFacade,
    decision: ApprovalDecision,
) -> None:
    task_id = pending_task(planner)
    with pytest.raises(DomainError):
        planner.decide(APPROVER, task_id, decision, at(9), " ")
    assert planner.approval_history(COORDINATOR, task_id) == []
    assert len(planner.status_history(COORDINATOR, task_id)) == 1
    assert planner.list_tasks(COORDINATOR).items[0].get_status() is TaskStatus.PENDING_APPROVAL


def test_rejection_is_final(planner: MaintenanceFacade) -> None:
    task_id = pending_task(planner)
    rejected = planner.decide(APPROVER, task_id, ApprovalDecision.REJECTED, at(9), "Отменено")
    assert rejected.get_status() is TaskStatus.REJECTED
    with pytest.raises(ConflictError):
        planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9, 30))
    assert len(planner.approval_history(COORDINATOR, task_id)) == 1


def test_approval_and_execution_role_checks(planner: MaintenanceFacade) -> None:
    task_id = pending_task(planner)
    with pytest.raises(DomainError):
        planner.decide(COORDINATOR, task_id, ApprovalDecision.APPROVED, at(9))
    with pytest.raises(ConflictError):
        planner.start(ENGINEER, task_id, at(10))
    planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    with pytest.raises(ConflictError):
        planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    with pytest.raises(ConflictError):
        planner.rename_task(COORDINATOR, task_id, "Другое название")
    with pytest.raises(ConflictError):
        planner.assign_engineer(COORDINATOR, task_id, OTHER_ENGINEER)
    with pytest.raises(DomainError):
        planner.start(COORDINATOR, task_id, at(10))
    with pytest.raises(DomainError):
        planner.start(OTHER_ENGINEER, task_id, at(10))
    with pytest.raises(DomainError):
        planner.start(ENGINEER, task_id, at(12))
    assert len(planner.approval_history(COORDINATOR, task_id)) == 1
    assert len(planner.status_history(COORDINATOR, task_id)) == 2


def test_execution_failure_and_invalid_finish(planner: MaintenanceFacade) -> None:
    task_id = approved_task(planner)
    with pytest.raises(ConflictError):
        planner.finish(ENGINEER, task_id, True, "Готово", at(11))
    planner.start(ENGINEER, task_id, at(10))
    with pytest.raises(DomainError):
        planner.finish(OTHER_ENGINEER, task_id, True, "Готово", at(11))
    with pytest.raises(DomainError):
        planner.finish(ENGINEER, task_id, False, " ", at(11))
    failed = planner.finish(ENGINEER, task_id, False, "Выполнен откат", at(13))
    assert failed.get_status() is TaskStatus.FAILED
    assert failed.result_description == "Выполнен откат"
    assert len(planner.status_history(COORDINATOR, task_id)) == 4


def test_history_write_failure_rolls_back_approval_and_task(
    planner: MaintenanceFacade,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task_id = pending_task(planner)
    before = planner.status_history(COORDINATOR, task_id)

    def fail_add(self: InMemoryHistoryRepository, history: StatusHistory) -> StatusHistory:
        raise RuntimeError("Сбой записи истории")

    # В этот момент решение и новый статус уже находятся в рабочем снимке.
    with monkeypatch.context() as patch:
        patch.setattr(InMemoryHistoryRepository, "add", fail_add)
        with pytest.raises(RuntimeError, match="Сбой записи истории"):
            planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    assert planner.list_tasks(COORDINATOR).items[0].get_status() is TaskStatus.PENDING_APPROVAL
    assert planner.approval_history(COORDINATOR, task_id) == []
    assert planner.status_history(COORDINATOR, task_id) == before
    planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    assert len(planner.approval_history(COORDINATOR, task_id)) == 1


def test_invalid_timestamp_rolls_back_submission(planner: MaintenanceFacade) -> None:
    planner.create_task(COORDINATOR, 1, "Обновление")
    planner.assign_engineer(COORDINATOR, 1, ENGINEER)
    with pytest.raises(DomainError):
        planner.submit_for_approval(COORDINATOR, 1, at(8).replace(tzinfo=None))
    assert planner.list_tasks(COORDINATOR).items[0].get_status() is TaskStatus.DRAFT
    assert planner.status_history(COORDINATOR, 1) == []


def test_pagination_with_65_tasks(planner: MaintenanceFacade) -> None:
    for number in range(65):
        planner.create_task(COORDINATOR, 1, f"Работа {number + 1}")
    first = planner.list_tasks(COORDINATOR, limit=50, offset=0)
    second = planner.list_tasks(COORDINATOR, limit=50, offset=50)
    assert first.total == second.total == 65
    assert len(first.items) == 50 and len(second.items) == 15
    assert [task.id for task in first.items + second.items] == list(range(1, 66))
    assert planner.list_external_tasks(offset=65).items == ()
    assert planner.list_external_tasks(offset=65).total == 65


@pytest.mark.parametrize(("limit", "offset"), [(0, 0), (-1, 0), (50, -1)])
def test_invalid_pagination(planner: MaintenanceFacade, limit: int, offset: int) -> None:
    with pytest.raises(DomainError):
        planner.list_tasks(COORDINATOR, limit, offset)
    with pytest.raises(DomainError):
        planner.list_external_tasks(limit, offset)


def test_query_role_and_missing_records(planner: MaintenanceFacade) -> None:
    task_id = pending_task(planner)
    assert planner.list_tasks(APPROVER).total == 1
    assert planner.list_tasks(ENGINEER).total == 1
    assert planner.list_tasks(OTHER_ENGINEER).total == 0
    with pytest.raises(NotFoundError):
        planner.list_tasks(999)
    with pytest.raises(DomainError):
        planner.approval_history(ENGINEER, task_id)
    with pytest.raises(DomainError):
        planner.status_history(APPROVER, task_id)
    with pytest.raises(NotFoundError):
        planner.status_history(COORDINATOR, 999)
    with pytest.raises(NotFoundError):
        planner.approval_history(COORDINATOR, 999)


def test_commit_publish_failure_rolls_back_approval_and_task(
    planner: MaintenanceFacade,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task_id = pending_task(planner)
    before = planner.status_history(COORDINATOR, task_id)

    def fail_publish(self: InMemoryStorage, data: object, version: int) -> None:
        raise RuntimeError("Сбой публикации снимка")

    # Все изменения (статус, решение, история) уже записаны в рабочий снимок и готовы к commit.
    with monkeypatch.context() as patch:
        patch.setattr(InMemoryStorage, "_publish", fail_publish)
        with pytest.raises(RuntimeError, match="Сбой публикации снимка"):
            planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))

    assert planner.list_tasks(COORDINATOR).items[0].get_status() is TaskStatus.PENDING_APPROVAL
    assert planner.approval_history(COORDINATOR, task_id) == []
    assert planner.status_history(COORDINATOR, task_id) == before

    # После устранения сбоя повторное согласование проходит успешно.
    approved = planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    assert approved.get_status() is TaskStatus.APPROVED
    assert len(planner.approval_history(COORDINATOR, task_id)) == 1
    assert len(planner.status_history(COORDINATOR, task_id)) == len(before) + 1
    assert planner.list_tasks(COORDINATOR).items[0].get_status() is TaskStatus.APPROVED
