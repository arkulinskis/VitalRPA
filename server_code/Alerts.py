"""Alerts: playbooks, the "if this happens, the robot does that" rules, and what they do.

A playbook = a trigger (an incident kind, "recovered" or "any") + optionally one site + actions:
  email   {type, to}    to = "" means the owner's alert address
  webhook {type, url}   POSTs JSON with "text" (Slack, Teams, Google Chat) and "content" (Discord)
  recheck {type}        the robot loads the site again right away on a fresh connection and writes the result as a note
  rollback {type}       asks whoever is on call for one tap, then calls the site's own rollback address (Rollback)
  repeat  {type, after} nobody pressed "I'm on it" after so many minutes: the email and webhook go out again, REPEATS times at most
One outage, one alert: while a robot sweep runs, "down" and "recovered" are held (hold / release) and sites that failed in
the same sweep go out as ONE message per playbook, which names the server if they share one (Racks).
Emails without an address go to whoever is on call, and wait during quiet hours unless they may wake somebody (Duty).
Every action is written to actions_log. Sample-fleet playbooks only pretend (nothing is sent).
"""
import datetime as dt
import threading

import anvil.email
import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables
import anvil.tables.query as q

from . import common as C
from . import Duty

TRIGGERS = [
    ("down", "A site goes down"),
    ("slow", "A site turns slow"),
    ("ssl", "A certificate is expiring or broken"),
    ("domain", "A domain is about to expire"),
    ("silence", "Visitors stop arriving"),
    ("jserrors", "JavaScript errors pile up"),
    ("heartbeat", "A cron job misses its check-in"),
    ("journey", "A journey breaks"),
    ("form", "A contact form test fails"),
    ("look", "A page suddenly looks different"),
    ("speed", "A page goes over its speed budget"),
    ("any", "Any new incident"),
    ("recovered", "Something recovers"),
]
TRIGGER_KEYS = {k for k, _ in TRIGGERS}
ACTION_TYPES = ("email", "webhook", "recheck", "rollback")
REPEAT_AFTER = (15, 30, 60)
REPEATS = 3
MAX_ACTIONS_PER_HOUR = 60
MAX_PLAYBOOKS = 30


# ----------------------------------------------------------------------------------------------- firing
_sweep = threading.local()   # .held = [(trigger, incident)] while this thread runs a sweep


def hold():
    _sweep.held = []


def release():
    """Send what the sweep held back, grouped. Always call it (finally), also after an error."""
    held, _sweep.held = getattr(_sweep, "held", None) or [], None
    groups: dict = {}
    for trigger, inc in held:
        if inc["owner"] is not None:
            groups.setdefault((inc["owner"].get_id(), trigger), []).append(inc)
    for (_, trigger), incs in groups.items():
        if trigger == "down" and len(incs) > 1:
            _count_grouped(incs)
        for pb in app_tables.playbooks.search(owner=incs[0]["owner"], enabled=True):
            mine = [i for i in incs if _matches(pb, trigger, i)]
            if len(mine) == 1:
                run_playbook(pb, mine[0], trigger)
            elif mine:
                run_together(pb, mine, trigger)


def _count_grouped(incs):
    from . import Guard, Racks
    sites = [i["site"] for i in incs if i["site"] is not None]
    server = Racks.shared_by(sites) if len(sites) == len(incs) else None
    if server:
        Guard.note(sites[0], "grouped", "%d sites on %s went down together: one message instead of %d" % (len(sites), server, len(sites)), n=len(sites) - 1)


def _matches(pb, trigger, incident):
    t = pb["trigger"]
    return (t == trigger or (t == "any" and trigger != "recovered")) and (pb["site"] is None or pb["site"] == incident["site"])


def fire(trigger, incident):
    owner = incident["owner"]
    if owner is None:
        return 0
    if trigger in ("down", "recovered") and getattr(_sweep, "held", None) is not None:
        _sweep.held.append((trigger, incident))
        return 0
    n = 0
    for pb in app_tables.playbooks.search(owner=owner, enabled=True):
        if not _matches(pb, trigger, incident):
            continue
        run_playbook(pb, incident, trigger)
        n += 1
    return n


