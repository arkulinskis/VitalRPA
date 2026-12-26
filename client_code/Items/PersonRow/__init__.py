from anvil import *

from ._anvil_designer import PersonRowTemplate
from ... import state, vr

STATES = {"ready": ("good", "Confirmed"), "waiting": ("warn", "Has to confirm"), "stopped": ("bad", "Stopped the messages")}


class PersonRow(PersonRowTemplate):
    """#oncall: a colleague, whether they agreed, and the link to send them."""

    def __init__(self, **properties):
        super().__init__(**properties)
        p, n = self.item, self.dom_nodes
        cls, label = STATES[p["state"]]
        n["name"].textContent, n["state"].textContent, n["state"].className = p["name"], label, "ui-badge " + cls
        n["mail"].textContent = p["email"] if p["state"] == "ready" else "Send them their link"
        state.set_control_attr(self.remove_button, "aria-label", "Remove " + p["name"])

    @handle("copy_button", "click")
    def copy_button_click(self, **event_args):
        state.toast("Link copied: send it to %s" % self.item["name"] if vr.copy(self.item["link"]) else self.item["link"], "ok")

    @handle("remove_button", "click")
    def remove_button_click(self, **event_args):
        self.parent.raise_event("x-remove", person=self.item)
