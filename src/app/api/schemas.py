"""Схемы входных команд, представлений ресурсов и страниц API."""

import re
from datetime import datetime
from typing import Annotated, Self

from pydantic import AfterValidator, AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field

from app.domain.enums import ApprovalDecision, TaskStatus
from app.domain.maintenance import Approval, MaintenanceWindow, StatusHistory
from app.domain.maintenance_ports import Page, TaskPage
from app.domain.task import MaintenanceTask

MAX_ID = 2**63 - 1
MAX_PAGE_SIZE = 100


def _valid_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Текст не должен содержать нулевой символ")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("Текст должен быть корректным Unicode") from exc
    return value


def _datetime_string(value: object) -> object:
    # Запрещаем Unix timestamp и неоднозначные строковые форматы.
    pattern = (
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
        r"(?:\.[0-9]+)?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})"
    )
    if not isinstance(value, str) or re.fullmatch(pattern, value) is None:
        raise ValueError("Дата и время должны соответствовать RFC 3339 и содержать часовой пояс")
    return value


Id = Annotated[int, Field(strict=True, ge=1, le=MAX_ID)]
Code = Annotated[str, Field(strict=True, min_length=1, max_length=64), AfterValidator(_valid_text)]
Title = Annotated[
    str, Field(strict=True, min_length=1, max_length=200), AfterValidator(_valid_text)
]
Description = Annotated[
    str, Field(strict=True, min_length=1, max_length=10_000), AfterValidator(_valid_text)
]
Reason = Annotated[str, Field(strict=True, max_length=2000), AfterValidator(_valid_text)]
Moment = Annotated[AwareDatetime, BeforeValidator(_datetime_string)]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: Id = Field(description="Идентификатор участника демонстрационного сценария")


class SystemCreate(Command):
    code: Code
    name: Title


class WindowCreate(Command):
    system_id: Id
    start_at: Moment
    end_at: Moment


class TaskCreate(Command):
    window_id: Id
    title: Title


class TaskRename(Command):
    title: Title


class EngineerAssign(Command):
    engineer_id: Id


class TimedCommand(Command):
    at: Moment


class ApprovalCommand(TimedCommand):
    decision: ApprovalDecision
    reason: Reason | None = None


class FinishCommand(TimedCommand):
    success: bool = Field(strict=True)
    description: Description


class SystemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str


class WindowRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    system_id: int
    start_at: datetime
    end_at: datetime


class TaskRead(BaseModel):
    id: int
    window_id: int
    title: str
    engineer_id: int | None
    status: TaskStatus
    started_at: datetime | None
    finished_at: datetime | None
    result_description: str | None

    @classmethod
    def from_task(cls, task: MaintenanceTask) -> Self:
        if task.id is None:
            raise RuntimeError("Ответ API требует сохранённую техническую работу")
        return cls(
            id=task.id,
            window_id=task.window_id,
            title=task.title,
            engineer_id=task.engineer_id,
            status=task.get_status(),
            started_at=task.started_at,
            finished_at=task.finished_at,
            result_description=task.result_description,
        )


class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    approver_id: int
    decision: ApprovalDecision
    decided_at: datetime
    reason: str | None


class HistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    employee_id: int
    previous_status: TaskStatus
    new_status: TaskStatus
    changed_at: datetime


class PageMetadata(BaseModel):
    total: int
    limit: int
    offset: int


class TaskPageRead(PageMetadata):
    items: list[TaskRead]

    @classmethod
    def from_page(cls, page: TaskPage) -> Self:
        return cls(
            items=[TaskRead.from_task(item) for item in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )


class WindowPageRead(PageMetadata):
    items: list[WindowRead]

    @classmethod
    def from_page(cls, page: Page[MaintenanceWindow]) -> Self:
        return cls(
            items=[WindowRead.model_validate(item) for item in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )


class ApprovalPageRead(PageMetadata):
    items: list[ApprovalRead]

    @classmethod
    def from_page(cls, page: Page[Approval]) -> Self:
        return cls(
            items=[ApprovalRead.model_validate(item) for item in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )


class HistoryPageRead(PageMetadata):
    items: list[HistoryRead]

    @classmethod
    def from_page(cls, page: Page[StatusHistory]) -> Self:
        return cls(
            items=[HistoryRead.model_validate(item) for item in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )


# Шаблонные схемы нужны до удаления отключённого маршрутизатора notes.
class NoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    text: str = Field(default="", max_length=10_000)


class NoteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    text: str
    created_at: datetime
