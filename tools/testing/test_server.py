"""Server tests against the strict mock of Anvil (tools/testing/mock).

    python tools/testing/test_server.py          -> prints ALL OK, or the first failure

call(name, ...) runs a server function the way the browser does: by name, with require_user enforced,
and the reply must be JSON (a datetime or a row in a reply fails here, like it would break the page).
Add tests for every new server function: the happy path, bad input, and someone who isn't allowed.
"""
import datetime as dt
import importlib
import json
import os
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
_tmp = pathlib.Path(tempfile.mkdtemp())
shutil.copytree(PROJECT / "server_code", _tmp / "app")
(_tmp / "app" / "__init__.py").write_text("")
os.environ["ANVIL_APP_YAML"] = str(PROJECT / "anvil.yaml")  # the mock's tables follow the app's own schema
sys.path[:0] = [str(HERE / "mock"), str(_tmp)]
import anvil.server  # noqa: E402
import anvil.users  # noqa: E402
import anvil.secrets  # noqa: E402
anvil.secrets.SECRETS["admin_emails"] = "admin@example.com"  # the App Secret, faked
from anvil.tables import app_tables as T  # noqa: E402

M = {p.stem: importlib.import_module("app." + p.stem) for p in sorted((PROJECT / "server_code").glob("*.py"))}
now = dt.datetime.now(dt.timezone.utc)


def call(name, *args):
    r = anvil.server.call(name, *args)
    json.dumps(r)  # strict: must be JSON-able
    return r


def as_user(row):
    anvil.users.CURRENT[0] = row
    anvil.server.session.use(row.get_id() if row is not None else None)


def denied(name, *args):
    try:
        call(name, *args)
    except anvil.server.PermissionDenied:
        return True
    return False


def ok(r, msg=""):
    assert isinstance(r, dict) and r.get("ok"), (msg, r)
    return r


def bad(r, msg=""):
    assert isinstance(r, dict) and r.get("ok") is False and r.get("error"), (msg, r)
    return r


def person(email, name=None, **kw):
    return T.users.add_row(email=email, enabled=True, signed_up=now, display_name=name, **kw)


# ---------------------------------------------------------------------------------- accounts
admin = person("admin@example.com", "The Admin")
ana = person("ana@example.com", "Ana")
bob = person("bob@example.com")

as_user(None)
assert call("get_me") is None
assert denied("update_profile", "X")
as_user(admin)
assert call("get_me")["is_admin"] is True, "ADMIN_EMAILS become admins on first sign-in"
as_user(ana)
me = call("get_me")
assert me["name"] == "Ana" and me["is_admin"] is False
assert ana["last_seen"] is not None
as_user(bob)
assert call("get_me")["name"] == "Bob", "a name comes from the email when none is set"
bad(call("update_profile", " x "))
assert ok(call("update_profile", "  Bob   Stone "))["me"]["name"] == "Bob Stone"

# ---------------------------------------------------------------------------------- feedback
as_user(None)
bad(call("submit_feedback", "bug", "hi"))
ok(call("submit_feedback", "bug", "The button is broken", "guest@example.com", {"page": "#home", "evil": "x" * 9999}))
fb = T.feedback.search()[0]
assert fb["name"] == "Guest" and fb["email"] == "guest@example.com" and "evil" not in fb["context"] and fb["status"] == "new"
for i in range(4):
    ok(call("submit_feedback", "idea", "Idea number %d" % i))
bad(call("submit_feedback", "idea", "One too many this hour"), "rate limit")
as_user(ana)
ok(call("submit_feedback", "nonsense-kind", "Signed-in feedback"))
assert T.feedback.get(message="Signed-in feedback")["kind"] == "other"
assert denied("list_feedback")
as_user(admin)
lst = call("list_feedback")
assert lst["counts"]["new"] == 6 and len(lst["items"]) == 6
fid = lst["items"][0]["id"]
ok(call("set_feedback_status", fid, "done", "Fixed it"))
assert call("list_feedback", "done")["items"][0]["note"] == "Fixed it"
bad(call("set_feedback_status", fid, "weird"))
bad(call("set_feedback_status", "nope", "done"))
ok(call("delete_feedback", fid))
assert len(call("list_feedback")["items"]) == 5

# ---------------------------------------------------------------------------------- admin
as_user(ana)
for fn, args in [("admin_overview", ()), ("list_users", ()), ("set_admin", (bob.get_id(), True)), ("demo_load", ()), ("demo_remove", ())]:
    assert denied(fn, *args), fn
