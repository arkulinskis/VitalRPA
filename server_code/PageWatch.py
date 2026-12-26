"""PageWatch: pages watched for two things that a "200 OK" hides: they suddenly look different, or they got slow.

One visit serves both. Everything is measured from our own server and said as such:
  look    the page's text blocks, structure, images and style files, compared with how it was. No picture is involved.
  speed   time to the first byte (connection included), size of the HTML, and the files the HTML asks for. Not the time a
          visitor's browser needs (the beacon measures that).
Real pictures exist only when the customer's browser script sends them (RunnerKit); they are compared as a grid of colour cells and always
called "picture", never mixed with the look above.

What always changes is left out: digits are ignored, two visits seconds apart show which blocks change by themselves, blocks that change
three visits in a row are dropped, and the owner can name classes to skip. A change is only reported when the next visit, 10 minutes later, sees it too.
"""
import base64
import datetime as dt
import hashlib
import re
import threading
import time
import urllib.parse

import anvil
import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables
import anvil.tables.query as q

from . import common as C
from . import Alerts, Incidents, Limits, Maintenance, PageRead, Probe, Walker

EVERY = [360, 720, 1440]
AGAIN_MIN = 10
SENSE = {"big": (40, 30), "normal": (20, 12), "all": (5, 3)}   # look score, picture share (percent) that count as "different"
SENSE_LABELS = [("Big changes only", "big"), ("Normal", "normal"), ("Every little thing", "all")]
KEEP = 60
SIDE_BY_SIDE = 4
VISIT_MAX_S = 45
COLS = 32


# ----------------------------------------------------------------------------------------------- one visit (network only)
def _h(s):
    return hashlib.sha256(s.encode("utf-8", "replace")).hexdigest()[:12]


def _plain(text):
    return re.sub(r"\d+", "#", PageRead.squash(text).lower())


def _file(url):
    """An address without its version (?ver=6.4, .a1b2c3d4.css), so a new build is not a new file."""
    u = urllib.parse.urlsplit(url)
    return u.netloc + re.sub(r"[.-][0-9a-f]{8,}(?=\.)", "", u.path)


def _name(f):
    return (f.rsplit("/", 1)[-1] or f)[:60]


def print_of(page, html_bytes):
    """What is kept of a page to compare it later."""
    blocks: dict = {}
    for path, text in page.blocks:
        key = _h(path + "|" + _plain(text))
        if key not in blocks:
            blocks[key] = [_h(path), text[:90], len(text)]
    n = page.requests()
    return {"title": page.title[:120], "blocks": blocks, "skeleton": page.skeleton, "styles": sorted({_file(u) for u in page.styles}),
            "scripts": sorted({_file(u) for u in page.scripts})[:120], "images": sorted({_file(u) for u in page.images})[:200],
            "words": len(page.text), "kb": round(html_bytes / 1024.0, 1), "requests": n, "js": page.needs_js(), "noindex": "noindex" in page.robots}


def visit(url, ignore=(), twice=True):
    """{"error"} or {"print", "ttfb", "ms", "kb", "all", "noisy"}. Two loads: the quicker one is the speed, the difference is the noise."""
    s = Walker.Session(None, timeout=12, max_s=VISIT_MAX_S - 5, agent=Probe.UA)
    loads = []
    for k in range(2 if twice else 1):
        if k:
            time.sleep(1.5)
        try:
            r = s.open(url)
        except Walker.Stop as e:
            return {"error": e.note}
        if not r["code"] or r["code"] >= 400 or r["error"]:
            return {"error": r["error"] or "HTTP %s" % r["code"]}
        if "challenge" in (r["headers"].get("cf-mitigated") or "").lower():
            return {"error": "A firewall asked the robot to prove it's human"}
        loads.append((r, PageRead.read(r["html"], r["url"], ignore)))
    r, page = loads[-1]
    now = print_of(page, r["bytes"])
    now["css"] = _styles(s, page, r["url"])
    noisy = []
    if len(loads) == 2:
        first = print_of(loads[0][1], loads[0][0]["bytes"])
        for a, b in ((first, now), (now, first)):
            noisy += [v[0] for k, v in a["blocks"].items() if k not in b["blocks"]]
            noisy += ["img:" + x for x in a["images"] if x not in b["images"]]
    best = min(loads, key=lambda x: x[0]["ttfb"] or 10 ** 6)[0]
    return {"print": now, "ttfb": best["ttfb"], "ms": best["ms"], "kb": now["kb"], "all": now["requests"]["all"], "noisy": sorted(set(noisy))[:80], "broken": Probe.broken_text(r["html"])}


