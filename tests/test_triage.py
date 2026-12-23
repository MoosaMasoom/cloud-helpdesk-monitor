import unittest
from datetime import datetime, timedelta, timezone

from cloud_helpdesk_monitor.models import Level, Priority, Status, Ticket
from cloud_helpdesk_monitor.triage import (
    assign, matrix_priority, sla_at_risk, sla_breaches, sort_queue, triage,
)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)


class MatrixTests(unittest.TestCase):
    def test_matrix(self):
        cases = [
            (Level.HIGH, Level.HIGH, Priority.P1),
            (Level.HIGH, Level.MEDIUM, Priority.P2),
            (Level.MEDIUM, Level.HIGH, Priority.P2),
            (Level.MEDIUM, Level.MEDIUM, Priority.P3),
            (Level.HIGH, Level.LOW, Priority.P3),
            (Level.MEDIUM, Level.LOW, Priority.P3),
            (Level.LOW, Level.LOW, Priority.P4),
        ]
        for impact, urgency, expected in cases:
            with self.subTest(impact=impact, urgency=urgency):
                self.assertEqual(matrix_priority(impact, urgency), expected)


class TriageTests(unittest.TestCase):
    def test_keyword_escalates_and_infers_category(self):
        t = triage(Ticket("Possible security breach in shared drive",
                          impact=Level.LOW, urgency=Level.LOW, created_at=NOW))
        self.assertEqual(t.priority, Priority.P1)
        self.assertEqual(t.category, "security")
        self.assertEqual(t.queue, "security")
        self.assertTrue(any("escalates" in r for r in t.triage_reasons))

    def test_keyword_does_not_downgrade(self):
        t = triage(Ticket("Portal is slow", impact=Level.HIGH, urgency=Level.HIGH,
                          created_at=NOW))
        self.assertEqual(t.priority, Priority.P1)

    def test_explicit_category_is_kept(self):
        t = triage(Ticket("Cannot login to VPN", category="network", created_at=NOW))
        self.assertEqual(t.category, "network")

    def test_sla_deadline_matches_priority(self):
        t = triage(Ticket("Outage for all users", impact=Level.HIGH,
                          urgency=Level.HIGH, created_at=NOW))
        self.assertEqual(t.sla_due_at, NOW + timedelta(hours=4))

    def test_empty_title_rejected(self):
        with self.assertRaises(ValueError):
            Ticket("   ")


class AssignmentTests(unittest.TestCase):
    def test_assigns_least_loaded_agent_in_queue(self):
        existing = [Ticket("a", queue="cloud", assignee="Priya (cloud)",
                           status=Status.ASSIGNED)]
        t = triage(Ticket("API error 500", category="cloud", created_at=NOW))
        assign(t, existing)
        self.assertEqual(t.assignee, "Sam (cloud)")
        self.assertEqual(t.status, Status.ASSIGNED)

    def test_resolved_tickets_do_not_count_as_load(self):
        existing = [Ticket("a", queue="cloud", assignee="Priya (cloud)",
                           status=Status.RESOLVED)]
        t = assign(triage(Ticket("API error 500", category="cloud", created_at=NOW)), existing)
        self.assertEqual(t.assignee, "Priya (cloud)")  # tie -> roster order


class SlaTests(unittest.TestCase):
    def _ticket(self, age_hours, **kw):
        # No escalation keywords, so medium+medium stays P3 (24h SLA).
        return triage(Ticket("Printer setup help", impact=Level.MEDIUM, urgency=Level.MEDIUM,
                             created_at=NOW - timedelta(hours=age_hours), **kw))

    def test_breached_at_risk_and_on_track(self):
        breached = self._ticket(30)          # P3 SLA is 24h
        at_risk = self._ticket(20)           # <25% of 24h left
        on_track = self._ticket(1)
        self.assertEqual(breached.sla_state(NOW), "breached")
        self.assertEqual(at_risk.sla_state(NOW), "at_risk")
        self.assertEqual(on_track.sla_state(NOW), "on_track")
        tickets = [on_track, at_risk, breached]
        self.assertEqual(sla_breaches(tickets, NOW), [breached])
        self.assertEqual(sla_at_risk(tickets, NOW), [at_risk])

    def test_resolved_ticket_never_breaches(self):
        t = self._ticket(100, status=Status.RESOLVED)
        self.assertEqual(t.sla_state(NOW), "met")
        self.assertEqual(sla_breaches([t], NOW), [])

    def test_sort_queue_open_then_priority(self):
        p4 = triage(Ticket("monitor", impact=Level.LOW, urgency=Level.LOW, created_at=NOW))
        p1 = triage(Ticket("outage", impact=Level.HIGH, urgency=Level.HIGH, created_at=NOW))
        done = triage(Ticket("done", impact=Level.HIGH, urgency=Level.HIGH,
                             status=Status.CLOSED, created_at=NOW))
        self.assertEqual(sort_queue([p4, done, p1]), [p1, p4, done])


if __name__ == "__main__":
    unittest.main()
