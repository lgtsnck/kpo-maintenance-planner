"""Подготовка вымышленных сотрудников для демонстрации."""

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.mapping import employee_from_row
from app.db.models import EmployeeRow
from app.db.repository import SqlEmployeeRepository
from app.domain.enums import EmployeeRole
from app.domain.maintenance import Employee

DEMO_EMPLOYEES = (
    ("Координатор", EmployeeRole.COORDINATOR),
    ("Согласующий", EmployeeRole.APPROVER),
    ("Инженер 1", EmployeeRole.ENGINEER),
    ("Инженер 2", EmployeeRole.ENGINEER),
)


def seed_demo_employees(factory: sessionmaker[Session]) -> list[Employee]:
    """Заполняет исключительно пустой справочник; существующие записи не меняются."""
    with factory.begin() as session:
        existing = list(session.scalars(select(EmployeeRow).order_by(EmployeeRow.id)))
        if existing:
            return [employee_from_row(row) for row in existing]
        repo = SqlEmployeeRepository(session)
        return [repo.add(Employee(name, role)) for name, role in DEMO_EMPLOYEES]
