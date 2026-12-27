# VitalRPA

Website robots for people and teams who run many websites. Robots check every site around the clock (24 check-ins a
day by default, every 5 minutes if it matters): status code, response time, a keyword that must be on the page, the TLS
certificate, the domain's expiry and the security headers. None of that needs any code on the site. An optional
inline beacon (under 1 KB, no cookies, runs after the page has loaded) adds real visitors, page-load times and the
JavaScript errors visitors hit. When something breaks, **playbooks** (the RPA part) act: email, webhooks for
Slack/Teams/Discord/Zapier, or a recheck on a fresh connection. Built on [Anvil](https://anvil.works).

- **App repo:** github.com/arkulinskis/VitalRPA (branch `master`). Anvil pulls `master`.
- **Live:** https://vitalrpa.com (DNS pointed at Anvil on 2026-10-29). Listed in the Addanapp portfolio (Working businesses).

## What it does

**For visitors (signed out):** a landing page (promise, a "Check any website now" box, a 3D server room with an example
fleet people can break, what the robots check, one status page per client, "lighter than your favicon", FAQ), public status pages (`#status/<slug>`, e.g. the sample `#status/northwind`),
sign-up, feedback, Privacy & Terms.
- **Free website check-up** (`#checkup/<host>`, no sign-up): the robots visit the address once and read status, speed,
  certificate, domain and security headers while the page types out the robot log; then a report card (one row per check,
  a status colour and what to do), Copy link, Run again (results older than 30 min) and "Watch it around the clock"
  (sign up, then the console opens Add site with the address filled in). Results are kept 2 days per run (shared links
  show the same card); 8 fresh runs per session per hour, 200 per hour in all, never a host checked in the last 30 min
  again; only public http(s) hosts on ports 80/443 (no private, local or metadata addresses, also after redirects).
- **Client reports** (`#report/<token>`, private link, no account): month picker (last full month, 6 months back),
  uptime / incidents / downtime / checks / response headline, one row per site, "What the robots handled", the owner's
  sign-off line, Print / PDF (clean A4). Sample: `#report/sample`.

**For members:**
- **Console** (`#home`): every site with a status light, a 24-hour strip (one cell per hour), 30-day uptime, average
  response + sparkline, visitors today, certificate days left, beacon state; on top one sentence that says what is wrong ("3 of 9 sites are down"), the facts beside it, and the **server
  room**; order by server or problems first; tag filter + search; the **robot log** (latest checks and
  incidents, terminal style); refreshes every minute. A UTC clock sits in the header and the open-incident count on the nav.
- **Server room** (3D, `Components/ServerRoom` + `theme/assets/vr-nd.js`): one cabinet per real server, one blade per site with its
  24-hour strip; a robot walks to whatever is broken; padlock = certificate or domain about to expire, cone = planned work. Click a
  blade for its site page. Sites are grouped by the address the robots connected to, or by the name given in "Hosted on"
  (`server_code/Racks.py`); sites behind Cloudflare and the like are never blamed on each other. Two or more neighbours down = "cPanel box
  3 is probably down", and one message instead of one per site.
- **Add many sites** (`#import`): paste a list or open a CSV; every line is shown (ready, already there, not an address, over the limit)
  before anything is added.
- **Planned work** (`#maintenance`): once, daily, weekly or monthly, for all sites, a tag or some sites. The robots keep checking, nobody is
  alerted, uptime stays clean; optionally announced on the status pages.
- **Limits** (`server_code/Limits.py`): 50 sites (10 of them faster than 15 min) and 25 status pages; with payments on, 10 sites and 1 page
  are free and the one-time Agency pack ($49, `lifetime_config.py`) gives the full number. Payments are off until `stripe_secret_key` is set.
- **Sample fleet:** people with no sites of their own see a read-only demo fleet (Mara Lindqvist's agency: 8 fictional
  `.example` sites with an outage, a slow site, an expiring certificate, a silent beacon, a late cron job). `#home/sample`
  opens it any time.
- **Add a site** (dialog): address, name, check interval (shows check-ins per day), keyword, expected status, slow limit,
  tags. The first check runs immediately, then the install tab opens.
- **Site page** (`#site/<id>/<tab>`): overview (uptime KPIs, 90-day uptime bars, response-time chart with hover
  crosshair and failed-check marks, TLS certificate, domain, security-header grade A-F, page weight/server, incidents),
  traffic (views/visitors per day and per hour, top pages, referrers, devices, real load time and TTFB), checks (last 80
  robot visits), JS errors (grouped, clear all), install (the snippet with copy, test beacon, "is it working?",
  where-to-paste tips), settings (all check settings, rotate beacon key, delete). Buttons: run check now, inspect TLS &
  domain, pause/resume (maintenance).
- **Incidents** (`#incidents[/resolved|/all]`): opened/closed by the robots, severity, timeline of notes, "I'm on it"
  (acknowledge), notes, mark resolved.
- **Robots** (`#bots`): the built-in robots (uptime sweeper, beacon listener, silence detector, heartbeat watchdog,
  certificate & domain inspector, janitor, morning digest) with schedule and last run; **playbooks** (if trigger [on site]
  → email / webhook / recheck, and a reminder every 15, 30 or 60 minutes (3 at most) until someone presses "I'm on it"; on/off, test run, edit, delete); **cron heartbeats** (a ping URL + curl command for
  backups/cron jobs; late = incident; test ping, pause); the log of everything the robots did.
- **Status pages** (`#statuspage[/<id>]`): one per client: address, title, intro, the sites of a tag or picked ones, public or private; written
  updates (investigating, cause found, watching the fix, resolved, notice), an RSS feed (`/_/api/status.rss?p=<slug>`) and a live badge
  (`/_/api/badge.svg?p=<slug>`). "Tell the client" on an incident opens the page with a first message to edit; nothing is published by itself.
- **Journeys** (site page, Journeys tab): open, follow, fill in, press, expect, must not show. First the owner shows the site is theirs (a
  file, a meta tag or the beacon's snippet). The robot walks over HTTP with cookies and hidden fields, says in its name that it's a robot, stops
  before ordering or paying, never sends a form with card fields, and says when a page needs JavaScript. For those pages it writes a Playwright
  script for the customer's own GitHub Actions or server, which reports each step to `/_/api/hb?t=jr_...`.
- **Contact form test:** once a week one message with a code. "Sent" is all the robot knows; "Arrived" is only written when somebody types the
  code or opens the link in the message.
- **Watched pages** (Pages tab): text, structure, images and style files compared with how the page should look, parts that always change left
  out by themselves; pictures from the customer's browser script are compared separately. A speed budget per page (first byte, KB of HTML, files
  asked for, all measured from our server) with the likely cause.
- **Quiet hours and on call** (`#oncall`, from Robots and Profile): time zone with daylight saving, weekends, which sites may still wake somebody,
  hand-overs with dates. A colleague gets a link, types their own address and confirms it with a code (`#duty/<token>`), and can stop any time.
  Nobody on call, or their mail fails = the owner.
- **Deploys and rollback** (site Settings): a deploy script reports each version; a playbook can ask for a rollback; the person on call gets a
  link that works once, for one hour (`#approve/<token>`); after a yes the robot calls the customer's own https address, signed, once, and
  looks at the site. No server passwords.
- **False alarm guard** (Incidents page): what was checked twice and not passed on, with the reason. There is no second robot location.
- **Client reports** (`#reports`, account menu): one private link per client tag (Copy, Edit, New link, Turn off), with the owner's name, colour,
  logo and contact, what they did that month, and "Caught before it hurt" (only what the log proves).
  In the Console, choosing a tag chip shows "Client report for #tag" (two clicks to a copyable link).
- **Renewals** (`#renewals`, account menu and the Console's Certificates tile): every certificate and domain sorted by
  days left (this week / 30 / 90 days / later / no data) with Inspect now, and a private calendar feed
  (`/_/api/renewals.ics?t=...`, https + webcal, Google/Apple/Outlook) with reminders 14 and 3 days before.
- **Broken pages and firewalls:** a page that answers 200 with a database error, a PHP failure or nothing at all counts as down; "text that
  must not appear" catches the rest. When a site's protection turns the robots away the state is "Robots blocked", not down.
- **Calm robots:** a failure gets a second look two minutes later, in a small task of its own so the other sites are never held up. Settings and Add site have "Alert after: 1 / 2 (recommended) / 3 / 5 failed checks in a row"; before a
  failure with no HTTP answer counts, the robot checks its own connection (google generate_204, then Cloudflare), and if
  that is down too the check shows "Not counted" and nothing else changes.
- **Profile:** name, theme, password reset, alert email, morning digest.
- New accounts get two playbooks: "email me when something breaks" and "...when it's fixed".

**For admins** (`#admin`; your admin email (App Secret `admin_emails`) becomes an admin on first sign-in):
- **Robots:** totals (sites, heartbeats, checks and page views today, open incidents), pause/resume all robots, run any
  robot now, recent runs.
- **Feedback inbox, Users, Demo data** (load/remove the sample fleet), as in every template app.

## The robots (Anvil Scheduled Tasks)

`SCHEDULED_TASKS` in `tools/sync_to_anvil.py` writes them into anvil.yaml:
- `bot_tick` every 5 minutes: uptime sweep (sites whose `next_check` is due), heartbeat watchdog, silence detector, journeys, watched pages, messages held during quiet hours.
- `bot_daily` at 06:00 UTC: certificate + domain inspector, janitor (checks > 30 days, fingerprints and check-ups > 2 days), digest.

Rules: a failed check is retried after 2 minutes (status `retrying`); the Nth failure in a row (Alert after, default 2)
= `down` + incident; a failure while the robot's own connection is down is "not counted" and stops that sweep; sites
already down go last in a sweep with an 8 s timeout, so a cluster of dead sites can't hold up the others;
while down, checks every 5 minutes; 3 slow checks in a row = `slow` incident; certificate ≤ 14 days (a self-renewing one: 22% of its lifetime, `Monitor.cert_warn_days`), domain ≤ 30 days
= incident; a site with the beacon and a silence alarm (`quiet_hours`) that hears no visitor for that long = incident;
50 JS errors in a day = incident. Every incident open/close runs the owner's playbooks.

## The beacon

`/_/api/b` (Beacon.py) receives `sendBeacon` pings: `k` site key, `t` v (view) or e (error), `p` path, `r` referrer
host, `w` width, `l` load ms, `f` TTFB ms, `m`/`s` error message/source. Bots are ignored by user agent. Unique visitors
= sha256(daily secret + IP + user agent), stored 2 days in `visits`; everything else is added to the site's `daily` row.
Heartbeats ping `/_/api/hb?t=<token>`; the same address takes journey reports (`jr_`) and deploys (`dp_`, with `&v=<version>`).

## Setting it up in Anvil (once)

1. In the Anvil editor: **Create app → Clone from GitHub**, and paste `https://github.com/arkulinskis/VitalRPA`.
2. **Users** service: email + password and "Continue with Google", sign-up allowed (already set in `anvil.yaml`; check it). **Email** service: on.
3. If it shows a **Schema Mismatch** alert, choose **"The schema of the source code is correct"** so Anvil creates the tables.
4. **Scheduled Tasks**: check that `bot_tick` (every 5 minutes) and `bot_daily` (daily 06:00) are listed; add them there if not.
5. **Run** it and sign up with **your admin email** (App Secret `admin_emails`) straight away (that account becomes the admin).
6. **Publish** (Publish → public URL, or your own domain).

<!-- libraries:start -->
## Libraries and outside services

What this project uses besides its own code. Generated by `APP_MAKER/tools/libraries.py`; to change it, edit `APP_MAKER/libraries/catalog.py` and re-run the script.

| Name | How it gets in | Used here for |
|---|---|---|
| [YouTube embeds](https://developers.google.com/youtube/player_parameters) | Outside web service | Plays a YouTube video inside the page (the privacy-friendlier youtube-nocookie address). |
| [Google Fonts](https://fonts.google.com) | Loaded from a CDN | IBM Plex Mono, IBM Plex Sans |

**Built into the browser:** localStorage, Clipboard.

**Anvil platform:** Anvil, Anvil Data Tables, Anvil Email, Anvil JS bridge (anvil.js), Anvil Secrets, Anvil Users, Anvil Google service, Anvil HTTP, Anvil timezones (anvil.tz).

**Build and test tools (not shipped):** axe-core, Node.js, Headless Chrome (DevTools Protocol), PyYAML.

<!-- libraries:end -->

## Working on it

See `.claude/skills/vitalrpa/SKILL.md` and `APP_MAP.md`. In short:

```
python tools/check.py                            # Anvil validator, JS syntax, asset hashes, server tests → ALL CHECKS PASSED
python -I tools/ui_test.py                       # the app in the Anvil App Server (Docker) + headless Chrome → ALL UI TESTS PASSED
python -I tools/ui_test.py --only smoke.js       # quick: every page opens without errors
git push origin master                           # deploy: Anvil pulls master
```

## Project layout

```
web/            core.js/core.css (engine + design tokens), app.js (header with UTC clock, footer, extra icons),
                pages/_shared.html (window.VR: status lights, charts, tooltips), pages/*.html
client_code/    Main.py (the only Anvil form: bridge to the server, sign-in), legal.py
server_code/    common.py (+ fleet scope helpers), Accounts.py, Feedback.py, Admin.py, DemoData.py (sample fleet),
                Probe.py (HTTP/TLS/RDAP, simulation), Monitor.py (one check + incidents), Incidents.py, Alerts.py (playbooks),
                Beacon.py (HTTP endpoints), Bots.py (scheduled robots, heartbeats, Robots page), Sites.py (console, site page),
                StatusPage.py, legal_server.py
assets/         icon.svg (pulse line on a dark tile) + generated PNG icons
tools/          sync_to_anvil.py (settings, tables, scheduled tasks), deploy.py, check.py, preview/ (dev server, UI tests, screenshots), testing/
```
