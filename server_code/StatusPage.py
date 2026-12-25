"""Status pages: public pages (#status/<slug>) that customers can bookmark during an outage, one per client if you like.
Each shows only what the owner chose: site names, today's state, 90 days of uptime, recent outages, planned work and the
updates the owner writes. Never addresses, notes, emails or traffic.

Also public, for a page that is public:
  /_/api/status.rss?p=<slug>            updates and outages as a feed
  /_/api/badge.svg?p=<slug>[&s=<id>]    a small live badge for a website footer (the whole page, or one site)
"""
import datetime as dt
import hashlib
import re
from email.utils import format_datetime

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables
import anvil.tables.query as q

from . import common as C
from . import DemoData, Lifetime, Limits, Maintenance

RESERVED = {"admin", "api", "app", "status", "vitalrpa", "login", "signup", "help", "support", "www", "demo", "test"}
STATE = {"up": "operational", "slow": "degraded", "retrying": "operational", "down": "outage", "paused": "maintenance",
         "pending": "waiting", "maintenance": "maintenance", "blocked": "operational"}
UPDATE_STATES = {"investigating": "Investigating", "identified": "Cause found", "monitoring": "Watching the fix", "resolved": "Resolved",
                 "notice": "Notice"}
GONE = "There's no public status page at this address."


# ----------------------------------------------------------------------------------------------- reading a page
def _sites(page):
    ids, tag, out = page["site_ids"] or [], C.col(page, "tag") or "", []
    for s in app_tables.sites.search(tables.order_by("name"), owner=page["owner"]):
        if s.get_id() in ids or (tag and tag in (s["tags"] or [])):
            out.append(s)
    order = {i: n for n, i in enumerate(ids)}
    return sorted(out, key=lambda s: order.get(s.get_id(), 999))


def _site_ref(site):
    """A public name for a site in badge links: says nothing about the row behind it."""
    return hashlib.sha256(("badge" + site.get_id()).encode()).hexdigest()[:10]


def _state(site, windows=None):
    if site["status"] in ("up", "slow", "pending", "retrying") and Maintenance.active_for(site, rows=windows):
        return "maintenance"
    return STATE.get(site["status"] or "pending", "operational")


def _overall(states):
    if states and all(s == "waiting" for s in states):
        return "waiting"
    return next((s for s in ("outage", "degraded", "maintenance") if s in states), "operational")


def _uptime(site, days):
    rows = app_tables.daily.search(site=site, day=q.greater_than(C.today() - dt.timedelta(days=days)))
    tot = fails = 0
    by_day = {}
    for d in rows:
        n, f = d["checks"] or 0, d["fails"] or 0
        tot, fails = tot + n, fails + f
        by_day[d["day"]] = (n, f)
    return (None if not tot else round(100.0 * (tot - fails) / tot, 2)), by_day


def _updates(page, days=30, limit=20):
    since = C.now() - dt.timedelta(days=days)
    try:
        rows = [u for u in app_tables.status_updates.search(page=page) if u["resolved"] is None or C.utc(u["resolved"]) > since]
    except AttributeError as e:  # the table arrives with the Schema Mismatch
        print("status_updates table missing: %r" % (e,))
        return []
    rows.sort(key=lambda u: (u["resolved"] is None, C.utc(u["created"])), reverse=True)
    return rows[:limit]


def _update_dict(u):
    return {"id": u.get_id(), "title": u["title"], "state": u["state"], "state_label": UPDATE_STATES.get(u["state"], u["state"]),
            "open": u["resolved"] is None, "created": C.iso(u["created"]), "resolved": C.iso(u["resolved"]),
            "entries": [dict(e, label=UPDATE_STATES.get(e.get("state"), "")) for e in reversed(u["entries"] or [])]}


def _outages(sites, days=14):
    since, out = C.now() - dt.timedelta(days=days), []
    for s in sites:
        for i in app_tables.incidents.search(site=s, started=q.greater_than(since)):
            if i["kind"] in ("down", "slow"):
                out.append({"title": i["title"], "severity": i["severity"], "started": C.iso(i["started"]),
                            "resolved": C.iso(i["resolved"]), "resolution": i["resolution"] or ""})
    return sorted(out, key=lambda x: x["started"], reverse=True)


def _public_page(slug):
    slug = C.text(slug, 40).lower()
    return app_tables.status_pages.get(slug=slug) if slug else None


def _branded(page):
    """The "checked by VitalRPA" line can only be hidden while the owner has the Agency pack."""
    return not (bool(C.col(page, "hide_brand")) and Lifetime.unlocked(page["owner"]))