def _styles(s, page, base):
    """The page's own style files (4 at most): do they still load, how big are they? A lost style file is the classic broken update."""
    own, out = Probe.registrable_domain(Probe.host_of(base)), {}
    for u in list(dict.fromkeys(page.styles)):
        if len(out) >= 4:
            break
        if Probe.registrable_domain(Probe.host_of(u)) != own:
            continue
        try:
            r = s.open(u, max_bytes=600 * 1024)
        except Walker.Stop:
            break
        out[_file(u)] = {"code": r["code"], "kb": round(r["bytes"] / 1024.0, 1), "h": _h(r["html"])}
    return out


# ----------------------------------------------------------------------------------------------- what changed
def _share_gone(a, b, weight):
    """How much of a (weighted) is not in b, both ways, 0 to 1."""
    total = sum(weight(x) for x in set(a) | set(b)) or 1
    return sum(weight(x) for x in set(a) ^ set(b)) / float(total)


def compare(old, new, noise=()):
    """{"score": 0-100, "items": [{"what", "weight"}], "paths": [...]} between two prints. paths = the places in the text that changed."""
    noise = set(noise or ())
    a = {k: v for k, v in old["blocks"].items() if v[0] not in noise}
    b = {k: v for k, v in new["blocks"].items() if v[0] not in noise}
    img_a, img_b = [x for x in old["images"] if "img:" + x not in noise], [x for x in new["images"] if "img:" + x not in noise]
    size = lambda k: (a.get(k) or b.get(k) or [0, "", 1])[2]
    text = _share_gone(a, b, size) if a or b else 0.0
    sk_a, sk_b = old["skeleton"], new["skeleton"]
    total = sum(max(sk_a.get(t, 0), sk_b.get(t, 0)) for t in set(sk_a) | set(sk_b)) or 1
    struct = sum(abs(sk_a.get(t, 0) - sk_b.get(t, 0)) for t in set(sk_a) | set(sk_b)) / float(total)
    images = _share_gone(img_a, img_b, lambda x: 1) if img_a or img_b else 0.0
    items: list = []
    say = lambda weight, what: items.append({"what": what, "weight": weight})
    floor = 0
    css_a, css_b = old.get("css") or {}, new.get("css") or {}
    for f, x in css_a.items():
        y = css_b.get(f)
        fine = x["code"] and x["code"] < 400
        if y is None and f not in new["styles"]:
            floor = max(floor, 45 if len(css_a) <= 2 else 25)
            say(3, "The style file %s is gone from the page" % _name(f))
        elif y is not None and fine and (not y["code"] or y["code"] >= 400):
            floor = max(floor, 70)
            say(3, "The style file %s doesn't load any more (%s)" % (_name(f), "HTTP %s" % y["code"] if y["code"] else "no answer"))
        elif y is not None and fine and y["kb"] < x["kb"] * .5 and x["kb"] > 2:
            floor = max(floor, 45)
            say(3, "The style file %s shrank from %s to %s KB" % (_name(f), x["kb"], y["kb"]))
        elif y is not None and y["h"] != x["h"]:
            floor = max(floor, 6)
            say(1, "The style file %s was changed" % _name(f))
    if old["words"] > 200 and new["words"] < old["words"] * .5:
        floor = max(floor, 70)
        say(3, "More than half of the text is gone (%d letters, was %d)" % (new["words"], old["words"]))
    if new.get("noindex") and not old.get("noindex"):
        floor = max(floor, 60)
        say(3, "The page now tells search engines to stay away (noindex)")
    if _plain(old["title"]) != _plain(new["title"]):
        floor = max(floor, 8)
        say(2, "The title was \u201c%s\u201d and is \u201c%s\u201d" % (old["title"] or "empty", new["title"] or "empty"))
    gone = sorted((v for k, v in a.items() if k not in b), key=lambda v: -v[2])
    came = sorted((v for k, v in b.items() if k not in a), key=lambda v: -v[2])
    moved = {v[0] for v in gone} & {v[0] for v in came}
    for v in gone[:6]:
        other = next((w for w in came if w[0] == v[0]), None)
        if other is not None:
            say(1, "\u201c%s\u201d now reads \u201c%s\u201d" % (_cut(v[1]), _cut(other[1])))
            came.remove(other)
        else:
            say(2, "Gone: \u201c%s\u201d" % _cut(v[1]))
    for v in came[:5]:
        say(1, "New: \u201c%s\u201d" % _cut(v[1]))
    lost, extra = [x for x in img_a if x not in img_b], [x for x in img_b if x not in img_a]
    if lost:
        say(2, "%d image%s gone: %s" % (len(lost), " is" if len(lost) == 1 else "s are", ", ".join(_name(x) for x in lost[:3])))
    if extra:
        say(1, "%d new image%s: %s" % (len(extra), "" if len(extra) == 1 else "s", ", ".join(_name(x) for x in extra[:3])))
    if struct > .1:
        say(2 if struct > .3 else 1, "The page is built differently: %d%% of its parts changed" % round(100 * struct))
    score = max(floor, round(100 * (.45 * text + .35 * struct + .2 * images)))
    items.sort(key=lambda x: -x["weight"])
    return {"score": min(100, score), "items": items[:12], "paths": sorted({v[0] for v in gone} | {v[0] for v in came} | moved)}


