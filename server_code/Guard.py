"""Guard: the false alarm guard. It keeps the list of alarms that were NOT sent and says why, and it writes down why the robot is
sure when one IS sent.

There is one robot location, and the app never claims another. What it does have:
  the second look       2 minutes later (Monitor, sites.confirm_checks)
  control addresses     two that always answer; when they don't, the robot's own line is down (Probe.reference_ok)
  the neighbours        other sites on the same server: one message for all of them (Alerts.release), and evidence in the text
  your own runner       a browser script (RunnerKit) that reported from the customer's machine in the last minutes: a real second place
"""
import datetime as dt

from anvil.tables import app_tables
import anvil.tables as tables
import anvil.tables.query as q

from . import common as C

REASONS = {
    "recovered": "It was fine again at the second look",
    "robot_line": "The robot's own connection was down",
    "runner": "Your own script could load it at the same time",
    "planned": "You had planned work there",
    "blocked": "A firewall wanted proof that the robot is human",
    "grouped": "Sites on one server went out as one message",
}
SAME_MIN = 120          # the same reason for the same site within this time is one alarm, counted up
RUNNER_FRESH_MIN = 10
KEEP_DAYS = 400


def note(site, reason, detail, n=1, at=None):
    """One alarm not sent. Never raises: counting must not break a check."""
    at = at or C.now()
    try:
        for r in app_tables.stopped_alarms.search(site=site, reason=reason, last=q.greater_than(at - dt.timedelta(minutes=SAME_MIN))):
            r.update(last=at, times=(r["times"] or 1) + n, detail=C.text(detail, 300))
            return
        app_tables.stopped_alarms.add_row(owner=site["owner"], site=site, at=at, last=at, reason=reason, detail=C.text(detail, 300), times=n, is_demo=bool(site["is_demo"]))
    except tables.TransactionConflict:
        raise
    except Exception as e:  # noqa: BLE001 - said in the log; also before the Schema Mismatch is accepted
        print("guard note failed: %r" % (e,))


def second_place(site):
    """The latest word of the customer's own runner about this site, if it is only minutes old: {"ok", "place", "at"} or None."""
    now = C.now()
    for j in app_tables.journeys.search(site=site, mode="browser", enabled=True, is_demo=False):
        home = (j["last_result"] or {}).get("home") or {}
        if not home.get("at"):
            continue
        at = dt.datetime.fromisoformat(home["at"])
        if (now - at).total_seconds() < RUNNER_FRESH_MIN * 60:
            return {"ok": bool(home.get("code") and home["code"] < 400), "code": home.get("code"), "place": (j["last_result"] or {}).get("place") or "your server", "at": at}
    return None


def runner_spoke(site, r):
    """A report arrived. While the site is down for our robot, what the runner saw goes on the incident."""
    home = r.get("home") or {}
    for inc in app_tables.incidents.search(site=site, kind="down", resolved=None):
        text = ("Second place (%s): the site answered HTTP %s there. The problem may only be between our robot and the site." % (r["place"], home["code"])
                if home.get("code") and home["code"] < 400 else "Second place (%s): the site doesn't work there either." % r["place"])
        notes = list(inc["notes"] or [])
        if not any(n.get("text") == text for n in notes):
            inc["notes"] = notes + [{"at": C.iso(C.now()), "by": "Robot", "text": text}]


def evidence(site, fails, code=None):
    """Why the robot is sure this time: one or two plain sentences for the incident."""
    from . import Racks
    out = ["Seen failing %d time%s in a row, and %s, so it isn't our line." % (fails, "" if fails == 1 else "s", "the server itself sent the error" if code else "the control address answered")]
    sites = list(app_tables.sites.search(owner=site["owner"]))
    names = Racks.names_for(sites)
    key, name, shared = Racks.key_of(site, names)
    if shared:
        near = [s for s in sites if s != site and not s["paused"] and Racks.key_of(s, names)[0] == key]
        bad = sum(1 for s in near if s["status"] in Racks.BAD)
        if near:
            out.append("On %s, %s." % (name, "its neighbour is fine" if len(near) == 1 and not bad else "all %d neighbours are fine" % len(near) if not bad else
                                       "%d of %d neighbours fail%s too" % (bad, len(near), "s" if bad == 1 else "")))
    two = second_place(site)
    if two:
        out.append("Your own script (%s) %s." % (two["place"], "could still load it" if two["ok"] else "couldn't load it either"))
    return " ".join(out)


def summary(owners, now=None):
    """The Incidents page: how many alarms were stopped in the last 30 days, why, and the latest ones."""
    now = now or C.now()
    rows = []
    for o in owners:
        rows += list(app_tables.stopped_alarms.search(owner=o, last=q.greater_than(now - dt.timedelta(days=30))))
    rows.sort(key=lambda r: C.utc(r["last"]), reverse=True)
    by: dict = {}
    for r in rows:
        by[r["reason"]] = by.get(r["reason"], 0) + (1 if r["reason"] != "grouped" else r["times"] or 1)
    false = sum(n for k, n in by.items() if k not in ("grouped", "planned"))
    return {"false_alarms": false, "planned": by.get("planned", 0), "grouped": by.get("grouped", 0),
            "reasons": [{"key": k, "label": REASONS[k], "n": by[k]} for k in REASONS if by.get(k)],
            "latest": [{"at": C.iso(r["last"]), "site": r["site"]["name"] if r["site"] is not None else "a removed site", "label": REASONS.get(r["reason"], ""), "detail": r["detail"] or "",
                        "times": r["times"] or 1} for r in rows[:12]]}
