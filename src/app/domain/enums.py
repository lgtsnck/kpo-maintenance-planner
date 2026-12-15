"""Перечисления предметной области Maintenance Planner."""

from enum import StrEnum


class EmployeeRole(StrEnum):
    COORDINATOR = "COORDINATOR"
    APPROVER = "APPROVER"
    ENGINEER = "ENGINEER"


class TaskStatus(StrEnum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ApprovalDecision(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RETURNED = "RETURNED"
