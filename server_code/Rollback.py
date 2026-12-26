"""Rollback: "go back to the last good version", with a tap from a person first.

VitalRPA holds no server password and runs nothing on anybody's server. The owner gives a site one address of their own (sites.rollback_url):
whatever is behind it knows how to go back. When a playbook with the action "rollback" fires, whoever is on call gets a link; only when that person
presses the button does the robot call the address: once, signed, and never after the request has expired. Then it looks at the site again and writes
down who approved, when, and how it went.

    POST rollback_url   {"event": "rollback", "id", "site", "to_version", "from_version", "approved_by", "approved_at", "expires"}
    X-VitalRPA-Timestamp: 1767225600
    X-VitalRPA-Signature: sha256=HMAC-SHA256(secret, timestamp + "." + body)      Idempotency-Key: <id>

A deploy script can say "a new version is live" (/_/api/hb?t=dp_...&v=1.4.2). A version is good when
the site was up for the 10 minutes after it, and still up when the next one replaced it.
"""
import datetime as dt
import hashlib
import hmac
import json
import time

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables
import anvil.tables.query as q

from . import common as C
from . import Probe

EXPIRES_MIN = 60
GOOD_MIN = 10
LOOKS_S = (45, 90, 180)       # when the site is looked at after the call
STATES = {"waiting": "Waiting for a tap", "running": "Called, watching the site", "done": "Rolled back, the site is up", "still_down": "Called, but the site is still down", "failed": "Your address refused",
          "declined": "Declined", "expired": "Expired, nothing was done", "not_needed": "Not needed any more", "unknown": "No result: look at your server"}


# ----------------------------------------------------------------------------------------------- deploys
def deployed(token, version):
    """(HTTP status, text): a deploy script says a new version is live."""
    s = app_tables.sites.get(deploy_token=token) if token else None
    if s is None:
        return 404, "Unknown deploy address"
    now = C.now()
    if len(app_tables.deploys.search(site=s, at=q.greater_than(now - dt.timedelta(hours=1)))) >= 30:
        return 429, "Too many deploys this hour"
    app_tables.deploys.add_row(owner=s["owner"], site=s, at=now, version=C.text(version, 40), is_demo=False)
    if not s["paused"]:
        s["next_check"] = now + dt.timedelta(minutes=1)        # look right after it, and at everything that can break
    for p in app_tables.watched_pages.search(site=s, enabled=True):
        p["next_run"] = now + dt.timedelta(minutes=2)
    for j in app_tables.journeys.search(site=s, enabled=True, mode="robot", kind="journey"):
        j["next_run"] = now + dt.timedelta(minutes=2)
    return 200, "OK, the robots will look at it"


def versions(site):
    """(the version that is live, the last good one before it) from the deploy log; None where nothing is known."""
    rows = list(app_tables.deploys.search(tables.order_by("at", ascending=False), site=site)[:12])
    if not rows:
        return None, None
    downs = [(C.utc(i["started"]), C.utc(i["resolved"]) or C.now()) for i in app_tables.incidents.search(site=site, kind="down")]
    for newer, d in zip(rows, rows[1:]):
        a, b = C.utc(d["at"]), C.utc(newer["at"])
        fine = not any(s < a + dt.timedelta(minutes=GOOD_MIN) and e > a or s < b < e for s, e in downs)
        if b - a >= dt.timedelta(minutes=GOOD_MIN) and fine and d["version"] != rows[0]["version"]:
            return rows[0], d
    return rows[0], None


# ----------------------------------------------------------------------------------------------- the owner's settings
def settings(site, me):
    if not C.can_edit(site, me):
        return None
    rows = list(app_tables.deploys.search(tables.order_by("at", ascending=False), site=site)[:5])
    asks = list(app_tables.approvals.search(tables.order_by("created", ascending=False), site=site)[:8])
    return {"url": C.col(site, "rollback_url") or "", "secret": C.col(site, "rollback_secret") or "", "deploy": C.origin() + "/_/api/hb?t=" + C.col(site, "deploy_token") + "&v=1.4.2" if C.col(site, "deploy_token") else "",
            "deploys": [{"at": C.iso(d["at"]), "version": d["version"] or "no number"} for d in rows], "log": [_log_dict(a) for a in asks]}


