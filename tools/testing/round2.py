"""Second half of test_server.py (it runs this file with its own names): journeys, watched pages, quiet hours, rollback, care reports.
A small website on this computer plays the customer's site; every host name leads to it, except in the guard tests."""
import base64  # noqa: F401
import hashlib
import hmac as _hmac
import http.server
import socket
import threading
import urllib.parse

J, W, PR, PW, DU, RB, GU, RK, PG = M["Journeys"], M["Walker"], M["Proof"], M["PageWatch"], M["Duty"], M["Rollback"], M["Guard"], M["RunnerKit"], M["PageRead"]
real_post = REAL_POST
SITE = {"code": 200, "css": "body{color:red}" * 40, "extra": "", "scripts": "", "proof": "", "meta": "", "got": [], "hook": [], "hook_code": 200, "home": None, "redirect": ""}


class Shop(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def say(self, html, code=200, headers=(), ctype="text/html; charset=utf-8"):
        raw = html if isinstance(html, bytes) else html.encode("utf-8")
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        host = self.headers.get("Host", "")
        cookie = self.headers.get("Cookie") or ""
        page = lambda body: self.say("<!doctype html><html><head><title>Fern Coffee | Beans roasted by the sea</title><meta name='description' content='x'>%s<link rel=stylesheet href='/s.css'></head><body>%s</body></html>" % (SITE["meta"], body), SITE["code"])
        if u.path == "/.well-known/vitalrpa.txt":
            return self.say(SITE["proof"], 200 if SITE["proof"] else 404, ctype="text/plain")
        if u.path == "/s.css":
            return self.say(SITE["css"] or "gone", 200 if SITE["css"] else 404, ctype="text/css")
        if u.path == "/away":
            return self.say("", 302, [("Location", SITE["redirect"])])
        if u.path == "/beans":
            return page("<h1>Beans</h1><form method=post action='/cart'><input type=hidden name=csrf value=abc123><label for=q>Quantity</label><input id=q name=qty value=1>"
                        "<select name=size><option value=250>250 g<option value=1000>1 kg</select><button>Add to cart</button></form>")
        if u.path == "/cart":
            return page("<p>%s in your cart</p><form method=post action='/order'><button>Place order</button></form><form method=post action='/pay'><input name=cardnumber><button>Continue</button></form>"
                        % ("2 items" if "cart=2" in cookie else "Nothing"))
        if u.path == "/contact":
            return page("<form method=post action='/contact'><label>Your name <input name=nm required></label><label>Email <input type=email name=em required></label>"
                        "<input name=website style='display:none' tabindex=-1><textarea name=msg required placeholder=Message></textarea><input type=submit value=Send></form>")
        if u.path == "/app":
            return self.say("<!doctype html><title>App</title><div id=root></div><script src=/a.js></script>")
        if SITE["home"] is not None:
            return self.say(SITE["home"], SITE["code"])
        page("<h1>Fern Coffee</h1><p>Fresh beans roasted in the back of the shop every single morning, posted the same day.</p><p>Open since 1998. Come in for a cup, a chat and a slice of cake.</p><a href='/beans'>Our beans</a> "
             "<a href='/contact'>Write to us</a><a href='/away'>Partner</a><img src='/a.jpg'>%s%s" % (SITE["extra"], SITE["scripts"]))

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        SITE["got"].append((self.path, dict(urllib.parse.parse_qsl(body.decode("utf-8", "replace"))), self.headers.get("X-VitalRPA")))
        if self.path == "/cart":
            f = SITE["got"][-1][1]
            if f.get("csrf") != "abc123":
                return self.say("no token", 403)
            return self.say("", 303, [("Location", "/cart"), ("Set-Cookie", "cart=%s; Path=/" % f.get("qty"))])
        if self.path == "/contact":
            return self.say("<p>Thank you, we will write back.</p>")
        if self.path == "/hook":
            SITE["hook"].append((dict((k.lower(), v) for k, v in self.headers.items()), body))
            return self.say("ok", SITE["hook_code"])
        self.say("ordered")


httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Shop)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
PORT = httpd.server_address[1]
guards = (P._resolves_public, P._public_connect)
clear = lambda: anvil.server.session.clear_all()

# ------------------------------------------------------------------ the address guard, for real (nothing patched yet)
for inside in ("http://127.0.0.1:%d/" % PORT, "http://localhost:%d/" % PORT, "http://169.254.169.254/latest/", "http://10.0.0.8/", "http://[::1]/"):
    try:
        W.Session(None).open(inside)
        raise SystemExit("a journey reached " + inside)
    except W.Stop as e:
        assert e.state == "refused", (inside, e.note)