def _recent_actions(owner):
    since = C.now() - dt.timedelta(hours=1)
    return len(app_tables.actions_log.search(owner=owner, at=q.greater_than(since)))


def _message(incident, trigger, playbook_name):
    from . import Incidents
    subject = Incidents.subject_name(incident)
    if trigger == "recovered":
        head = "RECOVERED: %s" % incident["title"]
        body = incident["resolution"] or "It's fine again."
    else:
        head = "%s: %s" % (incident["severity"].upper(), incident["title"])
        body = incident["detail"] or ""
    link = C.origin()
    if link and incident["site"] is not None:
        link += "/#site/" + incident["site"].get_id()
    elif link:
        link += "/#incidents"
    text = "%s\n%s\nStarted %s UTC" % (head, body, C.utc(incident["started"]).strftime("%Y-%m-%d %H:%M"))
    if link:
        text += "\n%s" % link
    text += "\n(VitalRPA robot: %s)" % playbook_name
    return subject, head, text


def _message_together(incidents, trigger, playbook_name):
    from . import Racks
    sites = [i["site"] for i in incidents if i["site"] is not None]
    server = Racks.shared_by(sites) if len(sites) == len(incidents) else None
    n = len(incidents)
    if trigger == "recovered":
        head = "RECOVERED: %d sites%s" % (n, " on " + server if server else "")
    elif server:
        head = "CRITICAL: %d sites on %s went down together" % (n, server)
    else:
        head = "CRITICAL: %d sites went down at the same time" % n
    lines = [head]
    if server and trigger != "recovered":
        lines.append("They share one server, so look there first.")
    lines.append("")
    from . import Incidents
    lines += ["- %s: %s" % (Incidents.subject_name(i), (i["resolution"] if trigger == "recovered" else i["detail"]) or "") for i in incidents[:40]]
    if n > 40:
        lines.append("- and %d more" % (n - 40))
    if C.origin():
        lines += ["", C.origin() + "/#home"]
    lines.append("(VitalRPA robot: %s)" % playbook_name)
    return "%d sites%s" % (n, " on " + server if server else ""), head, "\n".join(lines)


def run_together(pb, incidents, trigger, again=False):
    """One playbook, several sites of the same sweep: one email and one webhook call; rechecks stay per site."""
    subject, head, text = _message_together(incidents, trigger, pb["name"])
    if again:
        head, text = _again(head, text)
    for a in _doing(pb, again):
        if a.get("type") in ("recheck", "rollback"):
            for i in incidents[:10]:
                _run_action(a, pb, i, _subject(i), head, text, trigger=trigger)
        else:
            _run_action(a, pb, incidents[0], subject, head, text, together=incidents, trigger=trigger)
    pb.update(fired=(pb["fired"] or 0) + 1, last_fired=C.now())


def _doing(pb, again=False):
    """What the playbook does now; the repeat rule itself is no action, and a repeat doesn't recheck."""
    return [a for a in pb["actions"] or [] if a.get("type") != "repeat" and not (again and a.get("type") in ("recheck", "rollback"))]


def _again(head, text):
    head = "Nobody is on it yet: " + head
    return head, "%s\n%s\n\nOpen Incidents and press \"I'm on it\" to stop these reminders." % (head, text)


