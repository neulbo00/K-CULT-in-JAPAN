#!/usr/bin/env python3
"""Regression tests for generated-file staging safety."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sync_notion import validate_staged_paths, should_publish, guard_against_sharp_drop

ALLOWED = ["data.js", "schedule_data.js", "venue_data.js"]


def expect_error(paths, allowed, expected):
    try:
        validate_staged_paths(paths, allowed)
    except RuntimeError as exc:
        if expected not in str(exc):
            raise AssertionError(f"Unexpected error: {exc}") from exc
    else:
        raise AssertionError("Expected RuntimeError was not raised")


assert validate_staged_paths(["venue_data.js"], ALLOWED) == ["venue_data.js"]
assert validate_staged_paths(["schedule_data.js", "data.js"], ALLOWED) == ["data.js", "schedule_data.js"]
assert validate_staged_paths([], ALLOWED) == []
assert should_publish(False, True) is True  # pending generated file from earlier failed run
assert should_publish(True, False) is True   # fresh Notion content change
assert should_publish(False, False) is False # genuinely unchanged
expect_error(["venue_data.js", "README.md"], ALLOWED, "README.md")

guard_against_sharp_drop("schedules", 900, 1000, 0.75)
guard_against_sharp_drop("schedules", 750, 1000, 0.75)
try:
    guard_against_sharp_drop("schedules", 749, 1000, 0.75)
except RuntimeError as exc:
    assert "dropped from 1000 to 749" in str(exc)
else:
    raise AssertionError("Expected sharp dataset drop to be blocked")
guard_against_sharp_drop("schedules", 100, 1000, 0.75, allow_large_drop=True)
guard_against_sharp_drop("first sync", 10, None, 0.75)

print("Sync tests passed: staging safety, publication decisions, and sharp dataset-drop protection.")
