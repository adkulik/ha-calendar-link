# Changelog

## 0.2.3

- Fixed: wrong passwords sent at the same moment could get past the limit of 20 in 15 minutes. They are now checked one after the other. Only links with a password are affected.

## 0.2.2

- README: new header (logo and one row of badges) and a Support section with Buy Me a Coffee and GitHub Sponsors. Nothing else has changed.

## 0.2.1

- The subscribe screen, the page and the README now say how to subscribe with encryption from the first moment. The QR code and the buttons start without it, as iPhone and Google treat `webcal://` addresses that way.
- What to do if the Google Calendar link does not work.

## 0.2.0

- New: a password for a link. Google Calendar and Outlook on the web cannot send one, so give them a link without.
- New: a notification when an app fetches a link for the first time, in Home Assistant and on the phones you choose. It is on for links you already have; each app that uses them is reported once. Switch it off under **Configure > Change the settings**.

## 0.1.1

- Fixed: in the Home Assistant app on iPhone, the link for adding the calendar on the same device went back to the dashboard. It now opens a page in the browser with a button for the Calendar app.

## 0.1.0

First release.

- One link for one or more calendars, for iPhone, Google Calendar, Outlook and other apps.
- Setup ends with a QR code and add buttons.
- Reminders, filtering by event name, hidden descriptions and locations unless you turn them on.
- Apps keep their events while a calendar cannot be read, and Home Assistant tells you about it.
- The address can be replaced at any time, and a sensor shows when it was last fetched.
