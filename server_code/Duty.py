"""Duty: quiet hours and on-call. Who gets woken, for which sites, and who has the phone this week.

users.quiet = {"on", "tz", "from": "22:00", "to": "07:00", "weekend", "scope": "all" | "tag" | "sites", "tag", "site_ids",
               "journeys", "escalate"}
  - Emails wait until the quiet hours end and then arrive as one message. Webhooks go out at once (Slack and friends have their own
    quiet hours).
  - A site that goes down may wake somebody when it is in the scope. A site outside it waits, but never longer than `escalate`
    minutes: whatever is really dead reaches a person.
Hand-over: oncall_shifts give the phone to a person from one moment to another. Nobody on duty, not confirmed any more, or their mail fails:
the owner gets it. Nobody else is ever written to without having confirmed their own address (a code sent there), and every message to them holds
a link to stop. Times are kept in the owner's own time zone, so 22:00 stays 22:00 when the clocks change.
"""
import datetime as dt
import hmac
import re
import threading

import anvil.email
import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables
import anvil.tables.query as q

from . import common as C

DEFAULTS = {"on": False, "tz": "", "from": "22:00", "to": "07:00", "weekend": False, "scope": "all", "tag": "", "site_ids": [], "journeys": False, "escalate": 60}
ESCALATE = [30, 60, 120, 240]
MAX_PEOPLE, MAX_SHIFTS = 15, 40
_now = threading.local()     # .force = True while alerts that waited long enough are sent


def zone(name):
    """The time zone, or None when this server doesn't know the name."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001 - unknown name, empty name
        return None


def rules(owner):
    d = dict(DEFAULTS)
    d.update(C.col(owner, "quiet") or {})
    return d


# ----------------------------------------------------------------------------------------------- the clock
def _clock(text):
    m = re.match(r"^([01]?\d|2[0-3]):([0-5]\d)$", str(text or ""))
    return dt.time(int(m.group(1)), int(m.group(2))) if m else None


def _spans(r, day, z):
    """Quiet spans (UTC) that begin on this local day."""
    at = lambda d, t: dt.datetime.combine(d, t, tzinfo=z).astimezone(dt.timezone.utc)
    a, b = _clock(r["from"]) or dt.time(22), _clock(r["to"]) or dt.time(7)
    out = []
    if a != b:
        out.append((at(day, a), at(day if b > a else day + dt.timedelta(days=1), b)))
    if r["weekend"] and day.weekday() in (5, 6):
        out.append((at(day, dt.time(0)), at(day + dt.timedelta(days=1), dt.time(0))))
    return out


def quiet_span(r, now):
    """(start, end) of the quiet time that holds `now`, joined with what follows it directly, or None."""
    if not r["on"]:
        return None
    z = zone(r["tz"]) or dt.timezone.utc
    today = now.astimezone(z).date()
    spans = sorted(s for k in range(-3, 5) for s in _spans(r, today + dt.timedelta(days=k), z))
    joined: list = []
    for a, b in spans:
        if joined and a <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b])
    return next(((a, b) for a, b in joined if a <= now < b), None)


# ----------------------------------------------------------------------------------------------- who
def _usable(p):
    return p is not None and p["confirmed"] is not None and p["stopped"] is None


def on_call(owner, now=None):
    """The person who has the phone now, or None = the owner. When shifts overlap, the one that began last wins."""
    now = now or C.now()
    best = None
    for s in app_tables.oncall_shifts.search(owner=owner, starts=q.less_than_or_equal_to(now), ends=q.greater_than(now)):
        if best is None or C.utc(s["starts"]) > C.utc(best["starts"]):
            best = s
    return best["person"] if best is not None and _usable(best["person"]) else None


def send(owner, to, subject, text):
    """(ok, address, what happened). Without `to` it goes to whoever is on call; if that mail can't be sent, to the owner."""
    mine = owner["alert_email"] or owner["email"]
    if to:
        anvil.email.send(to=to, subject=subject, text=text, from_name="VitalRPA robots")
        return True, to, "Email sent"
    p = on_call(owner)
    if p is not None:
        try:
            anvil.email.send(to=p["email"], subject=subject, text="%s\n\nYou get this because you are on call for %s. Stop these messages: %s/#duty/%s"
                             % (text, C.name_of(owner), C.origin(), p["token"]), from_name="VitalRPA robots")
            return True, p["email"], "Email sent to %s, on call" % p["name"]
        except Exception as e:  # noqa: BLE001 - the phone must ring somewhere
            print("on-call mail failed: %r" % (e,))
            anvil.email.send(to=mine, subject=subject, text="%s\n\n(The mail to %s, who is on call, could not be sent. So it came to you.)" % (text, p["name"]), from_name="VitalRPA robots")
            return True, mine, "Email sent to you: the mail to %s failed" % p["name"]
    anvil.email.send(to=mine, subject=subject, text=text, from_name="VitalRPA robots")
    return True, mine, "Email sent"


