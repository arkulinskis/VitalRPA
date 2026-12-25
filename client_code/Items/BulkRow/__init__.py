from anvil import *

from ._anvil_designer import BulkRowTemplate
from ... import state


class BulkRow(BulkRowTemplate):
    """Add many sites: one line of the list as the robots read it."""

    def __init__(self, **properties):
        super().__init__(**properties)
        r, n = self.item, self.dom_nodes
        good = r["state"] == "ok"
        self.box.checked, self.box.enabled = good, good
        state.set_control_attr(self.box, "aria-label", "Add " + (r["name"] or r["url"]))
        n["row"].classList.add("is-" + r["state"])
        n["name"].textContent = r["name"] or r["url"] or "(empty)"
        n["url"].textContent = r["url"]
        n["tags"].textContent = " ".join("#" + t for t in r["tags"])
        n["why"].textContent = "Ready" if good else r["why"]

    @handle("box", "change")
    def box_change(self, **event_args):
        self.parent.raise_event("x-tick")

    def left_out(self):
        return self.item["state"] == "ok" and not self.box.checked
