"""Регистрация обслуживаемых ИТ-систем."""

from fastapi import APIRouter, status

from app.api.deps import MaintenanceDep
from app.api.problems import problem_responses
from app.api.schemas import SystemCreate, SystemRead

router = APIRouter(prefix="/systems", tags=["systems"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(400, 403, 404, 409, 422),
)
def register_system(payload: SystemCreate, facade: MaintenanceDep) -> SystemRead:
    system = facade.register_system(payload.employee_id, payload.code, payload.name)
    return SystemRead.model_validate(system)
