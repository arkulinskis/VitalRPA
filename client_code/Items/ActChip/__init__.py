from anvil import *

from ._anvil_designer import ActChipTemplate

ACT = {"email": ("mail", "Email"), "webhook": ("link", "Webhook"), "recheck": ("refresh", "Recheck"), "repeat": ("bell", "Reminder"), "rollback": ("refresh", "Rollback")}


class ActChip(ActChipTemplate):
    """Robots -> playbook: one action (email to whom, which webhook, a recheck on a fresh connection)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        a, n = self.item, self.dom_nodes
        t = a.get("type")
        label = (a.get("to") or "whoever is on call") if t == "email" else (a.get("url") or "").replace("https://", "") if t == "webhook" else "again after %s min" % a.get("after") if t == "repeat" else "after a tap" if t == "rollback" else "fresh recheck"
        icon, name = ACT.get(t, ("zap", t or ""))
        n["chip"].setAttribute("title", label)
        n["icon"].className = "ic ic-" + icon
        n["text"].textContent = "%s: %s" % (name, label)
