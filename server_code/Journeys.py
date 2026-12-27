"""Journeys: "can somebody still book a table / buy a coffee / write to us?", tried for real, every hour.

A journey belongs to a site its owner has proven (Proof) and runs in one of two places:
  mode "robot"    our server walks it over HTTP (Walker): links, forms, cookies; it can't run JavaScript and says so
  mode "browser"  a ready Playwright script (RunnerKit) walks it in a real browser on the CUSTOMER'S machine (GitHub Actions, a
                  server) and reports every step to our heartbeat address: /_/api/hb?t=jr_... (Beacon.heartbeat -> report)
kind "form" is the weekly contact form test: one message with a code. "Sent" is all the robot can know. "Arrived" is only ever written
when somebody types the code from the email, or opens the link that was inside it.

Runs: journey_runs (state ok | failed | stopped | skipped; form tests: waiting | arrived | lost | unconfirmed). Two failures in a row open
an incident ("journey" / "form"), the first one is tried again 5 minutes later. Nothing runs while the site itself is down, during planned
work, or when the robot's own line is down.
"""
import datetime as dt
import hmac
import json
import threading
import time

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables
import anvil.tables.query as q

from . import common as C
from . import Alerts, Incidents, Limits, Maintenance, Monitor, Probe, Proof, RunnerKit, Walker

EVERY = [60, 180, 360, 720, 1440]
WEEK = 10080
RETRY_MIN = 5
CONFIRM = 2
SIDE_BY_SIDE = 5
WAIT_DAYS = 3            # how long a form test waits for somebody to say whether the message arrived
RUNNER_GRACE_MIN = 90    # GitHub starts scheduled jobs late, sometimes by an hour
DO = [("open", "Open the page"), ("follow", "Follow the link"), ("fill", "Fill in"), ("press", "Press the button"),
      ("expect", "Expect the text"), ("absent", "Must not show")]


# ----------------------------------------------------------------------------------------------- reading
def _run_dict(r, me=None):
    return {"id": r.get_id(), "at": C.iso(r["at"]), "state": r["state"], "ok": bool(r["ok"]), "ms": r["ms"], "note": r["note"] or "",
            "steps": list(r["steps"] or []), "source": r["source"] or "robot", "answered": C.iso(r["answered"]), "answered_by": r["answered_by"] or ""}


def to_dict(j, me, runs=None):
    mine = C.can_edit(j, me)
    if runs is None:
        runs = list(app_tables.journey_runs.search(tables.order_by("at", ascending=False), journey=j)[:24])
    d = {"id": j.get_id(), "name": j["name"], "kind": j["kind"], "mode": j["mode"], "every_min": j["every_min"], "enabled": bool(j["enabled"]),
         "allow_order": bool(j["allow_order"]), "last_run": C.iso(j["last_run"]), "next_run": C.iso(j["next_run"]) if j["enabled"] and j["mode"] == "robot" else None,
         "state": j["last_state"] or "new", "note": j["last_note"] or "", "js": bool((j["last_result"] or {}).get("js")),
         "last_steps": list((j["last_result"] or {}).get("steps") or []), "place": (j["last_result"] or {}).get("place") or "",
         "steps": list(j["steps"] or []) if mine else [], "settings": dict(j["settings"] or {}) if mine else {},
         "runs": [_run_dict(r) for r in runs], "can_edit": mine, "demo": bool(j["is_demo"]),
         "token": j["token"] if mine and j["mode"] == "browser" and not j["is_demo"] else None}
    return d


def site_journeys(site, me):
    rows = sorted(app_tables.journeys.search(site=site), key=lambda j: C.utc(j["created"]))
    owner = site["owner"]
    return {"journeys": [to_dict(j, me) for j in rows], "proof": Proof.to_dict(site, me), "can_edit": C.can_edit(site, me), "do": [list(x) for x in DO],
            "every": EVERY, "limits": {"journeys": Limits.journeys(owner), "forms": Limits.form_tests(owner)}}


@anvil.server.callable(require_user=True)
def get_journeys(site_id):
    me = C.require_user()
    s = C.row_by_id(app_tables.sites, site_id)
    if not C.can_view(s, me):
        return C.fail("That site doesn't exist, or it isn't yours.")
    return C.ok(**site_journeys(s, me))