def _cut(s, n=60):
    return s if len(s) <= n else s[:n - 1].rstrip() + "\u2026"


def why_slower(good, now, over, extra=()):
    """The likely cause, from what is different since the last time it was within budget. Facts first; "likely" is said as likely."""
    out = []
    a, b = good.get("print") or {}, now["print"]
    fresh = [s for s in b["scripts"] if s not in (a.get("scripts") or [])]
    own = Probe.registrable_domain(b.get("host") or "")
    if fresh:
        hosts = sorted({x.split("/", 1)[0] for x in fresh if x.split("/", 1)[0] and Probe.registrable_domain(x.split("/", 1)[0]) != own})
        out.append("%d new script%s: %s%s" % (len(fresh), "" if len(fresh) == 1 else "s", ", ".join(_name(x) for x in fresh[:3]), " (from %s)" % ", ".join(hosts[:3]) if hosts else ""))
    ra, rb = a.get("requests") or {}, b["requests"]
    for kind, word in (("images", "image"), ("styles", "style file"), ("frames", "embedded page")):
        more = rb.get(kind, 0) - ra.get(kind, 0)
        if ra and more > 0:
            out.append("%d more %s%s" % (more, word, "" if more == 1 else "s"))
    if a and now["kb"] > (a.get("kb") or 0) * 1.25 and now["kb"] - (a.get("kb") or 0) > 15:
        out.append("The HTML grew from %d to %d KB" % (round(a.get("kb") or 0), round(now["kb"])))
    out += list(extra)
    if "ttfb" in over and not out:
        out.append("The page itself didn't change, so the server needs longer: look at hosting load, the cache and the database")
    return out[:6]


# ----------------------------------------------------------------------------------------------- recording a visit
def _budget_from(v):
    """A first budget with room to breathe, from the first measurement."""
    return {"budget_ms": int(max(800, round(v["ttfb"] * 1.5 / 50.0) * 50)), "budget_kb": int(max(100, round(v["kb"] * 1.4 / 10.0) * 10)), "budget_requests": int(max(20, v["all"] + 15))}


def _over(p, v):
    out = {}
    if p["budget_ms"] and v["ttfb"] > p["budget_ms"]:
        out["ttfb"] = "first byte after %d ms (budget %d)" % (v["ttfb"], p["budget_ms"])
    if p["budget_kb"] and v["kb"] > p["budget_kb"]:
        out["kb"] = "%d KB of HTML (budget %d)" % (round(v["kb"]), p["budget_kb"])
    if p["budget_requests"] and v["all"] > p["budget_requests"]:
        out["requests"] = "%d files asked for (budget %d)" % (v["all"], p["budget_requests"])
    return out


