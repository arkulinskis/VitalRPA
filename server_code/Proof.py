"""Proof: "this site is mine". Journeys and form tests send data to a site, so they only run on a site whose owner has shown
control of it. Three ways, whichever is easiest; the robot reads the home page (or one file) and looks for a word only the
owner of the account was given:

  file    https://site/.well-known/vitalrpa.txt holding exactly the site's code
  meta    <meta name="vitalrpa-site" content="CODE"> on the home page
  beacon  the visitor beacon's snippet on the home page, with this site's key in it

A beacon that was only RECEIVED proves nothing (anyone who knows the key can send one), and neither does a page address with
parameters (it could echo the code back), so only the bare home page counts. The proof is looked at again every 7 days: when
the page answers but the code is gone, journeys stop.
"""
import re

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import PageRead, Probe, Walker

AGAIN_DAYS = 7
WAYS = {"file": "a file", "meta": "a meta tag", "beacon": "the beacon snippet"}


def host_pair(host):
    """The host with and without www."""
    host = (host or "").lower()
    bare = host[4:] if host.startswith("www.") else host
    return {bare, "www." + bare} if bare else set()


@tables.in_transaction
def _token(site_id):
    s = C.must(app_tables.sites.get_by_id(site_id))
    if not s["proof_token"]:
        s["proof_token"] = C.token(24, "vrpa-")
    return s["proof_token"]


def token_of(site):
    return C.col(site, "proof_token") or _token(site.get_id())


def is_proven(site):
    return bool(site["is_demo"]) or C.col(site, "proven") is not None


def allowed_hosts(owner):
    """Every host this owner has proven: where their journeys may go."""
    out = set()
    for s in app_tables.sites.search(owner=owner):
        if C.col(s, "proven") is not None:
            out |= host_pair(Probe.host_of(s["url"]))
    return out


def home_of(site):
    u = site["url"].split("//", 1)
    return u[0] + "//" + u[1].split("/", 1)[0].split("?", 1)[0] + "/"


def look(site):
    """(way or None, did the site answer at all, what went wrong). Network only plus reading the row."""
    code, home = token_of(site), home_of(site)
    hosts = host_pair(Probe.host_of(home))
    answered, why = False, ""
    s = Walker.Session(hosts, timeout=10, max_s=25, agent=Probe.UA)
    try:
        r = s.open(home + ".well-known/vitalrpa.txt", max_bytes=2000)
        if r["code"] == 200 and r["html"].strip().lstrip("\ufeff") == code:
            return "file", True, ""
        answered = r["code"] is not None
        why = r["error"] or ""
    except Walker.Stop as e:
        why = e.note
    try:
        r = s.open(home, max_bytes=3 * 1024 * 1024)
        if r["code"] and r["code"] < 400:
            answered = True
            page = PageRead.read(r["html"], r["url"])
            if page.metas.get("vitalrpa-site", "").strip() == code:
                return "meta", True, ""
            key = site["site_key"] or ""
            if key and any(re.search(r"""["']%s["']""" % re.escape(key), x) for x in page.inline_scripts):
                return "beacon", True, ""
        else:
            answered, why = False, r["error"] or "HTTP %s" % r["code"]
    except Walker.Stop as e:
        answered, why = False, e.note
    return None, answered, why


def still_proven(site):
    """Before a robot sends data: is the proof fresh? Looks again after AGAIN_DAYS. False = the code is gone."""
    if site["is_demo"]:
        return True
    if C.col(site, "proven") is None:
        return False
    checked = C.col(site, "proof_checked") or site["proven"]
    if (C.now() - C.utc(checked)).days < AGAIN_DAYS:
        return True
    way, answered, _ = look(site)
    if way:
        site.update(proof_checked=C.now(), proven_how=way)
        return True
    if answered:
        site.update(proven=None, proven_how=None)
        return False
    return True   # the site didn't answer: that says nothing about whose it is


def to_dict(site, me):
    if not C.can_edit(site, me):
        return {"proven": is_proven(site), "how": None}
    code, home = token_of(site), home_of(site)
    return {"proven": is_proven(site), "how": WAYS.get(C.col(site, "proven_how") or "", None), "since": C.iso(C.col(site, "proven")), "code": code,
            "file": home + ".well-known/vitalrpa.txt", "tag": '<meta name="vitalrpa-site" content="%s">' % code}


@anvil.server.callable(require_user=True)
def prove_site(site_id):
    """"Look now": reads the file, the tag and the snippet once."""
    me = C.require_user()
    s = C.row_by_id(app_tables.sites, site_id)
    err = C.edit_error(s, me)
    if err:
        return C.fail(err)
    if C.rate_limited("prove", 20, 3600):
        return C.fail("That's a lot of tries in one hour. Give the change a little time to reach your site, then try again.")
    way, answered, why = look(s)
    if way is None:
        return C.fail("The code isn't there yet. The robot looked for the file, the tag and the beacon snippet on %s." % home_of(s) if answered
                      else "The robot couldn't read your site (%s)." % (why or "no answer"))
    s.update(proven=C.now(), proven_how=way, proof_checked=C.now())
    return C.ok(proof=to_dict(s, me))
