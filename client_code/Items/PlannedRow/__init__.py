from anvil import *
from anvil.js import window

from ._anvil_designer import PlannedRowTemplate


class PlannedRow(PlannedRowTemplate):
    """Public status page: planned work, now or in the next 14 days (times in the visitor's own time zone)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        w, n = self.item, self.dom_nodes
        n["title"].textContent = ("Happening now: " if w["now"] else "Planned: ") + w["title"]
        n["when"].textContent = "%s to %s (your time) \u00b7 %s" % (window.VR.localTime(w["start"]), window.VR.localTime(w["end"]), ", ".join(w["sites"][:5]))
        n["note"].textContent = w["note"]
        n["note"].hidden = not w["note"]
        n["row"].classList.toggle("is-now", w["now"])