def _around(site, since):
    """What else happened since the page was last fine: deploys, and neighbours on the same server that slowed down too."""
    from . import Racks
    out = []
    dep = [d for d in app_tables.deploys.search(tables.order_by("at", ascending=False), site=site, at=q.greater_than(since))[:3]]
    if dep:
        d = dep[0]
        out.append("Version %s went live at %s UTC" % (d["version"] or "(no number)", C.utc(d["at"]).strftime("%b %d %H:%M")))
    mine = list(app_tables.sites.search(owner=site["owner"]))
    names = Racks.names_for(mine)
    key, name, shared = Racks.key_of(site, names)
    near = [s for s in mine if s != site and shared and Racks.key_of(s, names)[0] == key and s["status"] == "slow"]
    if near:
        out.append("%d other site%s on %s %s slow too, so the server is the likely cause" % (len(near), "" if len(near) == 1 else "s", name, "is" if len(near) == 1 else "are"))
    return out


def _title(p, what):
    return "%s: %s %s" % (p["site"]["name"], p["name"], what)


def record(p, v):
    """One visit's result: baseline, look, speed, incidents, next turn."""
    now, every = C.now(), p["every_min"] or 1440
    if v.get("error"):
        p.update(error=C.text(v["error"], 200), next_run=now + dt.timedelta(minutes=min(every, 60)))
        return "error"
    new = v["print"]
    new["host"] = Probe.host_of(p["url"])
    noise = dict(p["noise"] or {})
    for k in v["noisy"]:
        noise[k] = 99                                     # changed between two loads seconds apart
    quiet = [k for k, n in noise.items() if n >= 3]
    changes: dict = {"error": None, "latest": new, "latest_at": now}
    soon = False
    if not p["baseline"]:
        changes.update(baseline=new, baseline_at=now, state="same", change=None)
        if not p["budget_ms"] and not p["budget_kb"] and not p["budget_requests"]:
            changes.update(_budget_from(v))
    else:
        d = compare(p["baseline"], new, quiet)
        limit = SENSE.get(p["sensitivity"] or "normal", SENSE["normal"])[0]
        if d["score"] >= limit:
            seen = ((p["change"] or {}).get("seen") or 0) + 1
            first = (p["change"] or {}).get("first") or C.iso(now)
            changes.update(change={"score": d["score"], "items": d["items"], "seen": seen, "first": first}, state="changed" if seen >= 2 else "maybe")
            soon = seen < 2
        else:
            if d["score"]:                                # small things move along; the ones that always move become noise
                for k in d["paths"]:
                    noise[k] = noise.get(k, 0) + 1
            if p["state"] in ("changed", "maybe") or d["score"]:
                changes.update(change=None)
            changes.update(state="same")
            if p["state"] != "changed":
                changes.update(baseline=new, baseline_at=now)
    if len(noise) > 200:
        noise = dict(sorted(noise.items(), key=lambda kv: -kv[1])[:200])
    changes["noise"] = noise
    # speed
    budget = {k: changes.get(k, p[k]) for k in ("budget_ms", "budget_kb", "budget_requests")}
    over = _over(budget, v)
    had = (p["speed"] or {}).get("streak") or 0
    streak = had + 1 if over else 0
    speed = {"ttfb": v["ttfb"], "ms": v["ms"], "kb": v["kb"], "all": v["all"], "parts": new["requests"], "over": list(over.values()), "streak": streak}
    changes.update(speed=speed, speed_state="over" if streak >= 2 else "maybe" if streak else "ok")
    if over:
        good = dict(p["good"] or {})
        since = dt.datetime.fromisoformat(good["at"]) if good.get("at") else now - dt.timedelta(days=1)
        changes["cause"] = why_slower(good, v, over, _around(p["site"], since))
        soon = soon or streak < 2
    else:
        changes.update(good={"at": C.iso(now), "print": {k: new[k] for k in ("scripts", "requests", "kb")}, "ttfb": v["ttfb"]}, cause=None)
    changes["history"] = (list(p["history"] or []) + [[C.iso(now), v["ttfb"], v["kb"], v["all"]]])[-KEEP:]
    changes["next_run"] = now + dt.timedelta(minutes=AGAIN_MIN if soon else every)
    was, was_speed = p["state"], p["speed_state"]
    p.update(**changes)
    site = p["site"]
    if p["state"] == "changed" and was != "changed":
        Incidents.open_incident(site["owner"], "look", _title(p, "suddenly looks different"), "; ".join(x["what"] for x in p["change"]["items"][:4]) + ". Compared: text, structure, images and style files.", site=site)
    elif p["state"] == "same" and was == "changed":
        _settle(p, "look", "The page looks like before again")
    if p["speed_state"] == "over" and was_speed != "over":
        Incidents.open_incident(site["owner"], "speed", _title(p, "is over its speed budget"), "%s. Likely cause: %s." % ("; ".join(over.values()).capitalize(), "; ".join(p["cause"]) or "not clear from the page"), site=site)
    elif p["speed_state"] == "ok" and was_speed == "over":
        _settle(p, "speed", "Within budget again: first byte after %d ms, %d KB, %d files" % (v["ttfb"], round(v["kb"]), v["all"]))
    return p["state"]