as_user(admin)
ov = call("admin_overview")
assert ov["users"] == 3 and ov["admins"] == 1 and ov["feedback_new"] == 5
assert len(call("list_users")["users"]) == 3 and len(call("list_users", "bob")["users"]) == 1
ok(call("set_admin", bob.get_id(), True))
assert bob["is_admin"] is True
bad(call("set_admin", admin.get_id(), False), "can't remove your own admin")
ok(call("set_enabled", bob.get_id(), False))
assert bob["enabled"] is False
bad(call("set_enabled", admin.get_id(), False))
ok(call("set_enabled", bob.get_id(), True))
ok(call("set_admin", bob.get_id(), False))
assert bob["is_admin"] is False

# ---------------------------------------------------------------------------------- VitalRPA: no network in tests
import anvil.email as E  # noqa: E402
import anvil.tables.query  # noqa: E402
P, MON, B, BOTS, D = M["Probe"], M["Monitor"], M["Beacon"], M["Bots"], M["DemoData"]
HDRS = {k: True for k, _, _ in P.SEC_HEADERS}
HDRS["https"] = True
NEXT = {"code": 200, "ms": 180, "error": None, "bytes": 5000, "server": "nginx", "redirects": 0, "headers": HDRS, "kw": True}


def fake_http(url, keyword=None, timeout=12, forbid=None):
    r = dict(NEXT)
    r["final_url"] = url
    r["keyword_found"] = (r.pop("kw") if keyword else None)
    return r


P.http_check = fake_http
POSTS, POST_CODE = [], {"code": 200}
REAL_POST, C_NOW = P.post_json, M["common"].now
P.post_json = lambda url, payload, timeout=10: (POSTS.append((url, payload)), POST_CODE["code"])[1]
CERT = {"days": 200}
P.cert_check = lambda host, timeout=8: {"expires": dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=CERT["days"]), "issuer": "Test CA", "error": None}
P.domain_check = lambda host, timeout=12: {"domain": host, "expires": dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=300), "error": None}


def set_next(**kw):
    NEXT.clear()
    NEXT.update({"code": 200, "ms": 180, "error": None, "bytes": 5000, "server": "nginx", "redirects": 0, "headers": HDRS, "kw": True})
    NEXT.update(kw)


def visitor_request(ua="Mozilla/5.0 (Windows NT 10.0) Test", ip="203.0.113.7"):
    anvil.server.request.headers = {"user-agent": ua}
    anvil.server.request.remote_address = ip
    anvil.server.request.query_params = {}


# ---------------------------------------------------------------------------------- URL rules
assert P.normalize_url("example.com") == "https://example.com/"
assert P.normalize_url("http://Example.com/a?b=1#x") == "http://example.com/a?b=1"
for badurl in ("localhost", "http://10.0.0.1/", "http://192.168.1.4", "ftp://example.com", "not a url", "https://intranet.local/", "https://user:pw@example.com"):
    assert P.normalize_url(badurl) is None, badurl
assert P.registrable_domain("shop.example.co.uk") == "example.co.uk" and P.registrable_domain("a.b.example.com") == "example.com"

# ---------------------------------------------------------------------------------- the sample fleet
as_user(None)
assert denied("get_console")
as_user(ana)
con = call("get_console")
assert D.state() == "loaded", "demo loads on first visit"
assert con["mode"] == "sample" and len(con["sites"]) == len(D.SITES) and con["has_own"] is False
assert con["totals"]["down"] >= 1 and con["totals"]["incidents"] >= 5 and con["feed"], con["totals"]
assert con["sites"][0]["status"] == "down", "down sites come first"
assert all(len(x["cells"]) == 24 for x in con["sites"])
demo_site = con["sites"][0]
assert not demo_site["can_edit"]
bad(call("update_site", demo_site["id"], {"url": "https://x.example.com"}), "the sample fleet is read-only")
bad(call("delete_site", demo_site["id"]))
detail = ok(call("get_site", demo_site["id"]))["site"]
assert detail["site_key"] == "vr_xxxxxxxxxx", "the sample's real keys stay hidden"
assert len(detail["uptime90"]) == 90 and detail["traffic"]["days"] and detail["security"]["items"]
ok(call("check_now", demo_site["id"]), "sample sites can be checked (simulated)")
shop = [x for x in con["sites"] if x["name"] == "Northwind Coffee shop"][0]
sd = ok(call("get_site", shop["id"]))["site"]
assert sd["traffic"]["views7"] > 1000 and sd["traffic"]["pages"][0]["name"] == "/" and sd["jserrors"], "sample traffic + errors"
bad(call("get_site", "nope"))
inc = call("list_incidents", "open")
assert inc["mode"] == "sample" and inc["open"] >= 6
assert bad(call("ack_incident", inc["incidents"][0]["id"]))
bots = call("get_bots")
assert bots["mode"] == "sample" and len(bots["playbooks"]) == len(D.PLAYBOOKS) and len(bots["heartbeats"]) == len(D.HEARTBEATS)
assert bots["log"] and all(h["token"] is None for h in bots["heartbeats"]), "sample heartbeat tokens stay hidden"
bad(call("delete_playbook", bots["playbooks"][0]["id"]))
bad(call("ping_heartbeat_now", bots["heartbeats"][0]["id"]))