# ----------------------------------------------------------------------------------------------- changing
def clean_steps(raw):
    """(steps, error)"""
    out = []
    for st in (raw if isinstance(raw, list) else [])[:Walker.MAX_STEPS + 1]:
        if not isinstance(st, dict) or st.get("do") not in Walker.KINDS:
            continue
        what = C.text(st.get("what"), 1200, multiline=True)
        if st["do"] not in ("open", "press") and not what:
            continue
        if st["do"] == "fill":
            got = Walker.pairs(what)
            if not got:
                return None, "Write one field per line, like \u201cEmail = test@example.com\u201d."
            for k, v in got:
                digits = "".join(c for c in v if c.isdigit())
                if len(digits) >= 13 and len(digits) >= len(v.replace(" ", "").replace("-", "")) or Walker.CARD.search(k):
                    return None, "No card numbers, please. The robot never sends a form with card fields."
        else:
            what = C.text(what, 200)
        if st["do"] == "open" and (what.startswith("//") or "://" in what and not Probe.normalize_url(what)):
            return None, "\u201c%s\u201d is not a page of a public website." % what
        out.append({"do": st["do"], "what": what})
    if not out:
        return None, "Add at least one step."
    if len(out) > Walker.MAX_STEPS:
        return None, "A journey has %d steps at most." % Walker.MAX_STEPS
    if out[0]["do"] not in ("open", "follow", "fill", "press"):
        out.insert(0, {"do": "open", "what": "/"})
    return out, None


def _count(owner, kind):
    return len(app_tables.journeys.search(owner=owner, kind=kind))


def _site_to_change(data, me):
    s = C.row_by_id(app_tables.sites, data.get("site_id"))
    return s, C.edit_error(s, me)


@anvil.server.callable(require_user=True)
def save_journey(data):
    me = C.require_user()
    data = data if isinstance(data, dict) else {}
    j = None
    if data.get("id"):
        j = C.row_by_id(app_tables.journeys, data["id"])
        err = C.edit_error(j, me)
        site = j["site"] if j is not None else None
    else:
        site, err = _site_to_change(data, me)
    if err or site is None:
        return C.fail(err or "That site no longer exists.")
    if not Proof.is_proven(site):
        return C.fail("First show that this site is yours: journeys send data to it.")
    name = C.text(data.get("name"), 60)
    if len(name) < 2:
        return C.fail("Give the journey a name, for example \u201cBook a table\u201d.")
    steps, err = clean_steps(data.get("steps"))
    if err:
        return C.fail(err)
    mode = "browser" if data.get("mode") == "browser" else "robot"
    every = data.get("every_min") if data.get("every_min") in EVERY else 60
    fields: dict = dict(name=name, steps=steps, mode=mode, every_min=every, allow_order=bool(data.get("allow_order")), next_run=C.now() if mode == "robot" else None)
    if j is None:
        have, cap = _count(site["owner"], "journey"), Limits.journeys(site["owner"])
        if have >= cap:
            return C.fail(Limits.more("journeys", have, cap))
        j = app_tables.journeys.add_row(owner=site["owner"], site=site, kind="journey", settings={}, enabled=True, token=C.token(24, "jr_"), last_run=None,
                                        last_state="new", last_note="", last_result=None, fails=0, created=C.now(), is_demo=False, **fields)
        Alerts.default_playbook(site["owner"])
    else:
        if j["mode"] != mode:
            fields.update(last_state="new", last_note="", last_result=None, fails=0, last_run=None, created=C.now())
            _close(j, "The journey was changed")
        Incidents.retitle(site, "\u201c%s\u201d" % j["name"], "\u201c%s\u201d" % name)
        j.update(**fields)
    return C.ok(journey=to_dict(j, me))


