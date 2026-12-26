"""Monitor: run one check on a site and record everything it means.

run_check(site): the check row, the day's totals, the site's status, and incidents:
  - a failed check is retried 2 minutes later before anyone is alarmed (status "retrying");
  - the Nth failure in a row (sites.confirm_checks: 1, 2 = default, 3 or 5) marks the site down and opens a "down" incident;
  - calm robots: before a failure with no HTTP answer counts, the robot checks its own connection (Probe.reference_ok);
    if that is down too, the check is written as "not counted" (source robot-network) and nothing else changes;
  - while a site is down the robots look every 5 minutes, so recovery is noticed quickly;
  - SLOW_STREAK slow checks in a row open a "slow" incident; a fast check closes it.
  - broken pages: a page that answers 200 but only says "Error establishing a database connection" (Probe.BROKEN_PAGES) or
    holds the site's "text that must not appear" is a failure;
  - planned work (Maintenance): checks go on, but a failure during a window is written as source "maintenance", counts for
    nothing and alerts nobody;
  - a firewall that asks the robot to prove it's human (Probe "challenge") is not an outage: status "blocked", one
    incident that says what to allow.
inspect(site): the certificate and domain checks (daily, or "Full inspection" on the site page).
"""
import datetime as dt
import threading
import time

from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Probe
from . import Incidents
from . import Guard
from . import Maintenance

SLOW_STREAK = 3
RETRY_MIN = 2
DOWN_EVERY_MIN = 5
SSL_WARN_DAYS = 14
# These issuers only hand out certificates that a program renews by itself, with a third of the lifetime left. One that is
# still there with less than about a fifth left was not renewed: the job on the server has probably stopped.
AUTO_ISSUERS = ("let's encrypt", "google trust services", "zerossl")
AUTO_LATE = 0.22
DOMAIN_WARN_DAYS = 30
INTERVALS = [5, 15, 30, 60, 180, 360, 720, 1440]


def profile(site):
    from . import DemoData
    p = DemoData.profile(site) if site["is_demo"] else None
    return p or {"base": 230, "jitter": 60, "url": site["url"], "headers": 3, "bytes": 52000}


def simulated(site):
    return bool(site["is_demo"]) or Probe.SIMULATE_ALL


def daily_row(site, day=None):
    day = day or C.today()
    for r in app_tables.daily.search(site=site, day=day):
        return r
    return app_tables.daily.add_row(site=site, day=day, checks=0, fails=0, ms_sum=0, views=0, visitors=0, errors=0,
                                    load_sum=0, load_n=0, ttfb_sum=0, pages={}, refs={}, devices={}, hours=[0] * 24,
                                    is_demo=bool(site["is_demo"]))


def evaluate(site, r):
    """('up' | 'slow' | 'fail', problem text or None) for one probe result."""
    code = r.get("code")
    if not code:
        return "fail", r.get("error") or "No answer"
    expect = site["expect_status"]
    good = (code == expect) if expect else (200 <= code < 400)
    if not good:
        why = Probe.reason(code)
        return "fail", "HTTP %d%s" % (code, (" " + why) if why else "") + (" (expected %d)" % expect if expect else "")
    if r.get("body_error") and site["keyword"]:
        return "fail", "The page broke off before the text could be checked (%s)" % r["body_error"]
    if r.get("keyword_found") is False:
        return "fail", 'The text "%s" is missing from the page' % (site["keyword"] or "")
    if r.get("forbid_found"):
        return "fail", 'The page shows "%s"' % (C.col(site, "forbid_text") or "")
    if r.get("broken"):
        return "fail", 'The page answers, but it shows "%s"' % r["broken"]
    if r.get("ms") and r["ms"] > (site["slow_ms"] or 3000):
        return "slow", "Slow: %d ms (limit %d ms)" % (r["ms"], site["slow_ms"] or 3000)
    return "up", None


CONFIRM_CHOICES = [1, 2, 3, 5]
NETWORK_SOURCE = "robot-network"   # a check that didn't count: the robot's own connection was down
MAINT_SOURCE = "maintenance"       # ... it failed during planned work
BLOCKED_SOURCE = "blocked"         # ... the site's firewall wanted proof that the robot is human
UNCOUNTED = (NETWORK_SOURCE, MAINT_SOURCE, BLOCKED_SOURCE)


def set_extra(site, **fields):
    """Columns added after launch, each in its own guarded statement."""
    done = True
    for k, v in fields.items():
        try:
            if site[k] != v:
                site[k] = v
        except tables.TransactionConflict:
            raise
        except Exception as e:  # noqa: BLE001 - column not there until the Schema Mismatch is accepted
            print("set_extra %s: %r" % (k, e))
            done = False
    return done