# ---------------------------------------------------------------------------------- adding a site, checks, incidents, playbooks
for badsite in ({"url": ""}, {"url": "localhost"}, {"url": "example.com", "interval_min": 7}, {"url": "example.com", "slow_ms": 10},
                {"url": "example.com", "expect_status": 999}, {"url": "example.com", "quiet_hours": 500}):
    bad(call("add_site", badsite), badsite)
sid = ok(call("add_site", {"url": "ana-shop.example.com", "name": "Ana's shop", "interval_min": 60, "tags": "Shop, client A, shop"}))["site_id"]
bad(call("add_site", {"url": "https://ana-shop.example.com/"}), "no duplicates")
site_row = T.sites.get_by_id(sid)
assert site_row["tags"] == ["shop", "client-a"] and site_row["status"] == "pending" and site_row["site_key"].startswith("vr_")
assert len(T.playbooks.search(owner=ana)) == 2, "a new fleet gets the default email playbooks"
con = call("get_console")
assert con["mode"] == "mine" and len(con["sites"]) == 1 and con["sites"][0]["can_edit"]
assert call("get_console", True)["mode"] == "sample", "the sample can still be opened"
r = ok(call("check_now", sid))["result"]
assert r["state"] == "up" and site_row["status"] == "up" and site_row["last_ms"] == 180
mail0 = len(E.OUTBOX)
set_next(code=503, ms=40)
r = ok(call("check_now", sid))["result"]
assert site_row["status"] == "retrying" and not T.incidents.search(site=site_row), "one failure is retried before alarming"
ok(call("check_now", sid))
assert site_row["status"] == "down"
open_inc = T.incidents.search(site=site_row, resolved=None)
assert len(open_inc) == 1 and open_inc[0]["kind"] == "down" and "503" in open_inc[0]["detail"]
assert len(E.OUTBOX) == mail0 + 1 and E.OUTBOX[-1]["to"] == "ana@example.com" and "CRITICAL" in E.OUTBOX[-1]["subject"]
ok(call("check_now", sid))
assert len(T.incidents.search(site=site_row)) == 1, "still down: no duplicate incident"
set_next()
ok(call("check_now", sid))
assert site_row["status"] == "up" and T.incidents.search(site=site_row)[0]["resolved"] is not None
assert "RECOVERED" in E.OUTBOX[-1]["subject"], "the default playbook says it's fixed"
set_next(ms=5000)
for i in range(3):
    ok(call("check_now", sid))
assert site_row["status"] == "slow" and T.incidents.get(site=site_row, kind="slow", resolved=None) is not None
set_next()
ok(call("check_now", sid))
assert T.incidents.get(site=site_row, kind="slow", resolved=None) is None, "fast again closes the slow incident"
ok(call("update_site", sid, {"url": "ana-shop.example.com", "name": "Ana's shop", "interval_min": 15, "keyword": "Buy now", "slow_ms": 2000}))
set_next(kw=False)
ok(call("check_now", sid))
assert site_row["last_error"] and "Buy now" in site_row["last_error"], "a missing keyword fails the check"
set_next()
ok(call("check_now", sid))
CERT["days"] = 10
ok(call("inspect_now", sid))
assert T.incidents.get(site=site_row, kind="ssl", resolved=None)["severity"] == "warning"
CERT["days"] = 80
ok(call("inspect_now", sid))
assert T.incidents.get(site=site_row, kind="ssl", resolved=None) is None
# self-renewing certificates: stuck ones are caught at 20 of 90 days, a healthy 6-day one stays quiet
MO = M["Monitor"]
assert [MO.cert_warn_days(*a) for a in (("Let's Encrypt", 90), ("Let's Encrypt", 45), ("Let's Encrypt", 6), ("DigiCert", 200), ("Let's Encrypt", None))] == [20, 10, 1, 14, 14]
_old_cert = P.cert_check
P.cert_check = lambda host, timeout=8: {"expires": dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=18, hours=2), "issuer": "Let's Encrypt", "error": None, "life": 90}
ok(call("inspect_now", sid))
assert "renew by themselves" in T.incidents.get(site=site_row, kind="ssl", resolved=None)["detail"] and site_row["ssl_life"] == 90
_r = call("get_renewals")
assert _r["stuck"] == 1 and any(i["stuck"] and i["kind"] == "cert" for g in _r["groups"] for i in g["items"])
P.cert_check = _old_cert
ok(call("inspect_now", sid))
assert T.incidents.get(site=site_row, kind="ssl", resolved=None) is None