@anvil.server.callable(require_user=True)
def look_at_form(site_id, path):
    """What the robot sees at the contact form's address. Sends nothing."""
    me = C.require_user()
    s, err = _site_to_change({"site_id": site_id}, me)
    if err:
        return C.fail(err)
    if not Proof.is_proven(s):
        return C.fail("First show that this site is yours: the test sends a message to it.")
    if C.rate_limited("look_at_form", 30, 3600):
        return C.fail("That's a lot of looks in one hour. Try again a bit later.")
    home, where, hosts = Proof.home_of(s), C.text(path, 200) or "/", Proof.allowed_hosts(s["owner"])      # rows are read here: a thread has no session
    r = _bounded(lambda: Walker.read_form(home, where, hosts), 30)
    if r is None:
        return C.fail("The page took too long to answer.")
    return C.ok(fields=r["fields"], js=r["js"]) if r["ok"] else C.fail(r["note"])


@anvil.server.callable(require_user=True)
def save_form_test(data):
    me = C.require_user()
    data = data if isinstance(data, dict) else {}
    j = None
    if data.get("id"):
        j = C.row_by_id(app_tables.journeys, data["id"])
        err = C.edit_error(j, me)
        site = j["site"] if j is not None else None
    else:
        site, err = _site_to_change(data, me)
    if err or site is None:
        return C.fail(err or "That site no longer exists.")
    if not Proof.is_proven(site):
        return C.fail("First show that this site is yours: the test sends a message to it.")
    path = C.text(data.get("path"), 200) or "/"
    if "://" in path and not Probe.normalize_url(path) or path.startswith("//"):
        return C.fail("Type the address of the contact page, like /contact.")
    extra = C.text(data.get("extra"), 1200, multiline=True)
    if any(Walker.CARD.search(k) for k, _ in Walker.pairs(extra)):
        return C.fail("No card fields, please.")
    settings = {"path": path, "extra": extra, "thanks": C.text(data.get("thanks"), 120), "link": bool(data.get("link"))}
    if j is None:
        have, cap = _count(site["owner"], "form"), Limits.form_tests(site["owner"])
        if have >= cap:
            return C.fail(Limits.more("form tests", have, cap))
        j = app_tables.journeys.add_row(owner=site["owner"], site=site, kind="form", mode="robot", name="Contact form", steps=[], settings=settings, every_min=WEEK,
                                        enabled=True, allow_order=False, token=C.token(24, "jr_"), next_run=C.now() + dt.timedelta(minutes=WEEK), last_run=None,
                                        last_state="new", last_note="", last_result=None, fails=0, created=C.now(), is_demo=False)
        Alerts.default_playbook(site["owner"])
    else:
        j["settings"] = settings
    return C.ok(journey=to_dict(j, me))


@anvil.server.callable(require_user=True)
def set_journey_enabled(journey_id, flag):
    me = C.require_user()
    j = C.row_by_id(app_tables.journeys, journey_id)
    err = C.edit_error(j, me)
    if err or j is None:
        return C.fail(err)
    j.update(enabled=bool(flag), next_run=(C.now() + dt.timedelta(minutes=1 if j["kind"] == "journey" else WEEK)) if flag and j["mode"] == "robot" else None, fails=0)
    if flag and j["mode"] == "browser":
        j["last_run"] = None       # the watchdog starts counting now
        j["created"] = C.now()
    if not flag:
        _close(j, "Switched off by %s" % C.name_of(me))
    return C.ok(journey=to_dict(j, me))


@anvil.server.callable(require_user=True)
def delete_journey(journey_id):
    me = C.require_user()
    j = C.row_by_id(app_tables.journeys, journey_id)
    if j is None:
        return C.ok()
    err = C.edit_error(j, me)
    if err:
        return C.fail(err)
    _close(j, "The journey was removed")
    remove(j)
    return C.ok()


def remove(j):
    for r in app_tables.journey_runs.search(journey=j):
        r.delete()
    j.delete()


@anvil.server.callable(require_user=True)
def new_journey_token(journey_id):
    me = C.require_user()
    j = C.row_by_id(app_tables.journeys, journey_id)
    err = C.edit_error(j, me)
    if err or j is None:
        return C.fail(err)
    j["token"] = C.token(24, "jr_")
    return C.ok(journey=to_dict(j, me))