def confirm_checks(site):
    """How many failed checks in a row open a "down" incident (Settings -> Alert after). Safe before the user has
    accepted the new column: anything missing or odd means the old rule, 2."""
    try:
        n = int(site["confirm_checks"] or 2)
    except Exception:  # noqa: BLE001 - NoSuchColumnError until the Schema Mismatch is accepted
        return 2
    return n if n in CONFIRM_CHOICES else 2


def _not_counted(site, r, at):
    """The robot's own line was down: record the check as "not counted", keep the site's status and failure count,
    and look again in 2 minutes. No incident, no playbook, no change to uptime."""
    why = r.get("error") or "No answer"
    app_tables.checks.add_row(site=site, at=at, ok=True, slow=False, code=None, ms=r.get("ms"),
                              error="Not counted: the robot's own connection failed (%s)" % why[:120],
                              source=NETWORK_SOURCE, is_demo=bool(site["is_demo"]))
    Guard.note(site, "robot_line", "%s, but the control addresses didn't answer either" % why[:120], at=at)
    site.update(last_check=at, next_check=at + dt.timedelta(minutes=RETRY_MIN))
    return {"state": "skipped", "status": site["status"], "code": None, "ms": r.get("ms"),
            "problem": "Not counted: the robot's own connection failed", "at": C.iso(at), "redirects": None, "bytes": None}


def _maintenance(site, r, at, problem, window):
    """The site failed (or was slow) during planned work: keep looking, stay quiet, count nothing."""
    app_tables.checks.add_row(site=site, at=at, ok=False, slow=False, code=r.get("code"), ms=r.get("ms"),
                              error="Planned work (%s): %s" % (window["title"], problem), source=MAINT_SOURCE, is_demo=bool(site["is_demo"]))
    Guard.note(site, "planned", "%s, during \u201c%s\u201d" % (problem, window["title"]), at=at)
    nxt = min(at + dt.timedelta(minutes=site["interval_min"] or 60), max(window["end"], at) + dt.timedelta(minutes=1))
    changes = dict(last_check=at, last_ms=r.get("ms"), last_code=r.get("code"), last_error=problem, next_check=nxt, fails=0, slow_streak=0)
    if not site["paused"] and site["status"] != "maintenance":
        changes.update(status="maintenance", status_since=at)
    site.update(**changes)
    return {"state": "maintenance", "status": site["status"], "code": r.get("code"), "ms": r.get("ms"), "problem": problem,
            "at": C.iso(at), "redirects": r.get("redirects"), "bytes": r.get("bytes")}


def _blocked(site, r, at):
    """The edge answered with "prove you're human": the site is probably fine, but the robots can't see it."""
    who = r["challenge"]
    why = "%s's firewall asked the robot to prove it's human (HTTP %s)" % (who, r.get("code"))
    app_tables.checks.add_row(site=site, at=at, ok=True, slow=False, code=r.get("code"), ms=r.get("ms"), error="Not counted: " + why,
                              source=BLOCKED_SOURCE, is_demo=bool(site["is_demo"]))
    Guard.note(site, "blocked", why, at=at)
    changes = dict(last_check=at, last_ms=r.get("ms"), last_code=r.get("code"), last_error=why,
                   next_check=at + dt.timedelta(minutes=site["interval_min"] or 60))
    if not site["paused"] and site["status"] != "blocked":
        changes.update(status="blocked", status_since=at)
    site.update(**changes)
    Incidents.open_incident(site["owner"], "blocked", "%s: the robots can't get in" % site["name"],
                            "%s. This is not an outage, but the site isn't being watched. In %s, allow the user agent "
                            "VitalRPA-Bot, then run a check." % (why, who), site=site)
    return {"state": "blocked", "status": site["status"], "code": r.get("code"), "ms": r.get("ms"), "problem": why,
            "at": C.iso(at), "redirects": r.get("redirects"), "bytes": r.get("bytes")}


def fetch(url, keyword, forbid, timeout):
    """The network part of a check. No tables, so Bots can run several side by side."""
    return Probe.http_check(url, keyword or None, timeout=timeout, forbid=forbid or None)


VISIT_MAX_S = 20   # a whole visit, redirects and a dripping page included (http_check's timeout is per network step)


