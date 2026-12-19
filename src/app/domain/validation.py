"""Общие проверки значений предметной области."""

from datetime import UTC, datetime

from app.domain.errors import DomainError


def require_text(value: str, field_name: str) -> str:
    """Удаляет внешние пробелы и отклоняет пустое значение."""
    value = value.strip()
    if not value:
        raise DomainError(f"{field_name}: значение не может быть пустым")
    return value


def to_utc(value: datetime) -> datetime:
    """Нормализует время в UTC без предположений о локальном часовом поясе."""
    if value.utcoffset() is None:
        raise DomainError("Дата и время должны содержать часовой пояс")
    return value.astimezone(UTC)



def require_page(limit: int, offset: int, message: str) -> None:
    """Проверяет допустимость параметров пагинации."""
    if limit <= 0 or offset < 0:
        raise DomainError(message)
