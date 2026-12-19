"""SQLAlchemy-транзакции для прикладных сценариев планировщика."""

from types import TracebackType
from typing import Self

from sqlalchemy.orm import Session, sessionmaker

from app.db.repository import SqlRepositoryFactory
from app.domain.maintenance_ports import RepositoryFactory, UnitOfWork


class SqlAlchemyUnitOfWorkFactory:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create(self) -> UnitOfWork:
        return SqlAlchemyUnitOfWork(self._session_factory)


class SqlAlchemyUnitOfWork:
    """Одна сессия на сценарий, явный commit и гарантированный rollback."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._session: Session | None = None
        self._factory: RepositoryFactory | None = None
        self._entered = False

    def __enter__(self) -> Self:
        if self._entered:
            raise RuntimeError("Unit of Work уже открыт")
        session = self._session_factory(close_resets_only=False)
        try:
            session.begin()
            connection = session.connection()
            if connection.dialect.name == "sqlite":
                # SQLite не поддерживает SELECT FOR UPDATE. Получаем право записи
                # до чтения, чтобы два сценария не приняли решение по старым данным.
                connection.exec_driver_sql("BEGIN IMMEDIATE")
        except BaseException:
            session.close()
            raise
        self._session = session
        self._factory = SqlRepositoryFactory(session)
        self._entered = True
        return self

    @property
    def repositories(self) -> RepositoryFactory:
        if self._factory is None:
            raise RuntimeError("Транзакция не активна")
        return self._factory

    def commit(self) -> None:
        if self._session is None:
            raise RuntimeError("Транзакция не активна")
        self._session.commit()
        self._close()

    def rollback(self) -> None:
        if self._session is not None:
            try:
                self._session.rollback()
            finally:
                self._close()

    def _close(self) -> None:
        session = self._session
        self._session = None
        self._factory = None
        if session is not None:
            session.close()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            self.rollback()
        finally:
            self._entered = False