@anvil.server.callable
def get_status_page(slug):
    DemoData.ensure_loaded()
    page, me = _public_page(slug), C.me()
    if page is None or not (page["public"] or (me is not None and page["owner"] == me)):
        return C.fail(GONE)
    if page["is_demo"]:
        DemoData.ensure_extras()
        DemoData.keep_alive()
    today, rows, sites = C.today(), [], _sites(page)
    windows = Maintenance.rows_for(page["owner"])
    for s in sites:
        up, by_day = _uptime(s, 90)
        bars = []
        for back in range(89, -1, -1):
            day = today - dt.timedelta(days=back)
            n, f = by_day.get(day, (0, 0))
            bars.append({"day": day.isoformat(), "pct": None if not n else round(100.0 * (n - f) / n, 2), "fails": f})
        rows.append({"name": s["name"], "state": _state(s, windows), "uptime": up, "bars": bars, "ref": _site_ref(s)})
    return C.ok(page={"id": page.get_id(), "title": page["title"], "intro": page["intro"] or "", "slug": page["slug"], "public": bool(page["public"]),
                      "overall": _overall([r["state"] for r in rows]), "sites": rows, "incidents": _outages(sites)[:20], "updated": C.iso(C.now()),
                      "updates": [_update_dict(u) for u in _updates(page)], "planned": Maintenance.public_for(page["owner"], sites),
                      "api": C.origin() + "/_/api/", "branded": _branded(page),
                      "mine": me is not None and page["owner"] == me, "demo": bool(page["is_demo"])})


# ----------------------------------------------------------------------------------------------- the owner's pages
@anvil.server.callable(require_user=True)
def list_status_pages():
    me = C.require_user()
    DemoData.ensure_loaded()
    sites = list(app_tables.sites.search(tables.order_by("name"), owner=me))
    pages = []
    for p in app_tables.status_pages.search(tables.order_by("created"), owner=me):
        shown, windows = _sites(p), Maintenance.rows_for(me)
        pages.append({"id": p.get_id(), "slug": p["slug"], "title": p["title"], "intro": p["intro"] or "", "site_ids": list(p["site_ids"] or []),
                      "tag": C.col(p, "tag") or "", "hide_brand": bool(C.col(p, "hide_brand")), "public": bool(p["public"]),
                      "count": len(shown), "overall": _overall([_state(s, windows) for s in shown]),
                      "open_updates": sum(1 for u in _updates(p) if u["resolved"] is None)})
    base = re.sub(r"[^a-z0-9]+", "-", (C.name_of(me) or "my").lower()).strip("-")[:30] or "my-sites"
    sample = app_tables.status_pages.get(slug="northwind")
    return {"pages": pages, "sites": [{"id": s.get_id(), "name": s["name"], "host": s["url"]} for s in sites],
            "tags": sorted({t for s in sites for t in (s["tags"] or [])}), "max_pages": Limits.pages(me),
            "suggest": {"slug": base + "-status", "title": "%s status" % C.name_of(me)},
            "sample_slug": sample["slug"] if sample is not None and sample["public"] else None}


@anvil.server.callable(require_user=True)
def save_status_page(data):
    me = C.require_user()
    data = data if isinstance(data, dict) else {}
    slug = C.text(data.get("slug"), 40).lower()
    if not re.match(r"^[a-z0-9][a-z0-9-]{2,39}$", slug) or slug in RESERVED:
        return C.fail("The address needs 3 to 40 letters, digits or dashes (and a few words are reserved).")
    title = C.text(data.get("title"), 80)
    if len(title) < 2:
        return C.fail("Give the page a title.")
    page = None
    if data.get("id"):
        page = C.row_by_id(app_tables.status_pages, data["id"])
        if page is None or page["owner"] != me:
            return C.fail("That status page isn't yours, or it no longer exists.")
    taken = app_tables.status_pages.get(slug=slug)
    if taken is not None and taken != page:
        return C.fail("Someone already uses that address. Try another.")
    mine = list(app_tables.sites.search(owner=me))
    wanted = [i for i in (data.get("site_ids") or []) if isinstance(i, str)]
    ids = [s.get_id() for s in mine if s.get_id() in wanted][:50]
    tag = C.text(data.get("tag"), 20).lower().lstrip("#")
    if tag and not any(tag in (s["tags"] or []) for s in mine):
        return C.fail("None of your sites has the tag #%s." % tag)
    hide = bool(data.get("hide_brand"))
    if hide and not (page is not None and C.col(page, "hide_brand")) and not Lifetime.unlocked(me):
        return C.fail("Your own branding is part of the Agency pack.")
    fields: dict = dict(slug=slug, title=title, intro=C.text(data.get("intro"), 400, multiline=True), site_ids=ids, public=bool(data.get("public")),
                        tag=tag, hide_brand=hide)
    if page is None:
        n, cap = len(app_tables.status_pages.search(owner=me)), Limits.pages(me)
        if n >= cap:
            return C.fail("You have %d status pages, the most one account can have." % n if cap == Limits.MAX_PAGES
                          else "One status page is free. The Agency pack gives you one per client, up to %d." % Limits.MAX_PAGES)
        page = app_tables.status_pages.add_row(owner=me, created=C.now(), is_demo=False, **fields)
    else:
        page.update(**fields)
    return C.ok(slug=slug, id=page.get_id())


