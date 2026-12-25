from anvil import *

from ._anvil_designer import PageRowTemplate
from ... import router, state

LED = {"operational": "up", "degraded": "slow", "maintenance": "maintenance", "outage": "down", "waiting": "pending"}


class PageRow(PageRowTemplate):
    """Status pages: one page in the owner's list, a link to its editor."""

    def __init__(self, **properties):
        super().__init__(**properties)
        p, n = self.item, self.dom_nodes
        n["row"].setAttribute("href", router.href("statuspage", p["id"]))
        n["led"].className = "vr-led s-" + LED.get(p["overall"], "up")
        n["title"].textContent = p["title"]
        n["sub"].textContent = "/%s \u00b7 %s%s" % (p["slug"], state.plural(p["count"], "site"),
                                                   " \u00b7 " + state.plural(p["open_updates"], "open update") if p["open_updates"] else "")
        n["badge"].textContent = "Public" if p["public"] else "Only you"
        n["badge"].className = "ui-badge" + (" good" if p["public"] else "")
