"""Проверки жизненного цикла технической работы и паттерна State."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.domain.enums import EmployeeRole, TaskStatus
from app.domain.errors import ConflictError, DomainError
from app.domain.maintenance import Employee, MaintenanceWindow
from app.domain.task import MaintenanceTask
from app.domain.task_states import TerminalState


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 10, hour, minute, tzinfo=UTC)


def engineer(employee_id: int = 1) -> Employee:
    return Employee(name="Инженер", role=EmployeeRole.ENGINEER, id=employee_id)


def window(window_id: int = 1) -> MaintenanceWindow:
    return MaintenanceWindow(id=window_id, system_id=1, start_at=at(10), end_at=at(12))


def task_in(status: TaskStatus) -> MaintenanceTask:
    """Создаёт работу через разрешённые бизнес-операции, а не подмену состояния."""
    task = MaintenanceTask(window_id=1, title="Обновление системы")
    if status is TaskStatus.DRAFT:
        return task
    task.assign_engineer(engineer())
    task.submit_for_approval()
    if status is TaskStatus.PENDING_APPROVAL:
        return task
    if status is TaskStatus.REJECTED:
        task.reject("Нет разрешения")
        return task
    task.approve()
    if status is TaskStatus.APPROVED:
        return task
    task.start(engineer(), window(), at(10))
    if status is not TaskStatus.IN_PROGRESS:
        task.finish(engineer(), status is TaskStatus.COMPLETED, "Результат", at(11))
    return task


def snapshot(task: MaintenanceTask) -> tuple[object, ...]:
    """Фиксирует наблюдаемые данные до операции, которая должна быть отклонена."""
    return (
        task.id,
        task.window_id,
        task.title,
        task.engineer_id,
        task.get_status(),
        task.started_at,
        task.finished_at,
        task.result_description,
    )


def test_new_task_is_draft() -> None:
    task = MaintenanceTask(window_id=1, title=" Обновление системы ")
    assert task.title == "Обновление системы"
    assert task.window_id == 1
    assert task.id is None
    assert task.get_status() is TaskStatus.DRAFT
    assert task.engineer_id is None
    assert task.started_at is None
    assert task.finished_at is None
    assert task.result_description is None


@pytest.mark.parametrize("title", ["", " \t "])
def test_task_rejects_empty_title(title: str) -> None:
    with pytest.raises(DomainError):
        MaintenanceTask(window_id=1, title=title)


def test_draft_can_be_edited_and_reassigned() -> None:
    task = task_in(TaskStatus.DRAFT)
    task.rename(" Новый план ")
    task.assign_engineer(engineer())
    task.assign_engineer(engineer(2))
    assert task.title == "Новый план"
    assert task.engineer_id == 2
    assert task.get_status() is TaskStatus.DRAFT


def test_invalid_rename_leaves_task_unchanged() -> None:
    task = task_in(TaskStatus.DRAFT)
    before = snapshot(task)
    with pytest.raises(DomainError):
        task.rename(" ")
    assert snapshot(task) == before


@pytest.mark.parametrize(
    "employee",
    [
        Employee(name="Координатор", role=EmployeeRole.COORDINATOR, id=2),
        Employee(name="Согласующий", role=EmployeeRole.APPROVER, id=2),
        Employee(name="Новый инженер", role=EmployeeRole.ENGINEER),
    ],
)
def test_invalid_assignment_preserves_previous_engineer(employee: Employee) -> None:
    task = task_in(TaskStatus.DRAFT)
    task.assign_engineer(engineer())
    before = snapshot(task)
    with pytest.raises(DomainError):
        task.assign_engineer(employee)
    assert snapshot(task) == before


def test_submission_requires_engineer() -> None:
    task = task_in(TaskStatus.DRAFT)
    before = snapshot(task)
    with pytest.raises(DomainError):
        task.submit_for_approval()
    assert snapshot(task) == before


def test_draft_can_be_submitted() -> None:
    task = task_in(TaskStatus.DRAFT)
    task.assign_engineer(engineer())
    task.submit_for_approval()
    assert task.get_status() is TaskStatus.PENDING_APPROVAL
    assert task.engineer_id == 1


def test_pending_task_can_be_approved() -> None:
    task = task_in(TaskStatus.PENDING_APPROVAL)
    task.approve()
    assert task.get_status() is TaskStatus.APPROVED


def test_pending_task_can_be_rejected() -> None:
    task = task_in(TaskStatus.PENDING_APPROVAL)
    task.reject("Нет разрешения")
    assert task.get_status() is TaskStatus.REJECTED
    assert task.started_at is None


def test_return_to_draft_preserves_assignment() -> None:
    task = task_in(TaskStatus.PENDING_APPROVAL)
    task.return_for_revision("Уточнить план")
    assert task.get_status() is TaskStatus.DRAFT
    assert task.engineer_id == 1
    assert task.title == "Обновление системы"


@pytest.mark.parametrize("operation", ["reject", "return_for_revision"])
@pytest.mark.parametrize("reason", ["", " \t "])
def test_negative_decision_requires_reason(operation: str, reason: str) -> None:
    task = task_in(TaskStatus.PENDING_APPROVAL)
    before = snapshot(task)
    with pytest.raises(DomainError):
        if operation == "reject":
            task.reject(reason)
        else:
            task.return_for_revision(reason)
    assert snapshot(task) == before


@pytest.mark.parametrize("moment", [at(10), at(11, 59)])
def test_approved_task_can_start_inside_window(moment: datetime) -> None:
    task = task_in(TaskStatus.APPROVED)
    task.start(engineer(), window(), moment)
    assert task.get_status() is TaskStatus.IN_PROGRESS
    assert task.started_at == moment


def test_start_normalizes_time() -> None:
    task = task_in(TaskStatus.APPROVED)
    moment = datetime(2026, 12, 10, 14, tzinfo=timezone(timedelta(hours=4)))
    task.start(engineer(), window(), moment)
    assert task.started_at == at(10)
    assert task.started_at is not None
    assert task.started_at.tzinfo is UTC


@pytest.mark.parametrize("moment", [at(9, 59), at(12), at(13), at(10).replace(tzinfo=None)])
def test_start_rejects_invalid_time(moment: datetime) -> None:
    task = task_in(TaskStatus.APPROVED)
    before = snapshot(task)
    with pytest.raises(DomainError):
        task.start(engineer(), window(), moment)
    assert snapshot(task) == before


def test_start_rejects_wrong_window() -> None:
    task = task_in(TaskStatus.APPROVED)
    before = snapshot(task)
    with pytest.raises(DomainError):
        task.start(engineer(), window(2), at(10))
    assert snapshot(task) == before


@pytest.mark.parametrize(
    "employee",
    [
        engineer(2),
        Employee(name="Инженер без ID", role=EmployeeRole.ENGINEER),
        Employee(name="Координатор", role=EmployeeRole.COORDINATOR, id=1),
    ],
)
@pytest.mark.parametrize("operation", ["start", "finish"])
def test_only_assigned_engineer_can_execute(employee: Employee, operation: str) -> None:
    task = task_in(TaskStatus.APPROVED if operation == "start" else TaskStatus.IN_PROGRESS)
    before = snapshot(task)
    with pytest.raises(DomainError):
        if operation == "start":
            task.start(employee, window(), at(10))
        else:
            task.finish(employee, True, "Готово", at(11))
    assert snapshot(task) == before


@pytest.mark.parametrize(
    ("success", "status"), [(True, TaskStatus.COMPLETED), (False, TaskStatus.FAILED)]
)
def test_finish_records_result_after_window(success: bool, status: TaskStatus) -> None:
    task = task_in(TaskStatus.IN_PROGRESS)
    task.finish(engineer(), success, " Результат работ ", at(13))
    assert task.get_status() is status
    assert task.started_at == at(10)
    assert task.finished_at == at(13)
    assert task.result_description == "Результат работ"


@pytest.mark.parametrize(
    ("description", "moment"),
    [("", at(11)), (" ", at(11)), ("Готово", at(9)), ("Готово", at(11).replace(tzinfo=None))],
)
def test_invalid_finish_does_not_change_task(description: str, moment: datetime) -> None:
    task = task_in(TaskStatus.IN_PROGRESS)
    before = snapshot(task)
    with pytest.raises(DomainError):
        task.finish(engineer(), True, description, moment)
    assert snapshot(task) == before


# Матрица из ADR 0003: все операции, не разрешённые для конкретного состояния.
ALLOWED = {
    TaskStatus.DRAFT: {"rename", "assign", "submit"},
    TaskStatus.PENDING_APPROVAL: {"approve", "reject", "return"},
    TaskStatus.APPROVED: {"start"},
    TaskStatus.IN_PROGRESS: {"finish"},
    TaskStatus.REJECTED: set(),
    TaskStatus.COMPLETED: set(),
    TaskStatus.FAILED: set(),
}
OPERATIONS = ("rename", "assign", "submit", "approve", "reject", "return", "start", "finish")


@pytest.mark.parametrize(
    ("status", "operation"),
    [(status, op) for status in TaskStatus for op in OPERATIONS if op not in ALLOWED[status]],
)
def test_forbidden_operation_leaves_task_unchanged(status: TaskStatus, operation: str) -> None:
    task = task_in(status)
    # У черновика есть инженер, чтобы запрет проверялся именно по состоянию.
    if status is TaskStatus.DRAFT:
        task.assign_engineer(engineer())
    actions = {
        "rename": lambda: task.rename("Новый план"),
        "assign": lambda: task.assign_engineer(engineer(2)),
        "submit": task.submit_for_approval,
        "approve": task.approve,
        "reject": lambda: task.reject("Причина"),
        "return": lambda: task.return_for_revision("Причина"),
        "start": lambda: task.start(engineer(), window(), at(10)),
        "finish": lambda: task.finish(engineer(), True, "Готово", at(11)),
    }
    before = snapshot(task)
    with pytest.raises(ConflictError):
        actions[operation]()
    assert snapshot(task) == before


@pytest.mark.parametrize("status", list(TaskStatus))
def test_restore_preserves_state_and_data(status: TaskStatus) -> None:
    original = task_in(status)
    restored = MaintenanceTask.restore(
        id=42,
        window_id=original.window_id,
        title=original.title,
        status=original.get_status(),
        engineer_id=original.engineer_id,
        started_at=original.started_at,
        finished_at=original.finished_at,
        result_description=original.result_description,
    )
    assert restored.id == 42
    assert snapshot(restored)[1:] == snapshot(original)[1:]


def test_restored_pending_task_can_be_approved() -> None:
    task = MaintenanceTask.restore(
        id=42, window_id=1, title="Работа", status=TaskStatus.PENDING_APPROVAL, engineer_id=1
    )
    task.approve()
    assert task.get_status() is TaskStatus.APPROVED
    assert task.id == 42


@pytest.mark.parametrize(
    ("status", "engineer_id", "started_at", "finished_at", "result"),
    [
        (TaskStatus.APPROVED, None, None, None, None),
        (TaskStatus.DRAFT, None, at(10), None, None),
        (TaskStatus.IN_PROGRESS, 1, None, None, None),
        (TaskStatus.IN_PROGRESS, 1, at(10), at(11), None),
        (TaskStatus.COMPLETED, 1, at(10), None, "Готово"),
        (TaskStatus.COMPLETED, 1, at(10), at(11), None),
        (TaskStatus.FAILED, 1, at(10), at(9), "Ошибка"),
        (TaskStatus.REJECTED, 1, None, None, "Ошибка"),
        (TaskStatus.COMPLETED, 1, at(10), at(11), " "),
    ],
)
def test_restore_rejects_inconsistent_data(
    status: TaskStatus,
    engineer_id: int | None,
    started_at: datetime | None,
    finished_at: datetime | None,
    result: str | None,
) -> None:
    with pytest.raises(DomainError):
        MaintenanceTask.restore(
            id=42,
            window_id=1,
            title="Работа",
            status=status,
            engineer_id=engineer_id,
            started_at=started_at,
            finished_at=finished_at,
            result_description=result,
        )


def test_terminal_state_rejects_nonterminal_status() -> None:
    with pytest.raises(DomainError):
        TerminalState(TaskStatus.DRAFT)


def test_full_task_lifecycle_with_revision() -> None:
    first_engineer = engineer(1)
    second_engineer = engineer(2)
    maintenance_window = window(1)

    task = MaintenanceTask(window_id=1, title="Обновление БД")
    assert task.get_status() is TaskStatus.DRAFT

    task.assign_engineer(first_engineer)
    assert task.engineer_id == 1

    task.submit_for_approval()
    assert task.get_status() is TaskStatus.PENDING_APPROVAL

    task.return_for_revision("Требуется уточнить план отката и сменить исполнителя")
    assert task.get_status() is TaskStatus.DRAFT
    assert task.engineer_id == 1

    task.rename("Обновление БД с резервным копированием")
    task.assign_engineer(second_engineer)
    assert task.title == "Обновление БД с резервным копированием"
    assert task.engineer_id == 2

    task.submit_for_approval()
    assert task.get_status() is TaskStatus.PENDING_APPROVAL
    task.approve()
    assert task.get_status() is TaskStatus.APPROVED

    start_time = at(10, 30)
    task.start(second_engineer, maintenance_window, start_time)
    assert task.get_status() is TaskStatus.IN_PROGRESS
    assert task.started_at == start_time

    finish_time = at(13, 0)
    task.finish(second_engineer, True, "Работы выполнены в полном объёме", finish_time)
    assert task.get_status() is TaskStatus.COMPLETED
    assert task.started_at == start_time
    assert task.finished_at == finish_time
    assert task.result_description == "Работы выполнены в полном объёме"
    assert task.title == "Обновление БД с резервным копированием"
    assert task.engineer_id == 2
