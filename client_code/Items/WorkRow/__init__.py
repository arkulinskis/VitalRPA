from anvil import *
from anvil.js import window

from ._anvil_designer import WorkRowTemplate
from ... import state, vr


class WorkRow(WorkRowTemplate):
    """Planned work: one window, with its next turn in the visitor's own time."""

    def __init__(self, **properties):
        super().__init__(**properties)
        w, n = self.item, self.dom_nodes
        n["when"].textContent = window.VR.localTime(w["next_start"] or w["starts"])
        n["long"].textContent = "%s, %s" % (vr.dur(int(w["minutes"] or 0)).strip(), w["repeat_label"].lower())
        n["title"].textContent = w["title"]
        names = w["names"]
        n["who"].textContent = "All sites" if w["all"] else ("#%s: " % w["tag"] if w["tag"] else "") + (", ".join(names[:4]) + (" and %d more" % (len(names) - 4) if len(names) > 4 else "") or "no sites")
        word, cls = ("Open now", "brand") if w["active"] else ("Over", "") if w["over"] else ("Announced", "good") if w["public"] else ("Private", "")
        n["badge"].textContent, n["badge"].className = word, "ui-badge " + cls
        n["row"].classList.toggle("is-over", w["over"])
        self.done_button.visible = w["active"] and w["can_edit"]
        self.edit_button.visible = self.delete_button.visible = w["can_edit"]

    @handle("done_button", "click")
    def done_button_click(self, **event_args):
        if state.call("end_maintenance", self.item["id"]):
            state.toast("Good. The robots alert you again from now on.", "ok")
            self.parent.raise_event("x-changed")

    @handle("edit_button", "click")
    def edit_button_click(self, **event_args):
        self.parent.raise_event("x-edit", window=self.item)

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        if confirm("The robots go back to alerting you about these sites.", title="Remove “%s”?" % self.item["title"],
                   buttons=[("Cancel", False), ("Remove", True)], role="app-dialog"):
            if state.call("delete_maintenance", self.item["id"]):
                self.parent.raise_event("x-changed")