TITLES = {"look": ("suddenly looks different", "looks different in the picture"), "speed": ("is over its speed budget",)}


def _settle(p, kind, how):
    mine = {C.text(_title(p, t), 160) for t in TITLES[kind]}
    for r in app_tables.incidents.search(site=p["site"], kind=kind, resolved=None):
        if r["title"] in mine:
            r.update(resolved=C.now(), resolution=C.text(how, 200))
            Alerts.fire("recovered", r)


# ----------------------------------------------------------------------------------------------- the robot
@tables.in_transaction
def _claim(ids, now):
    out = []
    for i in ids:
        p = app_tables.watched_pages.get_by_id(i)
        if p is None or not p["enabled"] or p["next_run"] is None or C.utc(p["next_run"]) > now:
            continue
        p["next_run"] = now + dt.timedelta(minutes=20)
        out.append(p)
    return out


def _ignored(p):
    return [x for x in re.split(r"[\s,]+", p["ignore"] or "") if x]


def visit_many(rows, budget_s=100):
    start, n = time.monotonic(), 0
    for i in range(0, len(rows), SIDE_BY_SIDE):
        group = rows[i:i + SIDE_BY_SIDE]
        if time.monotonic() - start > budget_s:
            for p in rows[i:]:
                p["next_run"] = C.now()
            break
        jobs, got = [(p, p["url"], _ignored(p)) for p in group], [None] * len(group)

        def go(k, url, ignore):
            try:
                got[k] = visit(url, ignore)
            except Exception as e:  # noqa: BLE001 - one odd page never stops the others
                print("page visit crashed: %r" % (e,))
                got[k] = {"error": "The robot couldn't read this page (%s)" % type(e).__name__}
        crew = [threading.Thread(target=go, args=(k, u, ig), daemon=True) for k, (_, u, ig) in enumerate(jobs)]
        end = time.monotonic() + VISIT_MAX_S
        for t in crew:
            t.start()
        for t in crew:
            t.join(max(0, end - time.monotonic()))
        for p, v in zip(group, list(got)):
            v = v or {"error": "Timed out"}
            if v.get("error") and not Probe.reference_ok(5):
                v = {"error": "Not counted: the robot's own connection failed"}
            record(p, v)
            n += 1
    return n


def sweep(budget_s=100):
    now = C.now()
    due = [p for p in app_tables.watched_pages.search(enabled=True, is_demo=False, next_run=q.less_than_or_equal_to(now))]
    ready = []
    for p in due[:40]:
        s = p["site"]
        if s["paused"] or s["status"] in ("down", "retrying", "blocked") or Maintenance.active_for(s, now):
            p["next_run"] = now + dt.timedelta(minutes=30)      # nothing to learn from a page that is down or being worked on
        else:
            ready.append(p.get_id())
    n = visit_many(_claim(ready, now), budget_s) if ready else 0
    return n, "Looked at %d page%s for changes and speed" % (n, "" if n == 1 else "s") if n else ""


