"""Maintenance windows: planned work on some sites, once or on a rhythm.

While a window is open the robots keep checking, but a failure counts for nothing and alerts nobody (Monitor).
Windows marked public are announced on the status pages that show those sites.

    window row   starts (UTC), minutes, repeat ("" | daily | weekly | monthly), tz (the owner's time zone, so "Sunday 02:00"
                 stays 02:00 when the clocks change), site_ids and / or tag (neither = every site of the owner)
"""
import calendar
import datetime as dt

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C

REPEATS = {"": "Once", "daily": "Every day", "weekly": "Every week", "monthly": "Every month"}
MAX_MINUTES = {"": 7 * 1440, "daily": 12 * 60, "weekly": 3 * 1440, "monthly": 7 * 1440}
MAX_WINDOWS = 30


def _zone(name):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001 - no name, an unknown name, or no time zone data here: UTC
        return dt.timezone.utc


def _month_later(day, n):
    m = day.year * 12 + day.month - 1 + n
    y, m = m // 12, m % 12 + 1
    return dt.date(y, m, min(day.day, calendar.monthrange(y, m)[1]))


def occurrence(starts, minutes, repeat, tz, now):
    """(start, end) of the window that is open at `now`, or else the next one. None when it's over for good."""
    starts, length = C.utc(starts), dt.timedelta(minutes=minutes or 0)
    if not repeat:
        return (starts, starts + length) if starts + length > now else None
    zone = _zone(tz)
    first = starts.astimezone(zone)
    today = now.astimezone(zone).date()
    for k in range(-1 if repeat != "daily" else -2, 4):
        if repeat == "monthly":
            n = (today.year - first.year) * 12 + today.month - first.month + k
            day = _month_later(first.date(), n)
        else:
            step = 7 if repeat == "weekly" else 1
            n = (today - first.date()).days // step + k
            day = first.date() + dt.timedelta(days=n * step)
        if n < 0:
            continue
        start = dt.datetime.combine(day, first.time(), tzinfo=zone).astimezone(dt.timezone.utc)
        if start + length > now:
            return start, start + length
    return None


def _when(w, now):
    return occurrence(w["starts"], w["minutes"], w["repeat"] or "", w["tz"] or "", now)


def covers(w, site):
    ids, tag = w["site_ids"] or [], w["tag"] or ""
    if not ids and not tag:
        return True
    return site.get_id() in ids or (bool(tag) and tag in (site["tags"] or []))


def rows_for(owner):
    try:
        return list(app_tables.maintenance.search(owner=owner))
    except AttributeError as e:  # the table arrives with the Schema Mismatch; the checks must go on without it
        print("maintenance table missing: %r" % (e,))
        return []


def active_for(site, now=None, rows=None):
    """{"title", "end", "public"} of the window that covers this site right now, or None."""
    now = now or C.now()
    for w in (rows_for(site["owner"]) if rows is None else rows):
        if not covers(w, site):
            continue
        when = _when(w, now)
        if when and when[0] <= now:
            return {"title": w["title"], "end": when[1], "public": bool(w["public"])}
    return None


def public_for(owner, sites, now=None):
    """What a status page announces: open or coming (14 days) public windows that touch these sites."""
    now = now or C.now()
    out = []
    for w in rows_for(owner):
        if not w["public"]:
            continue
        names = [s["name"] for s in sites if covers(w, s)]
        when = _when(w, now)
        if names and when and when[0] < now + dt.timedelta(days=14):
            out.append({"title": w["title"], "note": w["note"] or "", "start": C.iso(when[0]), "end": C.iso(when[1]),
                        "now": when[0] <= now, "sites": names, "repeat": REPEATS.get(w["repeat"] or "", "")})
    return sorted(out, key=lambda x: x["start"])


def to_dict(w, sites, me=None, now=None):
    now = now or C.now()
    when = _when(w, now)
    names = [s["name"] for s in sites if covers(w, s)]
    return {"id": w.get_id(), "title": w["title"], "note": w["note"] or "", "site_ids": list(w["site_ids"] or []), "tag": w["tag"] or "",
            "starts": C.iso(C.utc(w["starts"])), "minutes": w["minutes"], "repeat": w["repeat"] or "", "public": bool(w["public"]),
            "repeat_label": REPEATS.get(w["repeat"] or "", ""), "names": names, "all": not (w["site_ids"] or w["tag"]),
            "next_start": C.iso(when[0]) if when else None, "next_end": C.iso(when[1]) if when else None,
            "active": bool(when and when[0] <= now), "over": when is None, "can_edit": C.can_edit(w, me), "demo": bool(w["is_demo"])}