# someone else's site
as_user(bob)
assert call("get_console")["mode"] == "sample", "bob sees the sample, never Ana's sites"
bad(call("get_site", sid))
bad(call("check_now", sid))
bad(call("update_site", sid, {"url": "evil.example.com"}))
bad(call("delete_site", sid))
bad(call("set_site_paused", sid, True))
bad(call("rotate_site_key", sid))
as_user(ana)

# ---------------------------------------------------------------------------------- the beacon
key = site_row["site_key"]
visitor_request()
resp = B.beacon(k=key, t="v", p="/pricing", r="www.google.com", w="390", l="1200", f="210")
assert resp.status == 204
B.beacon(k=key, t="v", p="/", r="ana-shop.example.com", w="1440", l="900", f="150")
day = MON.daily_row(site_row)
assert day["views"] == 2 and day["visitors"] == 1, "same browser, same day = one visitor"
assert day["refs"] == {"google.com": 1, "(direct)": 1} and day["devices"] == {"phone": 1, "desktop": 1} and day["pages"]["/pricing"] == 1
visitor_request(ip="198.51.100.9")
B.beacon(k=key, t="v", p="/")
assert day["visitors"] == 2
visitor_request(ua="Mozilla/5.0 (compatible; Googlebot/2.1)")
B.beacon(k=key, t="v", p="/")
B.beacon(k="vr_unknown", t="v", p="/")
assert day["views"] == 3, "bots and unknown keys don't count"
B.beacon(k=key, t="v", p="/", x="1")
assert day["views"] == 4, "the app's own test beacon counts even from a headless browser"
visitor_request()
assert site_row["last_beat"] is not None
B.beacon(k=key, t="e", p="/cart", m="TypeError: x is undefined", s="/app.js:10")
B.beacon(k=key, t="e", p="/cart", m="TypeError: x is undefined", s="/app.js:10")
err = T.jserrors.get(site=site_row)
assert err["count"] == 2 and day["errors"] == 2
for i in range(B.SPIKE_ERRORS_PER_DAY):
    B.record({"k": key, "t": "e", "m": "Boom %d" % (i % 3)}, check_bot=False)
assert T.incidents.get(site=site_row, kind="jserrors", resolved=None) is not None, "an error flood opens an incident"
sd = ok(call("get_site", sid))["site"]
assert sd["traffic"]["today"]["views"] == 4 and sd["traffic"]["load_ms"] and sd["site_key"] == key and sd["jserrors"]
assert ok(call("beacon_status", sid))["state"] == "live"
ok(call("clear_js_errors", sid))
assert not T.jserrors.search(site=site_row) and T.incidents.get(site=site_row, kind="jserrors", resolved=None) is None
old_key = key
assert ok(call("rotate_site_key", sid))["site_key"] != old_key

# silence: the beacon used to hear visitors and stopped
site_row.update(quiet_hours=24, last_beat=now - dt.timedelta(hours=30))
BOTS.sweep_silence()
assert T.incidents.get(site=site_row, kind="silence", resolved=None) is not None
B.record({"k": site_row["site_key"], "t": "v", "p": "/"}, visitor="v1")
assert T.incidents.get(site=site_row, kind="silence", resolved=None) is None, "a new visitor ends the silence"

# ---------------------------------------------------------------------------------- heartbeats
bad(call("save_heartbeat", {"name": "Backup", "period_min": 7}))
bad(call("save_heartbeat", {"name": "", "period_min": 60}))
hb = ok(call("save_heartbeat", {"name": "Nightly backup", "period_min": 1440, "grace_min": 30}))["heartbeat"]
assert hb["token"].startswith("hb_") and hb["status"] == "waiting"
res = B.heartbeat(t=hb["token"])
hb_row = T.heartbeats.get_by_id(hb["id"])
assert res.status == 200 and hb_row["status"] == "up" and hb_row["pings"] == 1
assert B.heartbeat(t="nope").status == 404
hb_row["last_ping"] = now - dt.timedelta(hours=30)
BOTS.sweep_heartbeats()
assert hb_row["status"] == "late" and T.incidents.get(heartbeat=hb_row, resolved=None) is not None
ok(call("ping_heartbeat_now", hb["id"]))
assert hb_row["status"] == "up" and T.incidents.get(heartbeat=hb_row, resolved=None) is None
ok(call("set_heartbeat_paused", hb["id"], True))
assert hb_row["status"] == "paused"
ok(call("set_heartbeat_paused", hb["id"], False))
as_user(bob)
bad(call("delete_heartbeat", hb["id"]))
bad(call("save_heartbeat", {"id": hb["id"], "name": "mine now", "period_min": 60}))
as_user(ana)