@anvil.server.callable(require_user=True)
def journey_script(journey_id):
    """The Playwright script, the GitHub Actions file, and the address they report to."""
    me = C.require_user()
    j = C.row_by_id(app_tables.journeys, journey_id)
    err = C.edit_error(j, me)
    if err or j is None:
        return C.fail(err)
    pages = [p for p in app_tables.watched_pages.search(site=j["site"], enabled=True)]
    return C.ok(script=RunnerKit.script(j, pages), workflow=RunnerKit.workflow(j), report=C.origin() + "/_/api/hb?t=" + j["token"], every=j["every_min"], pictures=len(pages))


# ----------------------------------------------------------------------------------------------- running
def _bounded(fn, max_s):
    """fn() in a thread of its own, or None after max_s: one hanging site never holds up a robot."""
    box: list = []

    def go():
        try:
            box.append(fn())
        except Exception as e:  # noqa: BLE001 - said in the log, None for the caller
            print("journey crashed: %r" % (e,))
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(max_s)
    return box[0] if box else None


def _why_not(j):
    """Why this journey can't say anything right now, or None."""
    s = j["site"]
    if s["paused"]:
        return "The site is paused"
    if s["status"] in ("down", "retrying"):
        return "The site itself is down, so the journey waits"
    if Maintenance.active_for(s) is not None:
        return "Planned work on this site, so the journey waits"
    if not Proof.still_proven(s):
        return "The proof that this site is yours is gone, so the robot stopped. Prove it again under Journeys"
    if not Probe.reference_ok():
        return "Not counted: the robot's own connection failed"
    return None


def _job(j):
    """(function for the network part, or None when simulated). Reads the rows before the thread starts."""
    s, set_ = j["site"], dict(j["settings"] or {})
    home, hosts = Proof.home_of(s), Proof.allowed_hosts(j["owner"])
    if j["kind"] == "form":
        code, token = C.token(6).upper(), C.token(32)
        text = "This is an automatic test of your contact form by VitalRPA. Nobody needs to answer it.\nTest code: %s" % code
        if set_.get("link") and C.origin():
            text += "\nIf you can read this, please press: %s/#arrived/%s" % (C.origin(), token)
        text += "\n(Whoever looks after this website: type the code into VitalRPA to confirm that messages arrive.)"
        mail = j["owner"]["alert_email"] or j["owner"]["email"]
        return (lambda: Walker.send_contact(home, set_.get("path") or "/", Walker.pairs(set_.get("extra")), text, mail, hosts, set_.get("thanks") or "")), code, token
    steps, order = list(j["steps"] or []), bool(j["allow_order"])
    return (lambda: Walker.walk(home, steps, hosts, order)), None, None


def run_many(rows, budget_s=100, manual=False):
    """The network part side by side, the results one after the other. [(journey, result)]"""
    start, done = time.monotonic(), []
    for i in range(0, len(rows), SIDE_BY_SIDE):
        if time.monotonic() - start > budget_s:
            for j in rows[i:]:
                j["next_run"] = C.now()
            break
        group, jobs = rows[i:i + SIDE_BY_SIDE], []
        for j in group:
            why = _why_not(j)
            if why:
                _wait(j, why)
                done.append((j, {"state": "skipped", "note": why}))
                continue
            jobs.append((j,) + _job(j))
        got: list = [None] * len(jobs)

        def go(k, fn):
            try:
                got[k] = fn()
            except Exception as e:  # noqa: BLE001
                print("journey crashed: %r" % (e,))
                got[k] = {"state": "failed", "note": "The robot stumbled (%s)" % type(e).__name__, "ms": None, "steps": []}
        crew = [threading.Thread(target=go, args=(k, x[1]), daemon=True) for k, x in enumerate(jobs)]
        end = time.monotonic() + Walker.MAX_S + 10
        for t in crew:
            t.start()
        for t in crew:
            t.join(max(0, end - time.monotonic()))
        for k, (j, _, code, token) in enumerate(jobs):
            r = got[k] or {"state": "failed", "note": "It took longer than %d seconds" % Walker.MAX_S, "ms": Walker.MAX_S * 1000, "steps": []}
            record(j, r, "you" if manual else "robot", code=code, token=token)
            done.append((j, r))
    return done


def _wait(j, why):
    j.update(last_note=why, next_run=C.now() + dt.timedelta(minutes=30))


