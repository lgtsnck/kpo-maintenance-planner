"""Фиксация поведения Maintenance Planner до рефакторинга."""

from datetime import UTC, datetime, timedelta, timezone
from typing import cast
from unittest import TestCase

from app.adapters.maintenance_memory import InMemoryTaskRepository, TableData
from app.adapters.maintenance_uow import InMemoryStorage
from app.domain.enums import ApprovalDecision, EmployeeRole, TaskStatus
from app.domain.errors import ConflictError, DomainError
from app.domain.maintenance import Employee
from app.domain.task import MaintenanceTask
from app.services.facade import MaintenanceFacade, create_maintenance_facade

COORDINATOR = 1
APPROVER = 2
ENGINEER = 3
OTHER_ENGINEER = 4


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 18, hour, minute, tzinfo=UTC)


def make_planner() -> MaintenanceFacade:
    storage = InMemoryStorage()
    with storage.create() as uow:
        employees = uow.repositories.employees()
        for name, role in (
            ("Координатор", EmployeeRole.COORDINATOR),
            ("Согласующий", EmployeeRole.APPROVER),
            ("Инженер 1", EmployeeRole.ENGINEER),
            ("Инженер 2", EmployeeRole.ENGINEER),
        ):
            employees.add(Employee(name, role))
        uow.commit()
    planner = create_maintenance_facade(storage)
    planner.register_system(COORDINATOR, "ERP", "ERP")
    planner.plan_window(COORDINATOR, 1, at(10), at(12))
    return planner


def pending_task(planner: MaintenanceFacade) -> int:
    task = planner.create_task(COORDINATOR, 1, "Обновление")
    assert task.id is not None
    planner.assign_engineer(COORDINATOR, task.id, ENGINEER)
    planner.submit_for_approval(COORDINATOR, task.id, at(8))
    return task.id


