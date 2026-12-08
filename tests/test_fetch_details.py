import unittest
from datetime import datetime, timezone

from scripts.fetch_details_all import should_refresh
from server.data_quality import list_fingerprint


class IncrementalRefreshTests(unittest.TestCase):
    def setUp(self):
        self.row = {"infosharId": "A", "pfzcbh": "R", "infosharTime": "2026-01-01", "zczzt": "有效"}

    def test_failed_record_is_retried(self):
        self.assertTrue(should_refresh(self.row, {"found": False, "detail": None}, 30))

    def test_changed_list_record_is_retried(self):
        prior = {"found": True, "detail": {"x": 1}, "list_fingerprint": "old", "fetched_at": "2099-01-01T00:00:00+00:00"}
        self.assertTrue(should_refresh(self.row, prior, 30))

    def test_fresh_unchanged_success_is_skipped(self):
        prior = {"found": True, "detail": {"x": 1}, "list_fingerprint": list_fingerprint(self.row),
                 "fetched_at": datetime.now(timezone.utc).isoformat()}
        self.assertFalse(should_refresh(self.row, prior, 30))


if __name__ == "__main__":
    unittest.main()