assert "error" in PW.visit("http://127.0.0.1:%d/" % PORT), "a watched page can't be inside either"
try:
    real_post("https://127.0.0.1/hook", {})
    raise SystemExit("rollback reached a private address")
except OSError as e:
    assert "private" in str(e)


# from here every name leads to the little shop, but names called private stay private
def resolves(host):
    return not host.startswith("inside.")


def connect(seen):
    return lambda address, timeout=None, source_address=None, **kw: socket.create_connection(("127.0.0.1", PORT), timeout)


P._resolves_public, P._public_connect = resolves, connect
P._ref.update(at=__import__("time").monotonic() + 1e6, ok=True)

ana.update(display_name="Ana", alert_email=None)
as_user(ana); clear(); as_user(ana)
for s in list(T.sites.search(owner=ana)):
    ok(call("delete_site", s.get_id()))
sid = ok(call("add_site", {"url": "http://shop.test/", "name": "Fern", "interval_min": 60}))["site_id"]
fern = T.sites.get_by_id(sid)
fern.update(status="up", last_check=now, next_check=now + dt.timedelta(hours=1))

# ------------------------------------------------------------------ proof
STEPS = [{"do": "open", "what": "/"}, {"do": "follow", "what": "Our beans"}, {"do": "fill", "what": "Quantity = 2\nsize = 1 kg"}, {"do": "press", "what": "Add to cart"}, {"do": "expect", "what": "2 items in your cart"},
         {"do": "press", "what": "Place order"}]
jd = {"site_id": sid, "name": "Buy beans", "steps": STEPS, "every_min": 60, "mode": "robot"}
assert "yours" in bad(call("save_journey", jd))["error"], "no journey before the proof"
assert "yours" in bad(call("save_form_test", {"site_id": sid, "path": "/contact"}))["error"]
bad(call("prove_site", sid))
code = ok(call("get_journeys", sid))["proof"]["code"]
SITE["proof"] = "<!doctype html>" + code
bad(call("prove_site", sid), "the code somewhere in a page that answers everything is no proof")
SITE["proof"] = code + "\n"
assert ok(call("prove_site", sid))["proof"]["how"] == "a file"
fern.update(proven=None); SITE["proof"] = ""
SITE["meta"] = "<meta name='vitalrpa-site' content='%s'>" % code
assert ok(call("prove_site", sid))["proof"]["how"] == "a meta tag"
SITE["meta"] = ""; fern.update(proven=None)
SITE["extra"] = "<script>(function(){var k='%s';})()</script>" % fern["site_key"]
assert ok(call("prove_site", sid))["proof"]["how"] == "the beacon snippet"
fern["proof_checked"] = now - dt.timedelta(days=8); SITE["extra"] = ""
assert PR.still_proven(fern) is False and fern["proven"] is None, "the code is gone: journeys stop"
SITE["proof"] = code; ok(call("prove_site", sid))
as_user(bob)
bad(call("prove_site", sid)); bad(call("get_journeys", sid)); bad(call("save_journey", jd)); bad(call("get_pages", sid)); bad(call("get_rollback", sid))
as_user(ana)

# ------------------------------------------------------------------ journeys over HTTP
r = W.walk("http://shop.test/", STEPS, {"shop.test"})
assert r["state"] == "stopped" and [s["state"] for s in r["steps"]] == ["ok"] * 5 + ["stopped"], r
assert not any(p == "/order" for p, _, _ in SITE["got"]) and SITE["got"][-1][2] == "automated check", "it never orders, and says it is a robot"
assert W.walk("http://shop.test/", STEPS, {"shop.test"}, True)["state"] == "ok" and SITE["got"][-1][0] == "/order"
card = STEPS[:4] + [{"do": "press", "what": "Continue"}]
r = W.walk("http://shop.test/", card, {"shop.test"}, True)
assert r["state"] == "stopped" and "card" in r["note"] and SITE["got"][-1][0] != "/pay", "card forms never, whatever is allowed"
away = [{"do": "open", "what": "/"}, {"do": "follow", "what": "Partner"}]
for to in ("http://other.test/", "http://inside.shop.test/", "http://127.0.0.1/", "file:///etc/passwd"):
    SITE["redirect"] = to
    r = W.walk("http://shop.test/", away, {"shop.test", "inside.shop.test", "127.0.0.1"})
    assert r["state"] == "refused", (to, r)
