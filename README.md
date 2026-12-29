<p align="center"><img src="https://raw.githubusercontent.com/adkulik/ha-calendar-link/main/custom_components/calendar_link/brand/icon.png" alt="Calendar Link logo" width="128"></p>

# Calendar Link

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=adkulik&repository=ha-calendar-link&category=integration)
[![GitHub release](https://img.shields.io/github/v/release/adkulik/ha-calendar-link)](https://github.com/adkulik/ha-calendar-link/releases)
[![License](https://img.shields.io/github/license/adkulik/ha-calendar-link)](LICENSE)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-adkulik-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/adkulik)
[![GitHub Sponsors](https://img.shields.io/badge/GitHub%20Sponsors-adkulik-EA4AAA?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/adkulik)

Subscribe to your Home Assistant calendars on your iPhone, in Google Calendar, in Outlook or in any other calendar app: waste collection, birthdays, deliveries, anything that is a calendar entity.

![The last screen of the setup, with a QR code](docs/images/subscribe.png)

## What you get

- **One link for one or more calendars.** Make as many links as you like, for example one for the family and one for waste collection only.
- **Easy to add.** Setup ends with a QR code for iPhone and links that add the calendar to Google Calendar and Outlook.
- **Reminders.** For all-day events at a time you choose, the evening before by default. For events with a time, some minutes before.
- **Filters.** Show only events with certain words in their name, or leave some out.
- **Your data stays yours.** The link is read-only. Descriptions and locations are left out unless you turn them on. You can replace or delete a link at any time, and the old one stops at once.
- **No empty calendar after a hiccup.** While a calendar cannot be read, apps are told to keep what they have. If it lasts, Home Assistant shows a repair notice.
- **Password, if you want one.** Then the address alone is not enough. Works on iPhone and in other apps that can send a password, not in Google Calendar and Outlook on the web.
- **Know who uses it.** Home Assistant tells you when an app fetches a link for the first time, on your phone too if you like.
- **Last fetched.** A sensor shows when an app last asked for the events, and which one.

## Installation

You need Home Assistant 2026.10 or newer, and it has to be reachable from the internet (Home Assistant Cloud, a tunnel or your own domain).

1. Open the **Marketplace** (HACS) in Home Assistant and search for **Calendar Link**, or use this button:

   [![Open your Home Assistant instance and open Calendar Link in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=adkulik&repository=ha-calendar-link&category=integration)

   If it is not there yet, add `https://github.com/adkulik/ha-calendar-link` as a custom repository of the type **Integration**.
2. Download it and restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration > Calendar Link**, or use this button:

   [![Open your Home Assistant instance and start setting up Calendar Link.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=calendar_link)

To see the QR code again, change the settings or replace the link, select **Configure** (the cog) on the link.

## Good to know

| App | Refresh | Reminders |
| --- | --- | --- |
| iPhone, iPad, Mac | Set in the app | Yes, if *Remove Alarms* is off for the subscription |
| Google Calendar | Google decides, it can take a day | No, Google ignores them in subscribed calendars. Set your own for the calendar |
| Outlook | Microsoft decides, it can take a day | Depends on the version |

**Past events:** some calendars, such as Waste Collection Schedule, only give events from today on. Past ones then disappear from the subscription.

**Behind an extra sign-in** (Cloudflare Access, Authelia and the like): calendar apps cannot sign in there. Let the path `/api/calendar_link/` through, and nothing else.

**Password:** set it at setup under *More settings*, or later with **Configure > Password**. Apps ask for a user name as well: it can be anything. Google Calendar and Outlook on the web cannot send a password, so make them a link of their own. After 20 wrong passwords in 15 minutes the link takes none until the 15 minutes are over.

**Encryption:** the QR code, the button and the Google link use a `webcal://` address, because that is what makes apps offer a subscription. iPhone and Google first try it without encryption and rely on your server to send them on to `https://`. Someone on the same network could read the address then. For private calendars, copy the `https://` address from the screen and add it by hand (iPhone: *Calendar > Calendars > Add Calendar > Add Subscription Calendar*). Do the same if your server does not redirect `http://`.

**Tested with** the iPhone calendar and Google Calendar. Outlook has not been tested yet; reports are welcome.

**New apps:** the notification goes by the name an app gives itself. It cannot tell two iPhones apart, and a name can be faked, so it is a help and not a guarantee.

**Security:** anyone who has the address can read the events in it, so treat it like a password. It has 256 random bits and cannot be guessed. Calendar Link does not write it to logs, states or diagnostics, but Home Assistant itself writes every address it serves to the log while debug logging is on, and a proxy in front of it may do so too. Do not share such logs.

## Removal

Delete the links under **Settings > Devices & services > Calendar Link**, then remove the integration in the Marketplace. The addresses stop working; remove the subscriptions in the calendar apps as well.

## Support

This integration is free and will stay free. If you find it useful, you can support further development:

<a href="https://buymeacoffee.com/adkulik"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" height="50"></a>
<a href="https://github.com/sponsors/adkulik"><img src="https://raw.githubusercontent.com/adkulik/ha-calendar-link/main/images/github-sponsors-button.png" alt="Sponsor on GitHub" height="50"></a>
