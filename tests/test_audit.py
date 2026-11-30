import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fleet"))
from api import dispatch
from audit import analyze, demo_rows
from storage import LocalStore


class HistoricalAuditTest(unittest.TestCase):
    def test_demo_has_each_of_the_five_review_patterns(self):
        report = analyze(demo_rows(), "car")
        self.assertEqual(report["summary"]["findings"], 5)
        self.assertEqual({f["type"] for f in report["findings"]}, {
            "IMPOSSIBLE_JOURNEY", "DUPLICATE_CHARGE", "WRONG_CLASS", "PHANTOM_TOLL", "MISSING_EXEMPTION"})
        self.assertEqual(report["summary"]["atRisk"], 777.5)

    def test_private_audit_is_not_available_to_another_operator(self):
        with tempfile.TemporaryDirectory() as folder:
            store = LocalStore(Path(folder) / "audit.sqlite")
            claims = {"sub": "driver-a", "token_use": "id"}
            status, report = dispatch(store, lambda *_: None, "/audits", "POST", {}, {},
                                      {"transactions": demo_rows(), "vehicleClass": "car"}, claims, {})
            self.assertEqual(status, 201)
            self.assertFalse(report["synthetic"])
            self.assertEqual(dispatch(store, lambda *_: None, "/audits", "GET", {}, {}, {}, claims, {})[1]["summary"]["findings"], 5)
            other = {"sub": "driver-b", "token_use": "id"}
            self.assertEqual(dispatch(store, lambda *_: None, "/audits", "GET", {}, {}, {}, other, {})[1], {"empty": True})


if __name__ == "__main__":
    unittest.main()