def record(j, r, source, code=None, token=None):
    """Write one run down and open or close the journey's incident."""
    now, form = C.now(), j["kind"] == "form"
    if r["state"] == "noanswer" and source != "runner" and not Probe.reference_ok(5):
        return _wait(j, "Not counted: the robot's own connection failed")
    if r["state"] == "blocked":
        j.update(last_state="blocked", last_note=r["note"], last_run=now, last_result={"steps": r["steps"], "js": False}, next_run=now + dt.timedelta(minutes=j["every_min"] or 60))
        return None
    good = r["state"] in ("ok", "stopped")
    state = "waiting" if form and good else r["state"] if good else "failed"
    if form:
        for old in app_tables.journey_runs.search(journey=j, state="waiting"):
            old["state"] = "unconfirmed"
    app_tables.journey_runs.add_row(journey=j, site=j["site"], owner=j["owner"], at=now, ok=good, state=state, ms=r.get("ms"), steps=r.get("steps") or [], source=source,
                                    note=C.text(r["note"], 400), code=code if form and good else None, token=token if form and good else None, answered=None, answered_by=None, is_demo=bool(j["is_demo"]))
    fails = 0 if good else (j["fails"] or 0) + 1
    every = j["every_min"] or 60
    soon = RETRY_MIN if fails == 1 and not form else 60 if form and not good and fails < CONFIRM and not r.get("sent") else every
    j.update(last_run=now, last_state=state, last_note=C.text(r["note"], 400), fails=fails,
             last_result={"steps": r.get("steps") or [], "js": bool(r.get("js")), "place": r.get("place") or "", "home": r.get("home")})
    if j["mode"] != "browser":
        j["next_run"] = now + dt.timedelta(minutes=soon)
    if good and not form:
        _close(j, "The journey works again")
    elif not good and (fails >= CONFIRM or form and r.get("sent")):
        bad = next((s for s in r.get("steps") or [] if s.get("state") == "failed"), None)
        where = "Step %d (%s %s): " % (bad["n"], dict(DO).get(bad["do"], bad["do"]).lower(), bad["what"]) if bad else ""
        Incidents.open_incident(j["owner"], "form" if form else "journey", _title(j), where + r["note"], site=j["site"])
    return state


def _title(j):
    return "%s: the contact form test failed" % j["site"]["name"] if j["kind"] == "form" else "%s: \u201c%s\u201d is broken" % (j["site"]["name"], j["name"])


def _close(j, how):
    """Close this journey's incident (a site can have several journeys, so the title decides which is whose)."""
    titles = {_title(j), "%s: nobody confirmed the test message" % j["site"]["name"], "%s: contact form messages don't arrive" % j["site"]["name"],
              _silent(j)}
    n = 0
    for r in app_tables.incidents.search(site=j["site"], kind="form" if j["kind"] == "form" else "journey", resolved=None):
        if r["title"] in {C.text(t, 160) for t in titles}:
            r.update(resolved=C.now(), resolution=C.text(how, 200))
            Alerts.fire("recovered", r)
            n += 1
    return n


def _silent(j):
    return "%s: the browser script for \u201c%s\u201d has gone quiet" % (j["site"]["name"], j["name"])


@tables.in_transaction
def _claim(ids, now):
    out = []
    for i in ids:
        j = app_tables.journeys.get_by_id(i)
        if j is None or not j["enabled"] or j["mode"] != "robot" or j["next_run"] is None or C.utc(j["next_run"]) > now:
            continue
        j["next_run"] = now + dt.timedelta(minutes=15)
        out.append(j)
    return out


def sweep(budget_s=100):
    now = C.now()
    due = [j for j in app_tables.journeys.search(enabled=True, mode="robot", is_demo=False, next_run=q.less_than_or_equal_to(now))]
    due.sort(key=lambda j: C.utc(j["next_run"]))
    rows = _claim([j.get_id() for j in due[:40]], now) if due else []
    done = run_many(rows, budget_s)
    n = len(done) + _watch_runners(now) + _watch_forms(now)
    if not n:
        return 0, ""
    bad = sum(1 for _, r in done if r["state"] not in ("ok", "stopped", "skipped"))
    return n, "Walked %d journey%s, %d with a problem" % (len(done), "" if len(done) == 1 else "s", bad)


