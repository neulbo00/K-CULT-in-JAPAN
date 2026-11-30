#!/usr/bin/env python3
"""Validate the public Notion exports without requiring API credentials."""
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def read_payload(filename, variable):
    source = (ROOT / filename).read_text(encoding="utf-8")
    prefix = variable + "="
    if not source.startswith(prefix) or not source.rstrip().endswith(";"):
        raise ValueError(f"{filename}: unexpected JavaScript export wrapper")
    return json.loads(source[len(prefix):].rstrip()[:-1])


def page_key(url):
    return urlsplit(url or "").path.rstrip("/").rsplit("/", 1)[-1].replace("-", "").lower()


def unique_ids(rows, label):
    keys = [page_key(row.get("pageUrl")) for row in rows]
    if any(not key for key in keys):
        raise ValueError(f"{label}: a record has no Notion page URL")
    if len(keys) != len(set(keys)):
        raise ValueError(f"{label}: duplicate Notion page URL")
    return set(keys)


def valid_date(value, label, required=False):
    if not value:
        if required:
            raise ValueError(f"{label}: date is missing")
        return
    if not re.fullmatch(r"\\d{4}-\\d{2}-\\d{2}", value):
        raise ValueError(f"{label}: invalid ISO date {value!r}")
    date.fromisoformat(value)


def main():
    events_payload = read_payload("data.js", "window.KDATA")
    schedules_payload = read_payload("schedule_data.js", "window.KSCHEDULES")
    events = events_payload.get("events", [])
    schedules = schedules_payload.get("schedules", [])

    if events_payload.get("total") != len(events):
        raise ValueError("data.js: total does not match events length")
    if schedules_payload.get("total") != len(schedules):
        raise ValueError("schedule_data.js: total does not match schedules length")
    valid_date(events_payload.get("generatedAt"), "events.generatedAt", True)
    valid_date(schedules_payload.get("generatedAt"), "schedules.generatedAt", True)

    event_ids = unique_ids(events, "events")
    unique_ids(schedules, "schedules")
    for event in events:
        if not event.get("name", "").strip():
            raise ValueError("events: empty event name")
        valid_date(event.get("start"), f"event {event.get('name')} start")
        valid_date(event.get("end"), f"event {event.get('name')} end")
        if event.get("end") and (not event.get("start") or event["end"] < event["start"]):
            raise ValueError(f"event {event['name']}: invalid date range")

    orphan_relations = []
    for item in schedules:
        if not item.get("name", "").strip():
            raise ValueError("schedules: empty schedule name")
        valid_date(item.get("date"), f"schedule {item.get('name')} date", True)
        valid_date(item.get("dateEnd"), f"schedule {item.get('name')} dateEnd")
        if item.get("dateEnd") and item["dateEnd"] < item["date"]:
            raise ValueError(f"schedule {item['name']}: invalid date range")
        if item.get("eventUrl") and page_key(item["eventUrl"]) not in event_ids:
            orphan_relations.append(item.get("name", "(unnamed)"))
    if orphan_relations:
        raise ValueError("schedules: unresolved event Relation(s): " + ", ".join(orphan_relations[:5]))

    print(
        "Public data validation passed: "
        f"{len(events)} events, {len(schedules)} schedules, "
        f"{len(schedules) - sum(not x.get('region') for x in schedules)} region-tagged schedules."
    )


if __name__ == "__main__":
    main()
