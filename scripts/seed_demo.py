"""Создаёт демонстрационный справочник сотрудников после alembic upgrade head."""

from app.config import Settings
from app.db.seed import seed_demo_employees
from app.db.session import make_engine, make_session_factory


def main() -> None:
    engine = make_engine(Settings.from_env().database_url)
    try:
        employees = seed_demo_employees(make_session_factory(engine))
        for employee in employees:
            print(f"{employee.id}: {employee.name} ({employee.role})")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