def remind():
    """Open incidents nobody has picked up: run their playbooks again, one message per playbook. Runs with every robot tick."""
    now, due = C.now(), {}
    for inc in app_tables.incidents.search(resolved=None, acked=False, is_demo=False, started=q.greater_than(now - dt.timedelta(days=1))):
        if inc["owner"] is None or (inc["site"] is not None and (inc["site"]["paused"] or inc["site"]["status"] == "maintenance")):
            continue
        for pb in app_tables.playbooks.search(owner=inc["owner"], enabled=True):
            after = next((a.get("after") for a in pb["actions"] or [] if a.get("type") == "repeat"), None)
            if not after or not _matches(pb, inc["kind"], inc):
                continue
            if Duty.plan(inc["owner"], [inc], inc["kind"], now)["hold"]:
                continue       # quiet hours: the first message is still waiting itself
            sent = sum(1 for n in inc["notes"] or [] if n.get("repeat") == pb.get_id())
            if sent < REPEATS and C.utc(inc["started"]) + dt.timedelta(minutes=after * (sent + 1)) <= now:
                due.setdefault(pb.get_id(), (pb, []))[1].append((inc, sent + 1))
    for pb, items in due.values():
        incs = [i for i, _ in items]
        for inc, nth in items:   # written first: a broken webhook must not mean endless reminders
            inc["notes"] = list(inc["notes"] or []) + [{"at": C.iso(now), "by": "Robot", "repeat": pb.get_id(),
                                                        "text": "Nobody is on it yet: reminder %d of %d sent." % (nth, REPEATS)}]
        if len(incs) == 1:
            run_playbook(pb, incs[0], incs[0]["kind"], again=True)
        else:
            run_together(pb, incs, incs[0]["kind"], again=True)
    return sum(len(items) for _, items in due.values())


def _subject(incident):
    from . import Incidents
    return Incidents.subject_name(incident)


def _run_action(a, pb, incident, subject, head, text, test=False, together=None, trigger=""):
    kind = a.get("type")
    if not test and _recent_actions(pb["owner"]) >= MAX_ACTIONS_PER_HOUR:
        return _log(pb, subject, kind, "", "Skipped: more than %d actions this hour" % MAX_ACTIONS_PER_HOUR, False)
    try:
        ok, target, result = _do(a, pb, incident, head, text, test, together, trigger)
    except Exception as e:  # noqa: BLE001 - one broken action never stops the others
        ok, target, result = False, a.get("url") or a.get("to") or "", "Failed: %s" % str(e)[:140]
    return _log(pb, subject, kind, target, result, ok)


def run_playbook(pb, incident, trigger, test=False, again=False):
    subject, head, text = _message(incident, trigger, pb["name"])
    if again:
        head, text = _again(head, text)
    pb.update(fired=(pb["fired"] or 0) + 1, last_fired=C.now())
    return [_run_action(a, pb, incident, subject, head, text, test, trigger=trigger) for a in _doing(pb, again)]


def _do(a, pb, incident, head, text, test, together=None, trigger=""):
    owner, kind = pb["owner"], a.get("type")
    demo = bool(pb["is_demo"])
    if kind in ("email", "rollback") and not demo and not test:
        wait = Duty.hold_if_quiet(owner, together or [incident], pb, trigger)
        if wait:
            return True, "", wait
    if kind == "rollback":
        from . import Rollback
        return (True, "", "Simulated (sample fleet): nobody asked") if demo else (True, "", "Rollback skipped (test run)") if test else Rollback.ask(incident, pb)
    if kind == "email":
        if demo:
            return True, a.get("to") or owner["alert_email"] or owner["email"], "Simulated (sample fleet): email not sent"
        return Duty.send(owner, a.get("to"), "[VitalRPA] " + head[:150], text)
    if kind == "webhook":
        url = a.get("url") or ""
        if demo:
            return True, url, "Simulated (sample fleet): webhook not called"
        payload = {"text": text, "content": text[:1900], "event": "test" if test else incident["kind"],
                   "severity": incident["severity"], "title": incident["title"],
                   "resolved": incident["resolved"] is not None, "started": C.iso(incident["started"])}
        if incident["site"] is not None:
            payload["site"] = {"name": incident["site"]["name"], "url": incident["site"]["url"]}
        if together:
            payload["title"] = head
            payload["sites"] = [{"name": i["site"]["name"], "url": i["site"]["url"], "detail": i["detail"]} for i in together if i["site"] is not None]
        from . import Probe
        code = Probe.post_json(url, payload)
        return 200 <= code < 300, url, "Webhook delivered" if 200 <= code < 300 else "Webhook answered HTTP %s" % code
    if kind == "recheck":
        site = incident["site"]
        if site is None or test:
            return True, "", "Nothing to recheck" if site is None else "Recheck skipped (test run)"
        from . import Monitor
        res = Monitor.run_check(site, source="playbook")
        if res["state"] == "skipped":
            note = "Recheck on a fresh connection: not counted (the robot's own connection failed)"
        elif res["state"] in ("maintenance", "blocked"):
            note = "Recheck on a fresh connection: %s" % res["problem"]
        else:
            note = "Recheck on a fresh connection: %s" % ("still failing (%s)" % res["problem"] if res["state"] == "fail" else
                                                          "loads fine now (HTTP %s, %s ms)" % (res["code"], res["ms"]))
        incident["notes"] = list(incident["notes"] or []) + [{"at": C.iso(C.now()), "by": "Robot", "text": note}]
        return True, site["name"], note
    return False, "", "Unknown action"


