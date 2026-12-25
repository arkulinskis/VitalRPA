"""Add many sites at once: paste a list, or the CSV another monitor exported. Nothing is saved until bulk_add, which reads
the same text again, so what was previewed is what gets added.

Understood: one address per line; "address, name, #tag"; CSV with a header (UptimeRobot, Better Stack, Pingdom and
spreadsheets all have a column called something like URL and one like Name).
"""
import csv
import datetime as dt
import io
import re

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Alerts, Limits, Monitor, Probe

MAX_LINES, MAX_CHARS = 200, 60000
URL_HEADS = ("url", "url/ip", "address", "website", "site", "link", "host", "hostname", "domain", "monitor url")
NAME_HEADS = ("friendly name", "name", "friendly_name", "title", "label", "monitor", "monitor name", "pronounceable name", "pronounceable_name")
TAG_HEADS = ("tag", "tags", "group", "client", "folder")


def _tags(raw):
    out = []
    for t in re.split(r"[,;|]|\s+#|^#", raw or ""):
        t = C.text(t, 20).lower().lstrip("#").replace(" ", "-")
        if t and t not in out:
            out.append(t)
    return out[:6]


def _looks_like_url(cell):
    c = (cell or "").strip()
    return bool("." in c and Probe.normalize_url(c))


def _cells(text):
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    delim = max(",;\t", key=first.count)
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in row)]


def _head(row):
    low = [c.lower().lstrip("\ufeff") for c in row]
    find = lambda names: next((low.index(n) for n in names if n in low), None)
    url = find(URL_HEADS)
    return None if url is None else (url, find(NAME_HEADS), find(TAG_HEADS))


def _line(row):
    """(address, name, tags) from a row without a header."""
    if len(row) == 1:
        words = row[0].split()
        url = next((w for w in words if _looks_like_url(w)), words[0] if words else "")
        rest = [w for w in words if w != url]
        return url, " ".join(w for w in rest if not w.startswith("#")), [w[1:] for w in rest if w.startswith("#")]
    url = next((c for c in row if _looks_like_url(c)), row[0])
    rest = [c for c in row if c and c != url]
    tags = [t for c in rest if c.startswith("#") for t in _tags(c)]
    names = [c for c in rest if not c.startswith("#") and not re.match(r"^[\d.,:%\s-]+$", c)]
    return url, names[0] if names else "", tags


def parse(text, have_urls, room):
    """[{line, url, name, tags, state: ok | dup | bad | over, why}]"""
    rows = _cells(text)
    head = _head(rows[0]) if rows else None
    out, seen = [], set(have_urls)
    for i, row in enumerate(rows[1:] if head else rows):
        if head:
            pick = lambda k: row[k] if k is not None and k < len(row) else ""
            raw, name, tags = pick(head[0]), pick(head[1]), _tags(pick(head[2]))
        else:
            raw, name, tags = _line(row)
        url = Probe.normalize_url(raw)
        r = {"line": i + 1, "url": url or C.text(raw, 120), "name": C.text(name, 60), "tags": tags, "state": "ok", "why": ""}
        if not url:
            r.update(state="bad", why="Not a public web address")
        elif url in seen:
            r.update(state="dup", why="Already on your list")
        elif room <= 0:
            r.update(state="over", why="More than your plan holds")
        else:
            seen.add(url)
            room -= 1
        if url and not r["name"]:
            h = Probe.host_of(url)
            r["name"] = h[4:] if h.startswith("www.") else h
        out.append(r)
    return out


def _read(text, me):
    text = str(text or "")
    if not text.strip():
        return None, None, "Paste your addresses first, one per line."
    if len(text) > MAX_CHARS:
        return None, None, "That's a very long list. Paste up to %d sites at a time." % MAX_LINES
    mine = list(app_tables.sites.search(owner=me))
    try:
        rows = parse(text, [s["url"] for s in mine], Limits.sites(me) - len(mine))
    except csv.Error:
        return None, None, "That file isn't a list we can read. Try pasting the addresses, one per line."
    if len(rows) > MAX_LINES:
        return None, None, "That's %d lines. Paste up to %d at a time." % (len(rows), MAX_LINES)
    return rows, mine, None


@anvil.server.callable(require_user=True)
def bulk_preview(text):
    me = C.require_user()
    rows, mine, err = _read(text, me)
    if err or rows is None or mine is None:
        return C.fail(err)
    count = {k: sum(1 for r in rows if r["state"] == k) for k in ("ok", "dup", "bad", "over")}
    return C.ok(rows=rows, count=count, plan=Limits.summary(me, len(mine)))


@anvil.server.callable(require_user=True)
def bulk_limits():
    me = C.require_user()
    return dict(Limits.summary(me, len(app_tables.sites.search(owner=me))), intervals=Monitor.INTERVALS)


@anvil.server.callable(require_user=True)
def bulk_add(text, interval_min=60, tag="", leave_out=()):
    """Adds every line that is "ok" and not in leave_out (line numbers). The robots visit them right away, in the background."""
    me = C.require_user()
    rows, mine, err = _read(text, me)
    if err or rows is None or mine is None:
        return C.fail(err)
    if interval_min not in Monitor.INTERVALS:
        return C.fail("Pick how often the robots should check.")
    skip = set(leave_out or [])
    todo = [r for r in rows if r["state"] == "ok" and r["line"] not in skip]
    if not todo:
        return C.fail("There's nothing new to add in this list.")
    fast = sum(1 for s in mine if (s["interval_min"] or 60) < Limits.FAST_MIN)
    if interval_min < Limits.FAST_MIN and fast + len(todo) > Limits.FAST_SITES:
        err = Limits.fast_error(me, [{"interval_min": interval_min}] * (fast + len(todo)), interval_min)
        if err:
            return C.fail("Up to %d sites can be checked faster than every %d minutes. Pick 15 minutes or slower for this list."
                          % (Limits.FAST_SITES, Limits.FAST_MIN))
    if C.rate_limited("bulk_add", 10, 3600):
        return C.fail("That's a lot of lists in one hour. Try again a bit later.")
    now, extra = C.now(), _tags("#" + tag if tag else "")
    ids = []
    for i, r in enumerate(todo):
        row = app_tables.sites.add_row(
            owner=me, name=r["name"], url=r["url"], site_key=C.token(10, "vr_"), interval_min=interval_min, keyword=None, expect_status=None,
            slow_ms=3000, quiet_hours=0, tags=list(dict.fromkeys(extra + r["tags"]))[:6], paused=False, status="pending", status_since=now,
            next_check=now + dt.timedelta(seconds=i), fails=0, slow_streak=0, created=now, is_demo=False)
        ids.append(row.get_id())
    Alerts.default_playbook(me)
    anvil.server.launch_background_task("bot_first_visit", ids)
    return C.ok(added=len(todo))
