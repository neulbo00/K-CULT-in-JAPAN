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
    segment = urlsplit(url or "").path.rstrip("/").rsplit("/", 1)[-1]
    candidate = segment[-32:]
    return candidate.lower() if len(candidate) == 32 and all(c in "0123456789abcdefABCDEF" for c in candidate) else segment.replace("-", "").lower()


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
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{label}: invalid ISO date {value!r}")
    date.fromisoformat(value)


def main():
    events_payload = read_payload("data.js", "window.KDATA")
    schedules_payload = read_payload("schedule_data.js", "window.KSCHEDULES")
    venue_file = ROOT / "venue_data.js"
    venues_payload = read_payload("venue_data.js", "window.KVENUES") if venue_file.exists() else None
    events = events_payload.get("events", [])
    schedules = schedules_payload.get("schedules", [])
    venues = venues_payload.get("venues", []) if venues_payload else []

    if events_payload.get("total") != len(events):
        raise ValueError("data.js: total does not match events length")
    if schedules_payload.get("total") != len(schedules):
        raise ValueError("schedule_data.js: total does not match schedules length")
    if venues_payload and venues_payload.get("total") != len(venues):
        raise ValueError("venue_data.js: total does not match venues length")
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

    if venues_payload:
        venue_ids = unique_ids(venues, "venues")
        schedule_ids = {page_key(x.get("pageUrl")) for x in schedules}
        for venue in venues:
            if not venue.get("name", "").strip():
                raise ValueError("venues: empty venue name")
            if venue.get("mapVisible"):
                if venue.get("verification") != "검증 완료":
                    raise ValueError(f"venue {venue['name']}: mapVisible requires verified coordinates")
                if venue.get("normalized") != "정규화 완료" or not venue.get("address") or not venue.get("coordinateSource"):
                    raise ValueError(f"venue {venue['name']}: mapVisible requires normalized name, address and coordinate source")
                if not isinstance(venue.get("lat"), (int, float)) or not isinstance(venue.get("lng"), (int, float)):
                    raise ValueError(f"venue {venue['name']}: mapVisible requires numeric coordinates")
                if not (-90 <= venue["lat"] <= 90 and -180 <= venue["lng"] <= 180):
                    raise ValueError(f"venue {venue['name']}: coordinates are out of range")
                if not venue.get("scheduleUrls"):
                    raise ValueError(f"venue {venue['name']}: mapVisible requires at least one public schedule Relation")
            for schedule_url in venue.get("scheduleUrls", []):
                if page_key(schedule_url) not in schedule_ids:
                    raise ValueError(f"venue {venue['name']}: Relation points to a schedule outside the public export")
        for item in schedules:
            if item.get("venueUrl") and page_key(item["venueUrl"]) not in venue_ids:
                raise ValueError(f"schedule {item['name']}: unresolved venue Relation")
            if item.get("venueUrl"):
                matching = [v for v in venues if page_key(v.get("pageUrl")) == page_key(item["venueUrl"])]
                if not matching or page_key(item.get("pageUrl")) not in {page_key(u) for u in matching[0].get("scheduleUrls", [])}:
                    raise ValueError(f"schedule {item['name']}: venue Relation is not reciprocal")

    print(
        "Public data validation passed: "
        f"{len(events)} events, {len(schedules)} schedules, "
        f"{len(schedules) - sum(not x.get('region') for x in schedules)} region-tagged schedules"
        + (f", {len(venues)} venue master records." if venues_payload else "; venue_data.js will be generated by the next local Notion sync.")
    )


if __name__ == "__main__":
    main()