def _log(pb, subject, action, target, result, ok):
    app_tables.actions_log.add_row(owner=pb["owner"], at=C.now(), playbook=pb["name"], subject=C.text(subject, 120),
                                   action=action or "?", target=C.text(target, 200), result=C.text(result, 300), ok=ok,
                                   is_demo=bool(pb["is_demo"]))
    return {"action": action, "target": target, "result": result, "ok": ok}


# ----------------------------------------------------------------------------------------------- playbooks (people)
def to_dict(pb, me=None):
    return {"id": pb.get_id(), "name": pb["name"], "trigger": pb["trigger"],
            "trigger_label": dict(TRIGGERS).get(pb["trigger"], pb["trigger"]),
            "site_id": pb["site"].get_id() if pb["site"] is not None else None,
            "site_name": pb["site"]["name"] if pb["site"] is not None else "Any site",
            "actions": list(pb["actions"] or []), "enabled": bool(pb["enabled"]), "fired": pb["fired"] or 0,
            "last_fired": C.iso(pb["last_fired"]), "demo": bool(pb["is_demo"]), "can_edit": C.can_edit(pb, me)}


def clean_actions(actions, trigger=None):
    """(actions, error)."""
    out = []
    for a in (actions or [])[:6]:
        if not isinstance(a, dict):
            continue
        t = a.get("type")
        if t == "email":
            to = C.text(a.get("to"), 120)
            if to and ("@" not in to or "." not in to.split("@")[-1]):
                return None, "That email address doesn't look right: %s" % to
            out.append({"type": "email", "to": to})
        elif t == "webhook":
            url = C.text(a.get("url"), 400)
            from . import Probe
            clean = Probe.normalize_url(url)
            if not clean or not clean.startswith("https://"):
                return None, "Webhooks need a public https:// address."
            out.append({"type": "webhook", "url": clean})
        elif t in ("recheck", "rollback"):
            out.append({"type": t})
        elif t == "repeat" and a.get("after") in REPEAT_AFTER:
            out.append({"type": "repeat", "after": a["after"]})
    kinds = {a["type"] for a in out}
    if not kinds - {"repeat"}:
        return None, "Pick at least one thing for the robot to do."
    if "rollback" in kinds and trigger not in ("down", "journey", "any", None):
        return None, "A rollback can follow \u201cA site goes down\u201d or \u201cA journey breaks\u201d."
    if "repeat" in kinds and not kinds & {"email", "webhook"}:
        return None, "A reminder needs an email or a webhook to send."
    return out, None


def default_playbook(owner):
    """Every new fleet starts with one: email me when anything breaks or recovers."""
    if len(app_tables.playbooks.search(owner=owner)):
        return
    for name, trigger in (("Email me when something breaks", "any"), ("Email me when it's fixed", "recovered")):
        app_tables.playbooks.add_row(owner=owner, name=name, trigger=trigger, site=None, actions=[{"type": "email", "to": ""}],
                                     enabled=True, fired=0, last_fired=None, created=C.now(), is_demo=False)