@anvil.server.callable(require_user=True)
def list_maintenance(sample=None):
    me = C.require_user()
    owners, mode = C.scope(me, sample)
    now, out, sites = C.now(), [], []
    for o in owners:
        mine = list(app_tables.sites.search(tables.order_by("name"), owner=o))
        sites += mine
        out += [to_dict(w, mine, me, now) for w in rows_for(o)]
    out.sort(key=lambda w: (w["over"], not w["active"], w["next_start"] or w["starts"]))
    return {"mode": mode, "windows": out, "sites": [{"id": s.get_id(), "name": s["name"], "host": s["url"]} for s in sites],
            "tags": sorted({t for s in sites for t in (s["tags"] or [])}), "repeats": [[v, k] for k, v in REPEATS.items()]}


def _clean(data, me):
    title = C.text(data.get("title"), 80)
    if len(title) < 2:
        return None, "Say what the work is, for example “Server move”."
    repeat = data.get("repeat") or ""
    if repeat not in REPEATS:
        return None, "Pick how often it happens."
    try:
        starts = C.utc(dt.datetime.fromisoformat(str(data.get("starts") or "").replace("Z", "+00:00")))
        minutes = int(data.get("minutes") or 0)
    except (TypeError, ValueError):
        return None, "Pick when it starts and how long it takes."
    if starts is None or not 5 <= minutes <= MAX_MINUTES[repeat]:
        return None, "It can last from 5 minutes to %s." % {"": "7 days", "daily": "12 hours", "weekly": "3 days", "monthly": "7 days"}[repeat]
    if not repeat and starts + dt.timedelta(minutes=minutes) <= C.now():
        return None, "That time has already passed."
    if starts > C.now() + dt.timedelta(days=400):
        return None, "Pick a start within the next year."
    mine = list(app_tables.sites.search(owner=me))
    tag = C.text(data.get("tag"), 20).lower().lstrip("#")
    ids = [i for i in (data.get("site_ids") or []) if isinstance(i, str)]
    ids = [s.get_id() for s in mine if s.get_id() in ids]
    if data.get("scope") == "sites" and not ids:
        return None, "Tick at least one site."
    if data.get("scope") == "tag" and not any(tag and tag in (s["tags"] or []) for s in mine):
        return None, "None of your sites has that tag."
    scope = data.get("scope")
    return dict(title=title, note=C.text(data.get("note"), 300, multiline=True), starts=starts, minutes=minutes, repeat=repeat,
                tz=C.text(data.get("tz"), 60), tag=tag if scope == "tag" else "", site_ids=ids if scope == "sites" else [],
                public=bool(data.get("public"))), None


@anvil.server.callable(require_user=True)
def save_maintenance(data):
    me = C.require_user()
    data = data if isinstance(data, dict) else {}
    w = None
    if data.get("id"):
        w = C.row_by_id(app_tables.maintenance, data["id"])
        err = C.edit_error(w, me)
        if err:
            return C.fail(err)
    owner = w["owner"] if w is not None else me
    if not C.has_fleet(owner):
        return C.fail("Add a site first: planned work is always about one of your sites.")
    fields, err = _clean(data, owner)
    if err or fields is None:
        return C.fail(err)
    if w is None:
        if len(app_tables.maintenance.search(owner=me)) >= MAX_WINDOWS:
            return C.fail("You have %d windows already. Remove one that's over first." % MAX_WINDOWS)
        w = app_tables.maintenance.add_row(owner=me, created=C.now(), is_demo=False, **fields)
    else:
        w.update(**fields)
    return C.ok(id=w.get_id())


@anvil.server.callable(require_user=True)
def end_maintenance(window_id):
    """"Work is done": a one-off window ends now; a repeating one skips to its next turn by moving its start."""
    me = C.require_user()
    w = C.row_by_id(app_tables.maintenance, window_id)
    err = C.edit_error(w, me)
    if err:
        return C.fail(err)
    now = C.now()
    when = _when(w, now)
    if not when or when[0] > now:
        return C.fail("That window isn't open right now.")
    if w["repeat"]:
        nxt = occurrence(w["starts"], w["minutes"], w["repeat"], w["tz"] or "", when[1])
        if nxt:
            w["starts"] = nxt[0]
    else:
        w["minutes"] = max(0, int((now - C.utc(w["starts"])).total_seconds() // 60))
    for s in app_tables.sites.search(owner=w["owner"], status="maintenance"):
        if covers(w, s):
            s["next_check"] = now   # look again on the next robot run
    return C.ok()


@anvil.server.callable(require_user=True)
def delete_maintenance(window_id):
    me = C.require_user()
    w = C.row_by_id(app_tables.maintenance, window_id)
    if w is None:
        return C.ok()
    err = C.edit_error(w, me)
    if err:
        return C.fail(err)
    w.delete()
    return C.ok()
