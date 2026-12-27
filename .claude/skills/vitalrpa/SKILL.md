---
name: vitalrpa
description: Context, workflow and recipes for VitalRPA (folder VitalRPA-forms), the user's Anvil app built as native Anvil Forms (Python + HTML templates, a layout, custom components, RepeatingPanels).  Load this before any feature request, bug fix, restyle, content change or deploy for this app.
---

# VitalRPA: working on the app

**Read `APP_MAP.md` first**: it lists this app's pages, components, dialogs, server functions, tables and who
calls what, so changes don't need a re-read of the code. Regenerate it after every change
(`python -I APP_MAKER\standard\app_map.py vitalrpa`) and commit it with the change.

**What it is:** a console for people who run many websites. Robots (Anvil Scheduled Tasks) load every site on its own rhythm (hourly = 24 check-ins a day by default) and inspect certificates, domains and security headers with no code on the site; an optional inline beacon adds visitors, load times and JS errors. Incidents open and close themselves and run the owner's playbooks (the "RPA": email, webhook, second-robot recheck). Areas: Console, Site page, Incidents, Robots (playbooks + cron heartbeats), Status page (public `#status/<slug>`). New users see a read-only sample fleet until they add a site.

**Where it lives:**
- Folder `C:\Users\arkvi\Documents\CLAUDE\VitalRPA-forms\` = the git clone of **github.com/arkulinskis/VitalRPA**, branch `master`.
  "git" layout: the folder *is* the Anvil app. Anvil pulls master; pushing is the deploy. Live: **https://vitalrpa.com**.
- Converted to native Anvil Forms on branch `forms` from the JavaScript-template version, merged to master
  2026-11-07. The old folder `VitalRPA` (source layout + tools/deploy.py) is retired: its deploy.py refuses
  to run. Its old guide (`VitalRPA\.claude\skills\vitalrpa\SKILL.md`) still holds product recipes and content notes from the JavaScript
  version: read it for product knowledge only, never for file paths or workflow.
- Patterns from `C:\Users\arkvi\Documents\CLAUDE\APP_MAKER\template-forms` (the sections below are the template's; this app's own
  pages and modules are in APP_MAP.md). Anvil's own agent skills describe the same model: `client-forms`,
  `data-models`, `server-code`, `client-modules`, `anvil-yaml` (APP_MAKER/ANVIL_NOTES.md, "Native Anvil Forms").
- **README.md** lists every feature. Keep it up to date.

**What the user wants:** "an easy white background with IT sysadmin design". White page, 1px hairlines, small radii (8/6 px), IBM Plex Sans + IBM Plex Mono (mono for numbers, labels, the robot log, badges), brand blue `#0a5ce6`, pulse green `#00a46a` (eyebrows, the icon's ECG line), status colours good/warn/bad reserved for state and always with a label. Dark mode is a GitHub-dark style `#0b0f14`. The snippet must stay tiny and non-intrusive (runs after load, sendBeacon, no cookies) and much must work with no code at all (the robots). Claude assumes details and builds; Claude deploys. Mobile-first: every page must fit 390px.

**New Dawn (2026-12-25, branch new-dawn):** the standout is "it's the server, not your sites": `Racks.py` groups sites per real server,
`Alerts.hold/release` turns one sweep's failures into one message, `ServerRoom` shows it in 3D. Also `Maintenance.py`, `Bulk.py`, `Limits.py`, status page updates/feed/badge.
Every address the server fetches goes through `Probe` (`_public_connect` checks and pins the address, also after redirects and for webhooks):
never call urllib directly. Python hands the 3D engine JSON through `ServerRoom.show(racks, on_pick)`; `blade(site)` builds one blade.

## Workflow for any change

1. `git pull --ff-only` (Anvil commits "Edited ..." when the user changes something in the IDE; read those commits).
2. Edit: a page's template and Python side by side (`client_code/Pages/X/form_template.html` + `__init__.py`).
3. `python tools/check.py` (no -I) -> **ALL CHECKS PASSED**: Anvil's validator (`anvil validate`, type-checks every
   template and Python file against Anvil's API), JS syntax, asset hashes (`tools/assets.py`), server tests.
   Needs the Anvil CLI once: `npm install -g @anvil-works/anvil-cli`.
4. `python -I tools/ui_test.py` (Docker Desktop running) -> **ALL UI TESTS PASSED**: the folder runs as-is in the
   open-source Anvil App Server (container `vitalrpa-dev`) and headless Chrome walks tools/ui/flow.js, phone.js
   (true 390 px, no sideways scroll), admin.js and a11y.js (axe-core WCAG 2.2 AA on every page, light + dark, plus
   keyboard checks). Client edits show on reload; server edits need `--restart`. `--only a11y.js` runs one script.
   `--shots DIR` = screenshots of every page, desktop + phone, light + dark, guest + member: Read them.
