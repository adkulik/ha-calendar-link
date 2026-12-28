# Calendar Link

A Home Assistant custom integration (domain `calendar_link`) that serves calendars as secret iCalendar addresses. Distributed through HACS.

## Layout

- `ics.py`: writes the document; no Home Assistant code.
- `feed.py`: reads the calendars, filters, and reports failures.
- `password.py`: hashing, reading the header, stopping guesses. `visitors.py`: which apps fetched a link, and the notification.
- `http.py`: the public addresses. `config_flow.py`: setup, address screen, settings.
- `tests/`: pytest tests. `CHANGELOG.md`: one section per version, written for users.

## Rules for changes

- The token and the password must never reach logs, states, diagnostics or issues. Unknown tokens get 404, compared in constant time.
- Never answer with an empty or partial calendar when a source fails: 503, so that apps keep their events.
- Event ids must not depend on the ids integrations give; some are random at each update.
- No new dependencies. Everything on the event loop is async.
- Texts live in `strings.json`, mirrored in `translations/en.json` and `translations/hu.json`. Keep them in step.
- A release is a new `version` in `manifest.json` with a matching `## <version>` section in `CHANGELOG.md`; pushing it to `main` publishes it.
- Checks that must pass: `pip install -r tests/requirements.txt && pytest -q`, plus hassfest and HACS validation.
