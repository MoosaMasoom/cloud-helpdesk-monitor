import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from cloud_helpdesk_monitor.cli import main


def run(argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue()


class CliTests(unittest.TestCase):
    def test_demo_command(self):
        code, out = run(["demo"])
        self.assertEqual(code, 0)
        self.assertIn("demo (fictional data)", out)
        self.assertIn("Customer portal outage", out)

    def test_triage_command_saves_nothing(self):
        code, out = run(["triage", "Site down for all users",
                         "--impact", "high", "--urgency", "high"])
        self.assertEqual(code, 0)
        self.assertIn("[P1]", out)

    def test_add_list_report_dashboard_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "helpdesk.db")
            code, out = run(["--db", db, "add-ticket", "Cannot login after MFA reset",
                             "--impact", "medium", "--urgency", "high"])
            self.assertEqual(code, 0)
            self.assertIn("[P2]", out)

            code, out = run(["--db", db, "list", "--json"])
            tickets = json.loads(out)
            self.assertEqual(len(tickets), 1)
            self.assertEqual(tickets[0]["queue"], "account")

            code, out = run(["--db", db, "report"])
            self.assertIn("1 open", out)

            dashboard = Path(tmp) / "dashboard.html"
            code, out = run(["--db", db, "dashboard", "--out", str(dashboard)])
            self.assertEqual(code, 0)
            self.assertIn("Cannot login after MFA reset",
                          dashboard.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