# ---------------------------------------------------------------------------------- playbooks
bad(call("save_playbook", {"name": "x", "trigger": "down", "actions": [{"type": "email"}]}))
bad(call("save_playbook", {"name": "Hook", "trigger": "nope", "actions": [{"type": "email"}]}))
bad(call("save_playbook", {"name": "Hook", "trigger": "down", "actions": []}))
bad(call("save_playbook", {"name": "Hook", "trigger": "down", "actions": [{"type": "webhook", "url": "http://hooks.example.com/x"}]}))
bad(call("save_playbook", {"name": "Hook", "trigger": "down", "actions": [{"type": "email", "to": "not-an-email"}]}))
bad(call("save_playbook", {"name": "Hook", "trigger": "down", "site_id": demo_site["id"], "actions": [{"type": "recheck"}]}), "only own sites")
pb = ok(call("save_playbook", {"name": "Slack on-call", "trigger": "down", "site_id": sid,
                               "actions": [{"type": "webhook", "url": "https://hooks.example.com/T1/B2"}, {"type": "recheck"}]}))["playbook"]
assert pb["site_name"] == "Ana's shop" and len(pb["actions"]) == 2
POSTS.clear()
t = ok(call("test_playbook", pb["id"]))
assert POSTS and "Test run" in POSTS[0][1]["text"], "the test run calls the webhook"
assert t["results"][0]["ok"]
POSTS.clear()
set_next(code=500)
ok(call("check_now", sid))
ok(call("check_now", sid))
assert POSTS, "going down fires the site's playbook"
down = T.incidents.get(site=site_row, kind="down", resolved=None)
assert any("recheck" in (n["text"] or "").lower() for n in down["notes"]), "the recheck action writes a note"
set_next()
POST_CODE["code"] = 500
ok(call("test_playbook", pb["id"]))
assert T.actions_log.search(owner=ana, ok=False), "a failing webhook is logged, not raised"
ok(call("set_playbook_enabled", pb["id"], False))
as_user(bob)
bad(call("set_playbook_enabled", pb["id"], True))
bad(call("test_playbook", pb["id"]))
as_user(ana)
bots = call("get_bots")
assert bots["mode"] == "mine" and any(p["name"] == "Slack on-call" for p in bots["playbooks"]) and bots["log"] and bots["heartbeats"][0]["token"]
ok(call("delete_playbook", pb["id"]))

# ---------------------------------------------------------------------------------- incidents by hand
lst = call("list_incidents", "open")
assert lst["mode"] == "mine" and lst["open"] >= 1
iid = lst["incidents"][0]["id"]
as_user(bob)
bad(call("ack_incident", iid))
bad(call("add_incident_note", iid, "hi"))
as_user(ana)
acked = ok(call("ack_incident", iid))["incident"]
assert acked["acked"]
bad(call("add_incident_note", iid, " "))
assert len(ok(call("add_incident_note", iid, "Restarted the app server."))["incident"]["notes"]) == len(acked["notes"]) + 1
assert ok(call("resolve_incident", iid, "Fixed"))["incident"]["resolved"]
assert len(call("list_incidents", "all")["incidents"]) >= len(call("list_incidents", "resolved")["incidents"])

# ---------------------------------------------------------------------------------- status pages
for badpage in ({"slug": "ab", "title": "X"}, {"slug": "admin", "title": "Status"}, {"slug": "northwind", "title": "Mine"}, {"slug": "ana-status", "title": ""}):
    bad(call("save_status_page", badpage), badpage)
ok(call("save_status_page", {"slug": "ana-status", "title": "Ana's status", "intro": "Hi", "site_ids": [sid, demo_site["id"]], "public": False}))
assert T.status_pages.get(slug="ana-status")["site_ids"] == [sid], "only own sites go on a status page"
assert call("list_status_pages")["pages"][0]["slug"] == "ana-status"
as_user(None)
bad(call("get_status_page", "ana-status"), "private pages stay private")
sp = ok(call("get_status_page", "northwind"))["page"]
assert sp["overall"] in ("operational", "degraded", "outage") and len(sp["sites"]) == 3 and len(sp["sites"][0]["bars"]) == 90
assert "url" not in json.dumps(sp["sites"]), "status pages never show addresses"
as_user(ana)
ok(call("save_status_page", {"id": call("list_status_pages")["pages"][0]["id"], "slug": "ana-status", "title": "Ana's status", "site_ids": [sid], "public": True}))
as_user(None)
assert ok(call("get_status_page", "ana-status"))["page"]["sites"][0]["name"] == "Ana's shop"
bad(call("get_status_page", "no-such-page"))