@anvil.server.background_task
def bot_page(page_id):
    p = C.row_by_id(app_tables.watched_pages, page_id)
    if p is not None:
        visit_many([p])


# ----------------------------------------------------------------------------------------------- pictures from the customer's browser
def _grid(raw, rows):
    data = base64.b64decode(raw, validate=True)
    if len(data) != rows * COLS * 3:
        raise ValueError("grid size")
    return data


def picture_diff(old, new, busy=()):
    """{"share": percent, "cells": [...]} between two colour grids (COLS wide). busy = cells that move by themselves."""
    n, skip = max(len(old), len(new)) // 3, set(busy)
    cells = []
    for i in range(n):
        if i in skip:
            continue
        a, b = old[i * 3:i * 3 + 3], new[i * 3:i * 3 + 3]
        if len(a) < 3 or len(b) < 3 or max(abs(a[k] - b[k]) for k in range(3)) > 28:
            cells.append(i)
    live = max(1, n - len(skip))
    return {"share": round(100.0 * len(cells) / live, 1), "cells": cells[:3000]}


def take_pictures(site, pictures, place):
    """Store what a browser script sent: the first picture is the baseline, later ones are compared with it."""
    n = 0
    for x in (pictures if isinstance(pictures, list) else [])[:10]:
        try:
            p = C.row_by_id(app_tables.watched_pages, x.get("page")) if isinstance(x, dict) else None
            if p is None or p["site"] != site:
                continue
            rows = int(x["rows"])
            if not 1 <= rows <= 80:
                continue
            grid, jpeg = _grid(x["grid"], rows), base64.b64decode(x["jpeg"], validate=True)
        except (ValueError, KeyError, TypeError):
            continue
        if len(jpeg) > 450 * 1024 or not jpeg.startswith(b"\xff\xd8\xff"):
            continue
        busy = [i for i in (x.get("busy") or []) if isinstance(i, int) and 0 <= i < rows * COLS]
        fields: dict = dict(at=C.now(), image=anvil.BlobMedia("image/jpeg", jpeg, name="page.jpg"), grid=base64.b64encode(grid).decode("ascii"), rows=rows, place=C.text(place, 40))
        shots = {r["kind"]: r for r in app_tables.page_shots.search(page=p)}
        if "baseline" not in shots:
            app_tables.page_shots.add_row(page=p, kind="baseline", diff=None, is_demo=False, **fields)
            n += 1
            continue
        d = picture_diff(base64.b64decode(shots["baseline"]["grid"]), grid, busy)
        limit = SENSE.get(p["sensitivity"] or "normal", SENSE["normal"])[1]
        was = bool(((shots["latest"]["diff"] if "latest" in shots else None) or {}).get("changed"))
        d["changed"] = d["share"] >= limit
        if "latest" in shots:
            shots["latest"].update(diff=d, **fields)
        else:
            app_tables.page_shots.add_row(page=p, kind="latest", diff=d, is_demo=False, **fields)
        if d["changed"] and not was:
            Incidents.open_incident(site["owner"], "look", _title(p, "looks different in the picture"), "%s%% of the picture changed, compared with the one from %s UTC. Pictures taken by your own script (%s)."
                                    % (d["share"], C.utc(shots["baseline"]["at"]).strftime("%b %d %H:%M"), place), site=site)
        elif was and not d["changed"] and p["state"] != "changed":
            _settle(p, "look", "The picture looks like before again")
        n += 1
    return n