def _log_dict(a):
    return {"id": a.get_id(), "at": C.iso(a["created"]), "state": a["state"], "state_label": STATES.get(a["state"], a["state"]), "by": a["approved_by"] or "", "approved_at": C.iso(a["approved_at"]),
            "result": a["result"] or "", "to_version": a["to_version"] or "", "from_version": a["from_version"] or ""}


@tables.in_transaction
def _secrets(site_id, fresh):
    s = C.must(app_tables.sites.get_by_id(site_id))
    if not s["deploy_token"]:
        s["deploy_token"] = C.token(24, "dp_")
    if not s["rollback_secret"] or fresh:
        s["rollback_secret"] = C.token(40)


@anvil.server.callable(require_user=True)
def get_rollback(site_id):
    me = C.require_user()
    s = C.row_by_id(app_tables.sites, site_id)
    err = C.edit_error(s, me)
    if err or s is None:
        return C.fail(err)
    if not C.col(s, "deploy_token") or not C.col(s, "rollback_secret"):
        _secrets(s.get_id(), False)
    return C.ok(rollback=settings(C.row_by_id(app_tables.sites, site_id), me))


@anvil.server.callable(require_user=True)
def save_rollback(site_id, url):
    me = C.require_user()
    s = C.row_by_id(app_tables.sites, site_id)
    err = C.edit_error(s, me)
    if err or s is None:
        return C.fail(err)
    url = C.text(url, 400)
    clean = Probe.normalize_url(url) if url else None
    if url and (not clean or not clean.startswith("https://")):
        return C.fail("The rollback address must be a public https:// address.")
    s["rollback_url"] = clean
    return get_rollback(site_id)


@anvil.server.callable(require_user=True)
def new_rollback_secret(site_id):
    me = C.require_user()
    s = C.row_by_id(app_tables.sites, site_id)
    err = C.edit_error(s, me)
    if err or s is None:
        return C.fail(err)
    _secrets(s.get_id(), True)
    return get_rollback(site_id)


@anvil.server.callable(require_user=True)
def test_rollback(site_id):
    """A signed call with event "ping": the address should answer 2xx and do nothing."""
    me = C.require_user()
    s = C.row_by_id(app_tables.sites, site_id)
    err = C.edit_error(s, me)
    if err or s is None:
        return C.fail(err)
    if not C.col(s, "rollback_url"):
        return C.fail("Save your rollback address first.")
    if C.rate_limited("test_rollback", 10, 3600):
        return C.fail("That's a lot of tests in one hour. Try again a bit later.")
    try:
        code = _post(s, {"event": "ping", "id": C.token(16), "site": s["url"]})
    except OSError as e:
        return C.fail("Your address didn't answer: %s" % str(getattr(e, "reason", e))[:120])
    return C.ok(code=code) if 200 <= code < 300 else C.fail("Your address answered HTTP %d. It should answer 200 to a ping." % code)


def sign(secret, stamp, body):
    return "sha256=" + hmac.new(secret.encode("utf-8"), ("%s." % stamp).encode("utf-8") + body, hashlib.sha256).hexdigest()


def _post(site, payload):
    body, stamp = json.dumps(payload, sort_keys=True).encode("utf-8"), str(int(time.time()))
    return Probe.post_json(site["rollback_url"], None, timeout=20, body=body, headers={
        "X-VitalRPA-Timestamp": stamp, "X-VitalRPA-Signature": sign(site["rollback_secret"] or "", stamp, body), "Idempotency-Key": payload["id"]})


