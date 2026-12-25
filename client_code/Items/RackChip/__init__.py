from anvil import *

from ._anvil_designer import RackChipTemplate
from ... import state


class RackChip(RackChipTemplate):
    """Under the server room: one server; a click brings it to the middle (x-rack). The keyboard way around the 3D scene."""

    def __init__(self, **properties):
        super().__init__(**properties)
        r = self.item
        trouble = "%d down" % r["down"] if r["down"] else "%d slow" % r["slow"] if r["slow"] else state.plural(len(r["sites"]), "site")
        self.chip.text = "%s \u00b7 %s" % (r["name"], trouble)
        self.chip.role = ["cn-chip"] + (["on"] if r.get("on") else []) + (["bad"] if r["down"] else ["warn"] if r["slow"] else [])
        state.set_control_attr(self.chip, "aria-pressed", "true" if r.get("on") else "false")
        state.set_control_attr(self.chip, "data-key", r["key"])

    @handle("chip", "click")
    def chip_click(self, **event_args):
        self.parent.raise_event("x-rack", rack=self.item["key"])
