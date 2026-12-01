#!/usr/bin/env python3
"""Regression tests for generated-file staging safety."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sync_notion import validate_staged_paths, should_publish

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
print("Sync tests passed: partial staging, unrelated-path safety, and pending generated-file publication.")
