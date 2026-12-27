import anvil.server
from anvil import *
from anvil.js import window

from ._anvil_designer import WorkWindowTemplate
from ... import state, vr

LENGTHS = [15, 30, 60, 120, 240, 480, 720, 1440, 2880, 4320, 10080]


def plan_work(d, w=None, site_id=None):
    """Open the dialog. d = list_maintenance(); w = the window to edit; site_id = tick this site. True when saved."""
    return bool(alert(WorkWindow(d, w, site_id), buttons=[], role="app-dialog", dismissible=True))


class WorkWindow(WorkWindowTemplate):
    """Plan maintenance: what, when, how often, for which sites, announced or not."""

    def __init__(self, d, w=None, site_id=None, **properties):
        super().__init__(**properties)
        self.w = w
        v_: dict = w or {"title": "", "starts": None, "minutes": 60, "repeat": "", "tag": "", "site_ids": [site_id] if site_id else [], "public": True, "note": "", "all": False}
        v = v_
        if w:
            self.heading.text, self.save_button.text = "Change planned work", "Save"
        self.title_box.text, self.note_box.text = v["title"], v["note"]
        self.dom_nodes["starts"].value = window.VR.toLocal(v["starts"])
        self.length_box.items = [(vr.dur(m).strip() if m % 1440 else state.plural(m // 1440, "day"), m) for m in sorted(set(LENGTHS + [int(v["minutes"] or 60)]))]
        self.length_box.selected_value = int(v["minutes"] or 60)
        self.repeat_box.items = [(label, key) for label, key in d["repeats"]]
        self.repeat_box.selected_value = v["repeat"]
        self.scope_box.items = [("The sites I tick", "sites"), ("All my sites", "all")] + [("Every site tagged #" + t, "tag:" + t) for t in d["tags"]]
        self.scope_box.selected_value = "tag:" + v["tag"] if v["tag"] and v["tag"] in d["tags"] else "all" if v["all"] else "sites"
        self.picks_panel.items = [dict(s, on=s["id"] in v["site_ids"]) for s in d["sites"]]
        self.public_box.checked = v["public"]
        for box, name in ((self.length_box, "Takes"), (self.repeat_box, "Repeats"), (self.scope_box, "For")):
            state.set_control_attr(box, "aria-label", name)
        self._show()

    def _show(self):
        self.picks_part.visible = self.scope_box.selected_value == "sites"
        self.note_part.visible = bool(self.public_box.checked)

    @handle("scope_box", "change")
    def scope_box_change(self, **event_args):
        self._show()

    @handle("public_box", "change")
    def public_box_change(self, **event_args):
        self._show()

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        scope = str(self.scope_box.selected_value or "sites")
        data = {"id": self.w["id"] if self.w else None, "title": self.title_box.text or "", "note": self.note_box.text or "",
                "starts": window.VR.toIso(self.dom_nodes["starts"].value), "minutes": self.length_box.selected_value,
                "repeat": self.repeat_box.selected_value or "", "tz": window.VR.tz(), "scope": scope.split(":")[0],
                "tag": scope[4:] if scope.startswith("tag:") else "", "public": bool(self.public_box.checked),
                "site_ids": [getattr(c, "item")["id"] for c in self.picks_panel.get_components() if getattr(c, "picked")()]}
        self.save_button.enabled = False
        try:
            r = anvil.server.call("save_maintenance", data)
        finally:
            self.save_button.enabled = True
        if r.get("ok"):
            self.raise_event("x-close-alert", value=True)
        else:
            self.message.text, self.message.visible = r.get("error") or "That didn't work.", True
