"""Domain models for the cloud helpdesk monitor.

Everything here is plain stdlib dataclasses/enums so the project runs
anywhere Python 3.10+ runs, with nothing to install.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class Level(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def score(self) -> int:
        return {"low": 1, "medium": 2, "high": 3}[self.value]


class Priority(str, Enum):
    P1 = "P1"  # critical
    P2 = "P2"  # high
    P3 = "P3"  # medium
    P4 = "P4"  # low

    @property
    def rank(self) -> int:
        """Lower is more urgent; handy for sorting queues."""
        return {"P1": 1, "P2": 2, "P3": 3, "P4": 4}[self.value]

    @property
    def sla_hours(self) -> float:
        return {"P1": 4.0, "P2": 8.0, "P3": 24.0, "P4": 72.0}[self.value]


class Status(str, Enum):
    NEW = "new"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"

    @property
    def is_open(self) -> bool:
        return self in (Status.NEW, Status.ASSIGNED, Status.IN_PROGRESS)


CATEGORIES = ("account", "cloud", "hardware", "network", "security", "software", "general")


@dataclass
class Ticket:
    title: str
    description: str = ""
    requester: str = "unknown"
    category: str = "general"
    impact: Level = Level.MEDIUM
    urgency: Level = Level.MEDIUM
    priority: Priority = Priority.P3
    status: Status = Status.NEW
    assignee: str | None = None
    queue: str = "general"
    id: int | None = None
    created_at: datetime = field(default_factory=utcnow)
    sla_due_at: datetime | None = None
    triage_reasons: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.title = self.title.strip()
        if not self.title:
            raise ValueError("ticket title must not be empty")
        self.category = self.category.lower().strip() or "general"
        if self.category not in CATEGORIES:
            self.category = "general"
        # Coerce plain strings coming from CLI / JSON / SQLite.
        self.impact = Level(self.impact)
        self.urgency = Level(self.urgency)
        self.priority = Priority(self.priority)
        self.status = Status(self.status)

    @property
    def is_open(self) -> bool:
        return self.status.is_open

    def sla_state(self, now: datetime | None = None) -> str:
        """Return 'met', 'breached', 'at_risk' or 'on_track'."""
        if not self.is_open:
            return "met"
        if self.sla_due_at is None:
            return "on_track"
        now = now or utcnow()
        if now > self.sla_due_at:
            return "breached"
        total = (self.sla_due_at - self.created_at).total_seconds()
        remaining = (self.sla_due_at - now).total_seconds()
        if total > 0 and remaining <= 0.25 * total:
            return "at_risk"
        return "on_track"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.update(
            impact=self.impact.value, urgency=self.urgency.value,
            priority=self.priority.value, status=self.status.value,
            created_at=iso(self.created_at),
            sla_due_at=iso(self.sla_due_at) if self.sla_due_at else None,
        )
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Ticket":
        data = dict(data)
        if isinstance(data.get("created_at"), str):
            data["created_at"] = parse_iso(data["created_at"])
        if isinstance(data.get("sla_due_at"), str):
            data["sla_due_at"] = parse_iso(data["sla_due_at"])
        if isinstance(data.get("triage_reasons"), str):
            import json
            data["triage_reasons"] = json.loads(data["triage_reasons"] or "[]")
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class Endpoint:
    name: str
    url: str
    expected_status: int = 200
    timeout_seconds: float = 5.0

    def __post_init__(self) -> None:
        if not self.url.startswith(("http://", "https://")):
            raise ValueError(f"endpoint url must start with http:// or https://: {self.url!r}")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")


@dataclass
class CheckResult:
    name: str
    url: str
    ok: bool
    status_code: int | None = None
    latency_ms: float | None = None
    error: str | None = None
    checked_at: datetime = field(default_factory=utcnow)
    id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["checked_at"] = iso(self.checked_at)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CheckResult":
        data = dict(data)
        if isinstance(data.get("checked_at"), str):
            data["checked_at"] = parse_iso(data["checked_at"])
        data["ok"] = bool(data["ok"])
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
