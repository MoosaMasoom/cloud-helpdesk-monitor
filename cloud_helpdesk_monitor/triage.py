"""Ticket triage: impact/urgency matrix, keyword escalation, assignment.

The rules are deliberately small and explainable — every decision appends a
human-readable reason to ``ticket.triage_reasons`` so a support lead can see
*why* a ticket landed where it did, which matters more in a real queue than
a clever opaque score.
"""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from .models import Level, Priority, Status, Ticket

# impact score + urgency score -> priority (each score is 1..3)
_MATRIX: dict[int, Priority] = {
    6: Priority.P1,  # high + high
    5: Priority.P2,  # high + medium
    4: Priority.P3,  # medium + medium, or high + low
    3: Priority.P3,  # medium + low
    2: Priority.P4,  # low + low
}

# Keyword -> (minimum priority, category hint or None). Matched case-insensitively
# against title + description. Order matters only for the reasons list.
_KEYWORD_RULES: tuple[tuple[tuple[str, ...], Priority, str | None], ...] = (
    (("security breach", "data breach", "ransomware", "compromised", "phishing"), Priority.P1, "security"),
    (("outage", "service down", "site down", "all users", "everyone is affected"), Priority.P1, "cloud"),
    (("cannot login", "can't login", "locked out", "mfa", "password reset"), Priority.P2, "account"),
    (("vpn", "no internet", "network down", "wifi down", "dns"), Priority.P2, "network"),
    (("laptop won't start", "laptop wont start", "blue screen", "disk failure"), Priority.P2, "hardware"),
    (("slow", "intermittent", "timeout", "error 500", "502", "503"), Priority.P3, "cloud"),
)

# Category -> queue and the (fictional, demo) agents who staff it.
QUEUES: dict[str, list[str]] = {
    "account": ["Aroha (identity)", "Liam (identity)"],
    "cloud": ["Priya (cloud)", "Sam (cloud)"],
    "hardware": ["Wiremu (devices)"],
    "network": ["Priya (cloud)", "Wiremu (devices)"],
    "security": ["Aroha (identity)", "Priya (cloud)"],
    "software": ["Liam (identity)", "Sam (cloud)"],
    "general": ["Sam (cloud)", "Liam (identity)", "Wiremu (devices)"],
}


def matrix_priority(impact: Level, urgency: Level) -> Priority:
    return _MATRIX[impact.score + urgency.score]


def triage(ticket: Ticket) -> Ticket:
    """Set priority, category hint, queue and SLA deadline in place."""
    reasons: list[str] = []
    priority = matrix_priority(ticket.impact, ticket.urgency)
    reasons.append(
        f"impact={ticket.impact.value} + urgency={ticket.urgency.value} -> {priority.value}"
    )

    text = f"{ticket.title} {ticket.description}".lower()
    for keywords, floor, category_hint in _KEYWORD_RULES:
        hit = next((k for k in keywords if k in text), None)
        if hit is None:
            continue
        if floor.rank < priority.rank:
            reasons.append(f"keyword {hit!r} escalates {priority.value} -> {floor.value}")
            priority = floor
        else:
            reasons.append(f"keyword {hit!r} noted (already {priority.value})")
        if category_hint and ticket.category == "general":
            ticket.category = category_hint
            reasons.append(f"category inferred as {category_hint!r} from keyword {hit!r}")

    ticket.priority = priority
    ticket.queue = ticket.category if ticket.category in QUEUES else "general"
    ticket.sla_due_at = ticket.created_at + timedelta(hours=priority.sla_hours)
    reasons.append(f"SLA {priority.sla_hours:g}h -> due {ticket.sla_due_at.isoformat(timespec='minutes')}")
    ticket.triage_reasons = reasons
    return ticket


def assign(ticket: Ticket, open_tickets: list[Ticket]) -> Ticket:
    """Assign to the least-loaded agent in the ticket's queue (ties: roster order)."""
    roster = QUEUES.get(ticket.queue, QUEUES["general"])
    load = Counter(t.assignee for t in open_tickets if t.is_open and t.assignee)
    ticket.assignee = min(roster, key=lambda agent: load.get(agent, 0))
    if ticket.status is Status.NEW:
        ticket.status = Status.ASSIGNED
    ticket.triage_reasons.append(
        f"assigned to {ticket.assignee} (queue {ticket.queue!r}, "
        f"{load.get(ticket.assignee, 0)} open ticket(s) before this one)"
    )
    return ticket


def sort_queue(tickets: list[Ticket]) -> list[Ticket]:
    """Open tickets first, then by priority, then earliest SLA deadline."""
    return sorted(
        tickets,
        key=lambda t: (not t.is_open, t.priority.rank, t.sla_due_at or t.created_at, t.id or 0),
    )


def sla_breaches(tickets: list[Ticket], now=None) -> list[Ticket]:
    return [t for t in sort_queue(tickets) if t.sla_state(now) == "breached"]


def sla_at_risk(tickets: list[Ticket], now=None) -> list[Ticket]:
    return [t for t in sort_queue(tickets) if t.sla_state(now) == "at_risk"]
