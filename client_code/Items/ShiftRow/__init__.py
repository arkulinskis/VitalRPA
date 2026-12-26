from anvil import *
from anvil.js import window

from ._anvil_designer import ShiftRowTemplate
from ... import state


class ShiftRow(ShiftRowTemplate):
    """#oncall: one hand-over (who, from, until)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        s, n = self.item, self.dom_nodes
        n["name"].textContent = s["name"]
        n["when"].textContent = "%s to %s" % (window.VR.localTime(s["starts"]), window.VR.localTime(s["ends"]))
        n["now"].hidden = not s["now"]
        n["off"].hidden = s["ready"] or s["name"] == "You"
        state.set_control_attr(self.remove_button, "aria-label", "Remove the hand-over to " + s["name"])

    @handle("remove_button", "click")
    def remove_button_click(self, **event_args):
        self.parent.raise_event("x-remove", shift=self.item)