# ----------------------------------------------------------------------------------------------- asking
def ask(incident, pb):
    """The playbook action: (ok, target, result)."""
    from . import Duty
    s = incident["site"]
    if s is None or not C.col(s, "rollback_url"):
        return False, "", "No rollback address is set for this site"
    now = C.now()
    for a in app_tables.approvals.search(site=s, state=q.any_of("waiting", "running")):
        if C.utc(a["expires"]) > now or a["state"] == "running":
            return True, "", "Somebody was asked already"
        a["state"] = "expired"
    live, good = versions(s)
    p = Duty.on_call(pb["owner"], now)
    a = app_tables.approvals.add_row(owner=pb["owner"], site=s, incident=incident, person=p, token=C.token(32), state="waiting", created=now, expires=now + dt.timedelta(minutes=EXPIRES_MIN),
                                     from_version=live["version"] if live else None, to_version=good["version"] if good else None, sent_to=None, approved_by=None, approved_at=None, result=None, steps=[], is_demo=False)
    fresh = live is not None and now - C.utc(live["at"]) < dt.timedelta(days=1)
    text = "%s\n%s\n\n%s\n\nRoll back%s? Look first, then press the button there: %s/#approve/%s\nThe link works once and until %s UTC. Doing nothing changes nothing." % (
        incident["title"], incident["detail"] or "",
        "Version %s went live %d minutes before." % (live["version"] or "(no number)", max(0, (C.utc(incident["started"]) - C.utc(live["at"])).total_seconds() // 60)) if fresh and live
        else "No deploy was reported in the last day, so going back may not help.",
        " to version " + a["to_version"] if a["to_version"] else "", C.origin(), a["token"], C.utc(a["expires"]).strftime("%H:%M"))
    ok, to, result = Duty.send(pb["owner"], "", "[VitalRPA] Roll back %s?" % s["name"], text)
    a["sent_to"] = p["name"] if p is not None and to == p["email"] else C.name_of(pb["owner"])
    if p is not None and to != p["email"]:
        a["person"] = None         # the mail went to the owner instead: the tap will be theirs
    return ok, to, "Asked %s for a tap" % a["sent_to"]


def _state(a):
    """The state now, with what time or the site itself has changed since it was asked."""
    if a["state"] == "waiting":
        if a["incident"] is None or a["incident"]["resolved"] is not None:
            return "not_needed"
        if C.utc(a["expires"]) <= C.now():
            return "expired"
    if a["state"] == "running" and a["approved_at"] is not None and C.now() - C.utc(a["approved_at"]) > dt.timedelta(minutes=30):
        return "unknown"
    return a["state"]


def _public(a):
    s, st = a["site"], _state(a)
    return {"site": s["name"], "host": Probe.host_of(s["url"]), "title": a["incident"]["title"] if a["incident"] is not None else "", "detail": a["incident"]["detail"] if a["incident"] is not None else "",
            "state": st, "state_label": STATES.get(st, st), "from_version": a["from_version"] or "", "to_version": a["to_version"] or "", "expires": C.iso(a["expires"]), "asked": C.iso(a["created"]),
            "by": a["approved_by"] or "", "approved_at": C.iso(a["approved_at"]), "result": a["result"] or "", "steps": list(a["steps"] or []), "for": a["sent_to"] or ""}


def _by_token(token):
    token = C.text(token, 40)
    return app_tables.approvals.get(token=token) if len(token) == 32 else None


@anvil.server.callable
def get_approval(token):
    a = _by_token(token)
    return C.ok(approval=_public(a)) if a is not None else C.fail("This link belongs to no rollback. It may have been mistyped.")


@tables.in_transaction
def _decide(approval_id, yes, who):
    """The one place a waiting request ends. Read again inside the transaction: of two taps at once only one gets "go"."""
    a = C.must(app_tables.approvals.get_by_id(approval_id))
    st = _state(a)
    if a["state"] != "waiting":
        return "late"
    if st != "waiting":
        a["state"] = st
        return st
    a.update(state="running" if yes else "declined", approved_by=C.text(who, 80), approved_at=C.now())
    return "go" if yes else "declined"


def _answer(a, yes, who):
    r = _decide(a.get_id(), bool(yes), who)
    a = C.row_by_id(app_tables.approvals, a.get_id())
    if r == "go":
        _note(a, "%s approved the rollback%s." % (who, " to " + a["to_version"] if a["to_version"] else ""))
        anvil.server.launch_background_task("bot_rollback", a.get_id())
    elif r == "declined":
        _note(a, "%s said no to a rollback." % who)
    return C.ok(approval=_public(C.row_by_id(app_tables.approvals, a.get_id())), mine=r in ("go", "declined"))


@anvil.server.callable
def answer_approval(token, yes):
    """The tap, from the link in the mail. The link was sent to one person, so that name goes in the log."""
    a = _by_token(token)
    if a is None:
        return C.fail("This link belongs to no rollback. It may have been mistyped.")
    p = a["person"]
    return _answer(a, yes, "%s (link sent to them)" % (p["name"] if p is not None else a["sent_to"] or "The owner"))


@anvil.server.callable(require_user=True)
def answer_here(approval_id, yes):
    """The same tap from the Incidents page, by the signed-in owner."""
    me = C.require_user()
    a = C.row_by_id(app_tables.approvals, approval_id)
    err = C.edit_error(a, me)
    if err or a is None:
        return C.fail(err)
    return _answer(a, yes, C.name_of(me))


def _note(a, text):
    inc = a["incident"]
    if inc is not None:
        inc["notes"] = list(inc["notes"] or []) + [{"at": C.iso(C.now()), "by": "Robot", "text": text}]


def waiting_for(incident):
    """For the incident card: the open request, or the last one."""
    for a in app_tables.approvals.search(tables.order_by("created", ascending=False), incident=incident)[:1]:
        return dict(_log_dict(a), state=_state(a), state_label=STATES.get(_state(a), ""), expires=C.iso(a["expires"]))
    return None


# ----------------------------------------------------------------------------------------------- doing it
@anvil.server.background_task
def bot_rollback(approval_id):
    carry_out(approval_id)


def carry_out(approval_id, sleep=time.sleep):
    """One call, never repeated by us, then up to three looks at the site."""
    from . import Monitor
    a = C.row_by_id(app_tables.approvals, approval_id)
    if a is None or a["state"] != "running" or a["steps"]:
        return None
    s, steps = a["site"], []

    def step(text):
        steps.append({"at": C.iso(C.now()), "text": C.text(text, 200)})
        a["steps"] = steps
    step("Calling your rollback address")
    try:
        code = _post(s, {"event": "rollback", "id": hashlib.sha256(a["token"].encode("ascii")).hexdigest()[:24], "site": s["url"], "to_version": a["to_version"], "from_version": a["from_version"], "approved_by": a["approved_by"],
                         "approved_at": C.iso(a["approved_at"]), "expires": C.iso(a["expires"])})
        ok, said = 200 <= code < 300, "Your address answered HTTP %d" % code
    except OSError as e:
        ok, said = False, "Your address didn't answer: %s. It may still have done something, so look at the server" % str(getattr(e, "reason", e))[:100]
    step(said)
    if not ok:
        a.update(state="failed", result=said)
        _note(a, "Rollback: %s." % said)
        return "failed"
    for wait in LOOKS_S:
        sleep(wait)
        r = Monitor.run_check(s, source="rollback")
        step("Looked at the site: %s" % ("HTTP %s in %s ms" % (r["code"], r["ms"]) if r["state"] in ("up", "slow") else r["problem"] or r["state"]))
        if r["state"] in ("up", "slow"):
            a.update(state="done", result="The site is up again")
            _note(a, "Rolled back, and the site is up again.")
            return "done"
    a.update(state="still_down", result="The rollback was accepted, but the site is still down after %d minutes" % (sum(LOOKS_S) // 60))
    _note(a, a["result"] + ".")
    return "still_down"