r = W.walk("http://shop.test/", [{"do": "open", "what": "/app"}, {"do": "expect", "what": "Welcome"}], {"shop.test"})
assert r["state"] == "failed" and r["js"] and "JavaScript" in r["note"], "it says what it can't see"
bad(call("save_journey", dict(jd, steps=[]))); bad(call("save_journey", dict(jd, name="")))
bad(call("save_journey", dict(jd, steps=[{"do": "fill", "what": "Card number = 4242 4242 4242 4242"}])))
j1 = ok(call("save_journey", jd))["journey"]
E.OUTBOX.clear()
out = BOTS.run_bot("journeys", J.sweep)
assert out["handled"] == 1 and out["ok"], out
j1 = next(j for j in ok(call("get_journeys", sid))["journeys"] if j["id"] == j1["id"])
assert j1["state"] == "stopped" and len(j1["runs"]) == 1 and "2" not in j1["last_steps"][2]["what"], "typed values stay out of the results"
row = T.journeys.get_by_id(j1["id"])
due = lambda x: x.update(next_run=dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1))
due(row)
assert len(J._claim([row.get_id()], C_NOW())) == 1 and J._claim([row.get_id()], C_NOW()) == [], "two robots never walk the same journey"
row["steps"] = [{"do": "open", "what": "/"}, {"do": "expect", "what": "A text that is not there"}]
due(row); J.sweep()
assert row["last_state"] == "failed" and not T.incidents.search(site=fern, kind="journey"), "one failure is looked at again first"
assert (row["next_run"] - C_NOW()).total_seconds() < 400
due(row); J.sweep()
inc = T.incidents.get(site=fern, kind="journey", resolved=None)
assert inc is not None and "Step 2" in inc["detail"] and any("Buy beans" in m["subject"] + m["text"] for m in E.OUTBOX)
ok(call("save_journey", dict(jd, id=j1["id"], name="Buy coffee")))
assert "Buy coffee" in inc["title"]
due(row); J.sweep()
assert inc["resolved"] is not None and row["fails"] == 0
fern["status"] = "down"; due(row); J.sweep()
assert "down" in row["last_note"] and row["last_state"] == "stopped", "a dead site is not a broken journey"
fern["status"] = "up"
as_user(bob)
for fn in ("run_journey", "delete_journey", "journey_script", "new_journey_token"):
    r = call(fn, j1["id"]); assert not r.get("ok"), fn
bad(call("save_journey", dict(jd, id=j1["id"])))
as_user(ana)
ok(call("run_journey", j1["id"]))

# ------------------------------------------------------------------ the contact form test
f = ok(call("look_at_form", sid, "/contact"))
assert {x["kind"] for x in f["fields"]} == {"name", "email", "message"} and len(f["fields"]) == 3, f
ft = ok(call("save_form_test", {"site_id": sid, "path": "/contact", "thanks": "Thank you", "link": True}))["journey"]
ok(call("run_journey", ft["id"]))
sent = SITE["got"][-1][1]
run = T.journey_runs.get(journey=T.journeys.get_by_id(ft["id"]), state="waiting")
assert run["code"] in sent["msg"] and "website" not in [k for k, v in sent.items() if v], "the code is in, the honeypot stays empty"
got = ok(call("get_journeys", sid))["journeys"][1]
assert got["state"] == "waiting" and run["code"] not in json.dumps(got) and run["token"] not in json.dumps(got), "the app never tells the code"
bad(call("answer_form_test", run.get_id(), "WRONG1")); assert run["state"] == "waiting"
assert ok(call("answer_form_test", run.get_id(), None))["state"] == "lost" and T.incidents.get(site=fern, kind="form", resolved=None)["severity"] == "critical"
assert ok(call("answer_form_test", run.get_id(), run["code"].lower()))["state"] == "arrived"
assert not T.incidents.search(site=fern, kind="form", resolved=None)
clear(); as_user(ana)
ok(call("run_journey", ft["id"])); run2 = T.journey_runs.get(journey=T.journeys.get_by_id(ft["id"]), state="waiting")
as_user(None); bad(call("confirm_arrival", "x")); assert ok(call("confirm_arrival", run2["token"]))["host"] == "shop.test" and run2["state"] == "arrived"
as_user(ana); clear(); as_user(ana)
ok(call("run_journey", ft["id"])); run3 = T.journey_runs.get(journey=T.journeys.get_by_id(ft["id"]), state="waiting")
run3["at"] = now - dt.timedelta(days=4); J._watch_forms(C_NOW())
assert run3["state"] == "unconfirmed" and "nobody" in T.incidents.get(site=fern, kind="form", resolved=None)["title"], "silence is never called arrived"
ok(call("delete_journey", ft["id"]))