# ----------------------------------------------------------------------------------------------- the Pages tab
def to_dict(p, me):
    shots = {r["kind"]: r for r in app_tables.page_shots.search(page=p)}
    pics = {k: {"at": C.iso(r["at"]), "place": r["place"] or "", "rows": r["rows"]} for k, r in shots.items()}
    diff = (shots["latest"]["diff"] if "latest" in shots else None) or {}
    return {"id": p.get_id(), "url": p["url"], "name": p["name"], "every_min": p["every_min"], "enabled": bool(p["enabled"]), "sensitivity": p["sensitivity"] or "normal", "ignore": p["ignore"] or "",
            "state": p["state"] or "new", "change": p["change"], "baseline_at": C.iso(p["baseline_at"]), "latest_at": C.iso(p["latest_at"]), "speed_state": p["speed_state"] or "new",
            "speed": p["speed"], "cause": list(p["cause"] or []), "history": list(p["history"] or []), "budget_ms": p["budget_ms"], "budget_kb": p["budget_kb"], "budget_requests": p["budget_requests"],
            "error": p["error"] or "", "js": bool((p["latest"] or {}).get("js")), "noise": sum(1 for n in (p["noise"] or {}).values() if n >= 3), "pictures": pics,
            "picture_share": diff.get("share"), "picture_changed": bool(diff.get("changed")), "can_edit": C.can_edit(p, me), "demo": bool(p["is_demo"])}


@anvil.server.callable(require_user=True)
def get_pages(site_id):
    me = C.require_user()
    s = C.row_by_id(app_tables.sites, site_id)
    if not C.can_view(s, me):
        return C.fail("That site doesn't exist, or it isn't yours.")
    rows = sorted(app_tables.watched_pages.search(site=s), key=lambda p: C.utc(p["created"]))
    return C.ok(pages=[to_dict(p, me) for p in rows], can_edit=C.can_edit(s, me), home=s["url"], every=EVERY, senses=[list(x) for x in SENSE_LABELS], limit=Limits.watched(s["owner"]),
                has_script=len(app_tables.journeys.search(site=s, mode="browser")) > 0)


def _int(v, lo, hi):
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        return None
    return n if n == 0 or lo <= n <= hi else None


@anvil.server.callable(require_user=True)
def save_page(data):
    me = C.require_user()
    data = data if isinstance(data, dict) else {}
    p = None
    if data.get("id"):
        p = C.row_by_id(app_tables.watched_pages, data["id"])
        err = C.edit_error(p, me)
        site = p["site"] if p is not None else None
    else:
        site = C.row_by_id(app_tables.sites, data.get("site_id"))
        err = C.edit_error(site, me)
    if err or site is None:
        return C.fail(err or "That site no longer exists.")
    raw = C.text(data.get("url"), 500)
    url = Probe.normalize_url(urllib.parse.urljoin(site["url"], raw or "/"))
    if not url or Probe.registrable_domain(Probe.host_of(url)) != Probe.registrable_domain(Probe.host_of(site["url"])):
        return C.fail("Pick a page of this site, like /pricing.")
    nums = {"budget_ms": _int(data.get("budget_ms"), 50, 60000), "budget_kb": _int(data.get("budget_kb"), 5, 20000), "budget_requests": _int(data.get("budget_requests"), 1, 2000)}
    if any(v is None for v in nums.values()):
        return C.fail("The budget needs whole numbers. Leave a field empty for no limit.")
    path = urllib.parse.urlsplit(url).path or "/"
    fields: dict = dict(url=url, name=C.text(data.get("name"), 40) or ("Home page" if path == "/" else path[:40]), every_min=data.get("every_min") if data.get("every_min") in EVERY else 1440,
                        sensitivity=data.get("sensitivity") if data.get("sensitivity") in SENSE else "normal", ignore=C.text(data.get("ignore"), 300))
    if p is None:
        mine = list(app_tables.watched_pages.search(owner=site["owner"]))
        if len(mine) >= Limits.watched(site["owner"]):
            return C.fail(Limits.more("watched pages", len(mine), Limits.watched(site["owner"])))
        if any(x["url"] == url for x in mine):
            return C.fail("You're already watching that page.")
        if C.rate_limited("add_page", 40, 3600):
            return C.fail("That's a lot of new pages in one hour. Try again a bit later.")
        p = app_tables.watched_pages.add_row(owner=site["owner"], site=site, enabled=True, baseline=None, latest=None, state="new", change=None, noise={}, speed_state="new", speed=None, good=None, cause=None,
                                             history=[], next_run=C.now(), error=None, created=C.now(), is_demo=False, budget_ms=nums["budget_ms"] or None, budget_kb=nums["budget_kb"] or None,
                                             budget_requests=nums["budget_requests"] or None, **fields)
        Alerts.default_playbook(site["owner"])
        anvil.server.launch_background_task("bot_page", p.get_id())
    else:
        Incidents.retitle(site, "%s: %s " % (site["name"], p["name"]), "%s: %s " % (site["name"], fields["name"]))
        fields["enabled"] = True
        fresh = p["url"] != url or (p["ignore"] or "") != fields["ignore"]
        p.update(budget_ms=nums["budget_ms"] or None, budget_kb=nums["budget_kb"] or None, budget_requests=nums["budget_requests"] or None, **fields)
        if fresh:
            _settle(p, "look", "The page watch was changed")
            p.update(baseline=None, baseline_at=None, state="new", change=None, noise={}, next_run=C.now())
            for r in app_tables.page_shots.search(page=p):
                r.delete()
        if p["speed"]:
            v = dict(p["speed"])
            over = _over(p, v)
            p.update(speed=dict(v, over=list(over.values()), streak=1 if over else 0), speed_state="maybe" if over else "ok", next_run=C.now() if over else p["next_run"])
            if not over:
                _settle(p, "speed", "Within the new budget")
    return C.ok(page=to_dict(p, me))


