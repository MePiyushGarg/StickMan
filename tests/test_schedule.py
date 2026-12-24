import unittest
from datetime import datetime, timezone

from src.schedule import scheduled_publish_at


class ScheduledPublishTests(unittest.TestCase):
    def test_morning_short_uses_same_day_release_when_ahead_of_time(self):
        now = datetime(2026, 12, 24, 2, 0, tzinfo=timezone.utc)
        expected = datetime(2026, 12, 24, 3, 30, tzinfo=timezone.utc)
        self.assertEqual(scheduled_publish_at("short-morning", now), expected)

    def test_morning_short_moves_to_next_day_when_target_has_passed(self):
        now = datetime(2026, 12, 24, 4, 0, tzinfo=timezone.utc)
        expected = datetime(2026, 12, 25, 3, 30, tzinfo=timezone.utc)
        self.assertEqual(scheduled_publish_at("short-morning", now), expected)

    def test_evening_short_uses_same_day_release(self):
        now = datetime(2026, 12, 24, 11, 30, tzinfo=timezone.utc)
        expected = datetime(2026, 12, 24, 12, 30, tzinfo=timezone.utc)
        self.assertEqual(scheduled_publish_at("short-evening", now), expected)

    def test_long_video_uses_next_sunday_when_target_has_passed(self):
        now = datetime(2026, 12, 27, 6, 0, tzinfo=timezone.utc)
        expected = datetime(2027, 1, 3, 5, 30, tzinfo=timezone.utc)
        self.assertEqual(scheduled_publish_at("long-weekly", now), expected)

    def test_rejects_naive_datetime(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            scheduled_publish_at("short-morning", datetime(2026, 12, 24, 2, 0))


if __name__ == "__main__":
    unittest.main()