5. Commit only your files as arkulinskis with the Co-Authored-By line; `git push origin master`.
   New tables/columns: tell the user to accept the **Schema Mismatch** alert ("The schema of the source code is correct").

## Architecture

```
anvil.yaml                 startup: module `startup`; db_schema; services; head_html (fonts, Prepsto, theme assets with ?v=)
client_code/
  startup.py               get_me, Privacy & Terms kit, router.start()
  router.py                PAGES (who may open each page), NAV (main menu), _form (page -> Form), go/href/replace
  state.py                 me(), call() (expected {"ok": False} -> toast + None), toast(), store, set_attr, dates
  auth.py                  sign in / up / reset / Continue with Google / sign out
  legal.py                 Privacy & Terms (installed from APP_MAKER/legal-kit; don't edit here)
  Layouts/Shell            header + account menu + footer + phone tab bar; slot "content"; refresh(page)
  Pages/                   Landing, Auth, Home (EXAMPLE), Profile, Admin (overview, feedback, users, demo data)
  Components/              custom components (Initials = the example); wrap any JS engine here
  Items/                   RepeatingPanel item templates: NavLink, ItemCard (EXAMPLE), FeedbackRow, UserRow
  Dialogs/                 dialog Forms for alert(): AddItem (EXAMPLE)
server_code/               common.py (C.*), Accounts, Admin, DemoData, Feedback, ExampleItems (EXAMPLE), SchemaCheck
theme/assets/              app.css (tokens + pages + the role layer), icons.css (generated), app-kit.js, theme.css
                           (loading spinner), icon.svg + PNGs (tools/make_icons.py)
tools/                     check.py, assets.py, build_icons.py, make_icons.py, ui_test.py + ui/, live/drive.mjs, testing/
```

## How things are done here

- **Page** = `client_code/Pages/X/` with `<anvil-form layout="VitalRPA.Layouts.Shell"><anvil-block slot="content">`
  and `class X(XTemplate)` taking `args=()` (the URL parts after `#x/`). Register it in router.py: `PAGES`, `_form`,
  and `NAV` if it belongs in the menu (max 4). Add its address to tools/ui/phone.js and its journey to flow.js.
- **The layout is reused between pages** (open_form keeps the Shell when the layout matches): anything in the Shell
  that depends on the user or the page goes in `Shell.refresh(page)`.
- **Navigation** = plain `<a href="#page">`; in code `router.go("page", arg)`; build links with `router.href`.
- **Static copy** = plain HTML in the template. **Text that changes** = a `Label` (role for the look).
- **Actions** = Anvil `Button` + `@handle("name", "click")`, roles `["btn", "btn-primary", "ic-plus"]`. Button roles
  are aliases of `.ui-btn` in app.css: `btn-primary`, `btn-ghost`, `btn-danger` + `btn-solid`, `btn-sm`, `btn-lg`,
  `btn-icon`, `btn-block`. Icons: role `ic-<name>` on Buttons/Links, `<i class="ic ic-<name>">` in HTML
  (names in app-kit.js `UI.ICONS`; add one there and run tools/build_icons.py).
- **Inputs** = TextBox / TextArea / DropDown / CheckBox (styled by app.css through `.ui input`, `.ui textarea`).
  Read `.text` / `.selected_value` / `.checked`; `pressed_enter` for Enter.
- **Plain HTML that changes** = `anvil:name="x"`, then `self.x.visible`, `self.x.classes["on"] = ...`,
  `self.x.style[...]`; attributes with `state.set_attr(self.x, "href", ...)`. Native clicks:
  `anvil:on-dom:click="self.x_click"` + `def x_click(self, event)`.
- **Lists** = `RepeatingPanel` + an `Items/` Form; never build repeated HTML strings. Bind fields in the item template
  (`bind:text="self.item['title']"`). Grid/flex CSS goes on the panel's items container: `.anvil-role-<role> > div`.
  Item -> page: `self.parent.raise_event("x-something", ...)` + `panel.add_event_handler("x-something", ...)`.
  Role `contents` lets a panel's items join the surrounding grid.
- **Dialogs** = a Form in `Dialogs/`, `alert(Form(...), buttons=[], role="app-dialog")`; it closes itself with
  `self.raise_event("x-close-alert", value=...)`. Yes/no: `confirm(text, title=..., buttons=[("Cancel", False), ("Delete", True)])`.