@anvil.server.callable(require_user=True)
def look_now(page_id):
    me = C.require_user()
    p = C.row_by_id(app_tables.watched_pages, page_id)
    err = C.edit_error(p, me)
    if err or p is None:
        return C.fail(err)
    if C.rate_limited("look_now", 20, 3600):
        return C.fail("That's a lot of looks in one hour. Try again a bit later.")
    before = C.iso(p["latest_at"])
    p["next_run"] = C.now() + dt.timedelta(minutes=20)
    anvil.server.launch_background_task("bot_page", p.get_id())
    return C.ok(before=before)


@anvil.server.callable(require_user=True)
def accept_look(page_id):
    """"This is how it should look": the latest visit (and picture) becomes the one to compare with."""
    me = C.require_user()
    p = C.row_by_id(app_tables.watched_pages, page_id)
    err = C.edit_error(p, me)
    if err or p is None:
        return C.fail(err)
    if p["latest"]:
        p.update(baseline=p["latest"], baseline_at=p["latest_at"], state="same", change=None)
    shots = {r["kind"]: r for r in app_tables.page_shots.search(page=p)}
    if "latest" in shots:
        if "baseline" in shots:
            shots["baseline"].delete()
        shots["latest"].update(kind="baseline", diff=None)
    _settle(p, "look", "%s says this is how it should look" % C.name_of(me))
    return C.ok(page=to_dict(p, me))


@anvil.server.callable(require_user=True)
def delete_page(page_id):
    me = C.require_user()
    p = C.row_by_id(app_tables.watched_pages, page_id)
    if p is None:
        return C.ok()
    err = C.edit_error(p, me)
    if err:
        return C.fail(err)
    for kind in ("look", "speed"):
        _settle(p, kind, "No longer watched")
    remove(p)
    return C.ok()


def remove(p):
    for r in app_tables.page_shots.search(page=p):
        r.delete()
    p.delete()


@anvil.server.callable(require_user=True)
def get_pictures(page_id):
    """The two pictures side by side, with the cells that differ. Only for people who may see the site."""
    me = C.require_user()
    p = C.row_by_id(app_tables.watched_pages, page_id)
    if not C.can_view(p, me):
        return C.fail("That page doesn't exist, or it isn't yours.")
    out, diff = {}, {}
    for r in app_tables.page_shots.search(page=p):
        if r["image"] is not None:
            out[r["kind"]] = {"at": C.iso(r["at"]), "place": r["place"], "rows": r["rows"], "src": "data:image/jpeg;base64," + base64.b64encode(r["image"].get_bytes()).decode("ascii")}
        if r["kind"] == "latest":
            diff = r["diff"] or {}
    return C.ok(shots=out, cells=diff.get("cells") or [], share=diff.get("share"), cols=COLS, name=p["name"])