class TestMaintenanceBehavior(TestCase):
    def test_pagination_validation_and_filtered_page(self) -> None:
        planner = make_planner()
        for engineer_id in (ENGINEER, OTHER_ENGINEER, ENGINEER):
            task = planner.create_task(COORDINATOR, 1, "Обновление")
            assert task.id is not None
            planner.assign_engineer(COORDINATOR, task.id, engineer_id)

        page = planner.list_tasks(ENGINEER, limit=1, offset=1)
        assert [task.id for task in page.items] == [3]
        assert (page.total, page.limit, page.offset) == (2, 1, 1)
        assert planner.list_tasks(ENGINEER, limit=1, offset=2).items == ()
        assert planner.list_external_tasks().total == 3

        repository = InMemoryTaskRepository(TableData())
        for limit, offset in ((0, 0), (1, -1), (-1, 2)):
            with self.subTest(limit=limit, offset=offset):
                # Проверка пагинации выполняется до поиска сотрудника.
                with self.assertRaisesRegex(DomainError, "^Размер страницы должен"):
                    planner.list_tasks(999, limit, offset)
                with self.assertRaisesRegex(DomainError, "^Размер страницы должен"):
                    planner.list_external_tasks(limit, offset)
                with self.assertRaisesRegex(DomainError, "^Некорректные параметры пагинации$"):
                    repository.list_page(limit, offset)

    def test_approval_decisions_and_history(self) -> None:
        for decision, status, reason in (
            (ApprovalDecision.APPROVED, TaskStatus.APPROVED, None),
            (ApprovalDecision.REJECTED, TaskStatus.REJECTED, " Уточнить риски "),
            (ApprovalDecision.RETURNED, TaskStatus.DRAFT, " Уточнить план "),
        ):
            with self.subTest(decision=decision):
                planner = make_planner()
                task_id = pending_task(planner)
                task = planner.decide(APPROVER, task_id, decision, at(9), reason)
                assert task.get_status() is status
                assert task.engineer_id == ENGINEER
                approval = planner.approval_history(COORDINATOR, task_id)[0]
                assert approval.decision is decision
                assert approval.reason == (reason.strip() if reason is not None else None)
                assert approval.approver_id == APPROVER
                assert approval.decided_at == at(9)
                history = planner.status_history(COORDINATOR, task_id)
                assert len(history) == 2
                assert history[-1].previous_status is TaskStatus.PENDING_APPROVAL
                assert history[-1].new_status is status

    def test_invalid_approval_does_not_change_task_or_history(self) -> None:
        planner = make_planner()
        task_id = pending_task(planner)
        history = planner.status_history(COORDINATOR, task_id)
        with self.assertRaisesRegex(DomainError, "^Для отклонения или возврата"):
            planner.decide(APPROVER, task_id, ApprovalDecision.RETURNED, at(9), " ")
        with self.assertRaisesRegex(DomainError, "^Неизвестное решение согласующего$"):
            planner.decide(APPROVER, task_id, cast(ApprovalDecision, "APPROVED"), at(9))
        task = planner.list_tasks(COORDINATOR).items[0]
        assert task.get_status() is TaskStatus.PENDING_APPROVAL
        assert planner.approval_history(COORDINATOR, task_id) == []
        assert planner.status_history(COORDINATOR, task_id) == history

    def test_restore_validation_order(self) -> None:
        with self.assertRaisesRegex(DomainError, "^Для данного статуса"):
            MaintenanceTask.restore(
                id=1, window_id=1, title="Обновление", status=TaskStatus.COMPLETED
            )
        with self.assertRaisesRegex(DomainError, "^Время начала"):
            MaintenanceTask.restore(
                id=1,
                window_id=1,
                title="Обновление",
                status=TaskStatus.COMPLETED,
                engineer_id=ENGINEER,
            )
        with self.assertRaisesRegex(DomainError, "^Время окончания"):
            MaintenanceTask.restore(
                id=1,
                window_id=1,
                title="Обновление",
                status=TaskStatus.COMPLETED,
                engineer_id=ENGINEER,
                started_at=at(10),
            )
        with self.assertRaisesRegex(DomainError, "^Описание результата"):
            MaintenanceTask.restore(
                id=1,
                window_id=1,
                title="Обновление",
                status=TaskStatus.COMPLETED,
                engineer_id=ENGINEER,
                started_at=at(10),
                finished_at=at(11),
            )

    def test_repository_add_preserves_full_task_state_and_isolation(self) -> None:
        planner = make_planner()
        task_id = pending_task(planner)
        planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
        planner.start(ENGINEER, task_id, at(10))
        completed = planner.finish(ENGINEER, task_id, True, " Готово ", at(13))

        fresh = MaintenanceTask(completed.window_id, completed.title)
        employee = Employee("Инженер", EmployeeRole.ENGINEER, id=ENGINEER)
        fresh.assign_engineer(employee)
        fresh.submit_for_approval()
        fresh.approve()
        fresh.start(employee, planner.list_windows()[0], at(10))
        fresh.finish(employee, True, " Готово ", at(13))

        repository = InMemoryTaskRepository(TableData())
        stored = repository.add(fresh)
        assert fresh.id is None
        assert stored.id == 1
        assert stored.get_status() is TaskStatus.COMPLETED
        assert stored.window_id == completed.window_id
        assert stored.title == completed.title
        assert stored.engineer_id == completed.engineer_id
        assert stored.started_at == completed.started_at
        assert stored.finished_at == completed.finished_at
        assert stored.result_description == completed.result_description
        read_back = repository.get(1)
        assert read_back is not None
        assert read_back is not stored
        assert read_back.get_status() is TaskStatus.COMPLETED
        assert read_back.result_description == "Готово"

        draft = repository.add(MaintenanceTask(1, "Черновик"))
        draft.rename("Несохранённое изменение")
        assert draft.id is not None
        original = repository.get(draft.id)
        assert original is not None
        assert original.title == "Черновик"

    def test_finish_validation_order_and_normalized_result(self) -> None:
        planner = make_planner()
        task_id = pending_task(planner)
        planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
        planner.start(ENGINEER, task_id, at(10))
        before = planner.status_history(COORDINATOR, task_id)

        with self.assertRaisesRegex(DomainError, "^Выполнять работу может"):
            planner.finish(OTHER_ENGINEER, task_id, False, "", at(9))
        with self.assertRaisesRegex(DomainError, "^Описание результата"):
            planner.finish(ENGINEER, task_id, False, "", at(9))
        with self.assertRaisesRegex(DomainError, "^Окончание работы"):
            planner.finish(ENGINEER, task_id, False, "Ошибка", at(9))
        assert planner.status_history(COORDINATOR, task_id) == before

        local_finish = datetime(2026, 12, 18, 17, tzinfo=timezone(timedelta(hours=4)))
        failed = planner.finish(ENGINEER, task_id, False, " Ошибка ", local_finish)
        assert failed.get_status() is TaskStatus.FAILED
        assert failed.finished_at == at(13)
        assert failed.finished_at.tzinfo is UTC
        assert failed.result_description == "Ошибка"
        assert len(planner.status_history(COORDINATOR, task_id)) == len(before) + 1

    def test_restore_validation_order_dates_and_result_text(self) -> None:
        with self.assertRaisesRegex(DomainError, "^Окончание работы"):
            MaintenanceTask.restore(
                id=1,
                window_id=1,
                title="Обновление",
                status=TaskStatus.COMPLETED,
                engineer_id=ENGINEER,
                started_at=at(11),
                finished_at=at(10),
                result_description="Готово",
            )
        with self.assertRaisesRegex(DomainError, "^Описание результата"):
            MaintenanceTask.restore(
                id=1,
                window_id=1,
                title="Обновление",
                status=TaskStatus.COMPLETED,
                engineer_id=ENGINEER,
                started_at=at(10),
                finished_at=at(11),
                result_description=" ",
            )
        with self.assertRaisesRegex(
                DomainError, "^Описание результата: значение не может быть пустым$"
        ):
            MaintenanceTask.restore(
                id=1,
                window_id=1,
                title="Обновление",
                status=TaskStatus.COMPLETED,
                engineer_id=ENGINEER,
                started_at=at(11),
                finished_at=at(10),
                result_description=" ",
            )

    def test_start_validation_order_and_normalized_time(self) -> None:
        planner = make_planner()
        task_id = pending_task(planner)
        planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
        before = planner.status_history(COORDINATOR, task_id)

        with self.assertRaisesRegex(DomainError, "^Выполнять работу может"):
            planner.start(OTHER_ENGINEER, task_id, at(9))
        with self.assertRaisesRegex(DomainError, "^Начало выполнения допускается"):
            planner.start(ENGINEER, task_id, at(9))
        with self.assertRaisesRegex(DomainError, "^Начало выполнения допускается"):
            planner.start(ENGINEER, task_id, at(12))
        assert planner.status_history(COORDINATOR, task_id) == before

        local_start = datetime(2026, 12, 18, 14, 30, tzinfo=timezone(timedelta(hours=4)))
        started = planner.start(ENGINEER, task_id, local_start)
        assert started.get_status() is TaskStatus.IN_PROGRESS
        assert started.started_at == at(10, 30)
        assert started.started_at is not None
        assert started.started_at.tzinfo is UTC
        assert len(planner.status_history(COORDINATOR, task_id)) == len(before) + 1

    def test_system_code_normalization_and_adjacent_windows(self) -> None:
        planner = make_planner()
        with self.assertRaisesRegex(ConflictError, "уже зарегистрирована"):
            planner.register_system(COORDINATOR, " ERP ", "Дубликат")

        adjacent = planner.plan_window(COORDINATOR, 1, at(12), at(14))
        assert adjacent.id == 2
        with self.assertRaisesRegex(ConflictError, "пересекается"):
            planner.plan_window(COORDINATOR, 1, at(13, 59), at(15))

    def test_forbidden_transition_raises_conflict_error_with_status(self) -> None:
        planner = make_planner()
        task = planner.create_task(COORDINATOR, 1, "Обновление")
        assert task.id is not None
        planner.assign_engineer(COORDINATOR, task.id, ENGINEER)

        with self.assertRaisesRegex(
                ConflictError,
                "^Начало выполнения: операция недопустима в статусе DRAFT$",
        ):
            planner.start(ENGINEER, task.id, at(10))
        assert planner.status_history(COORDINATOR, task.id) == []