# ------------------------------------------------------------------ the browser script reports back
bj = ok(call("save_journey", {"site_id": sid, "name": "Book online", "steps": STEPS, "mode": "browser", "every_min": 60}))["journey"]
kit = ok(call("journey_script", bj["id"]))
assert bj["token"] in kit["report"] and bj["token"] not in kit["script"] and bj["token"] not in kit["workflow"], "the secret never stands in a file for GitHub"


def tell(token, payload):
    raw = json.dumps(payload).encode()
    return J.report(token, raw)


good_steps = [{"state": "ok", "ms": 5}] * 5 + [{"state": "stopped", "note": "Stopped"}]
assert tell("jr_nope", {})[0] == 404 and tell(j1.get("token") or "jr_x", {})[0] == 404
assert tell(bj["token"], [])[0] == 400
assert tell(bj["token"], {"steps": good_steps, "place": "GitHub", "home": {"code": 200, "ms": 90}})[0] == 200
assert tell(bj["token"], {"steps": good_steps})[0] == 429
b_row = T.journeys.get_by_id(bj["id"])
assert b_row["last_state"] == "stopped" and b_row["last_result"]["place"] == "GitHub"
b_row["next_run"] = None
assert tell(bj["token"], {"steps": [{"state": "ok"}] * 3})[0] == 200 and b_row["last_state"] == "failed", "a script that ends early is no success"
b_row.update(last_run=now - dt.timedelta(hours=4)); J._watch_runners(C_NOW())
assert b_row["last_state"] == "quiet" and any("quiet" in i["title"] for i in T.incidents.search(site=fern, kind="journey", resolved=None))
b_row["next_run"] = None; tell(bj["token"], {"steps": good_steps, "place": "GitHub", "home": {"code": 200, "ms": 90}})
assert not T.incidents.search(site=fern, kind="journey", resolved=None)

# ------------------------------------------------------------------ the false alarm guard
MON.confirm_checks(fern)
set_next(code=500, error=None, kw=None)
MON.run_check(fern); MON.run_check(fern)
assert fern["status"] == "retrying" and T.stopped_alarms.get(site=fern, reason="runner"), "the customer's own runner saw it working"
set_next(); MON.run_check(fern)
assert T.stopped_alarms.get(site=fern, reason="recovered") is not None
g = call("list_incidents", "open")["guard"]
assert g["false_alarms"] == 2, g
b_row.update(last_result=None)
set_next(code=500, error=None, kw=None); MON.run_check(fern); MON.run_check(fern)
down = T.incidents.get(site=fern, kind="down", resolved=None)
assert "isn't our line" in down["detail"], down["detail"]
set_next(); MON.run_check(fern); assert down["resolved"] is not None

# ------------------------------------------------------------------ looks and speed
bad(call("save_page", {"site_id": sid, "url": "https://evil.test/"}))
pid = ok(call("save_page", {"site_id": sid, "url": "/", "name": "Home"}))["page"]["id"]
page = T.watched_pages.get_by_id(pid)
assert page["state"] == "same" and page["budget_ms"] >= 800 and page["baseline"], (page["state"], page["error"])
bad(call("save_page", {"site_id": sid, "url": "/"}), "twice the same")
see = lambda: (page.update(next_run=now - dt.timedelta(minutes=1)), PW.sweep())
SITE["extra"] = "<p>Visitors today: 48</p>"; see()
SITE["extra"] = "<p>Visitors today: 912</p>"; see()
assert page["state"] == "same" and page["change"] is None, "numbers that tick are nothing"
SITE["css"] = ""; see()
assert page["state"] == "maybe" and not T.incidents.search(site=fern, kind="look"), "first it looks again"
assert (page["next_run"] - C_NOW()).total_seconds() < 700
see()
look = T.incidents.get(site=fern, kind="look", resolved=None)
assert page["state"] == "changed" and "s.css" in look["detail"], look and look["detail"]
SITE["css"] = "body{color:red}" * 40; see()
assert page["state"] == "same" and look["resolved"] is not None
SITE["home"] = "<!doctype html><title>Fern Coffee | Beans roasted by the sea</title><p>Hello</p>"; see(); see()
assert page["state"] == "changed"
ok(call("accept_look", pid)); assert page["state"] == "same" and not T.incidents.search(site=fern, kind="look", resolved=None)
SITE["home"] = None; ok(call("accept_look", pid)); see(); ok(call("accept_look", pid))
ok(call("save_page", {"id": pid, "url": "/", "name": "Home", "budget_requests": 6, "budget_ms": 5000, "budget_kb": 100, "sensitivity": "big"}))
page = T.watched_pages.get_by_id(pid); see(); assert page["speed_state"] == "ok", page["speed"]
SITE["scripts"] = "".join("<script src='https://cdn.chat.test/w%d.js'></script>" % i for i in range(6)); see(); see()
sp = T.incidents.get(site=fern, kind="speed", resolved=None)
assert page["speed_state"] == "over" and "6 new scripts" in sp["detail"] and "cdn.chat.test" in sp["detail"], sp and sp["detail"]
SITE["scripts"] = ""; see(); assert sp["resolved"] is not None and page["speed_state"] == "ok"
bad(call("save_page", {"id": pid, "url": "/", "budget_ms": "fast"}))
# pictures from the customer's script: a grid of colours, compared cell by cell
grid = lambda c, half=None: base64.b64encode(b"".join(bytes(half if half and i >= 320 else c) for i in range(640))).decode()
pic = lambda g: [{"page": pid, "rows": 20, "grid": g, "busy": [], "jpeg": base64.b64encode(b"\xff\xd8\xff" + b"0" * 50).decode()}]
assert PW.take_pictures(fern, pic(grid((250, 250, 250))), "GitHub") == 1
PW.take_pictures(fern, pic(grid((245, 250, 250))), "GitHub")
assert ok(call("get_pages", sid))["pages"][0]["picture_share"] == 0
PW.take_pictures(fern, pic(grid((250, 250, 250), (10, 10, 10))), "GitHub")
pd = ok(call("get_pages", sid))["pages"][0]
assert pd["picture_changed"] and pd["picture_share"] == 50 and "picture" in T.incidents.get(site=fern, kind="look", resolved=None)["title"]
assert PW.take_pictures(fern, [{"page": pid, "rows": 20, "grid": "xx", "jpeg": "??"}, {"page": "nope"}, 7], "x") == 0
assert len(ok(call("get_pictures", pid))["shots"]) == 2
as_user(bob)
for fn in ("get_pictures", "look_now", "accept_look"):
    bad(call(fn, pid))
