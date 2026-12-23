"""Plain-text report shared by the CLI ``report`` and ``demo`` commands."""
from __future__ import annotations

from collections import Counter
from datetime import datetime

from .health import uptime_percent
from .models import CheckResult, Ticket, utcnow
from .triage import sla_at_risk, sla_breaches, sort_queue


def format_report(tickets: list[Ticket], health: list[CheckResult],
                  *, now: datetime | None = None, heading: str = "Cloud Helpdesk Monitor — report") -> str:
    now = now or utcnow()
    open_tickets = [t for t in tickets if t.is_open]
    by_priority = Counter(t.priority.value for t in open_tickets)
    by_queue = Counter(t.queue for t in open_tickets)
    breaches, at_risk = sla_breaches(tickets, now), sla_at_risk(tickets, now)
    uptime = uptime_percent(health)

    lines = [
        heading,
        "=" * len(heading),
        f"Generated: {now.strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        f"Tickets: {len(tickets)} total, {len(open_tickets)} open "
        f"(P1={by_priority.get('P1', 0)} P2={by_priority.get('P2', 0)} "
        f"P3={by_priority.get('P3', 0)} P4={by_priority.get('P4', 0)})",
        "Open by queue: " + (", ".join(f"{q}={n}" for q, n in sorted(by_queue.items())) or "none"),
        f"SLA breached: {len(breaches)}   SLA at risk: {len(at_risk)}",
        "",
        "Queue (open first, then priority, then SLA deadline):",
    ]
    for t in sort_queue(tickets):
        due = t.sla_due_at.strftime("%m-%d %H:%M") if t.sla_due_at else "—"
        lines.append(
            f"  #{t.id} [{t.priority.value}] {t.title} "
            f"({t.status.value}, {t.queue}, {t.assignee or 'unassigned'}, "
            f"SLA due {due} UTC, {t.sla_state(now).replace('_', ' ')})"
        )
    if breaches:
        lines += ["", "SLA breaches needing escalation:"]
        lines += [f"  ! #{t.id} [{t.priority.value}] {t.title} — {t.assignee or 'unassigned'}"
                  for t in breaches]
    lines += ["", "Endpoint health (latest check each):"]
    for r in health:
        latency = f"{r.latency_ms:g} ms" if r.latency_ms is not None else "—"
        detail = r.error or f"HTTP {r.status_code}"
        lines.append(f"  {'UP  ' if r.ok else 'DOWN'} {r.name:<18} {detail:<28} {latency}")
    if not health:
        lines.append("  (no checks recorded)")
    elif uptime is not None:
        lines.append(f"  Checks OK: {uptime:g}% of {len(health)} endpoint(s)")
    return "\n".join(lines) + "\n"
