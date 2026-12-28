# Calendar Link Implementation Plan

**Goal:** subscribe to Home Assistant calendars from any calendar app.
**Spec:** ../specs/2026-12-28-calendar-link-design.md

- [x] Task 1: `ics.py`: `render(name, events, ...) -> str`; pure Python, tested against the `icalendar` parser.
- [x] Task 2: `feed.py`: reads calendars, filters, tracks failures and last fetch. `http.py`: the view (GET, HEAD, ETag, 404, 503).
- [x] Task 3: `config_flow.py`: setup, link screen, settings, new address. `sensor.py`, `diagnostics.py`, texts.
- [x] Task 4: README, changelog, CI, icon. Full suite, hassfest-style checks, independent review.

## Review focus
- Two events with the same name and day; accents and long names at the 75-byte fold; summer/winter time.
- HA restarting while a phone fetches: must not empty the phone.
- Calendar renamed or deleted; provider failing for an hour.
- Address changed: the old one stops working at once.
- No external address set in HA: setup must explain it.
