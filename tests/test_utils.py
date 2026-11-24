"""Tests for cipppy.utils parsing helpers."""

from datetime import datetime, timezone

import pytest

from cipppy.utils import parse_bool, parse_datetime


class TestParsing:
    @pytest.mark.parametrize(
        "value,expected",
        [
            (None, None),
            ("", None),
            ("garbage", None),
            (12345, None),
            ("2026-11-01T08:15:00Z", datetime(2026, 11, 1, 8, 15, tzinfo=timezone.utc)),
            ("2026-11-01T08:15:00", datetime(2026, 11, 1, 8, 15, tzinfo=timezone.utc)),
            (
                "2026-11-01T08:15:00.5+00:00",
                datetime(2026, 11, 1, 8, 15, 0, 500000, tzinfo=timezone.utc),
            ),
            (datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=timezone.utc)),
        ],
    )
    def test_parse_datetime(self, value, expected):
        assert parse_datetime(value) == expected

    @pytest.mark.parametrize(
        "value,expected",
        [
            (None, None),
            ("", None),
            (True, True),
            ("False", False),
            ("yes", True),
            (0, False),
            ("maybe", None),
            ([], None),
        ],
    )
    def test_parse_bool(self, value, expected):
        assert parse_bool(value) is expected