def _watch_runners(now):
    """Browser scripts that stopped reporting."""
    n = 0
    for j in app_tables.journeys.search(enabled=True, mode="browser", is_demo=False, last_state=q.not_("quiet")):
        since = C.utc(j["last_run"])
        if since is None or j["site"]["paused"]:
            continue          # never reported yet: the page says "waiting for the first report"
        if now > since + dt.timedelta(minutes=(j["every_min"] or 60) + RUNNER_GRACE_MIN):
            j.update(last_state="quiet", last_note="No report since %s UTC" % since.strftime("%b %d %H:%M"))
            Incidents.open_incident(j["owner"], "journey", _silent(j), "It last reported at %s UTC. GitHub switches scheduled workflows off after 60 quiet days in a public "
                                    "repository: open its Actions page and look." % since.strftime("%b %d %H:%M"), site=j["site"], severity="warning")
            n += 1
    return n


def _watch_forms(now):
    n = 0
    for r in app_tables.journey_runs.search(state="waiting", is_demo=False, at=q.less_than(now - dt.timedelta(days=WAIT_DAYS))):
        j = r["journey"]
        r["state"] = "unconfirmed"
        if j is None:
            continue
        if j["last_state"] == "waiting":
            j.update(last_state="unconfirmed", last_note="Nobody has said whether the message arrived")
        Incidents.open_incident(j["owner"], "form", "%s: nobody confirmed the test message" % j["site"]["name"],
                                "The website accepted a test message on %s UTC, but nobody typed its code. It may have arrived, or not: look in the inbox and the spam folder "
                                "for \u201cTest code\u201d." % C.utc(r["at"]).strftime("%b %d %H:%M"), site=j["site"])
        n += 1
    return n


@anvil.server.background_task
def bot_journey(journey_id):
    j = C.row_by_id(app_tables.journeys, journey_id)
    if j is not None:
        run_many([j], manual=True)


@anvil.server.callable(require_user=True)
def run_journey(journey_id):
    """"Try it now". The walk takes up to a minute, so it runs in the background and the page asks for the result."""
    me = C.require_user()
    j = C.row_by_id(app_tables.journeys, journey_id)
    err = C.edit_error(j, me)
    if err or j is None:
        return C.fail(err)
    if j["mode"] != "robot":
        return C.fail("This journey runs in your own browser script: start it there.")
    if C.rate_limited("run_journey", 5 if j["kind"] == "form" else 20, 3600):
        return C.fail("That's a lot of tries in one hour. Try again a bit later.")
    why = _why_not(j)
    if why:
        return C.fail(why + ".")
    before = C.iso(j["last_run"])
    anvil.server.launch_background_task("bot_journey", j.get_id())
    return C.ok(before=before)


# ----------------------------------------------------------------------------------------------- did the message arrive?
def _arrived(run, who):
    j = run["journey"]
    run.update(state="arrived", answered=C.now(), answered_by=C.text(who, 80))
    if j is not None:
        if j["last_state"] in ("waiting", "unconfirmed", "lost"):
            j.update(last_state="arrived", last_note="The message arrived", fails=0)
        _close(j, "The test message arrived")


@anvil.server.callable(require_user=True)
def answer_form_test(run_id, code):
    """The owner types the code from the email. Only the right code counts as "arrived"; code = None says "it didn't arrive"."""
    me = C.require_user()
    r = C.row_by_id(app_tables.journey_runs, run_id)
    err = C.edit_error(r, me)
    if err or r is None:
        return C.fail(err)
    if r["state"] not in ("waiting", "unconfirmed", "lost") or not r["code"]:
        return C.fail("This test is already answered.")
    if code is None:
        r.update(state="lost", answered=C.now(), answered_by=C.name_of(me))
        r["journey"].update(last_state="lost", last_note="The website accepted the message, but it didn't arrive")
        s = r["site"]
        _close(r["journey"], "Answered by %s" % C.name_of(me))
        Incidents.open_incident(r["owner"], "form", "%s: contact form messages don't arrive" % s["name"],
                                "The website accepted a test message, but no email came. Look at the form's address, the spam folder and the mail settings of the website (SPF, SMTP).",
                                site=s, severity="critical")
        return C.ok(state="lost")
    if C.rate_limited("form_code", 12, 3600):
        return C.fail("That's a lot of codes in one hour. Try again a bit later.")
    if not hmac.compare_digest(C.text(code, 20).upper().encode("utf-8"), r["code"].encode("utf-8")):
        return C.fail("That isn't the code of this test. It has %d letters and numbers, after \u201cTest code\u201d in the email." % len(r["code"]))
    _arrived(r, "the code, typed by %s" % C.name_of(me))
    return C.ok(state="arrived")