# ----------------------------------------------------------------------------------------------- now or in the morning
def _in_scope(r, site):
    if r["scope"] == "tag":
        return r["tag"] in (site["tags"] or [])
    if r["scope"] == "sites":
        return site.get_id() in (r["site_ids"] or [])
    return True


def plan(owner, incidents, trigger, now=None):
    """{"hold": bool, "due", "escalate", "why"} for these incidents (one message)."""
    now = now or C.now()
    go = {"hold": False, "due": None, "escalate": None, "why": ""}
    if getattr(_now, "force", False):
        return go
    r = rules(owner)
    span = quiet_span(r, now)
    if span is None:
        return go
    escalate = None
    for i in incidents:
        site, dead = i["site"], i["kind"] == "down" and trigger != "recovered"
        if dead and site is not None and _in_scope(r, site):
            return go
        if i["kind"] == "journey" and trigger != "recovered" and r["journeys"] and site is not None and _in_scope(r, site):
            return go
        if dead:
            at = max(now, C.utc(i["started"]) + dt.timedelta(minutes=r["escalate"]))
            escalate = min(escalate, at) if escalate else at
        if trigger == "recovered" and i["kind"] in ("down", "journey") and not len(app_tables.held_alerts.search(incident=i)):
            return go         # somebody was woken for this one: let them go back to sleep
    z = zone(r["tz"]) or dt.timezone.utc
    return {"hold": True, "due": span[1], "escalate": escalate if escalate and escalate < span[1] else None,
            "why": "Quiet hours: waits until %s" % span[1].astimezone(z).strftime("%a %H:%M")}


def hold_if_quiet(owner, incidents, pb, trigger):
    """None = send it now. Otherwise it is put aside, and the text says until when."""
    now = C.now()
    p = plan(owner, incidents, trigger, now)
    if not p["hold"]:
        return None
    for i in incidents:
        if not len(app_tables.held_alerts.search(incident=i, playbook=pb, trigger=trigger)):
            app_tables.held_alerts.add_row(owner=owner, incident=i, playbook=pb, trigger=trigger, at=now, due=p["due"], escalate=p["escalate"])
    return p["why"]


@tables.in_transaction
def _take(ids):
    """The held rows that are still there, taken away in one go: two robot runs at once never send the same alert twice."""
    out = []
    for i in ids:
        h = app_tables.held_alerts.get_by_id(i)
        if h is None:
            continue
        out.append((h["owner"], h["incident"], h["playbook"], h["trigger"]))
        h.delete()
    return out