# ---------------------------------------------------------------------------------- alerts + robots
as_user(ana)
bad(call("save_alerts", "nope", True))
assert ok(call("save_alerts", "oncall@example.com", True))["alerts"]["digest_on"]
assert call("get_alerts")["alert_email"] == "oncall@example.com"
mail0 = len(E.OUTBOX)
BOTS.digest()
assert len(E.OUTBOX) == mail0 + 1 and E.OUTBOX[-1]["to"] == "oncall@example.com" and "Ana's shop" in E.OUTBOX[-1]["text"]
site_row["next_check"] = now - dt.timedelta(minutes=1)
runs = BOTS.bot_tick()
assert [r["bot"] for r in runs] == ["uptime", "heartbeat", "silence", "journeys", "pages"] and all(r["ok"] for r in runs), runs
assert all(r["ok"] for r in BOTS.bot_daily())
T.checks.add_row(site=site_row, at=now - dt.timedelta(days=40), ok=True, slow=False, code=200, ms=1, error=None, source="robot", is_demo=False)
BOTS.janitor()
assert not T.checks.search(site=site_row, at=anvil.tables.query.less_than(now - dt.timedelta(days=31))), "the janitor deletes old checks"
for fn, args in [("admin_bots", ()), ("admin_run_bot", ("uptime",)), ("admin_set_bots_paused", (True,))]:
    assert denied(fn, *args), fn
as_user(admin)
assert call("admin_bots")["stats"]["sites"] >= 1
ok(call("admin_run_bot", "uptime"))
bad(call("admin_run_bot", "nope"))
ok(call("admin_set_bots_paused", True))
assert BOTS.bot_tick() == "paused"
ok(call("admin_set_bots_paused", False))
assert call("admin_overview")["sites"] == 1

# ---------------------------------------------------------------------------------- demo data on / off, deleting a site
ok(call("demo_remove"))
assert D.state() == "removed" and not T.sites.search(is_demo=True) and not T.users.search(is_demo=True)
assert T.sites.get_by_id(sid) is not None, "removing the demo keeps real sites"
as_user(bob)
assert call("get_console")["mode"] == "mine" and call("get_console")["sites"] == [], "no sample once it's removed"
as_user(admin)
ok(call("demo_load"))
ok(call("demo_load"))
assert len(T.sites.search(is_demo=True)) == len(D.SITES), "reloading replaces the demo instead of doubling it"
T.app_settings.get(key="demo_alive")["value"] = (now - dt.timedelta(hours=3)).isoformat()
D.keep_alive()
as_user(ana)
ok(call("delete_site", sid))
assert not [x for x in T.sites.search() if x.get_id() == sid] and not T.checks.search(site=site_row) and not T.daily.search(site=site_row)
assert call("list_status_pages")["pages"][0]["site_ids"] == []

# ---------------------------------------------------------------------------------- New Dawn (2026-12-25)
import threading
import time as _time
naps, BOTS.time = [], type("T", (), {"monotonic": staticmethod(_time.monotonic), "sleep": staticmethod(lambda s: naps.append(s))})
# a visit that never ends is cut off, its neighbour is unharmed, and an exploding page is only a failed check
_fetch = M["Monitor"].fetch
def _odd(url, *a):
    if url == "hang":
        _time.sleep(5)
    if url == "boom":
        raise ValueError("bad page")
    return {"code": 200}
M["Monitor"].fetch = _odd
t0 = _time.monotonic()
got = M["Monitor"].fetch_all([("hang",), ("fine",), ("boom",)], 0.5)
assert _time.monotonic() - t0 < 2 and "Timed out" in got[0]["error"] and got[1]["code"] == 200 and "ValueError" in got[2]["error"], got
M["Monitor"].fetch = _fetch
MT, RK, BK, SP = M["Maintenance"], M["Racks"], M["Bulk"], M["StatusPage"]
for host in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "100.64.0.1", "::1", "::ffff:10.0.0.1", "[fd00::1]", "2002:7f00:1::"):
    assert P._private_ip(host), host
