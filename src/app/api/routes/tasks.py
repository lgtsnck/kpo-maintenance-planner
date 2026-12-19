"""Ресурсы работ, переходы состояния и история."""

from fastapi import APIRouter, status

from app.api.deps import MaintenanceDep
from app.api.parameters import ActorId, Limit, Offset, TaskId
from app.api.problems import problem_responses
from app.api.schemas import (
    ApprovalCommand,
    ApprovalPageRead,
    EngineerAssign,
    FinishCommand,
    HistoryPageRead,
    TaskCreate,
    TaskPageRead,
    TaskRead,
    TaskRename,
    TimedCommand,
)

router = APIRouter(tags=["tasks"])

COMMAND_ERRORS = problem_responses(400, 403, 404, 409, 422)
READ_ERRORS = problem_responses(403, 404, 422)


@router.get("/external/tasks", responses=problem_responses(422))
def list_external_tasks(
    facade: MaintenanceDep, limit: Limit = 50, offset: Offset = 0
) -> TaskPageRead:
    """Чтение работ внешним потребителем в демонстрационной среде."""
    return TaskPageRead.from_page(facade.list_external_tasks(limit, offset))


@router.get("/tasks", responses=READ_ERRORS)
def list_tasks(
    employee_id: ActorId, facade: MaintenanceDep, limit: Limit = 50, offset: Offset = 0
) -> TaskPageRead:
    return TaskPageRead.from_page(facade.list_tasks(employee_id, limit, offset))


@router.post("/tasks", status_code=status.HTTP_201_CREATED, responses=COMMAND_ERRORS)
def create_task(payload: TaskCreate, facade: MaintenanceDep) -> TaskRead:
    return TaskRead.from_task(
        facade.create_task(payload.employee_id, payload.window_id, payload.title)
    )


@router.get("/tasks/{task_id}", responses=READ_ERRORS)
def get_task(task_id: TaskId, employee_id: ActorId, facade: MaintenanceDep) -> TaskRead:
    return TaskRead.from_task(facade.get_task(employee_id, task_id))


@router.patch("/tasks/{task_id}", responses=COMMAND_ERRORS)
def rename_task(task_id: TaskId, payload: TaskRename, facade: MaintenanceDep) -> TaskRead:
    return TaskRead.from_task(facade.rename_task(payload.employee_id, task_id, payload.title))


@router.put("/tasks/{task_id}/assignee", responses=COMMAND_ERRORS)
def assign_engineer(task_id: TaskId, payload: EngineerAssign, facade: MaintenanceDep) -> TaskRead:
    return TaskRead.from_task(
        facade.assign_engineer(payload.employee_id, task_id, payload.engineer_id)
    )


@router.post("/tasks/{task_id}/submission", responses=COMMAND_ERRORS)
def submit_task(task_id: TaskId, payload: TimedCommand, facade: MaintenanceDep) -> TaskRead:
    return TaskRead.from_task(facade.submit_for_approval(payload.employee_id, task_id, payload.at))


@router.post("/tasks/{task_id}/approvals", responses=COMMAND_ERRORS)
def decide_task(task_id: TaskId, payload: ApprovalCommand, facade: MaintenanceDep) -> TaskRead:
    return TaskRead.from_task(
        facade.decide(payload.employee_id, task_id, payload.decision, payload.at, payload.reason)
    )


@router.post("/tasks/{task_id}/start", responses=COMMAND_ERRORS)
def start_task(task_id: TaskId, payload: TimedCommand, facade: MaintenanceDep) -> TaskRead:
    return TaskRead.from_task(facade.start(payload.employee_id, task_id, payload.at))


@router.post("/tasks/{task_id}/finish", responses=COMMAND_ERRORS)
def finish_task(task_id: TaskId, payload: FinishCommand, facade: MaintenanceDep) -> TaskRead:
    return TaskRead.from_task(
        facade.finish(
            payload.employee_id, task_id, payload.success, payload.description, payload.at
        )
    )


@router.get("/tasks/{task_id}/approvals", responses=READ_ERRORS)
def list_approvals(
    task_id: TaskId,
    employee_id: ActorId,
    facade: MaintenanceDep,
    limit: Limit = 50,
    offset: Offset = 0,
) -> ApprovalPageRead:
    return ApprovalPageRead.from_page(
        facade.approval_history_page(employee_id, task_id, limit, offset)
    )


@router.get("/tasks/{task_id}/history", responses=READ_ERRORS)
def list_history(
    task_id: TaskId,
    employee_id: ActorId,
    facade: MaintenanceDep,
    limit: Limit = 50,
    offset: Offset = 0,
) -> HistoryPageRead:
    return HistoryPageRead.from_page(
        facade.status_history_page(employee_id, task_id, limit, offset)
    )
