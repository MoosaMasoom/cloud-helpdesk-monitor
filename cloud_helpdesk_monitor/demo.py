"""Sample data + a network-free demo run.

The demo seeds an in-memory store with fictional tickets, triages and assigns
them, runs health checks through a fake checker (no network), and prints a
report. One ticket is deliberately aged past its SLA so breach detection is
visible in the output.
"""
from __future__ import annotations

from datetime import timedelta

from .health import check_all
from .models import Endpoint, Level, Status, Ticket, utcnow
from .store import Store
from .triage import assign, triage

# Fictional endpoints for the demo; the fake checker below answers for them.
DEMO_ENDPOINTS = [
    Endpoint("Customer portal", "https://portal.example.co.nz/health"),
    Endpoint("API gateway", "https://api.example.co.nz/health"),
    Endpoint("Status page", "https://status.example.co.nz/"),
    Endpoint("Legacy reports", "https://reports.example.co.nz/health"),
]
_FAKE_RESPONSES = {  # url -> (status, latency_ms); legacy reports is down
    "https://portal.example.co.nz/health": (200, 142.0),
    "https://api.example.co.nz/health": (200, 88.0),
    "https://status.example.co.nz/": (200, 61.0),
    "https://reports.example.co.nz/health": (503, 2040.0),
}


def fake_checker(endpoint: Endpoint) -> tuple[int, float]:
    return _FAKE_RESPONSES[endpoint.url]


def sample_tickets(now=None) -> list[Ticket]:
    now = now or utcnow()
    return [
        Ticket("Customer portal outage — all users affected",
               "Portal returns 503 for every customer since 09:10.",
               requester="service-desk", impact=Level.HIGH, urgency=Level.HIGH,
               created_at=now - timedelta(minutes=35)),
        Ticket("Cannot login after MFA reset",
               "User locked out after changing phones; MFA codes rejected.",
               requester="j.taylor@example.co.nz", impact=Level.MEDIUM, urgency=Level.HIGH,
               created_at=now - timedelta(hours=2)),
        Ticket("VPN drops for Hamilton office",
               "Intermittent VPN disconnects, roughly hourly.",
               requester="ops@example.co.nz", category="network",
               impact=Level.MEDIUM, urgency=Level.MEDIUM,
               created_at=now - timedelta(hours=5)),
        Ticket("Laptop won't start after update",
               "Blue screen on boot for a new starter starting Monday.",
               requester="hr@example.co.nz", impact=Level.MEDIUM, urgency=Level.LOW,
               created_at=now - timedelta(hours=30)),  # aged: will breach its SLA
        Ticket("Request: second monitor for desk 12",
               "Standard hardware request, no deadline.",
               requester="a.chen@example.co.nz", category="hardware",
               impact=Level.LOW, urgency=Level.LOW,
               created_at=now - timedelta(hours=3)),
        Ticket("Password reset completed",
               "Verified identity and reset password with the user on the call.",
               requester="r.patel@example.co.nz", impact=Level.LOW, urgency=Level.MEDIUM,
               status=Status.RESOLVED, created_at=now - timedelta(hours=6)),
    ]


def seed_demo(store: Store, now=None) -> Store:
    now = now or utcnow()
    for ticket in sample_tickets(now):
        triage(ticket)
        if ticket.is_open:
            assign(ticket, store.list_tickets())
        store.add_ticket(ticket)
    store.record_health(check_all(DEMO_ENDPOINTS, checker=fake_checker))
    return store