assert not P._private_ip("8.8.8.8") and not P._private_ip("2606:4700::1111")
import socket as _socket
_real = _socket.getaddrinfo
_socket.getaddrinfo = lambda h, p, *a, **k: [(2, 1, 6, "", ("192.168.1.5", p or 0))]
try:
    P._public_connect({})(("rebind.example.com", 443), timeout=1)
    raise AssertionError("a name that turns private at connection time must be refused")
except OSError as e:
    assert "private" in str(e)
finally:
    _socket.getaddrinfo = _real
assert P.broken_text("<h1>Error establishing a database connection</h1>") and not P.broken_text("fine")
# windows: Sunday 02:00 in Berlin stays 02:00 across the clock change; the open one wins; over = None
U = dt.timezone.utc
w0 = dt.datetime(2026, 10, 18, 0, 0, tzinfo=U)   # 02:00 summer time
s1, e1 = MT.occurrence(w0, 60, "weekly", "Europe/Berlin", dt.datetime(2026, 10, 26, 12, tzinfo=U))
assert (s1.day, s1.hour) in ((1, 1), (1, 0)), s1
assert MT.occurrence(w0, 60, "", "", dt.datetime(2026, 10, 18, 0, 30, tzinfo=U))[0] == w0 and MT.occurrence(w0, 60, "", "", dt.datetime(2026, 10, 18, 2, tzinfo=U)) is None
assert MT.occurrence(dt.datetime(2026, 1, 31, 5, tzinfo=U), 60, "monthly", "", dt.datetime(2026, 2, 10, tzinfo=U))[0].day == 28
as_user(ana)
text = "Friendly Name,URL/IP,Tags\nOne,https://one.example.com,acme\nTwo,two.example.com,acme;shop\nBad,http://localhost,\nOne again,https://one.example.com/,"
pv = ok(call("bulk_preview", text))
assert [r["state"] for r in pv["rows"]] == ["ok", "ok", "bad", "dup"] and pv["rows"][1]["tags"] == ["acme", "shop"], pv["rows"]
assert [r["name"] for r in BK.parse("https://a.example.com Shop A #acme\nb.example.com, Shop B, #acme", [], 1)] == ["Shop A", "Shop B"]
assert ok(call("bulk_add", text, 60, "bulk", []))["added"] == 2
two = list(T.sites.search(owner=ana, tags=anvil.tables.query.not_(None)))
two = [x for x in two if "bulk" in (x["tags"] or [])]
# a site is taken by one run only
free = two[0]
free["next_check"] = None
nw = dt.datetime.now(dt.timezone.utc)
assert len(BOTS._claim([free.get_id()], nw)) == 1 and BOTS._claim([free.get_id()], nw) == [], "an overlapping run leaves a claimed site alone"
free["next_check"] = None
for x in two:
    x["server_ip"] = "203.0.113.9"
two[0]["host_label"] = "Box 9"
bad(call("save_maintenance", {"title": "Move", "starts": "x", "minutes": 60}))
start = (dt.datetime.now(U) - dt.timedelta(minutes=5)).isoformat()
wid = ok(call("save_maintenance", {"title": "Server move", "starts": start, "minutes": 60, "scope": "tag", "tag": "bulk", "public": True, "tz": "America/Toronto"}))["id"]
NEXT["code"] = 500
POSTS.clear()
E.OUTBOX.clear()
for x in two:
    x.update(next_check=None)
BOTS.sweep_uptime()
assert all(x["status"] == "maintenance" and not x["fails"] for x in two) and not T.incidents.search(site=two[0]) and not E.OUTBOX, "planned work stays quiet"
as_user(bob)
bad(call("end_maintenance", wid))
bad(call("delete_maintenance", wid))
as_user(ana)
ok(call("end_maintenance", wid))
for _ in range(2):
    for x in two:
        x.update(next_check=None)
    BOTS.sweep_uptime()
assert all(x["status"] == "down" for x in two)
assert len(E.OUTBOX) == 1 and "2 sites on Box 9 went down together" in E.OUTBOX[0]["subject"], [m["subject"] for m in E.OUTBOX]
con = call("get_console")
rack = next(r for r in con["racks"] if r["name"] == "Box 9")
assert len(rack["sites"]) == 2 and rack["verdict"]["title"] == "Box 9 is probably down"
NEXT.update(code=403, challenge="Cloudflare")
MON.run_check(two[0])
assert two[0]["status"] == "blocked"
NEXT.update(code=200, challenge=None, broken="Error establishing a database connection")
assert MON.run_check(two[0])["state"] == "fail"
NEXT["broken"] = None
p2 = ok(call("save_status_page", {"slug": "acme-status", "title": "Acme", "tag": "bulk", "site_ids": [], "public": True}))["id"]
# reminders until someone is on it: once per interval, one message for both sites, never more than three, stopped by "I'm on it"
bad(call("save_playbook", {"name": "Only remind", "trigger": "down", "actions": [{"type": "repeat", "after": 15}]}))
rp = ok(call("save_playbook", {"name": "Remind", "trigger": "down", "actions": [{"type": "email", "to": ""}, {"type": "repeat", "after": 15}]}))["playbook"]
AL, pair = M["Alerts"], [T.incidents.get(site=x, kind="down", resolved=None) for x in two]
for r in T.incidents.search(owner=ana, resolved=None):
    if r not in pair:
        r["acked"] = True
