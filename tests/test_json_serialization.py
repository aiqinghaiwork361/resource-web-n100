"""Tests for framework-independent JSON serialization helpers."""
import datetime
import decimal
import unittest

from utils.json_serialization import json_default


class JsonSerializationTests(unittest.TestCase):
    def test_datetime_date_and_time_use_iso_format(self):
        self.assertEqual(
            json_default(datetime.datetime(2026, 12, 19, 1, 2, 3)),
            "2026-12-19T01:02:03",
        )
        self.assertEqual(
            json_default(datetime.date(2026, 12, 19)),
            "2026-12-19",
        )
        self.assertEqual(
            json_default(datetime.time(1, 2, 3)),
            "01:02:03",
        )

    def test_timedelta_decimal_and_bytes(self):
        self.assertEqual(json_default(datetime.timedelta(seconds=90)), 90.0)
        self.assertEqual(json_default(decimal.Decimal("1.25")), 1.25)
        self.assertEqual(json_default(b"hello"), "hello")
        self.assertEqual(json_default(bytearray(b"world")), "world")

    def test_unknown_values_fall_back_to_string(self):
        class CustomValue:\n            def __str__(self):\n                return "custom-value"\n\n        self.assertEqual(json_default(CustomValue()), "custom-value")


if __name__ == "__main__":
    unittest.main(verbosity=2)
