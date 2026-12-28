# Calendar Link: design

Approved by Ádám on 2026-12-28. First real use: his waste collection calendar.

## Why
A Home Assistant calendar cannot be subscribed to from a phone. People ask for it, mostly for waste collection dates.
Calendar Share does part of this; its timed events, repeated events, calendar name and failure handling have gaps.

## Goals
- Any HA calendars, one or several per link, on iPhone, Google Calendar and Outlook, without YAML.
- One entry per link, each with its own secret address: delete it or replace the address at any time.
- Setup ends on a screen with a QR code (iPhone) and add buttons (Google, Outlook).
- Reminders, filtering by event name, and a switch for description and location (off by default: they can hold private data).
- A failing calendar never empties the phone, and HA says what is wrong.
- Read-only; the address never reaches logs or diagnostics; last fetch time is visible.
- English and Hungarian UI, English README, HACS.

## Non-goals
CalDAV, writing back, making HA reachable from outside, controlling how often Google refreshes.

## Approaches
1. Improve Calendar Share: smallest work, but its owner decides. 2. Own integration from scratch: chosen by Ádám.
3. Push to Google/iCloud: needs account sign-ins, rejected.

## Decisions left to the builder (mine)
- Domain `calendar_link`, HA 2026.10+, no dependencies: a small RFC 5545 writer.
- Address `/api/calendar_link/<43 characters>.ics`; unknown address: 404.
- Timed events are written in UTC, so no time zone definitions are needed.
- UIDs are computed (link, name, start, running number): the waste integration gives random ones.
- A calendar missing, unavailable or failing: 503 for the whole link, so clients keep what they have. Same until HA has started.
- Repair issue at once if a calendar was deleted, after an hour of failures otherwise. A renamed calendar is followed.
- Default reminder for all-day events: the evening before, 19:00. None for timed events.
- Default range: 30 days back, 365 ahead.