as_user(ana); ok(call("accept_look", pid))

# ------------------------------------------------------------------ quiet hours and on call
U = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc)
rule = dict(DU.DEFAULTS, on=True, tz="Europe/Riga")
assert DU.quiet_span(rule, U(2026, 1, 10, 23)) == (U(2026, 1, 10, 20), U(2026, 1, 11, 5))
assert DU.quiet_span(rule, U(2026, 7, 10, 23)) == (U(2026, 7, 10, 19), U(2026, 7, 11, 4)), "22:00 stays 22:00 in summer"
assert DU.quiet_span(rule, U(2026, 3, 28, 23)) == (U(2026, 3, 28, 20), U(2026, 3, 29, 4)), "the night the clocks go forward is an hour shorter"
assert DU.quiet_span(rule, U(2026, 10, 24, 23)) == (U(2026, 10, 24, 19), U(2026, 10, 25, 5)), "and longer in autumn"
assert DU.quiet_span(rule, U(2026, 1, 10, 12)) is None
wk = DU.quiet_span(dict(rule, weekend=True), U(2026, 1, 10, 12))
assert wk == (U(2026, 1, 9, 20), U(2026, 1, 12, 5)), wk
bad(call("save_quiet", {"on": True, "tz": "Mars/Base", "from": "22:00", "to": "07:00"})); bad(call("save_quiet", {"on": True, "tz": "UTC", "from": "9", "to": "07:00"}))
hm = lambda d: (C_NOW() + d).strftime("%H:%M")
quiet = {"on": True, "tz": "UTC", "from": hm(-dt.timedelta(hours=1)), "to": hm(dt.timedelta(hours=3)), "scope": "sites", "site_ids": [], "escalate": 60}
bad(call("save_quiet", quiet))
fern["tags"] = ["vip"]
ok(call("save_quiet", dict(quiet, scope="tag", tag="vip")))
I = M["Incidents"]
E.OUTBOX.clear()
i1 = I.open_incident(ana, "down", "Fern is down", "x", site=fern)
assert len(E.OUTBOX) == 1, "a site that may wake somebody does"
I.resolve(site=fern, kind="down", how="Back"); n0 = len(E.OUTBOX)
i2 = I.open_incident(ana, "look", "Fern: Home suddenly looks different", "x", site=fern)
assert len(E.OUTBOX) == n0 and T.held_alerts.get(incident=i2) is not None, "small things wait"
fern["tags"] = ["other"]
i3 = I.open_incident(ana, "down", "Fern is down", "x", site=fern)
assert len(E.OUTBOX) == n0
DU.release(); assert len(E.OUTBOX) == n0
DU.release(C_NOW() + dt.timedelta(minutes=61))
assert len(E.OUTBOX) == n0 + 1 and E.OUTBOX[-1]["to"] == "ana@example.com", ("a dead site still reaches somebody", len(E.OUTBOX) - n0, [m["to"] for m in E.OUTBOX], ana["alert_email"], [dict(h) for h in T.held_alerts.search()])
DU.release(C_NOW() + dt.timedelta(hours=5))
assert len(E.OUTBOX) == n0 + 2 and "While it was quiet" in E.OUTBOX[-1]["text"] and not T.held_alerts.search()
I.resolve(site=fern, kind="down", how="Back"); i2.update(resolved=C_NOW())
ok(call("save_quiet", dict(quiet, on=False, scope="all")))
r = ok(call("add_person", "Theo"))
tok = r["person"]["link"].rsplit("/", 1)[1]
theo = T.oncall_people.get(token=tok)
span = [(C_NOW() + dt.timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M") for m in (-5, 600)]
bad(call("add_shift", theo.get_id(), *span), "nobody is put on call before they agreed")
as_user(None)
bad(call("duty_send_code", tok, "nope")); bad(call("duty_page", "x" * 32))
E.OUTBOX.clear(); ok(call("duty_send_code", tok, "theo@example.com"))
assert E.OUTBOX[-1]["to"] == "theo@example.com"
for _ in range(6):
    bad(call("duty_confirm", tok, "AAAAAA"))
bad(call("duty_confirm", tok, theo["code"]), "too many guesses")
ok(call("duty_send_code", tok, "theo@example.com")); assert ok(call("duty_confirm", tok, theo["code"]))["state"] == "ready"
assert "ana@example.com" not in json.dumps(call("duty_page", tok))
ok(call("duty_send_code", tok, "theo@example.com")); bad(call("duty_send_code", tok, "theo@example.com"), "3 mails an hour at most"); ok(call("duty_confirm", tok, theo["code"]))
as_user(ana)
ok(call("add_shift", theo.get_id(), *span)); bad(call("add_shift", theo.get_id(), span[1], span[0]))
assert ok({"ok": True, **call("get_duty")})["now"] == "Theo"
E.OUTBOX.clear(); assert DU.send(ana, "", "S", "T")[1] == "theo@example.com" and "#duty/" in E.OUTBOX[-1]["text"]
real_send = E.send
E.send = lambda **kw: (_ for _ in ()).throw(RuntimeError("bounced")) if kw["to"].startswith("theo") else real_send(**kw)
assert DU.send(ana, "", "S", "T")[1] == "ana@example.com", "his mail fails: the owner gets it"
E.send = real_send
as_user(None); ok(call("duty_stop", tok)); assert DU.on_call(ana) is None, "stop works at once"
as_user(bob); bad(call("add_shift", theo.get_id(), *span)); call("remove_person", theo.get_id()); assert T.oncall_people.get(token=tok) is not None
as_user(ana)

# ------------------------------------------------------------------ rollback
P.post_json = real_post
rb = ok(call("get_rollback", sid))["rollback"]
bad(call("save_rollback", sid, "http://shop.test/hook")); bad(call("save_rollback", sid, "https://10.0.0.1/hook")); bad(call("test_rollback", sid))
ok(call("save_rollback", sid, "https://shop.test/hook"))
real_url = fern["rollback_url"]
P_post = P.post_json


def plain_post(url, payload, timeout=10, body=None, headers=None):   # the little shop speaks http only: same body, same headers
    import urllib.request as ur
    req = ur.Request("http://127.0.0.1:%d/hook" % PORT, data=body, method="POST", headers=headers or {})
    try:
        return ur.urlopen(req, timeout=5).getcode()
    except ur.HTTPError as e:
        return e.code


P.post_json = plain_post
assert ok(call("test_rollback", sid))["code"] == 200
head, body = SITE["hook"][-1]
assert json.loads(body)["event"] == "ping" and head["x-vitalrpa-signature"] == "sha256=" + _hmac.new(rb["secret"].encode(), head["x-vitalrpa-timestamp"].encode() + b"." + body, hashlib.sha256).hexdigest()
dtok = rb["deploy"].split("t=")[1].split("&")[0]
assert RB.deployed("dp_x", "1")[0] == 404 and RB.deployed(dtok, "1.0")[0] == 200 and RB.deployed(dtok, "1.1")[0] == 200
old = T.deploys.get(version="1.0"); old["at"] = now - dt.timedelta(days=1)
pb = T.playbooks.search(owner=ana)[0]
inc = I.open_incident(ana, "down", "Fern is down", "HTTP 500", site=fern)
E.OUTBOX.clear()
assert RB.ask(inc, pb)[0] and "1.0" in E.OUTBOX[-1]["text"]
assert RB.ask(inc, pb)[2] == "Somebody was asked already" and len(E.OUTBOX) == 1
a = T.approvals.get(state="waiting")
hooks = len(SITE["hook"])
as_user(None)
pub = ok(call("get_approval", a["token"]))["approval"]
assert pub["to_version"] == "1.0" and "@" not in json.dumps(pub) and "hook" not in json.dumps(pub)
RB.LOOKS_S = (0, 0, 0)
assert [RB._decide(a.get_id(), True, "one"), RB._decide(a.get_id(), True, "two")] == ["go", "late"], "two taps at once: one call"
assert a["approved_by"] == "one"
set_next(); assert RB.carry_out(a.get_id()) == "done" and RB.carry_out(a.get_id()) is None and len(SITE["hook"]) == hooks + 1
assert json.loads(SITE["hook"][-1][1])["to_version"] == "1.0" and a["token"][:16] not in SITE["hook"][-1][1].decode()
assert inc["resolved"] is not None and any("Rolled back" in n["text"] for n in inc["notes"])
as_user(ana)
inc = I.open_incident(ana, "down", "Fern is down", "HTTP 500", site=fern); RB.ask(inc, pb); a = T.approvals.get(state="waiting"); a["expires"] = now - dt.timedelta(minutes=1)
as_user(None); assert ok(call("answer_approval", a["token"], True))["approval"]["state"] == "expired" and len(SITE["hook"]) == hooks + 1
RB.ask(inc, pb); a = T.approvals.get(state="waiting"); I.resolve(site=fern, kind="down", how="Back")
assert ok(call("answer_approval", a["token"], True))["approval"]["state"] == "not_needed" and len(SITE["hook"]) == hooks + 1, "the site is back: nothing is touched"
as_user(ana)
inc = I.open_incident(ana, "down", "Fern is down", "HTTP 500", site=fern); RB.ask(inc, pb); a = T.approvals.get(state="waiting")
as_user(bob); bad(call("answer_here", a.get_id(), True)); as_user(ana)
SITE["hook_code"] = 500; assert ok(call("answer_here", a.get_id(), True))["approval"]["state"] == "failed"; SITE["hook_code"] = 200
RB.ask(inc, pb); a = T.approvals.get(state="waiting"); assert ok(call("answer_here", a.get_id(), False))["approval"]["state"] == "declined"
I.resolve(site=fern, kind="down", how="Back")

# ------------------------------------------------------------------ the care report
rep = ok(call("save_report", {"title": "Fern: website care", "tag": "", "note": ""}))["report"]
bad(call("save_report_brand", rep["id"], {"brand_name": "X", "brand_color": "red"}))
bad(call("save_report_brand", rep["id"], {"logo": anvil.BlobMedia("image/svg+xml", b"<svg onload=alert(1)>")}))
ok(call("save_report_brand", rep["id"], {"brand_name": "Ana's Web Care", "brand_color": "#0f766e", "contact": "ana", "logo": anvil.BlobMedia("image/png", b"\x89PNG123")}))
key = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
ok(call("save_report_work", rep["id"], key, "- Updated the plugins\n\n* New photos")); bad(call("save_report_work", rep["id"], "1999-01", "x"))
rn = C_NOW()
for title, res, days in (("Fern: certificate expires in 12 days", "Certificate valid for 89 days", 0), ("Fern: certificate expires in 1 day", "Certificate valid for 89 days", 3), ("Fern: domain expires in 9 days", "Resolved by Ana", 0)):
    T.incidents.add_row(owner=ana, site=fern, heartbeat=None, kind="ssl" if "cert" in title else "domain", severity="warning", title=title, detail="", started=rn - dt.timedelta(days=days, minutes=2), resolved=rn - dt.timedelta(minutes=1),
                        resolution=res, acked=False, notes=[], is_demo=False)
as_user(None)
cr = ok(call("get_report", rep["token"], key))["report"]
assert cr["brand"]["name"] == "Ana's Web Care" and cr["brand"]["logo"].startswith("data:image/png") and cr["work"] == ["Updated the plugins", "New photos"]
renewed = [x for x in cr["caught"]["items"] if "renewed" in x["text"]]
assert len(renewed) == 1 and "11 days" in renewed[0]["text"], "only what the log proves: %r" % renewed
assert cr["caught"]["stopped"] == 2 and cr["caught"]["arrived"] == 0, cr["caught"]
as_user(ana)
bad(call("save_report_brand", "nope", {})); as_user(bob); bad(call("save_report_work", rep["id"], key, "x")); as_user(ana)
old_token = rep["token"]; ok(call("rotate_report_link", rep["id"])); as_user(None); bad(call("get_report", old_token)); as_user(ana)
ok(call("save_alerts", "", False, True)); assert ana["care_mail"] is True
E.OUTBOX.clear(); real_today = M["common"].today
M["common"].today = lambda: dt.date(2026, 12, 1)
assert M["Reports"].care_mail() == 1 and M["Reports"].care_mail() == 0 and E.OUTBOX[-1]["to"] == "ana@example.com"
M["common"].today = real_today

# ------------------------------------------------------------------ bulk add from a client list
text = "Harbor Dental (harbordental.com)\n1. Maple & Co. Law - https://maplelaw.ca/contact #law\ninfo@littlefern.org\nJane Doe jane@gmail.com\nwww.pinecrest.co.uk"
rows = ok(call("bulk_preview", text))["rows"]
assert [(r["url"], r["name"], r["state"]) for r in rows] == [("https://harbordental.com/", "Harbor Dental", "ok"), ("https://maplelaw.ca/contact", "Maple & Co. Law", "ok"), ("https://littlefern.org/", "littlefern.org", "ok"),
                                                             (rows[3]["url"], rows[3]["name"], "bad"), ("https://www.pinecrest.co.uk/", "pinecrest.co.uk", "ok")], rows
rows = ok(call("bulk_preview", "Client,Contact\nHarbor Dental,mail@harbordental.com\nFern,fern.test"))["rows"]
assert [r["url"] for r in rows if r["state"] == "ok"] == ["https://harbordental.com/", "https://fern.test/"], rows
BA = ok(call("bulk_add", "http://one.test\nhttp://two.test, My two", 60, "", []))
pr = ok(call("bulk_progress", BA["ids"]))
assert pr["done"] and pr["sites"][0]["name"] == "Fern Coffee" and pr["sites"][1]["name"] == "My two" and pr["sites"][0]["ssl_days"] is None and pr["sites"][0]["domain_days"], pr
as_user(bob); assert ok(call("bulk_progress", BA["ids"]))["sites"] == []; as_user(ana)
for x in BA["ids"]:
    ok(call("delete_site", x))

# ------------------------------------------------------------------ the free check-up
as_user(None); clear()
anvil.server.context.client.ip = "203.0.113.50"
read_page = M["Checkup"]._read_page
M["Checkup"]._read_page = lambda u: read_page(u.replace("https://", "http://"))      # the little shop has no certificate
SITE["meta"] = "<meta name=robots content=noindex>"
r = ok(call("checkup_http", "http://a.checkme.test")); r = ok(call("checkup_tls", r["run_id"]))
assert any(x["key"] == "search" and x["status"] == "bad" for x in r["rows"]), r["rows"]
SITE["meta"] = ""
c_row = T.checkups.get(host="a.checkme.test"); assert c_row["visitor"] and "203" not in c_row["visitor"]
clear(); fails = 0
for i in range(12):
    clear(); fails += 0 if call("checkup_http", "b%d.checkme.test" % i).get("ok") else 1
assert fails == 3, "ten an hour for one domain: %d" % fails
for i in range(8):
    clear(); last = call("checkup_http", "site%d.test" % i)
assert not last.get("ok") and "connection" in last["error"], last
bad(call("checkup_http", "http://169.254.169.254/")); bad(call("checkup_http", "localhost"))

# ------------------------------------------------------------------ the free amounts, once payments are on
as_user(ana); clear(); as_user(ana)
LT, LM = M["Lifetime"], M["Limits"]
keep = LT.unlocked
LT.unlocked = lambda user=None, s=None, was_free=False: False
assert (LM.journeys(ana), LM.form_tests(ana), LM.watched(ana), LM.branded(ana)) == (2, 1, 5, 1)
assert "Agency pack" in bad(call("save_journey", dict(jd, name="Third")))["error"]
LT.unlocked = keep

# ------------------------------------------------------------------ a site takes everything with it
ok(call("delete_site", sid))
for t in ("journeys", "journey_runs", "watched_pages", "page_shots", "deploys", "approvals", "stopped_alarms", "held_alerts"):
    assert not getattr(T, t).search(is_demo=False) if t != "held_alerts" else not T.held_alerts.search(), t
sample = call("get_console", True)
shop = next(s for s in sample["sites"] if s["name"] == "Northwind Coffee shop")
jj = ok(call("get_journeys", shop["id"]))["journeys"]
assert jj and jj[0]["demo"] and not jj[0]["can_edit"] and jj[0]["last_steps"]
P._resolves_public, P._public_connect = guards
httpd.shutdown()