def release(now=None):
    """Every robot tick: wake somebody for sites that stayed dead, and send the morning message when quiet hours are over."""
    from . import Alerts
    now = now or C.now()
    urgent, morning = [], []
    for h in app_tables.held_alerts.search():
        inc = h["incident"]
        if h["owner"] is None or inc is None or h["playbook"] is None:
            h.delete()
        elif C.utc(h["due"]) <= now:
            morning.append(h.get_id())
        elif h["escalate"] is not None and C.utc(h["escalate"]) <= now and inc["resolved"] is None and not inc["acked"]:
            urgent.append(h.get_id())
    n = 0
    _now.force = True
    try:
        for _, inc, pb, trigger in _take(urgent):
            only = [a for a in pb["actions"] or [] if a.get("type") in ("email", "rollback")]
            subject, head, text = Alerts._message(inc, trigger, pb["name"])
            text += "\n\nThis site may not wake anybody at once, but it has been down since %s UTC." % C.utc(inc["started"]).strftime("%H:%M")
            for a in only:
                Alerts._run_action(a, pb, inc, subject, head, text, trigger=trigger)
            n += 1
        groups: dict = {}
        for owner, inc, pb, trigger in _take(morning):
            for a in pb["actions"] or []:
                if a.get("type") == "email":
                    key = (owner.get_id(), a.get("to") or "")
                    groups.setdefault(key, (owner, pb, {}))[2].setdefault(inc.get_id(), inc)
        for (_, to), (owner, pb, incs) in groups.items():
            subject, text = morning_text(list(incs.values()))
            try:
                ok, target, result = send(owner, to, subject, text)
            except Exception as e:  # noqa: BLE001 - one bad address never stops the others
                ok, target, result = False, to, "Failed: %s" % str(e)[:140]
            Alerts._log(pb, "%d thing%s from the quiet hours" % (len(incs), "" if len(incs) == 1 else "s"), "email", target, result, ok)
            n += 1
    finally:
        _now.force = False
    return n


def morning_text(incs):
    incs.sort(key=lambda i: (i["resolved"] is not None, C.utc(i["started"])))
    still = [i for i in incs if i["resolved"] is None]
    lines = ["While it was quiet: %d thing%s, %s." % (len(incs), "" if len(incs) == 1 else "s", "%d still open" % len(still) if still else "all over by now"), ""]
    for i in incs[:60]:
        a = C.utc(i["started"]).strftime("%b %d %H:%M")
        lines.append("- %s (%s UTC%s)" % (i["title"], a, ", still open" if i["resolved"] is None else " to %s, %s" % (C.utc(i["resolved"]).strftime("%H:%M"), i["resolution"] or "over")))
    if C.origin():
        lines += ["", C.origin() + "/#incidents"]
    return "[VitalRPA] " + ("%d open since the night" % len(still) if still else "Quiet hours: all over by now"), "\n".join(lines)


# ----------------------------------------------------------------------------------------------- the owner's page
def _person(p):
    return {"id": p.get_id(), "name": p["name"], "email": p["email"] or "", "state": "stopped" if p["stopped"] is not None else "ready" if p["confirmed"] is not None else "waiting",
            "link": C.origin() + "/#duty/" + p["token"]}


@anvil.server.callable(require_user=True)
def get_duty():
    me = C.require_user()
    now, r = C.now(), rules(me)
    span = quiet_span(r, now)
    sites = list(app_tables.sites.search(tables.order_by("name"), owner=me))
    p = on_call(me, now)
    shifts = sorted(app_tables.oncall_shifts.search(owner=me, ends=q.greater_than(now - dt.timedelta(days=1))), key=lambda s: C.utc(s["starts"]))
    return {"rules": r, "quiet_until": C.iso(span[1]) if span else None, "now": p["name"] if p is not None else None, "me": me["alert_email"] or me["email"],
            "people": [_person(x) for x in app_tables.oncall_people.search(tables.order_by("created"), owner=me)],
            "shifts": [{"id": s.get_id(), "name": s["person"]["name"] if s["person"] is not None else "You", "starts": C.iso(s["starts"]), "ends": C.iso(s["ends"]),
                        "ready": s["person"] is not None and _usable(s["person"]), "now": C.utc(s["starts"]) <= now < C.utc(s["ends"])} for s in shifts],
            "sites": [{"id": s.get_id(), "name": s["name"], "host": s["url"]} for s in sites], "tags": sorted({t for s in sites for t in (s["tags"] or [])}),
            "escalate": ESCALATE, "waiting": len(app_tables.held_alerts.search(owner=me))}