@anvil.server.callable(require_user=True)
def delete_status_page(page_id):
    me = C.require_user()
    page = C.row_by_id(app_tables.status_pages, page_id)
    if page is None:
        return C.ok()
    err = C.edit_error(page, me)
    if err:
        return C.fail(err)
    for u in app_tables.status_updates.search(page=page):
        u.delete()
    page.delete()
    return C.ok()


# ----------------------------------------------------------------------------------------------- updates the owner writes
@anvil.server.callable(require_user=True)
def post_status_update(page_id, data):
    """A new update on a page, or (data["id"]) the next entry of one that's open."""
    me = C.require_user()
    data = data if isinstance(data, dict) else {}
    page = C.row_by_id(app_tables.status_pages, page_id)
    err = C.edit_error(page, me)
    if err or page is None:
        return C.fail(err)
    st = data.get("state")
    if st not in UPDATE_STATES:
        return C.fail("Pick where things stand.")
    text = C.text(data.get("text"), 1000, multiline=True)
    if len(text) < 3:
        return C.fail("Write a sentence or two for your customers.")
    if C.rate_limited("status_update", 40, 3600):
        return C.fail("That's a lot of updates in one hour. Try again a bit later.")
    now = C.now()
    entry = {"at": C.iso(now), "state": st, "text": text}
    done = now if st in ("resolved", "notice") else None
    if data.get("id"):
        u = C.row_by_id(app_tables.status_updates, data["id"])
        if u is None or u["page"] != page:
            return C.fail("That update no longer exists.")
        entries = list(u["entries"] or [])
        if len(entries) >= 40:
            return C.fail("This one has a lot of entries already. Start a new update.")
        u.update(state=st, entries=entries + [entry], updated=now, resolved=done)
    else:
        title = C.text(data.get("title"), 120)
        if len(title) < 3:
            return C.fail("Give the update a title, for example “Online shop is slow”.")
        u = app_tables.status_updates.add_row(page=page, owner=page["owner"], title=title, state=st, entries=[entry], created=now, updated=now,
                                              resolved=done, is_demo=False)
    return C.ok(update=_update_dict(u))


DRAFTS = {
    "down": ("%s is not reachable", "%s has not been answering since %s UTC. We are looking into it and will write here again as soon as we know more."),
    "slow": ("%s is slow", "Pages on %s have been loading slowly since %s UTC. We are looking for the cause and will write here again as soon as we know more."),
    "ssl": ("Security warning on %s", "Browsers may show a security warning on %s since %s UTC. We are renewing the certificate."),
}


@anvil.server.callable(require_user=True)
def draft_for_incident(incident_id):
    """The status pages that show an incident's site, and a first message in plain words. Nothing is published here."""
    me = C.require_user()
    r = C.row_by_id(app_tables.incidents, incident_id)
    err = C.edit_error(r, me)
    if err or r is None:
        return C.fail(err)
    if r["site"] is None or r["kind"] not in DRAFTS:
        return C.fail("There is nothing for customers to read about this one.")
    title, text = DRAFTS[r["kind"]]
    name, since = r["site"]["name"], C.utc(r["started"]).strftime("%H:%M")
    pages = [p for p in app_tables.status_pages.search(tables.order_by("created"), owner=me) if r["site"] in _sites(p)]
    return C.ok(pages=[{"id": p.get_id(), "title": p["title"], "public": bool(p["public"])} for p in pages],
                mine=[] if pages else [p.get_id() for p in app_tables.status_pages.search(owner=me)],
                title=title % name, text=text % (name, since))


@anvil.server.callable(require_user=True)
def delete_status_update(update_id):
    me = C.require_user()
    u = C.row_by_id(app_tables.status_updates, update_id)
    if u is None:
        return C.ok()
    err = C.edit_error(u, me)
    if err:
        return C.fail(err)
    u.delete()
    return C.ok()


