"""SQLite persistence (stdlib ``sqlite3``) for tickets and health results."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .models import CheckResult, Ticket, iso

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    requester TEXT NOT NULL DEFAULT 'unknown', category TEXT NOT NULL DEFAULT 'general',
    impact TEXT NOT NULL, urgency TEXT NOT NULL, priority TEXT NOT NULL,
    status TEXT NOT NULL, assignee TEXT, queue TEXT NOT NULL DEFAULT 'general',
    created_at TEXT NOT NULL, sla_due_at TEXT, triage_reasons TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS health_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, url TEXT NOT NULL, ok INTEGER NOT NULL,
    status_code INTEGER, latency_ms REAL, error TEXT, checked_at TEXT NOT NULL
);
"""

_TICKET_COLS = (
    "title, description, requester, category, impact, urgency, priority, status,"
    " assignee, queue, created_at, sla_due_at, triage_reasons"
)


class Store:
    """Thin repository over a SQLite file (or ``:memory:`` for tests/demo)."""

    def __init__(self, path: str | Path = "helpdesk.db") -> None:
        self.path = str(path)
        self._conn = sqlite3.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- tickets ---------------------------------------------------------
    def add_ticket(self, ticket: Ticket) -> Ticket:
        cur = self._conn.execute(
            f"INSERT INTO tickets ({_TICKET_COLS}) VALUES ({','.join('?' * 13)})",
            (
                ticket.title, ticket.description, ticket.requester, ticket.category,
                ticket.impact.value, ticket.urgency.value, ticket.priority.value,
                ticket.status.value, ticket.assignee, ticket.queue,
                iso(ticket.created_at),
                iso(ticket.sla_due_at) if ticket.sla_due_at else None,
                json.dumps(ticket.triage_reasons),
            ),
        )
        self._conn.commit()
        ticket.id = cur.lastrowid
        return ticket

    def list_tickets(self, *, open_only: bool = False) -> list[Ticket]:
        rows = self._conn.execute("SELECT * FROM tickets ORDER BY id").fetchall()
        tickets = [Ticket.from_dict(dict(r)) for r in rows]
        return [t for t in tickets if t.is_open] if open_only else tickets

    def get_ticket(self, ticket_id: int) -> Ticket | None:
        row = self._conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        return Ticket.from_dict(dict(row)) if row else None

    def update_ticket(self, ticket: Ticket) -> Ticket:
        if ticket.id is None:
            raise ValueError("cannot update a ticket without an id")
        self._conn.execute(
            "UPDATE tickets SET title=?, description=?, requester=?, category=?, impact=?,"
            " urgency=?, priority=?, status=?, assignee=?, queue=?, sla_due_at=?,"
            " triage_reasons=? WHERE id=?",
            (
                ticket.title, ticket.description, ticket.requester, ticket.category,
                ticket.impact.value, ticket.urgency.value, ticket.priority.value,
                ticket.status.value, ticket.assignee, ticket.queue,
                iso(ticket.sla_due_at) if ticket.sla_due_at else None,
                json.dumps(ticket.triage_reasons), ticket.id,
            ),
        )
        self._conn.commit()
        return ticket

    # -- health results ----------------------------------------------------
    def record_health(self, results: list[CheckResult]) -> list[CheckResult]:
        for r in results:
            cur = self._conn.execute(
                "INSERT INTO health_results (name, url, ok, status_code, latency_ms, error,"
                " checked_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (r.name, r.url, int(r.ok), r.status_code, r.latency_ms, r.error, iso(r.checked_at)),
            )
            r.id = cur.lastrowid
        self._conn.commit()
        return results

    def list_health(self, limit: int = 100) -> list[CheckResult]:
        rows = self._conn.execute(
            "SELECT * FROM health_results ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [CheckResult.from_dict(dict(r)) for r in reversed(rows)]

    def latest_health(self) -> list[CheckResult]:
        """Most recent result per endpoint name, sorted by name."""
        rows = self._conn.execute(
            "SELECT * FROM health_results WHERE id IN"
            " (SELECT MAX(id) FROM health_results GROUP BY name) ORDER BY name"
        ).fetchall()
        return [CheckResult.from_dict(dict(r)) for r in rows]
