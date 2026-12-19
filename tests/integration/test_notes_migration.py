"""Миграция 0003 удаляет только таблицу шаблона, сохраняя данные планировщика."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.db.models import ITSystemRow
from app.db.session import make_engine


def test_drop_notes_migration_preserves_maintenance_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = make_engine(url)
    try:
        command.upgrade(config, "0002")
        assert "notes" in inspect(engine).get_table_names()
        with Session(engine) as session:
            session.add(ITSystemRow(code="ERP", name="ERP"))
            session.commit()

        for revision, notes_present in [("0003", False), ("0002", True), ("0003", False)]:
            if notes_present:
                command.downgrade(config, revision)
            else:
                command.upgrade(config, revision)
            assert ("notes" in inspect(engine).get_table_names()) is notes_present
            with Session(engine) as session:
                assert session.scalars(select(ITSystemRow.code)).all() == ["ERP"]
    finally:
        engine.dispose()