def fetch_all(jobs, max_s=VISIT_MAX_S):
    """Several visits side by side; the results in the same order. A visit that isn't done after max_s counts as timed out and
    is left behind (daemon thread), so one hanging site never holds up the others or the end of the task."""
    out: list = [None] * len(jobs)

    def visit(i, args):
        try:
            out[i] = fetch(*args)
        except Exception as e:  # noqa: BLE001 - a page that breaks the reader is a failed check, not a crashed sweep
            out[i] = {"code": None, "ms": None, "error": "Couldn't read the answer (%s)" % type(e).__name__}
    crew = [threading.Thread(target=visit, args=(i, a), daemon=True) for i, a in enumerate(jobs)]
    end = time.monotonic() + max_s
    for t in crew:
        t.start()
    for t in crew:
        t.join(max(0, end - time.monotonic()))
    return [r or {"code": None, "ms": int(max_s * 1000), "error": "Timed out after %d s" % max_s} for r in list(out)]


def fetch_args(site, timeout=12):
    return site["url"], site["keyword"], C.col(site, "forbid_text"), timeout


def run_check(site, at=None, source="robot", timeout=12, result=None):
    """Check the site now (or at `at`, for the demo's catch-up) and record it. Returns a summary dict.
    result: what fetch() already brought back."""
    at = at or C.now()
    if simulated(site):
        r = Probe.simulate(profile(site), "%s|%s" % (site["url"], at.strftime("%Y%m%d%H%M")))
    else:
        r = result or fetch_all([fetch_args(site, timeout)], 15)[0]
    state, problem = evaluate(site, r)
    if state == "fail" and not r.get("code") and not simulated(site) and not Probe.reference_ok():
        return _not_counted(site, r, at)
    if r.get("ip"):
        set_extra(site, server_ip=r["ip"])
    if r.get("server") and state != "up" and site["server"] != r["server"]:
        site["server"] = r["server"]
    if r.get("challenge") and state == "fail" and not simulated(site):
        return _blocked(site, r, at)
    window = Maintenance.active_for(site, at) if state != "up" else None
    if window is not None:
        return _maintenance(site, r, at, problem, window)
    demo = bool(site["is_demo"])
    app_tables.checks.add_row(site=site, at=at, ok=state != "fail", slow=state == "slow", code=r.get("code"),
                              ms=r.get("ms"), error=problem, source=source, is_demo=demo)
    d = daily_row(site, at.date())
    d.update(checks=(d["checks"] or 0) + 1, fails=(d["fails"] or 0) + (1 if state == "fail" else 0),
             ms_sum=(d["ms_sum"] or 0) + (r.get("ms") or 0))

    fails = (site["fails"] or 0) + 1 if state == "fail" else 0
    slow_streak = (site["slow_streak"] or 0) + 1 if state == "slow" else 0
    interval = site["interval_min"] or 60
    need = confirm_checks(site)
    if state == "fail" and fails >= need and site["status"] != "down" and not demo:
        two = Guard.second_place(site)
        if two and two["ok"] and C.utc(two["at"]) >= at - dt.timedelta(minutes=RETRY_MIN + 1):   # seen working while we saw it fail
            Guard.note(site, "runner", "%s here, but %s loaded it at %s UTC" % (problem, two["place"], C.utc(two["at"]).strftime("%H:%M")), at=at)
            need = fails + 1
    if state != "fail" and site["status"] == "retrying" and site["fails"]:
        Guard.note(site, "recovered", "%s, then fine again %d minutes later" % (site["last_error"] or "It failed", max(1, round((at - (C.utc(site["last_check"]) or at)).total_seconds() / 60))), at=at)
    if state == "fail" and fails < need:
        status, nxt = "retrying", at + dt.timedelta(minutes=RETRY_MIN)
    elif state == "fail":
        status, nxt = "down", at + dt.timedelta(minutes=min(interval, DOWN_EVERY_MIN))
    else:
        status, nxt = ("slow" if state == "slow" else "up"), at + dt.timedelta(minutes=interval)
    changes = dict(last_check=at, last_ms=r.get("ms"), last_code=r.get("code"), last_error=problem, fails=fails,
                   slow_streak=slow_streak, next_check=nxt)
    if not site["paused"]:
        changes["status"] = status
        if status != site["status"]:
            changes["status_since"] = at
    if r.get("headers"):
        changes["sec_headers"] = r["headers"]
    if r.get("bytes") is not None:
        changes["page_bytes"] = r["bytes"]
    if r.get("server"):
        changes["server"] = r["server"]
    site.update(**changes)

    name = site["name"]
    if state == "fail" and fails >= need:
        known = site["status_since"] is not None and C.utc(site["status_since"]) != at   # down already: the incident is open
        Incidents.open_incident(site["owner"], "down", "%s is down" % name,
                                problem if known or demo else "%s. %s" % (problem, Guard.evidence(site, fails, r.get("code"))), site=site)
    if site["status"] != "blocked":
        Incidents.resolve(site=site, kind="blocked", how="The robots can load it again")
    if state != "fail":
        Incidents.resolve(site=site, kind="down", how="Back up: HTTP %s in %s ms" % (r.get("code"), r.get("ms")))
    if state == "slow" and slow_streak >= SLOW_STREAK:
        Incidents.open_incident(site["owner"], "slow", "%s is slow" % name,
                                "%d slow checks in a row (latest %d ms)" % (slow_streak, r.get("ms") or 0), site=site)
    if state == "up":
        Incidents.resolve(site=site, kind="slow", how="Fast again: %s ms" % r.get("ms"))
    return {"state": state, "status": site["status"], "code": r.get("code"), "ms": r.get("ms"), "problem": problem,
            "at": C.iso(at), "redirects": r.get("redirects"), "bytes": r.get("bytes")}