@anvil.server.callable(require_user=True)
def save_quiet(data):
    me = C.require_user()
    data = data if isinstance(data, dict) else {}
    a, b = _clock(data.get("from")), _clock(data.get("to"))
    if a is None or b is None:
        return C.fail("Type the times like 22:00 and 07:00.")
    if a == b:
        return C.fail("Quiet hours need a start and an end that differ.")
    tz = C.text(data.get("tz"), 60)
    if zone(tz) is None:
        return C.fail("We don't know the time zone \u201c%s\u201d. Try one like Europe/Riga or America/Toronto." % tz)
    scope = data.get("scope") if data.get("scope") in ("all", "tag", "sites") else "all"
    mine = list(app_tables.sites.search(owner=me))
    ids = [s.get_id() for s in mine if s.get_id() in (data.get("site_ids") or [])]
    tag = C.text(data.get("tag"), 20).lower().lstrip("#")
    if scope == "sites" and not ids:
        return C.fail("Tick at least one site that may wake somebody.")
    if scope == "tag" and not any(tag and tag in (s["tags"] or []) for s in mine):
        return C.fail("None of your sites has that tag.")
    me["quiet"] = {"on": bool(data.get("on")), "tz": tz, "from": a.strftime("%H:%M"), "to": b.strftime("%H:%M"), "weekend": bool(data.get("weekend")), "scope": scope, "tag": tag if scope == "tag" else "",
                   "site_ids": ids if scope == "sites" else [], "journeys": bool(data.get("journeys")), "escalate": data.get("escalate") if data.get("escalate") in ESCALATE else 60}
    span = quiet_span(rules(me), C.now())
    for h in app_tables.held_alerts.search(owner=me):    # new rules, new end: nothing stays behind
        h["due"] = min(C.utc(h["due"]), span[1]) if span else C.now()
    return C.ok(duty=get_duty())


@anvil.server.callable(require_user=True)
def add_person(name):
    """A colleague who can be put on call. They only count after confirming their own address through their link."""
    me = C.require_user()
    name = C.text(name, 60)
    if len(name) < 2:
        return C.fail("Type the person's name.")
    if len(app_tables.oncall_people.search(owner=me)) >= MAX_PEOPLE:
        return C.fail("That's %d people already, the most for now." % MAX_PEOPLE)
    p = app_tables.oncall_people.add_row(owner=me, name=name, email=None, token=C.token(32), code=None, code_at=None, tries=0, confirmed=None, stopped=None, created=C.now(), is_demo=False)
    return C.ok(duty=get_duty(), person=_person(p))


@anvil.server.callable(require_user=True)
def remove_person(person_id):
    me = C.require_user()
    p = C.row_by_id(app_tables.oncall_people, person_id)
    if p is not None:
        err = C.edit_error(p, me)
        if err:
            return C.fail(err)
        for s in app_tables.oncall_shifts.search(person=p):
            s.delete()
        p.delete()
    return C.ok(duty=get_duty())


@anvil.server.callable(require_user=True)
def add_shift(person_id, starts, ends):
    """Local date-times ("2026-12-24T17:00") in the owner's time zone. person_id "" = the owner (to take a day out of a longer shift)."""
    me = C.require_user()
    z = zone(rules(me)["tz"])
    if z is None:
        return C.fail("Save your time zone first (above).")
    p = None
    if person_id:
        p = C.row_by_id(app_tables.oncall_people, person_id)
        err = C.edit_error(p, me)
        if err or p is None:
            return C.fail(err)
        if not _usable(p):
            return C.fail("%s hasn't confirmed yet. Send them their link first." % p["name"])
    try:
        a, b = [dt.datetime.fromisoformat(str(x)[:16]).replace(tzinfo=z).astimezone(dt.timezone.utc) for x in (starts, ends)]
    except ValueError:
        return C.fail("Pick when it starts and when it ends.")
    if b <= a:
        return C.fail("It has to end after it starts.")
    if b <= C.now():
        return C.fail("That time has already passed.")
    if b - a > dt.timedelta(days=120):
        return C.fail("One hand-over lasts 120 days at most.")
    if len(app_tables.oncall_shifts.search(owner=me, ends=q.greater_than(C.now()))) >= MAX_SHIFTS:
        return C.fail("That's %d hand-overs already, the most for now." % MAX_SHIFTS)
    app_tables.oncall_shifts.add_row(owner=me, person=p, starts=a, ends=b, created=C.now(), is_demo=False)
    return C.ok(duty=get_duty())


@anvil.server.callable(require_user=True)
def remove_shift(shift_id):
    me = C.require_user()
    s = C.row_by_id(app_tables.oncall_shifts, shift_id)
    if s is not None:
        err = C.edit_error(s, me)
        if err:
            return C.fail(err)
        s.delete()
    return C.ok(duty=get_duty())


