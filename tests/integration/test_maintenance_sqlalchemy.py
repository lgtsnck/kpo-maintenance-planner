"""Сопоставление хранилищ и проверки транзакций SQLAlchemy."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier

import pytest
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import Session

from app.adapters.maintenance_uow import InMemoryStorage
from app.db.base import Base
from app.db.mapping import as_utc, optional_utc
from app.db.repository import SqlHistoryRepository
from app.db.session import make_engine, make_session_factory
from app.db.uow import SqlAlchemyUnitOfWorkFactory
from app.domain.enums import ApprovalDecision, EmployeeRole, TaskStatus
from app.domain.errors import ConflictError, DomainError, NotFoundError
from app.domain.maintenance import Employee, ITSystem, StatusHistory
from app.domain.maintenance_ports import UnitOfWorkFactory
from app.domain.task import MaintenanceTask
from app.services.facade import MaintenanceFacade, create_maintenance_facade

COORDINATOR = 1
APPROVER = 2
ENGINEER = 3
OTHER_ENGINEER = 4


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 19, hour, minute, tzinfo=UTC)


@pytest.fixture
def sql_factory(tmp_path: Path) -> Iterator[SqlAlchemyUnitOfWorkFactory]:
    engine = make_engine(f"sqlite:///{tmp_path / 'planner.db'}")
    Base.metadata.create_all(engine)
    try:
        yield SqlAlchemyUnitOfWorkFactory(make_session_factory(engine))
    finally:
        engine.dispose()


@pytest.fixture(params=["memory", "sqlite"])
def storage(request: pytest.FixtureRequest) -> UnitOfWorkFactory:
    if request.param == "memory":
        return InMemoryStorage()
    factory: SqlAlchemyUnitOfWorkFactory = request.getfixturevalue("sql_factory")
    return factory


def make_planner(storage: UnitOfWorkFactory) -> MaintenanceFacade:
    with storage.create() as uow:
        for name, role in (
            ("Координатор", EmployeeRole.COORDINATOR),
            ("Согласующий", EmployeeRole.APPROVER),
            ("Инженер 1", EmployeeRole.ENGINEER),
            ("Инженер 2", EmployeeRole.ENGINEER),
        ):
            uow.repositories.employees().add(Employee(name, role))
        uow.commit()
    planner = create_maintenance_facade(storage)
    planner.register_system(COORDINATOR, "ERP", "Система ERP")
    planner.plan_window(COORDINATOR, 1, at(10), at(12))
    return planner


def pending_task(planner: MaintenanceFacade) -> int:
    task = planner.create_task(COORDINATOR, 1, "Обновление")
    assert task.id is not None
    planner.assign_engineer(COORDINATOR, task.id, ENGINEER)
    planner.submit_for_approval(COORDINATOR, task.id, at(8))
    return task.id


def test_same_lifecycle_and_history_for_both_storages(storage: UnitOfWorkFactory) -> None:
    planner = make_planner(storage)
    task_id = pending_task(planner)
    planner.decide(APPROVER, task_id, ApprovalDecision.RETURNED, at(8, 15), " Уточнить план ")
    planner.rename_task(COORDINATOR, task_id, "Обновление с резервной копией")
    planner.submit_for_approval(COORDINATOR, task_id, at(8, 30))
    planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    local = timezone(timedelta(hours=4))
    planner.start(ENGINEER, task_id, at(10, 30).astimezone(local))
    planner.finish(ENGINEER, task_id, True, " Готово ", at(11).astimezone(local))

    restored = planner.list_tasks(COORDINATOR).items[0]
    assert restored.id == task_id
    assert restored.title == "Обновление с резервной копией"
    assert restored.engineer_id == ENGINEER
    assert restored.get_status() is TaskStatus.COMPLETED
    assert restored.started_at == at(10, 30)
    assert restored.finished_at == at(11)
    assert restored.started_at is not None and restored.started_at.tzinfo is UTC
    assert restored.finished_at is not None and restored.finished_at.tzinfo is UTC
    assert restored.result_description == "Готово"

    approvals = planner.approval_history(COORDINATOR, task_id)
    assert [entry.decision for entry in approvals] == [
        ApprovalDecision.RETURNED,
        ApprovalDecision.APPROVED,
    ]
    assert approvals[0].reason == "Уточнить план"
    assert approvals[1].reason is None
    assert all(entry.decided_at.tzinfo is UTC for entry in approvals)
    history = planner.status_history(COORDINATOR, task_id)
    assert [entry.new_status for entry in history] == [
        TaskStatus.PENDING_APPROVAL,
        TaskStatus.DRAFT,
        TaskStatus.PENDING_APPROVAL,
        TaskStatus.APPROVED,
        TaskStatus.IN_PROGRESS,
        TaskStatus.COMPLETED,
    ]
    assert all(entry.changed_at.tzinfo is UTC for entry in history)
    assert [entry.id for entry in history] == list(range(1, 7))
    window = planner.list_windows()[0]
    assert window.start_at == at(10) and window.start_at.tzinfo is UTC
    assert window.end_at == at(12) and window.end_at.tzinfo is UTC


def test_same_planning_conflicts_and_rights(storage: UnitOfWorkFactory) -> None:
    planner = make_planner(storage)
    with pytest.raises(ConflictError, match="уже зарегистрирована"):
        planner.register_system(COORDINATOR, " ERP ", "Дубликат")
    with pytest.raises(ConflictError, match="пересекается"):
        planner.plan_window(COORDINATOR, 1, at(11), at(13))
    assert planner.plan_window(COORDINATOR, 1, at(12), at(14)).id == 2
    with pytest.raises(DomainError, match="ролью"):
        planner.create_task(ENGINEER, 1, "Нет доступа")
    with pytest.raises(NotFoundError, match="не найдено"):
        planner.create_task(COORDINATOR, 999, "Нет окна")

    task_id = pending_task(planner)
    planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    before = planner.status_history(COORDINATOR, task_id)
    with pytest.raises(DomainError, match="Выполнять работу может"):
        planner.start(OTHER_ENGINEER, task_id, at(10))
    with pytest.raises(DomainError, match="Начало выполнения допускается"):
        planner.start(ENGINEER, task_id, at(12))
    assert planner.status_history(COORDINATOR, task_id) == before
    assert planner.list_tasks(COORDINATOR).items[0].get_status() is TaskStatus.APPROVED


def test_same_filtered_pagination(storage: UnitOfWorkFactory) -> None:
    planner = make_planner(storage)
    for number in range(1, 6):
        task = planner.create_task(COORDINATOR, 1, f"Работа {number}")
        assert task.id == number
        engineer = ENGINEER if number % 2 else OTHER_ENGINEER
        planner.assign_engineer(COORDINATOR, number, engineer)
    planner.create_task(COORDINATOR, 1, "Без назначения")
    page = planner.list_tasks(ENGINEER, limit=1, offset=1)
    assert (page.total, page.limit, page.offset) == (3, 1, 1)
    assert [item.id for item in page.items] == [3]
    empty = planner.list_tasks(ENGINEER, limit=2, offset=10)
    assert empty.total == 3 and empty.items == ()
    assert [item.id for item in planner.list_external_tasks(2, 1).items] == [2, 3]
    assert planner.list_tasks(COORDINATOR).total == 6
    with pytest.raises(DomainError, match="Размер страницы"):
        planner.list_tasks(COORDINATOR, limit=0)


def test_same_repository_identity_and_detached_task(storage: UnitOfWorkFactory) -> None:
    make_planner(storage)
    with storage.create() as uow:
        repo = uow.repositories.tasks()
        original = MaintenanceTask(1, "Первоначальная работа")
        task = repo.add(original)
        assert original.id is None and task.id == 1
        with pytest.raises(ConflictError, match="идентификатор"):
            repo.add(task)
        with pytest.raises(NotFoundError, match="не найдена"):
            repo.save(original)
        with pytest.raises(NotFoundError, match="не найдена"):
            repo.save(
                MaintenanceTask.restore(id=999, window_id=1, title="Нет", status=TaskStatus.DRAFT)
            )
        with pytest.raises(DomainError, match="параметры пагинации"):
            repo.list_page(0, 0)
        task.rename("Не сохранять")
        uow.commit()
    with storage.create() as uow:
        repo = uow.repositories.tasks()
        restored = repo.get(1)
        assert restored is not None and restored is not task
        assert restored.title == "Первоначальная работа"
        assert repo.get(999) is None
        assert uow.repositories.employees().get(999) is None
        assert uow.repositories.windows().get(999) is None
        assert uow.repositories.systems().get(999) is None
        restored.rename("Сохранено")
        repo.save(restored)
        uow.commit()
    with storage.create() as uow:
        saved = uow.repositories.tasks().get(1)
        assert saved is not None and saved.title == "Сохранено"


def test_sql_rollback_without_commit_and_after_exception(
    sql_factory: SqlAlchemyUnitOfWorkFactory,
) -> None:
    with sql_factory.create() as uow:
        uow.repositories.systems().add(ITSystem("ERP", "ERP"))
    with pytest.raises(RuntimeError, match="сбой"), sql_factory.create() as uow:
        uow.repositories.systems().add(ITSystem("BW", "BW"))
        raise RuntimeError("сбой")
    with sql_factory.create() as uow:
        assert uow.repositories.systems().by_code("ERP") is None
        assert uow.repositories.systems().by_code("BW") is None
        uow.repositories.systems().add(ITSystem("PI", "PI"))
        uow.rollback()
        with pytest.raises(RuntimeError, match="не активна"):
            uow.commit()
        with pytest.raises(RuntimeError, match="не активна"):
            _ = uow.repositories
    with sql_factory.create() as uow:
        assert uow.repositories.systems().by_code("PI") is None


def test_sql_uow_closes_session_and_rejects_reentry(
    sql_factory: SqlAlchemyUnitOfWorkFactory,
) -> None:
    uow = sql_factory.create()
    with pytest.raises(RuntimeError, match="не активна"):
        uow.commit()
    with uow:
        with pytest.raises(RuntimeError, match="уже открыт"), uow:
            pass
        repo = uow.repositories.systems()
        repo.add(ITSystem("ERP", "ERP"))
        uow.commit()
        with pytest.raises(InvalidRequestError):
            repo.add(ITSystem("Нельзя", "Не сохранять"))
    with uow:
        assert uow.repositories.systems().by_code("ERP") is not None
        assert uow.repositories.systems().by_code("Нельзя") is None


def test_sql_duplicate_code_rolls_back_all_inserts(
    sql_factory: SqlAlchemyUnitOfWorkFactory,
) -> None:
    with pytest.raises(ConflictError, match="уже зарегистрирована"), sql_factory.create() as uow:
        repo = uow.repositories.systems()
        repo.add(ITSystem("ERP", "Первая"))
        repo.add(ITSystem("ERP", "Вторая"))
    with sql_factory.create() as uow:
        assert uow.repositories.systems().by_code("ERP") is None


def test_sql_history_failure_rolls_back_task_and_approval(
    sql_factory: SqlAlchemyUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    planner = make_planner(sql_factory)
    task_id = pending_task(planner)
    before = planner.status_history(COORDINATOR, task_id)
    original_add = SqlHistoryRepository.add

    def fail_after_flush(self: SqlHistoryRepository, history: StatusHistory) -> StatusHistory:
        original_add(self, history)
        raise RuntimeError("Сбой после записи истории")

    with monkeypatch.context() as patch:
        patch.setattr(SqlHistoryRepository, "add", fail_after_flush)
        with pytest.raises(RuntimeError, match="Сбой после записи истории"):
            planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    assert planner.list_tasks(COORDINATOR).items[0].get_status() is TaskStatus.PENDING_APPROVAL
    assert planner.status_history(COORDINATOR, task_id) == before
    assert planner.approval_history(COORDINATOR, task_id) == []
    planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    assert len(planner.approval_history(COORDINATOR, task_id)) == 1
    assert len(planner.status_history(COORDINATOR, task_id)) == len(before) + 1


def test_sql_commit_failure_rolls_back_everything(
    sql_factory: SqlAlchemyUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    planner = make_planner(sql_factory)
    task_id = pending_task(planner)
    before = planner.status_history(COORDINATOR, task_id)

    def fail_commit(self: Session) -> None:
        raise RuntimeError("Сбой commit")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="Сбой commit"):
            planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    assert planner.list_tasks(COORDINATOR).items[0].get_status() is TaskStatus.PENDING_APPROVAL
    assert planner.status_history(COORDINATOR, task_id) == before
    assert planner.approval_history(COORDINATOR, task_id) == []


def test_sql_records_survive_new_engine_and_facade(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'persistent.db'}"
    engine = make_engine(url)
    try:
        Base.metadata.create_all(engine)
        planner = make_planner(SqlAlchemyUnitOfWorkFactory(make_session_factory(engine)))
        task_id = pending_task(planner)
        planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
        planner.start(ENGINEER, task_id, at(10))
        planner.finish(ENGINEER, task_id, False, "Ошибка запуска", at(11))
        before_history = planner.status_history(COORDINATOR, task_id)
        before_approvals = planner.approval_history(COORDINATOR, task_id)
    finally:
        engine.dispose()
    reopened = make_engine(url)
    try:
        planner = create_maintenance_facade(
            SqlAlchemyUnitOfWorkFactory(make_session_factory(reopened))
        )
        task = planner.list_tasks(COORDINATOR).items[0]
        assert task.id == task_id and task.get_status() is TaskStatus.FAILED
        assert task.result_description == "Ошибка запуска"
        assert task.started_at == at(10) and task.finished_at == at(11)
        assert planner.status_history(COORDINATOR, task_id) == before_history
        assert planner.approval_history(COORDINATOR, task_id) == before_approvals
    finally:
        reopened.dispose()


def test_read_mapping_normalizes_naive_and_offset_datetimes() -> None:
    local = timezone(timedelta(hours=4))
    assert as_utc(at(10).replace(tzinfo=None)) == at(10)
    assert as_utc(at(10).astimezone(local)) == at(10)
    assert as_utc(at(10).astimezone(local)).tzinfo is UTC
    assert optional_utc(None) is None


def concurrent_outcomes(operation: Callable[[], object]) -> list[bool]:
    start = Barrier(2)

    def attempt() -> bool:
        start.wait(timeout=5)
        try:
            operation()
        except ConflictError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(attempt) for _ in range(2)]
        return [future.result(timeout=10) for future in futures]


def test_sql_concurrent_windows_cannot_overlap(sql_factory: SqlAlchemyUnitOfWorkFactory) -> None:
    planner = make_planner(sql_factory)
    results = concurrent_outcomes(lambda: planner.plan_window(COORDINATOR, 1, at(12), at(14)))
    assert sorted(results) == [False, True]
    assert len(planner.list_windows()) == 2


def test_sql_concurrent_decisions_cannot_duplicate_history(
    sql_factory: SqlAlchemyUnitOfWorkFactory,
) -> None:
    planner = make_planner(sql_factory)
    task_id = pending_task(planner)
    results = concurrent_outcomes(
        lambda: planner.decide(APPROVER, task_id, ApprovalDecision.APPROVED, at(9))
    )
    assert sorted(results) == [False, True]
    assert len(planner.approval_history(COORDINATOR, task_id)) == 1
    assert len(planner.status_history(COORDINATOR, task_id)) == 2