# ----------------------------------------------------------------------------------------------- feed + badge
def _xml(s):
    s = re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(s or ""))
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def rss_for(page, link):
    items = []
    for u in _updates(page):
        for e in u["entries"] or []:
            when = dt.datetime.fromisoformat(e["at"])
            items.append((when, "%s: %s" % (UPDATE_STATES.get(e.get("state"), "Update"), u["title"]), e.get("text") or "", "u%s%s" % (u.get_id(), e["at"])))
    for i in _outages(_sites(page)):
        started = dt.datetime.fromisoformat(i["started"])
        items.append((started, i["title"], "Started %s UTC" % started.strftime("%d %b %Y %H:%M"), "o" + i["title"] + i["started"]))
        if i["resolved"]:
            ended = dt.datetime.fromisoformat(i["resolved"])
            items.append((ended, "Resolved: " + i["title"], "Back to normal at %s UTC" % ended.strftime("%d %b %Y %H:%M"), "r" + i["title"] + i["started"]))
    items.sort(key=lambda x: x[0], reverse=True)
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<rss version="2.0"><channel>', "<title>%s status</title>" % _xml(page["title"]),
           "<link>%s</link>" % _xml(link), "<description>%s</description>" % _xml(page["intro"] or "Updates and outages"), "<ttl>5</ttl>"]
    for when, title, text, key in items[:50]:
        out.append("<item><title>%s</title><link>%s</link><description>%s</description><pubDate>%s</pubDate><guid isPermaLink=\"false\">%s</guid></item>"
                   % (_xml(title), _xml(link), _xml(text), format_datetime(when), hashlib.sha256(key.encode()).hexdigest()[:24]))
    out.append("</channel></rss>")
    return "\n".join(out)


@anvil.server.http_endpoint("/status.rss")
def status_rss(p=None, **kw):
    page = _public_page(p)
    if page is None or not page["public"]:
        return anvil.server.HttpResponse(404, GONE)
    body = rss_for(page, "%s/#status/%s" % (C.origin(), page["slug"]))
    return anvil.server.HttpResponse(200, body, headers={"Content-Type": "application/rss+xml; charset=utf-8", "Cache-Control": "public, max-age=300"})


BADGE = {"waiting": ("not checked yet", "#4a5568"), "operational": ("all good", "#0f7a37"), "degraded": ("slow", "#9a5b00"), "maintenance": ("planned work", "#4a5568"), "outage": ("down", "#cf2330")}


def badge_svg(label, state, uptime):
    word, color = BADGE.get(state, BADGE["operational"])
    value = word if state != "operational" or uptime is None else ("%.2f" % uptime).rstrip("0").rstrip(".") + "% uptime"
    label = label if len(label) <= 28 else label[:27] + "\u2026"
    lw, vw = int(len(label) * 6.6) + 32, int(len(value) * 6.6) + 18
    w = lw + vw
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="24" role="img" aria-label="{a}"><title>{a}</title>'
            '<clipPath id="r"><rect width="{w}" height="24" rx="5"/></clipPath><g clip-path="url(#r)"><rect width="{w}" height="24" fill="#1b2430"/>'
            '<rect x="{lw}" width="{vw}" height="24" fill="{c}"/></g>'
            '<path d="M8 12h3.5l2-5 3 10 2-5H22" fill="none" stroke="#2bd38a" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'
            '<g fill="#fff" font-family="Verdana,DejaVu Sans,sans-serif" font-size="11"><text x="27" y="16" textLength="{lt}" lengthAdjust="spacingAndGlyphs">{l}</text>'
            '<text x="{vx}" y="16" textLength="{vt}" lengthAdjust="spacingAndGlyphs">{v}</text></g></svg>').format(
                w=w, lw=lw, vw=vw, c=color, l=_xml(label), v=_xml(value), a=_xml("%s: %s" % (label, value)), vx=lw + 9, lt=lw - 34, vt=vw - 18)


@anvil.server.http_endpoint("/badge.svg")
def status_badge(p=None, s=None, **kw):
    page = _public_page(p)
    head = {"Content-Type": "image/svg+xml; charset=utf-8", "Cache-Control": "public, max-age=300"}
    if page is None or not page["public"]:
        return anvil.server.HttpResponse(404, badge_svg("status page", "maintenance", None).replace("planned work", "not found"), headers=head)
    sites = _sites(page)
    if s:
        sites = [x for x in sites if _site_ref(x) == s]
        if not sites:
            return anvil.server.HttpResponse(404, badge_svg("site", "maintenance", None).replace("planned work", "not found"), headers=head)
    windows, ups = Maintenance.rows_for(page["owner"]), [u for u in (_uptime(x, 90)[0] for x in sites) if u is not None]
    svg = badge_svg(sites[0]["name"] if s else page["title"], _overall([_state(x, windows) for x in sites]), round(sum(ups) / len(ups), 2) if ups else None)
    return anvil.server.HttpResponse(200, svg, headers=head)
