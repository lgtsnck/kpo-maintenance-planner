"""SQLAlchemy-реализации портов хранения. Транзакцией управляет Unit of Work."""

import sqlite3
from collections.abc import Callable

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.mapping import (
    approval_from_row,
    approval_to_row,
    as_utc,
    employee_from_row,
    employee_to_row,
    history_from_row,
    history_to_row,
    system_from_row,
    system_to_row,
    task_from_row,
    task_to_row,
    update_task_row,
    window_from_row,
    window_to_row,
)
from app.db.models import (
    ApprovalRow,
    EmployeeRow,
    ITSystemRow,
    MaintenanceTaskRow,
    MaintenanceWindowRow,
    NoteRow,
    StatusHistoryRow,
)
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
from app.domain.notes import Note
from app.domain.task import MaintenanceTask
from app.domain.validation import require_page


def _is_duplicate_system_code(error: IntegrityError) -> bool:
    original = error.orig
    if isinstance(original, sqlite3.IntegrityError):
        # В таблице ИТ-систем код — единственный UNIQUE-столбец кроме PK.
        return getattr(original, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_UNIQUE
    diagnostic = getattr(original, "diag", None)
    return (
        getattr(original, "sqlstate", None) == "23505"
        and getattr(diagnostic, "constraint_name", None) == "uq_it_systems_code"
    )


def _note_from_row(row: NoteRow) -> Note:
    return Note(id=row.id, title=row.title, text=row.text, created_at=as_utc(row.created_at))


class SqlNoteRepository:
    """Шаблонный репозиторий до переключения HTTP API на планировщик."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, note: Note) -> Note:
        row = NoteRow(title=note.title, text=note.text, created_at=note.created_at)
        self._session.add(row)
        self._session.flush()
        return _note_from_row(row)

    def get(self, note_id: int) -> Note | None:
        row = self._session.get(NoteRow, note_id)
        return None if row is None else _note_from_row(row)

    def list_all(self) -> list[Note]:
        rows = self._session.scalars(select(NoteRow).order_by(NoteRow.id))
        return [_note_from_row(row) for row in rows]


class SqlRepository[R: Base, E]:
    """Общие операции с ORM-записями и независимыми доменными экземплярами."""

    def __init__(
        self,
        session: Session,
        row_type: type[R],
        from_row: Callable[[R], E],
        *,
        lock_on_get: bool = False,
    ) -> None:
        self._session = session
        self._row_type = row_type
        self._from_row = from_row
        self._lock_on_get = lock_on_get

    def _insert(self, entity_id: int | None, row: R) -> E:
        if entity_id is not None:
            raise ConflictError("Новая запись не должна иметь идентификатор")
        self._session.add(row)
        self._session.flush()
        return self._from_row(row)

    def _get(self, entity_id: int) -> E | None:
        row = self._session.get(self._row_type, entity_id, with_for_update=self._lock_on_get)
        return self._from_row(row) if row is not None else None

    def _many(self, statement: Select[R]) -> list[E]:
        return [self._from_row(row) for row in self._session.scalars(statement)]

    def _page(self, statement: Select[R], count: Select[int], limit: int, offset: int) -> Page[E]:
        require_page(limit, offset, "Некорректные параметры пагинации")
        total = self._session.execute(count).scalar_one()
        rows = self._many(statement.limit(limit).offset(offset))
        return Page(tuple(rows), total, limit, offset)


class SqlSystemRepository(SqlRepository[ITSystemRow, ITSystem]):
    def __init__(self, session: Session) -> None:
        # В PostgreSQL планирование окон одной системы сериализуется блокировкой строки.
        super().__init__(session, ITSystemRow, system_from_row, lock_on_get=True)

    def add(self, system: ITSystem) -> ITSystem:
        try:
            return self._insert(system.id, system_to_row(system))
        except IntegrityError as exc:
            # Возможен конфликт с параллельной регистрацией того же кода.
            if _is_duplicate_system_code(exc):
                raise ConflictError("ИТ-система с таким кодом уже зарегистрирована") from exc
            raise

    def get(self, system_id: int) -> ITSystem | None:
        return self._get(system_id)

    def by_code(self, code: str) -> ITSystem | None:
        row = self._session.scalar(select(ITSystemRow).where(ITSystemRow.code == code))
        return self._from_row(row) if row is not None else None


class SqlEmployeeRepository(SqlRepository[EmployeeRow, Employee]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, EmployeeRow, employee_from_row)

    def add(self, employee: Employee) -> Employee:
        return self._insert(employee.id, employee_to_row(employee))

    def get(self, employee_id: int) -> Employee | None:
        return self._get(employee_id)


class SqlWindowRepository(SqlRepository[MaintenanceWindowRow, MaintenanceWindow]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, MaintenanceWindowRow, window_from_row)

    def add(self, window: MaintenanceWindow) -> MaintenanceWindow:
        return self._insert(window.id, window_to_row(window))

    def get(self, window_id: int) -> MaintenanceWindow | None:
        return self._get(window_id)

    def for_system(self, system_id: int) -> list[MaintenanceWindow]:
        statement = (
            select(MaintenanceWindowRow)
            .where(MaintenanceWindowRow.system_id == system_id)
            .order_by(MaintenanceWindowRow.id)
        )
        return self._many(statement)

    def list_all(self) -> list[MaintenanceWindow]:
        return self._many(select(MaintenanceWindowRow).order_by(MaintenanceWindowRow.id))

    def list_page(self, limit: int, offset: int) -> Page[MaintenanceWindow]:
        statement = select(MaintenanceWindowRow).order_by(MaintenanceWindowRow.id)
        count = select(func.count()).select_from(MaintenanceWindowRow)
        return self._page(statement, count, limit, offset)


class SqlTaskRepository(SqlRepository[MaintenanceTaskRow, MaintenanceTask]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, MaintenanceTaskRow, task_from_row, lock_on_get=True)

    def add(self, task: MaintenanceTask) -> MaintenanceTask:
        return self._insert(task.id, task_to_row(task))

    def get(self, task_id: int) -> MaintenanceTask | None:
        return self._get(task_id)

    def save(self, task: MaintenanceTask) -> None:
        if task.id is None:
            raise NotFoundError("Сохраняемая техническая работа не найдена")
        row = self._session.get(MaintenanceTaskRow, task.id, with_for_update=True)
        if row is None:
            raise NotFoundError("Сохраняемая техническая работа не найдена")
        update_task_row(row, task)
        self._session.flush()

    def list_page(self, limit: int, offset: int, engineer_id: int | None = None) -> TaskPage:
        statement = select(MaintenanceTaskRow)
        count = select(func.count()).select_from(MaintenanceTaskRow)
        if engineer_id is not None:
            predicate = MaintenanceTaskRow.engineer_id == engineer_id
            statement = statement.where(predicate)
            count = count.where(predicate)
        page = self._page(statement.order_by(MaintenanceTaskRow.id), count, limit, offset)
        return TaskPage(page.items, page.total, page.limit, page.offset)


class SqlApprovalRepository(SqlRepository[ApprovalRow, Approval]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, ApprovalRow, approval_from_row)

    def add(self, approval: Approval) -> Approval:
        return self._insert(approval.id, approval_to_row(approval))

    def for_task(self, task_id: int) -> list[Approval]:
        statement = (
            select(ApprovalRow).where(ApprovalRow.task_id == task_id).order_by(ApprovalRow.id)
        )
        return self._many(statement)

    def for_task_page(self, task_id: int, limit: int, offset: int) -> Page[Approval]:
        predicate = ApprovalRow.task_id == task_id
        statement = select(ApprovalRow).where(predicate).order_by(ApprovalRow.id)
        count = select(func.count()).select_from(ApprovalRow).where(predicate)
        return self._page(statement, count, limit, offset)


class SqlHistoryRepository(SqlRepository[StatusHistoryRow, StatusHistory]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, StatusHistoryRow, history_from_row)

    def add(self, history: StatusHistory) -> StatusHistory:
        return self._insert(history.id, history_to_row(history))

    def for_task(self, task_id: int) -> list[StatusHistory]:
        statement = (
            select(StatusHistoryRow)
            .where(StatusHistoryRow.task_id == task_id)
            .order_by(StatusHistoryRow.id)
        )
        return self._many(statement)

    def for_task_page(self, task_id: int, limit: int, offset: int) -> Page[StatusHistory]:
        predicate = StatusHistoryRow.task_id == task_id
        statement = select(StatusHistoryRow).where(predicate).order_by(StatusHistoryRow.id)
        count = select(func.count()).select_from(StatusHistoryRow).where(predicate)
        return self._page(statement, count, limit, offset)


class SqlRepositoryFactory:
    """Все шесть продуктов используют одну и ту же SQLAlchemy-сессию."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def systems(self) -> SystemRepository:
        return SqlSystemRepository(self._session)

    def employees(self) -> EmployeeRepository:
        return SqlEmployeeRepository(self._session)

    def windows(self) -> WindowRepository:
        return SqlWindowRepository(self._session)

    def tasks(self) -> TaskRepository:
        return SqlTaskRepository(self._session)

    def approvals(self) -> ApprovalRepository:
        return SqlApprovalRepository(self._session)

    def history(self) -> HistoryRepository:
        return SqlHistoryRepository(self._session)
