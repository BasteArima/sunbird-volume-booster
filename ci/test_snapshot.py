from datetime import datetime, timedelta, timezone
import unittest

from snapshot import due, render


class SnapshotTest(unittest.TestCase):
    now = datetime(2026, 12, 25, 1, 42, tzinfo=timezone.utc)
    env = dict(GITHUB_RUN_ID="123", DISCORD_VERSION="2.0.101652",
               DISCORD_STATUS="known", DISCORD_RESULT="success",
               SUNBIRD_TAG="v0.8.7", SUNBIRD_ABI="known", SUNBIRD_RESULT="success")

    def test_interval_across_year_boundary(self):
        self.assertTrue(due("", self.now))
        text = render(self.env, self.now)
        self.assertIn("2.0.101652", text)
        self.assertIn("v0.8.7", text)
        self.assertFalse(due(text, self.now + timedelta(days=30, seconds=-1)))
        self.assertTrue(due(text, self.now + timedelta(days=30)))

    def test_changed_and_failed_checks(self):
        text = render(dict(self.env, DISCORD_RESULT="failure", SUNBIRD_ABI="changed"), self.now)
        self.assertIn("не завершилась", text)
        self.assertIn("изменился", text)
        self.assertNotIn("совпадает", text)
        text = render(dict(self.env, DISCORD_STATUS="new", SUNBIRD_TAG="bad|value"), self.now)
        self.assertIn("Новая сборка", text)
        self.assertNotIn("bad|value", text)

    def test_invalid_or_future_report(self):
        for text in ("unrelated file", render(self.env, self.now + timedelta(days=1))):
            with self.assertRaises(ValueError):
                due(text, self.now)
