"""Зависимости FastAPI и сборка прикладных сервисов."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from app.db.uow import SqlAlchemyUnitOfWorkFactory
from app.services.facade import MaintenanceFacade, create_maintenance_facade


def get_session(request: Request) -> Iterator[Session]:
    # Сессия для /health.
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory.begin() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_maintenance_facade(request: Request) -> MaintenanceFacade:
    factory: sessionmaker[Session] = request.app.state.session_factory
    # Каждый HTTP-обработчик вызывает один сценарий, который сам открывает UoW.
    # Внешняя транзакция здесь не нужна: иначе возникнет двойной commit.
    return create_maintenance_facade(SqlAlchemyUnitOfWorkFactory(factory))


MaintenanceDep = Annotated[MaintenanceFacade, Depends(get_maintenance_facade)]
