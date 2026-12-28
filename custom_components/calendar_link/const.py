"""Constants of Calendar Link."""

from typing import Final

DOMAIN: Final = "calendar_link"

CONF_TOKEN: Final = "token"

CONF_PASSWORD_HASH: Final = "password_hash"

CONF_CALENDARS: Final = "calendars"
CONF_REMINDER: Final = "reminder"
CONF_REMINDER_TIME: Final = "reminder_time"
CONF_REMINDER_MINUTES: Final = "reminder_minutes"
CONF_DETAILS: Final = "details"
CONF_INCLUDE: Final = "include"
CONF_EXCLUDE: Final = "exclude"
CONF_DAYS_BACK: Final = "days_back"
CONF_DAYS_AHEAD: Final = "days_ahead"
CONF_NOTIFY_NEW_APP: Final = "notify_new_app"
CONF_NOTIFY_TARGETS: Final = "notify_targets"

REMINDER_NONE: Final = "none"
REMINDER_DAY_BEFORE: Final = "day_before"
REMINDER_SAME_DAY: Final = "same_day"

DEFAULT_REMINDER_TIME: Final = "19:00:00"
DEFAULT_DAYS_BACK: Final = 30
DEFAULT_DAYS_AHEAD: Final = 365