@anvil.server.callable(require_user=True)
def save_playbook(data):
    me = C.require_user()
    data = data if isinstance(data, dict) else {}
    pb = None
    if data.get("id"):
        pb = C.row_by_id(app_tables.playbooks, data["id"])
        err = C.edit_error(pb, me)
        if err:
            return C.fail(err)
    name = C.text(data.get("name"), 80)
    if len(name) < 2:
        return C.fail("Give the playbook a name.")
    trigger = data.get("trigger")
    if trigger not in TRIGGER_KEYS:
        return C.fail("Pick what should set it off.")
    site = None
    if data.get("site_id"):
        site = C.row_by_id(app_tables.sites, data["site_id"])
        owner = pb["owner"] if pb is not None else me
        if site is None or site["owner"] != owner:
            return C.fail("Pick one of your own sites.")
    actions, err = clean_actions(data.get("actions"), trigger)
    if err:
        return C.fail(err)
    fields: dict = dict(name=name, trigger=trigger, site=site, actions=actions, enabled=data.get("enabled") is not False)
    if pb is None:
        if len(app_tables.playbooks.search(owner=me)) >= MAX_PLAYBOOKS:
            return C.fail("You have %d playbooks already. Remove one first." % MAX_PLAYBOOKS)
        pb = app_tables.playbooks.add_row(owner=me, fired=0, last_fired=None, created=C.now(), is_demo=False, **fields)
    else:
        pb.update(**fields)
    return C.ok(playbook=to_dict(pb, me))


@anvil.server.callable(require_user=True)
def set_playbook_enabled(playbook_id, flag):
    me = C.require_user()
    pb = C.row_by_id(app_tables.playbooks, playbook_id)
    err = C.edit_error(pb, me)
    if err:
        return C.fail(err)
    pb["enabled"] = bool(flag)
    return C.ok(playbook=to_dict(pb, me))


@anvil.server.callable(require_user=True)
def delete_playbook(playbook_id):
    me = C.require_user()
    pb = C.row_by_id(app_tables.playbooks, playbook_id)
    if pb is None:
        return C.ok()
    err = C.edit_error(pb, me)
    if err:
        return C.fail(err)
    pb.delete()
    return C.ok()


class _FakeIncident(dict):
    """A pretend incident for "Test run", shaped like a row."""
    def get_id(self):
        return "test"


@anvil.server.callable(require_user=True)
def test_playbook(playbook_id):
    me = C.require_user()
    pb = C.row_by_id(app_tables.playbooks, playbook_id)
    err = C.edit_error(pb, me)
    if err:
        return C.fail(err)
    if C.rate_limited("test_playbook", 10, 3600):
        return C.fail("That's a lot of test runs. Try again in a while.")
    fake = _FakeIncident(owner=pb["owner"], site=pb["site"], heartbeat=None, kind="test", severity="test",
                         title="Test run of “%s”" % pb["name"],
                         detail="This is a test from VitalRPA. If you can read it, the robot can reach you.",
                         started=C.now(), resolved=None, resolution=None, notes=[], is_demo=pb["is_demo"])
    results = run_playbook(pb, fake, "test", test=True)
    return C.ok(results=results, playbook=to_dict(pb, me))


def log_for(owners, limit=40):
    rows = []
    for o in owners:
        rows += list(app_tables.actions_log.search(tables.order_by("at", ascending=False), owner=o))
    rows.sort(key=lambda r: C.utc(r["at"]), reverse=True)
    return [{"at": C.iso(r["at"]), "playbook": r["playbook"], "subject": r["subject"], "action": r["action"],
             "target": r["target"], "result": r["result"], "ok": bool(r["ok"])} for r in rows[:limit]]
