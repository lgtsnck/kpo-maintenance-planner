"""Планирование и чтение окон обслуживания."""

from fastapi import APIRouter, status

from app.api.deps import MaintenanceDep
from app.api.parameters import Limit, Offset
from app.api.problems import problem_responses
from app.api.schemas import WindowCreate, WindowPageRead, WindowRead

router = APIRouter(prefix="/windows", tags=["windows"])


@router.get("", responses=problem_responses(422))
def list_windows(facade: MaintenanceDep, limit: Limit = 50, offset: Offset = 0) -> WindowPageRead:
    """Публичный для демонстрационного API список окон, включая внешний сценарий."""
    return WindowPageRead.from_page(facade.list_windows_page(limit, offset))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(400, 403, 404, 409, 422),
)
def plan_window(payload: WindowCreate, facade: MaintenanceDep) -> WindowRead:
    window = facade.plan_window(
        payload.employee_id, payload.system_id, payload.start_at, payload.end_at
    )
    return WindowRead.model_validate(window)
