from anvil import *

from ._anvil_designer import FilledRowTemplate
from ... import router, vr


class FilledRow(FilledRowTemplate):
    """Add many sites, afterwards: one new site and what the robots have found out so far."""

    def __init__(self, **properties):
        super().__init__(**properties)
        s, n = self.item, self.dom_nodes
        n["name"].textContent = s["name"]
        n["name"].setAttribute("href", router.href("site", s["id"]))
        n["host"].textContent = s["host"]
        n["led"].className = "vr-led s-" + s["status"]
        n["status"].textContent = "On the way" if s["status"] == "pending" else "%s%s" % (vr.STATUS.get(s["status"], s["status"]), ", " + vr.ms(s["ms"]) if s["ms"] and not s["error"] else "")
        wait = "" if s["done"] else "looking it up"
        self._days("ssl", "Certificate", s["ssl_days"], s["ssl_error"] or wait or ("no https" if not s["https"] else "unknown"), 14)
        self._days("dom", "Domain", s["domain_days"], wait or s["domain_error"] or "no public date", 30)

    def _days(self, key, word, days, other, warn):
        node = self.dom_nodes[key]
        node.textContent = "%s: %s" % (word, "%d days left" % days if days is not None else other)
        node.className = "bad" if days is not None and days <= 3 else "warn" if days is not None and days <= warn else ""
