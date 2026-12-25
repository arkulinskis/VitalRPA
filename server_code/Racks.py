"""Racks: which sites really share a server, so a dead server reads as one problem and not as ten.

A site's rack, best answer first:
  1. the name its owner gave the server (sites.host_label, "Hosted on" in the settings); other sites on the same address
     inherit it
  2. the address the robots actually connected to (sites.server_ip)
  3. a delivery network such as Cloudflare: its address says nothing about the real server, so those sites sit together
     in a "real server hidden" rack and are never blamed on each other
"""
from . import common as C

NETWORKS = {"cloudflare": "Cloudflare", "cloudfront": "CloudFront", "akamai": "Akamai", "fastly": "Fastly", "vercel": "Vercel",
            "netlify": "Netlify", "bunnycdn": "Bunny", "github.com": "GitHub Pages", "gws": "Google", "squarespace": "Squarespace",
            "pepyaka": "Wix"}
BAD = ("down", "retrying")


def network_of(site):
    low = (site["server"] or "").lower()
    return next((name for k, name in NETWORKS.items() if k in low), None)


def _label(site):
    if site["is_demo"]:
        from . import DemoData
        return (DemoData.profile(site) or {}).get("rack") or ""
    return C.col(site, "host_label") or ""


def key_of(site, names=None):
    """(key, name, shared). shared = the sites really stand or fall together."""
    label, ip, net = _label(site), C.col(site, "server_ip") or "", network_of(site)
    if not label and ip and not net:
        label = (names or {}).get(ip, "")
    if label:
        return "label:" + label.lower(), label, True
    if net:
        return "net:" + net, net, False
    if ip:
        return "ip:" + ip, "Server " + ip, True
    return "new", "Server not known yet", False


def names_for(sites):
    """{address: the name its owner gave it}, so naming one site names its neighbours."""
    out = {}
    for s in sites:
        ip, label = C.col(s, "server_ip"), _label(s)
        if ip and label and not network_of(s):
            out.setdefault(ip, label)
    return out


def _join(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def verdict(name, sites):
    """The sentence that matters when neighbours fail together, or None. sites = summaries of one shared rack."""
    live = [s for s in sites if not s["paused"] and s["status"] != "maintenance"]
    down = [s for s in live if s["status"] in BAD]
    slow = [s for s in live if s["status"] == "slow"]
    if len(down) + len(slow) < 2 or not down:
        return None
    if len(down) == len(live):
        return {"rack": name, "level": "down", "title": "%s is probably down" % name,
                "text": "All %d sites on it fail at the same time. Call the host, not your developers." % len(live)}
    if len(down) >= 2:
        return {"rack": name, "level": "down", "title": "%d of %d sites on %s are down together" % (len(down), len(live), name),
                "text": "%s. Look at the server they share first." % _join([s["name"] for s in down])}
    return {"rack": name, "level": "slow", "title": "%s is struggling" % name,
            "text": "%s down and %s slow, on the same server. Look there first." % (
                _join([s["name"] for s in down]) + " is", _join([s["name"] for s in slow]) + (" is" if len(slow) == 1 else " are"))}


def build(rows, summaries):
    """Racks for the console: [{key, name, shared, sites: [ids], down, slow, verdict}], and each summary gets "rack"."""
    names, by_id, racks = names_for(rows), {s["id"]: s for s in summaries}, {}
    for r in rows:
        key, name, shared = key_of(r, names)
        x = racks.setdefault(key, {"key": key, "name": name, "shared": shared, "members": []})
        s = by_id[r.get_id()]
        s["rack"], s["rack_name"] = key, name
        x["members"].append(s)
    out = []
    for x in racks.values():
        members = x.pop("members")
        x["sites"] = [s["id"] for s in members]
        x["down"] = sum(1 for s in members if s["status"] in BAD)
        x["slow"] = sum(1 for s in members if s["status"] == "slow")
        x["verdict"] = verdict(x["name"], members) if x["shared"] else None
        out.append(x)
    return sorted(out, key=lambda x: (not x["shared"], -len(x["sites"]), x["name"].lower()))


def shared_by(sites):
    """The one server all these site rows share (for a combined alert), or None."""
    if len(sites) < 2:
        return None
    from anvil.tables import app_tables
    names = names_for(list(app_tables.sites.search(owner=sites[0]["owner"])))
    keys = {key_of(s, names) for s in sites}
    if len(keys) != 1:
        return None
    _, name, shared = keys.pop()
    return name if shared else None
