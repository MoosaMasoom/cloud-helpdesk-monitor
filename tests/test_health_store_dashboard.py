import tempfile
import unittest
from pathlib import Path

from cloud_helpdesk_monitor.dashboard import render_dashboard
from cloud_helpdesk_monitor.demo import seed_demo
from cloud_helpdesk_monitor.health import check_all, check_endpoint, uptime_percent
from cloud_helpdesk_monitor.models import CheckResult, Endpoint, Status, Ticket
from cloud_helpdesk_monitor.report import format_report
from cloud_helpdesk_monitor.store import Store
from cloud_helpdesk_monitor.triage import triage


class HealthTests(unittest.TestCase):
    """All checks use fake checkers — the suite never touches the network."""

    def test_ok_result(self):
        r = check_endpoint(Endpoint("api", "https://api.example.test/health"),
                           checker=lambda ep: (200, 42.04))
        self.assertTrue(r.ok)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.latency_ms, 42.0)
        self.assertIsNone(r.error)

    def test_unexpected_status_is_down_with_reason(self):
        r = check_endpoint(Endpoint("api", "https://api.example.test/health"),
                           checker=lambda ep: (503, 900.0))
        self.assertFalse(r.ok)
        self.assertIn("expected HTTP 200, got 503", r.error)

    def test_transport_failure_is_captured_not_raised(self):
        def boom(ep):
            raise TimeoutError("timed out")
        r = check_endpoint(Endpoint("api", "https://api.example.test/"), checker=boom)
        self.assertFalse(r.ok)
        self.assertIsNone(r.status_code)
        self.assertIn("TimeoutError", r.error)

    def test_check_all_and_uptime(self):
        endpoints = [Endpoint("a", "https://a.example.test/"),
                     Endpoint("b", "https://b.example.test/")]
        results = check_all(endpoints, checker=lambda ep: (200 if ep.name == "a" else 500, 10.0))
        self.assertEqual(uptime_percent(results), 50.0)
        self.assertIsNone(uptime_percent([]))

    def test_invalid_endpoint_rejected(self):
        with self.assertRaises(ValueError):
            Endpoint("bad", "ftp://example.test/")


class StoreTests(unittest.TestCase):
    def test_ticket_round_trip_and_update(self):
        with Store(":memory:") as store:
            t = store.add_ticket(triage(Ticket("Cannot login", requester="a@example.test")))
            self.assertIsNotNone(t.id)
            fetched = store.get_ticket(t.id)
            self.assertEqual(fetched.title, "Cannot login")
            self.assertEqual(fetched.triage_reasons, t.triage_reasons)
            fetched.status = Status.RESOLVED
            store.update_ticket(fetched)
            self.assertEqual(store.list_tickets(open_only=True), [])
            self.assertEqual(len(store.list_tickets()), 1)

    def test_health_latest_per_endpoint(self):
        with Store(":memory:") as store:
            store.record_health([CheckResult("api", "https://a.example.test/", ok=False,
                                             status_code=503)])
            store.record_health([CheckResult("api", "https://a.example.test/", ok=True,
                                             status_code=200, latency_ms=12.0)])
            latest = store.latest_health()
            self.assertEqual(len(latest), 1)
            self.assertTrue(latest[0].ok)

    def test_file_backed_store_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "helpdesk.db"
            with Store(path) as store:
                store.add_ticket(triage(Ticket("VPN down")))
            with Store(path) as store:
                self.assertEqual([t.title for t in store.list_tickets()], ["VPN down"])


class DashboardAndReportTests(unittest.TestCase):
    def test_dashboard_escapes_ticket_html(self):
        evil = triage(Ticket("<script>alert(1)</script> outage"))
        evil.id = 1
        page = render_dashboard([evil], [])
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("<style>", page)          # inline CSS, no external assets
        self.assertNotIn("http://", page.split("<style>")[0])

    def test_demo_seeds_breach_and_down_endpoint(self):
        with Store(":memory:") as store:
            seed_demo(store)
            tickets, health = store.list_tickets(), store.latest_health()
        self.assertEqual(len(tickets), 6)
        self.assertEqual(len(health), 4)
        self.assertEqual(sum(not r.ok for r in health), 1)
        report = format_report(tickets, health)
        self.assertIn("SLA breached: 1", report)
        self.assertIn("DOWN Legacy reports", report)
        self.assertIn("Checks OK: 75%", report)


if __name__ == "__main__":
    unittest.main()