# ----------------------------------------------------------------------------------------------- the colleague's page (#duty/<token>)
def _by_token(token):
    token = C.text(token, 40)
    return app_tables.oncall_people.get(token=token) if len(token) == 32 else None


def _typed_name(user):
    """The owner's typed name for a stranger's page: never one made from an email address."""
    return C.text(user["display_name"], 60) or "A VitalRPA user"


GONE = "This link doesn't work any more. Ask the person who sent it for a new one."


@anvil.server.callable
def duty_page(token):
    p = _by_token(token)
    if p is None:
        return C.fail(GONE)
    now = C.now()
    shifts = sorted(app_tables.oncall_shifts.search(person=p, ends=q.greater_than(now)), key=lambda s: C.utc(s["starts"]))
    return C.ok(name=p["name"], owner=_typed_name(p["owner"]), state=_person(p)["state"], email=_mask(p["email"]), code_sent=p["code"] is not None,
                shifts=[{"starts": C.iso(s["starts"]), "ends": C.iso(s["ends"])} for s in shifts])


def _mask(email):
    if not email:
        return ""
    a, b = email.split("@", 1)
    return a[:2] + "\u2026@" + b


@tables.in_transaction
def _new_code(person_id, email):
    """At most 3 code mails an hour per link, counted in the row (a fresh browser session changes nothing)."""
    p = C.must(app_tables.oncall_people.get_by_id(person_id))
    fresh = p["code_at"] is not None and (C.now() - C.utc(p["code_at"])).total_seconds() < 3600
    sent = (p["tries"] or 0) // 100 if fresh else 0
    if sent >= 3:
        return None
    code = "".join(c for c in C.token(6)).upper()
    p.update(code=code, code_at=p["code_at"] if fresh and sent else C.now(), tries=(sent + 1) * 100, email=email, confirmed=None, stopped=None)
    return code


@anvil.server.callable
def duty_send_code(token, email):
    p = _by_token(token)
    if p is None:
        return C.fail(GONE)
    email = C.text(email, 120).lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", email):
        return C.fail("That email address doesn't look right.")
    day = C.now() - dt.timedelta(days=1)
    if sum((x["tries"] or 0) // 100 for x in app_tables.oncall_people.search(owner=p["owner"], code_at=q.greater_than(day))) >= 12:
        return C.fail("Too many codes were sent for this account today. Try again tomorrow.")
    code = _new_code(p.get_id(), email)
    if code is None:
        return C.fail("Three codes went out already. Try again in an hour.")
    anvil.email.send(to=email, subject="[VitalRPA] Your code: %s" % code, from_name="VitalRPA robots",
                     text="Your code is %s\n\n%s would like to put you on call for their websites. Type the code on the page you opened to agree.\nIf you didn't ask for this, do nothing: you won't hear from us again."
                     % (code, _typed_name(p["owner"])))
    return C.ok(email=_mask(email))


@tables.in_transaction
def _check_code(person_id, code):
    p = C.must(app_tables.oncall_people.get_by_id(person_id))
    if not p["code"] or p["code_at"] is None or (C.now() - C.utc(p["code_at"])).total_seconds() > 3600:
        return "That code is too old. Ask for a new one."
    if (p["tries"] or 0) % 100 >= 6:
        return "Too many wrong codes. Ask for a new one."
    if not hmac.compare_digest(C.text(code, 12).upper().encode("utf-8"), p["code"].encode("utf-8")):
        p["tries"] = (p["tries"] or 0) + 1
        return "That isn't the code. Look at the newest email from VitalRPA."
    p.update(confirmed=C.now(), stopped=None, code=None)
    return None


@anvil.server.callable
def duty_confirm(token, code):
    p = _by_token(token)
    if p is None:
        return C.fail(GONE)
    err = _check_code(p.get_id(), code)
    return C.fail(err) if err else duty_page(token)


@anvil.server.callable
def duty_stop(token):
    """"Stop these messages": works at once, without an account."""
    p = _by_token(token)
    if p is None:
        return C.fail(GONE)
    p.update(stopped=C.now(), confirmed=None, code=None)
    return duty_page(token)