@anvil.server.callable
def confirm_arrival(token):
    """The link inside the test message: only somebody who received it can open it. Public, says very little."""
    token = C.text(token, 40)
    r = app_tables.journey_runs.get(token=token) if len(token) == 32 else None
    if r is None:
        return C.fail("This link belongs to no test message. It may be an old one.")
    if r["state"] in ("waiting", "unconfirmed", "lost"):
        _arrived(r, "the link in the message")
    return C.ok(host=Probe.host_of(r["site"]["url"]))


# ----------------------------------------------------------------------------------------------- the customer's own browser
REPORT_MAX = 3 * 1024 * 1024


@tables.in_transaction
def _take_report(journey_id, now):
    """One report a minute, also when two arrive together."""
    j = app_tables.journeys.get_by_id(journey_id)
    if j is None or (j["next_run"] is not None and C.utc(j["next_run"]) > now):
        return False
    j["next_run"] = now + dt.timedelta(seconds=60)   # browser journeys have no turn of their own, so this is only the guard
    return True


def report(token, raw):
    """(HTTP status, text) for one report of a browser script."""
    j = app_tables.journeys.get(token=token) if token else None
    if j is None or j["mode"] != "browser":
        return 404, "Unknown journey"
    if not j["enabled"]:
        return 409, "This journey is switched off"
    if len(raw) > REPORT_MAX:
        return 413, "Too big"
    try:
        d = json.loads(raw.decode("utf-8")) if raw else {}
    except ValueError:
        return 400, "Not JSON"
    if not isinstance(d, dict) or not isinstance(d.get("steps"), list):
        return 400, "No steps in the report"
    if not _take_report(j.get_id(), C.now()):
        return 429, "One report a minute"
    known, steps = list(j["steps"] or []), []
    for i, st in enumerate(d["steps"][:Walker.MAX_STEPS]):
        st = st if isinstance(st, dict) else {}
        mine = known[i] if i < len(known) else {"do": "open", "what": ""}
        state = st.get("state") if st.get("state") in ("ok", "failed", "stopped", "skipped") else "failed"
        steps.append({"n": i + 1, "do": mine["do"], "what": Walker.shown(mine), "state": state, "note": C.text(st.get("note"), 300), "ms": _whole(st.get("ms")), "path": C.text(st.get("path"), 120)})
    bad = next((s for s in steps if s["state"] == "failed"), None)
    end = next((s for s in steps if s["state"] == "stopped"), None)
    done = len(steps) >= len(known) and all(s["state"] == "ok" for s in steps)
    state = "failed" if bad else "stopped" if end else "ok" if done else "failed"
    note = bad["note"] if bad else end["note"] if end else "Every step worked" if done else "The script stopped after %d of %d steps" % (len(steps), len(known))
    home: dict = d["home"] if isinstance(d.get("home"), dict) else {}
    r = {"state": state, "note": note, "ms": _whole(d.get("ms")), "steps": steps, "place": C.text(d.get("place"), 40) or "your server",
         "home": {"code": _whole(home.get("code")), "ms": _whole(home.get("ms")), "at": C.iso(C.now())}}
    record(j, r, "runner")
    from . import Guard, PageWatch
    Guard.runner_spoke(j["site"], r)
    pics = PageWatch.take_pictures(j["site"], d.get("pictures"), r["place"])
    return 200, "OK %s%s" % (state, ", %d picture%s" % (pics, "" if pics == 1 else "s") if pics else "")


def _whole(v):
    try:
        return max(0, min(int(v), 10 ** 7))
    except (TypeError, ValueError, OverflowError):
        return None