def inspect(site):
    """Certificate + domain registration. Opens or closes "ssl" and "domain" incidents."""
    host = Probe.host_of(site["url"])
    https = (site["url"] or "").startswith("https://")
    if simulated(site):
        cert = Probe.simulate_cert(profile(site)) if https else None
        dom = Probe.simulate_domain(profile(site), host)
    else:
        cert = Probe.cert_check(host) if https else None
        dom = Probe.domain_check(host)
    changes = {"inspected": C.now()}
    name = site["name"]
    if cert is not None:
        changes.update(ssl_expires=cert["expires"], ssl_issuer=cert["issuer"], ssl_error=cert["error"])
        days = _days_left(cert["expires"])
        if cert["error"]:
            Incidents.open_incident(site["owner"], "ssl", "%s: certificate problem" % name, cert["error"], site=site, severity="critical")
        elif days is not None and days <= cert_warn_days(cert["issuer"], cert.get("life")):
            sev = "critical" if days <= 3 else "warning"
            Incidents.open_incident(site["owner"], "ssl", "%s: certificate expires in %s" % (name, _plural_days(days)),
                                    ("%s certificates renew by themselves, and this one should have by now. The renewal job on the "
                                     "server has probably stopped: run it by hand and read its error." % cert["issuer"])
                                    if cert.get("life") and self_renewing(cert["issuer"]) else
                                    "Issued by %s. Renew it, or check that auto-renewal still works." % (cert["issuer"] or "?"),
                                    site=site, severity=sev)
        else:
            Incidents.resolve(site=site, kind="ssl", how="Certificate valid for %s" % _plural_days(days))
    else:
        changes.update(ssl_expires=None, ssl_issuer=None, ssl_error=None)
    changes.update(domain_expires=dom["expires"], domain_error=dom["error"])
    ddays = _days_left(dom["expires"])
    if ddays is not None and ddays <= DOMAIN_WARN_DAYS:
        Incidents.open_incident(site["owner"], "domain", "%s: domain expires in %s" % (name, _plural_days(ddays)),
                                "%s must be renewed at the registrar." % dom["domain"], site=site,
                                severity="critical" if ddays <= 7 else "warning")
    elif ddays is not None:
        Incidents.resolve(site=site, kind="domain", how="Domain renewed (%s left)" % _plural_days(ddays))
    site.update(**changes)
    set_extra(site, ssl_life=(cert or {}).get("life"))
    return {"ssl_days": _days_left(changes.get("ssl_expires")), "ssl_error": changes.get("ssl_error"),
            "domain_days": ddays, "domain_error": dom["error"]}


def self_renewing(issuer):
    return any(a in (issuer or "").lower() for a in AUTO_ISSUERS)


def cert_warn_days(issuer, life):
    """Days left at which a certificate needs a person: 14, or for self-renewing ones a share of their lifetime
    (90 days: 20, 45 days: 10, 6 days: 1), so short ones do not cry wolf and stuck ones are caught early."""
    return max(1, round(life * AUTO_LATE)) if life and self_renewing(issuer) else SSL_WARN_DAYS


def cert_state(site):
    """(needs a person, renewal looks stuck) for a site's certificate."""
    days, issuer = _days_left(site["ssl_expires"]), site["ssl_issuer"]
    life = C.col(site, "ssl_life") or (90 if site["is_demo"] and self_renewing(issuer) else None)
    if site["ssl_error"]:
        return True, False
    if days is None:
        return False, False
    due = days <= cert_warn_days(issuer, life)
    return due, bool(due and life and self_renewing(issuer))


def _days_left(when):
    when = C.utc(when)
    return None if when is None else int((when - C.now()).total_seconds() // 86400)


def days_left(when):
    return _days_left(when)


def _plural_days(n):
    return "%d day%s" % (n, "" if n == 1 else "s") if n is not None else "?"