- **Toasts** = `state.toast(msg, "ok" | "error")` (Anvil Notification with roles).
- **Server calls** = `state.call("fn", ...)` for normal flows (expected `{"ok": False, "error"}` -> toast, returns None);
  a page that shows a friendly state instead (not found, private) calls `anvil.server.call` and checks `ok` itself.
  Server functions: `@anvil.server.callable(require_user=True)`, `C.require_user()` / `C.require_admin()`, ownership
  checks, return plain dicts (`C.ok(...)` / `C.fail("...")`), never other people's emails. Tables are `client: none`.
- **JavaScript** only for engines Python is too slow for (canvas, SVG drawing, WebGL, audio, maps, PDF): put it in
  `theme/assets/<name>.js`, load it in head_html (then `python tools/assets.py`), wrap it in one Python module
  (`from anvil.js import window`) and/or a `Components/` custom component. Little Hero Books is the worked example.

- **Accessibility (WCAG 2.2 AA, the legal bar; 2026-11-04)**: tools/ui/a11y.js runs axe-core on every page (light +
  dark, guest + member) and fails on serious problems; add new pages to its PUBLIC/MEMBER lists. The rules:
  - Text colours reach 4.5:1 on every surface: check new tokens (`--c-faint`, `--c-accent` used as text, status
    colours on their `-soft` fills). Text on good/bad/warn fills is `var(--c-on-status)` (white light, ink dark).
  - Every field has a name: wrap it in `<label class="ui-field"><span>Caption</span>...</label>`, or
    `state.set_control_attr(box, "aria-label", "...")` when the caption isn't a label (set it AFTER `.items` on a
    DropDown: Anvil rebuilds the select). Name/email/phone/password get `autocomplete` (set_control_attr).
  - The page's title Label is a heading: `state.heading(label, 1)` (one per page; Labels render as divs).
  - Toggle buttons say they're on: `.ui-seg` buttons get aria-pressed from the "on" class automatically (app-kit.js);
    elsewhere `state.set_control_attr(btn, "aria-pressed", ...)`. Never `role="tablist"` without real tabs.
  - Messages that appear are read out: roles msg-error/msg-note get role alert/status automatically; other changing
    Labels: `state.live(label)`. Hidden text just for screen readers: Label role `sr`.
  - When a click redraws a RepeatingPanel, keep the keyboard's place: give the item's button a `data-key` and call
    `state.refocus(panel, key)` after the event (PlanPlate's Items/Chip). Buttons have no `.focus()`: `state.focus(btn)`.
  - Images: content images get real alt text (photos: their caption); decorative ones `alt=""`; a Button icon image
    is set to alt="" automatically. Hidden anti-spam fields: `tabindex=-1`, `autocomplete=off`.

- **Design kit (2026-11-05)**: `APP_MAKER/design/README.md` is the bar for every visual change (craft floor, the
  "AI-made" tells, motion rules, worst-case data). app.css carries its CSS between `design-kit:start/end` (easing and
  duration tokens, browser surfaces, text wrapping, press feedback, gentle reduced motion): every transition uses
  `--ease-*` / `--dur-*`, no `ease-in`, no `transition: all`, no eyebrow labels, no gradient text. Checks:
  `python -I APP_MAKER/tools/design_check.py vitalrpa` (source; check.py prints its summary) and tools/ui/design.js
  (rendered, desktop + phone, inside ui_test.py; add new pages to its PUBLIC/MEMBER). Deliberate exceptions:
  `design-ok: <rule>` comment on the line.

## Recipes

- **New table or column:** `db_schema` in anvil.yaml (same shape as the existing tables, `client: none`), then add it
  to server tests. Deploy, then the Schema Mismatch step. Personal data -> the legal kit (below).
- **New server function:** in a server module + tests in tools/testing/test_server.py (happy path, bad input,
  someone not allowed; public ones in `PUBLIC`).
- **Demo content:** DemoData.py (`is_demo=True`, `DEMO_TABLES`, children first).
- **Restyle:** tokens at the top of app.css (light and dark blocks), fonts in head_html, the spinner in theme.css
  (`python -I APP_MAKER/tools/loaders.py apply vitalrpa <preset>`), `LEGAL_THEME` in startup.py.
- **Icon:** edit theme/assets/icon.svg, `python -I tools/make_icons.py`, then `python tools/assets.py`.

## Features added 2026-11-20 (improvement round)

- **Free check-up** `#checkup/<host>`: public callables `checkup_http(address, fresh)` then `checkup_tls(run_id)` (two
  calls so each stays under a call timeout). Never weaken `Checkup.clean_host` (http/https only, ports 80/443, public
  hostnames) or Probe's resolve-time private-network checks: they are the SSRF guard. Limits: 30-min cache per host,
  8 fresh runs per session per hour, 200 per hour globally (rows in `checkups`), janitor deletes rows after 2 days.
- **Client reports** `#reports` / `#report/<token>`: a client = a tag (`""` = all sites). `get_report` is public and must
  only read the report owner's sites; downtime = `down` incidents clipped to the month. Print styles: `@media print` at
  the end of app.css. The Console's tag chip shows "Client report for #tag" (`report_for_tag`).
- **Renewals** `#renewals`: `get_renewals` uses `C.scope` (sample fleet for people without sites); calendar feed
  `/_/api/renewals.ics?t=<token>` (CRLF, folded at 75 octets, 2 VALARMs); unknown/rotated token = 404.
  Self-renewing issuers (Let's Encrypt, Google Trust Services, ZeroSSL): `sites.ssl_life` + `Monitor.cert_state` say when a renewal is late; `VR.horizon` draws the 90-day line.
- **Calm robots:** `sites.confirm_checks` (1/2/3/5) is read with `Monitor.confirm_checks` and written with
  `Monitor.set_confirm_checks` in its own guarded statement, so nothing breaks before the Schema Mismatch is accepted.
  The landing must never claim a second location or screenshots again (neither exists; the recheck runs on the same
  Anvil server, "on a fresh connection").

## Round 2 (2026-12-26): journeys, watched pages, on call, rollback

| Module | What |
|---|---|
| `Proof` | "this site is mine": file, meta tag or beacon snippet; looked at again every 7 days. Needed before anything that sends data |
| `Walker` | walks steps over HTTP (cookies, hidden fields); `STRONG` / `WEAK` = words that order or pay, in every language we know; stops there |
| `Journeys` | journeys and the weekly form test, runs, incidents, `report()` for the browser script |
| `RunnerKit` | writes the Playwright script and the GitHub workflow. The secret is never inside them |
| `PageRead`, `PageWatch` | reading a page into parts, comparing, noise, speed budgets, pictures from the script |
| `Guard` | the alarms that were stopped, with the reason |
| `Duty` | quiet hours, on call, hand-overs, held messages |
| `Rollback` | deploys, the approval link (once, one hour), the signed call |

- **Every fetch goes through Probe or Walker** (private addresses refused, also after redirects). Never `urllib` on a customer's address directly.
- **No database rows inside threads.** Read what you need first and pass plain values: in Anvil a thread has no session ("Call from invalid
  context"). The mock can't show this, only the App Server.
- A form test is `waiting` until a person answers; never write `arrived` without the code or the link.
- `Rollback._decide` reads the approval again inside the transaction: two taps at once make one call. Keep it that way.
- Free amounts are in `Limits.FREE` / `MAX` and in the texts of `lifetime_config.py`: change both.
- UI classes of this round start with `jy-`. Two sites tabs (`SiteTabs/Journeys`, `Pages`) stop their timers in `hide`.
- Printing: the light colours in `@media print` need `:root:root:root`, or a report printed from dark mode has pale text on white.
- To click through journeys locally the guard has to be off inside your own test container only, never in the source.

## Gotchas

- The local App Server (1.18) lags hosted Anvil: no `HtmlComponent.attrs` (use state.set_attr), `Notification(role=)`
  raises (state.toast falls back), notifications are `.anvil-alert[data-notify]`, components are wrapped in
  `<anvil-dropzone>` (app.css: `display: contents`). app.css styles both. Test on hosted Anvil too for big changes.
- Anvil's alert() without `large=True` is a 300 px modal: our role `app-dialog` widens it.
- Headless Chrome: Anvil's service worker breaks reused profiles (drive.mjs bypasses it); phone width needs device
  emulation (`MOBILE=390,844`), windows can't go below ~500 px.
- `require_secure_passwords` rejects leaked passwords: tests use random ones.
- Heredocs in the Bash tool mangle quotes: write files with the Write tool.
- A script's `el.focus()` doesn't always match `:focus-visible`, so tests check focus rings through the CSS rules,
  not computed styles. Never put `outline: none` on `input:focus` without `:not([type=checkbox]):not([type=radio])`.
- Never write Anvil's theme-colour token pattern (percent, `color:`, name, percent) in theme.css.

## Privacy & Terms (legal kit)

From `C:/Users/arkvi/Documents/CLAUDE/APP_MAKER/legal-kit`: change `apps/vitalrpa.json`, then there
`python -I build.py vitalrpa && python -I install.py vitalrpa` (writes theme/assets/legal-kit.js,
client_code/legal.py, server_code/legal_server.py and the head_html tag), then `python tools/assets.py` and deploy.
Sign-up keeps the tick box (`legal.consent_field()` in Pages/Auth). Feedback = Prepsto only ("Submit feedback").
- Client and server modules share ONE Python package: a server module can't have the same name as a client
  package or module (server `Items.py` + client `Items/` = "Cannot resolve imported module"). The template's example
  server module is `ExampleItems.py` for that reason.
