"""Command-line interface.

Examples (from the project root):
    python -m cloud_helpdesk_monitor demo
    python -m cloud_helpdesk_monitor --db helpdesk.db add-ticket "Cannot login" --impact high
    python -m cloud_helpdesk_monitor --db helpdesk.db list
    python -m cloud_helpdesk_monitor triage "Site down for all users" --impact high --urgency high
    python -m cloud_helpdesk_monitor --db helpdesk.db check https://example.com
    python -m cloud_helpdesk_monitor --db helpdesk.db dashboard --out dashboard.html
    python -m cloud_helpdesk_monitor --db helpdesk.db report
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .dashboard import write_dashboard
from .demo import seed_demo
from .health import check_all
from .models import CATEGORIES, Endpoint, Level, Ticket
from .report import format_report
from .store import Store
from .triage import assign, sort_queue, triage


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cloud-helpdesk-monitor",
        description="Service-desk ticket triage + endpoint health checks (Python stdlib only).",
    )
    parser.add_argument("--db", default="helpdesk.db",
                        help="SQLite database path (default: helpdesk.db; use :memory: for throwaway runs)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("add-ticket", help="add, triage and assign a ticket")
    p.add_argument("title")
    p.add_argument("--description", default="")
    p.add_argument("--requester", default="unknown")
    p.add_argument("--category", choices=CATEGORIES, default="general")
    p.add_argument("--impact", choices=[l.value for l in Level], default="medium")
    p.add_argument("--urgency", choices=[l.value for l in Level], default="medium")

    p = sub.add_parser("list", help="list tickets in queue order")
    p.add_argument("--open", action="store_true", help="only open tickets")
    p.add_argument("--json", action="store_true", help="output JSON instead of text")

    p = sub.add_parser("triage", help="show how a ticket would be triaged (nothing is saved)")
    p.add_argument("title")
    p.add_argument("--description", default="")
    p.add_argument("--category", choices=CATEGORIES, default="general")
    p.add_argument("--impact", choices=[l.value for l in Level], default="medium")
    p.add_argument("--urgency", choices=[l.value for l in Level], default="medium")

    p = sub.add_parser("check", help="health-check one or more URLs and record the results")
    p.add_argument("urls", nargs="+", metavar="URL")
    p.add_argument("--expected-status", type=int, default=200)
    p.add_argument("--timeout", type=float, default=5.0)

    p = sub.add_parser("dashboard", help="write a static HTML dashboard")
    p.add_argument("--out", default="dashboard.html")

    sub.add_parser("report", help="print a text report from the database")

    p = sub.add_parser("demo", help="seed fictional sample data (no network) and print a report")
    p.add_argument("--dashboard", metavar="PATH", help="also write the demo HTML dashboard here")
    return parser


def _print_ticket(ticket: Ticket) -> None:
    label = f"#{ticket.id}" if ticket.id is not None else "(preview, not saved)"
    print(f"{label} [{ticket.priority.value}] {ticket.title}")
    print(f"    status={ticket.status.value} queue={ticket.queue} "
          f"assignee={ticket.assignee or 'unassigned'} "
          f"sla_due={ticket.sla_due_at.isoformat(timespec='minutes') if ticket.sla_due_at else '—'}")
    for reason in ticket.triage_reasons:
        print(f"    - {reason}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "triage":
        ticket = triage(Ticket(args.title, description=args.description,
                               category=args.category, impact=Level(args.impact),
                               urgency=Level(args.urgency)))
        assign(ticket, [])
        _print_ticket(ticket)
        return 0

    if args.command == "demo":
        with Store(":memory:") as store:
            seed_demo(store)
            tickets, health = store.list_tickets(), store.latest_health()
            print(format_report(tickets, health, heading="Cloud Helpdesk Monitor — demo (fictional data)"), end="")
            if args.dashboard:
                path = write_dashboard(args.dashboard, tickets, health)
                print(f"\nDemo dashboard written to {path}")
        return 0

    with Store(args.db) as store:
        if args.command == "add-ticket":
            ticket = triage(Ticket(args.title, description=args.description,
                                   requester=args.requester, category=args.category,
                                   impact=Level(args.impact), urgency=Level(args.urgency)))
            assign(ticket, store.list_tickets())
            _print_ticket(store.add_ticket(ticket))
        elif args.command == "list":
            tickets = sort_queue(store.list_tickets(open_only=args.open))
            if args.json:
                print(json.dumps([t.to_dict() for t in tickets], indent=2))
            elif not tickets:
                print("No tickets.")
            else:
                for t in tickets:
                    print(f"#{t.id} [{t.priority.value}] {t.title} "
                          f"({t.status.value}, {t.queue}, {t.assignee or 'unassigned'}, "
                          f"SLA {t.sla_state().replace('_', ' ')})")
        elif args.command == "check":
            endpoints = [Endpoint(url, url, expected_status=args.expected_status,
                                  timeout_seconds=args.timeout) for url in args.urls]
            results = store.record_health(check_all(endpoints))
            for r in results:
                latency = f"{r.latency_ms:g} ms" if r.latency_ms is not None else "—"
                print(f"{'UP  ' if r.ok else 'DOWN'} {r.url}  {r.error or f'HTTP {r.status_code}'}  {latency}")
            return 0 if all(r.ok for r in results) else 1
        elif args.command == "dashboard":
            path = write_dashboard(Path(args.out), store.list_tickets(), store.latest_health())
            print(f"Dashboard written to {path}")
        elif args.command == "report":
            print(format_report(store.list_tickets(), store.latest_health()), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
