"""Проверяемые параметры пути и запроса."""

from typing import Annotated

from fastapi import Path, Query

from app.api.schemas import MAX_ID, MAX_PAGE_SIZE

TaskId = Annotated[int, Path(ge=1, le=MAX_ID)]
ActorId = Annotated[int, Query(ge=1, le=MAX_ID, description="ID участника демонстрации")]
Limit = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
Offset = Annotated[int, Query(ge=0, le=MAX_ID)]