E.OUTBOX.clear()
assert AL.remind() == 0 and not E.OUTBOX
for r in pair:
    r["started"] = r["started"] - dt.timedelta(minutes=16)
assert AL.remind() == 2 and len(E.OUTBOX) == 1 and "Nobody is on it yet" in E.OUTBOX[0]["subject"], E.OUTBOX
assert AL.remind() == 0, "not twice in the same interval"
for r in pair:
    r["started"] = r["started"] - dt.timedelta(hours=5)
assert [AL.remind() for _ in range(4)] == [2, 2, 0, 0], "three at most"
for r in pair:
    r["notes"] = []
ok(call("ack_incident", pair[0].get_id()))
assert AL.remind() == 1
ok(call("delete_playbook", rp["id"]))
inc = ok(call("add_incident_note", next(i["id"] for i in call("list_incidents")["incidents"] if i["kind"] == "down" and i["site_id"] == two[1].get_id()), "Seen"))["incident"]
dr = ok(call("draft_for_incident", inc["id"]))
assert [p["id"] for p in dr["pages"]] == [p2] and two[1]["name"] in dr["title"] and not T.status_updates.search(page=T.status_pages.get(slug="acme-status")), dr
as_user(bob)
bad(call("draft_for_incident", inc["id"]))
as_user(ana)
bad(call("post_status_update", p2, {"title": "Slow shop", "state": "nope", "text": "We are on it."}))
u1 = ok(call("post_status_update", p2, {"title": "Slow <shop>", "state": "investigating", "text": "We are on it."}))["update"]
as_user(bob)
bad(call("post_status_update", p2, {"title": "Hacked", "state": "notice", "text": "Nope nope"}))
bad(call("delete_status_update", u1["id"]))
bad(call("delete_status_page", p2))
as_user(None)
acme = ok(call("get_status_page", "acme-status"))["page"]
assert len(acme["sites"]) == 2 and acme["updates"][0]["open"] and "example.com" not in json.dumps(acme["sites"])
row = T.status_pages.get(slug="acme-status")
assert "Slow &lt;shop&gt;" in SP.rss_for(row, "https://x/#status/acme-status")
import xml.dom.minidom as _x
_x.parseString(SP.rss_for(row, "https://x/#status/acme-status")); _x.parseString(SP.badge_svg("A & B <c>", "operational", 99.5))
as_user(ana)
ok(call("delete_status_page", p2))
for x in two:
    ok(call("delete_site", x.get_id()))
ok(call("delete_maintenance", wid))

# ---------------------------------------------------------------------------------- Privacy & Terms
if "legal_server" in M:
    as_user(ana)
    st = call("legal_state")
    assert st["signedIn"] and st["accepted_version"] is None
    ok(call("legal_accept", st["version"], "signup"))
    assert ana["legal_source"] == "signup" and call("legal_state")["accepted_version"] == st["version"]

# ---------------------------------------------------------------------------------- journeys, watched pages, quiet hours, rollback, care reports
exec(compile((HERE / "round2.py").read_text(encoding="utf-8"), str(HERE / "round2.py"), "exec"))

# ---------------------------------------------------------------------------------- every callable is covered by a permission check
# A callable that changes data without require_user / a C.require_* check is a security hole. List the public ones here.
PUBLIC = {"confirm_arrival", "duty_page", "duty_send_code", "duty_confirm", "duty_stop", "get_approval", "answer_approval", "log_client_error", "session_ping", "get_me", "submit_feedback", "get_status_page", "legal_state", "legal_accept", "checkup_http", "checkup_tls", "get_report", "lifetime_status", "lifetime_confirm"}
for name, (f, need) in sorted(anvil.server.CALLABLES.items()):
    if name in PUBLIC:
        continue
    assert need, "%s is callable by anyone: add require_user=True (or list it in PUBLIC in test_server.py)" % name

print("ALL OK (%d server functions)" % len(anvil.server.CALLABLES))
