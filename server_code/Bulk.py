"""Add many sites at once: paste a list, or the CSV another monitor exported. Nothing is saved until bulk_add, which reads
the same text again, so what was previewed is what gets added.

Understood: one address per line; "address, name, #tag"; a client list as people write it ("Harbor Dental (harbordental.com)",
"Maple Law, info@maplelaw.com": the part after the @ is their website unless it's a mail provider); CSV with a header (UptimeRobot, Better Stack, Pingdom and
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


# mail providers: an address there says nothing about the client's own website
MAILBOXES = re.compile(r"(?i)^(gmail|googlemail|outlook|hotmail|live|msn|yahoo|ymail|icloud|me|mac|aol|gmx|web|t-online|orange|free|laposte|videotron|sympatico|inbox|mail|proton|protonmail|pm|fastmail|zoho|yandex|bk|list|comcast|verizon|att|btinternet)\.[a-z.]{2,8}$")
LINE_END = re.compile(r"\.(?:[a-z]{2,24}|xn--[a-z0-9-]+)$")


def _bare(word):
    return (word or "").strip().strip("()[]<>{}\"\u201c\u201d'`,;!").rstrip(".:")


def _looks_like_url(cell):
    c = _bare(cell)
    url = Probe.normalize_url(c) if "." in c and "@" not in c else None
    return bool(url and ("://" in c or LINE_END.search(Probe.host_of(url)) or re.match(r"^[\d.]+(:\d+)?(/|$)", c)))


def _from_mail(word):
    """info@maplelaw.com -> maplelaw.com, or "" for Gmail and friends."""
    m = re.match(r"^(?:mailto:)?[^@\s]+@([a-z0-9.-]+\.[a-z]{2,24})$", _bare(word).lower())
    return m.group(1) if m and not MAILBOXES.match(m.group(1)) else ""


def _free_text(words):
    """(address, the words that are left) from one line as a person wrote it."""
    sure = [w for w in words if _looks_like_url(w)]
    if sure:
        hit = next((w for w in sure if "://" in w or _bare(w).lower().startswith("www.")), sure[-1])
        return _bare(hit), [w for w in words if w != hit and "@" not in w]
    for w in words:
        if _from_mail(w):
            return _from_mail(w), [x for x in words if x != w]
    return (_bare(words[0]) if len(words) == 1 else ""), [w for w in words if "@" not in w]


def _tidy(name):
    return re.sub(r"^[\s\-*\u2022\u2013\u2014|:.)\d]*(?=\D)|[\s\-\u2013\u2014|:,(]+$", "", " ".join(name.split())) if not name.strip().isdigit() else ""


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
        url, rest = _free_text(words)
        return url or row[0], _tidy(" ".join(w for w in rest if not w.startswith("#"))), [w[1:] for w in rest if w.startswith("#")]
    hit = next((c for c in row if _looks_like_url(c)), None)
    if hit is None:       # no cell is an address by itself: "Harbor Dental (harbordental.com)", "info@maplelaw.com"
        hit = next((c for c in row if _free_text(c.split())[0] and (len(c.split()) > 1 or "@" in c)), row[0])
        url, left = _free_text(hit.split())
        row = [_tidy(" ".join(left)) if c == hit else c for c in row] if url else row
        url = url or row[0]
    else:
        url = _bare(hit)
    rest = [c for c in row if c and c != hit and "@" not in c]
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
            next_check=now, fails=0, slow_streak=0, created=now, is_demo=False)
        ids.append(row.get_id())
    Alerts.default_playbook(me)
    anvil.server.launch_background_task("bot_first_visit", ids)
    return C.ok(added=len(todo), ids=ids)


@anvil.server.callable(require_user=True)
def bulk_progress(ids):
    """What the robots have filled in so far for sites that were just added: name, first visit, certificate and domain dates."""
    me = C.require_user()
    out = []
    for i in (ids if isinstance(ids, (list, tuple)) else [])[:MAX_LINES]:
        s = C.row_by_id(app_tables.sites, i)
        if s is None or not C.can_view(s, me):
            continue
        out.append({"id": i, "name": s["name"], "host": Probe.host_of(s["url"]), "status": s["status"] or "pending", "ms": s["last_ms"], "error": s["last_error"] or "",
                    "ssl_days": Monitor.days_left(s["ssl_expires"]), "ssl_error": s["ssl_error"] or "", "domain_days": Monitor.days_left(s["domain_expires"]),
                    "domain_error": s["domain_error"] or "", "https": (s["url"] or "").startswith("https"), "done": s["inspected"] is not None and s["last_check"] is not None})
    return C.ok(sites=out, done=all(x["done"] for x in out))
