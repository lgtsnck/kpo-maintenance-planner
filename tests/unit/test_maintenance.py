"""Проверки базовых сущностей и временных интервалов."""

from dataclasses import replace, FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.domain.enums import ApprovalDecision, EmployeeRole, TaskStatus
from app.domain.errors import DomainError
from app.domain.maintenance import Approval, Employee, ITSystem, MaintenanceWindow, StatusHistory


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 10, hour, minute, tzinfo=UTC)


def test_system_normalizes_text_and_has_no_id_before_storage() -> None:
    system = ITSystem(code=" SYS-01 ", name=" ERP ")
    assert (system.code, system.name, system.id) == ("SYS-01", "ERP", None)
    assert replace(system, id=1).id == 1
    assert system.id is None


@pytest.mark.parametrize(("code", "name"), [(" ", "ERP"), ("SYS-01", "\t")])
def test_system_rejects_empty_fields(code: str, name: str) -> None:
    with pytest.raises(DomainError):
        ITSystem(code=code, name=name)


def test_employee_has_one_role() -> None:
    employee = Employee(name=" Инженер 1 ", role=EmployeeRole.ENGINEER, id=1)
    assert employee.name == "Инженер 1"
    assert employee.role is EmployeeRole.ENGINEER


def test_employee_rejects_empty_name() -> None:
    with pytest.raises(DomainError):
        Employee(name=" ", role=EmployeeRole.ENGINEER)


@pytest.mark.parametrize("end_hour", [9, 10])
def test_window_rejects_invalid_interval(end_hour: int) -> None:
    with pytest.raises(DomainError):
        MaintenanceWindow(system_id=1, start_at=at(10), end_at=at(end_hour))


@pytest.mark.parametrize(
    ("moment", "expected"),
    [(at(9, 59), False), (at(10), True), (at(11, 59), True), (at(12), False)],
)
def test_window_contains_half_open_interval(moment: datetime, expected: bool) -> None:
    window = MaintenanceWindow(system_id=1, start_at=at(10), end_at=at(12))
    assert window.contains(moment) is expected


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (8, 10, False),
        (9, 11, True),
        (10, 12, True),
        (11, 12, True),
        (11, 13, True),
        (12, 14, False),
        (13, 14, False),
        (9, 13, True),
    ],
)
def test_window_overlap_is_symmetric(start: int, end: int, expected: bool) -> None:
    first = MaintenanceWindow(system_id=1, start_at=at(10), end_at=at(12))
    second = MaintenanceWindow(system_id=1, start_at=at(start), end_at=at(end))
    assert first.overlaps(second) is expected
    assert second.overlaps(first) is expected


def test_window_normalizes_timezone() -> None:
    zone = timezone(timedelta(hours=4))
    start = datetime(2026, 12, 10, 14, tzinfo=zone)
    end = datetime(2026, 12, 10, 16, tzinfo=zone)
    window = MaintenanceWindow(system_id=1, start_at=start, end_at=end)
    assert window.start_at == at(10)
    assert window.end_at == at(12)
    assert window.start_at.tzinfo is UTC
    assert window.contains(start)


def test_window_rejects_naive_datetime() -> None:
    with pytest.raises(DomainError):
        MaintenanceWindow(system_id=1, start_at=at(10).replace(tzinfo=None), end_at=at(12))
    window = MaintenanceWindow(system_id=1, start_at=at(10), end_at=at(12))
    with pytest.raises(DomainError):
        window.contains(at(11).replace(tzinfo=None))


@pytest.mark.parametrize("decision", [ApprovalDecision.REJECTED, ApprovalDecision.RETURNED])
@pytest.mark.parametrize("reason", [None, "", "  "])
def test_negative_approval_requires_reason(decision: ApprovalDecision, reason: str | None) -> None:
    with pytest.raises(DomainError):
        Approval(task_id=1, approver_id=2, decision=decision, decided_at=at(10), reason=reason)


def test_approval_preserves_reason() -> None:
    approval = Approval(
        task_id=1,
        approver_id=2,
        decision=ApprovalDecision.RETURNED,
        decided_at=at(10),
        reason=" Уточнить план работ ",
    )
    assert approval.reason == "Уточнить план работ"
    assert approval.decision is ApprovalDecision.RETURNED


def test_positive_approval_does_not_require_reason() -> None:
    approval = Approval(
        task_id=1,
        approver_id=2,
        decision=ApprovalDecision.APPROVED,
        decided_at=at(10),
    )
    assert approval.reason is None


def test_history_records_actual_transition() -> None:
    history = StatusHistory(
        task_id=1,
        employee_id=2,
        previous_status=TaskStatus.DRAFT,
        new_status=TaskStatus.PENDING_APPROVAL,
        changed_at=at(10),
    )
    assert history.previous_status is TaskStatus.DRAFT
    assert history.new_status is TaskStatus.PENDING_APPROVAL
    assert history.changed_at == at(10)


def test_history_rejects_unchanged_status() -> None:
    with pytest.raises(DomainError):
        StatusHistory(
            task_id=1,
            employee_id=2,
            previous_status=TaskStatus.DRAFT,
            new_status=TaskStatus.DRAFT,
            changed_at=at(10),
        )


def test_maintenance_window_crosses_midnight() -> None:
    window = MaintenanceWindow(
        system_id=1,
        start_at=datetime(2026, 12, 10, 23, 0, tzinfo=UTC),
        end_at=datetime(2026, 12, 11, 2, 0, tzinfo=UTC),
    )

    assert window.contains(datetime(2026, 12, 11, 1, 0, tzinfo=UTC)) is True
    assert window.contains(datetime(2026, 12, 11, 2, 0, tzinfo=UTC)) is False


def test_maintenance_windows_different_timezones_overlap() -> None:
    tz_utc4 = timezone(timedelta(hours=4))

    window_utc = MaintenanceWindow(
        system_id=1,
        start_at=datetime(2026, 12, 10, 10, 0, tzinfo=UTC),
        end_at=datetime(2026, 12, 10, 12, 0, tzinfo=UTC),
    )
    window_utc4 = MaintenanceWindow(
        system_id=1,
        start_at=datetime(2026, 12, 10, 14, 0, tzinfo=tz_utc4),
        end_at=datetime(2026, 12, 10, 16, 0, tzinfo=tz_utc4),
    )

    assert window_utc.start_at == window_utc4.start_at
    assert window_utc.end_at == window_utc4.end_at
    assert window_utc.overlaps(window_utc4) is True
    assert window_utc4.start_at.tzinfo is timezone.utc
    assert window_utc4.end_at.tzinfo is timezone.utc


def test_maintenance_window_naive_end_raises_domain_error() -> None:
    start_aware = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    end_naive = datetime(2026, 12, 10, 12, 0)

    with pytest.raises(DomainError):
        MaintenanceWindow(
            system_id=1,
            start_at=start_aware,
            end_at=end_naive,
        )


def test_maintenance_windows_different_systems_overlap() -> None:
    start_at = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    end_at = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

    window_1 = MaintenanceWindow(system_id=1, start_at=start_at, end_at=end_at)
    window_2 = MaintenanceWindow(system_id=2, start_at=start_at, end_at=end_at)

    assert window_1.overlaps(window_2) is True


def test_it_system_is_immutable() -> None:
    system = ITSystem(code="BILLING", name="Биллинговая система", id=1)

    with pytest.raises(FrozenInstanceError):
        system.name = "CRM"

    assert system.name == "Биллинговая система"