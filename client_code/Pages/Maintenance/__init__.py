from anvil import *

from ._anvil_designer import MaintenanceTemplate
from ... import state
from ...Dialogs.WorkWindow import plan_work


class Maintenance(MaintenanceTemplate):
    """#maintenance: planned work. Checks go on, alerts stay quiet, status pages announce it."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        state.heading(self.title, 1)
        self.windows_panel.add_event_handler("x-changed", self._load)
        self.windows_panel.add_event_handler("x-edit", self._edit)
        self.d: dict = {}
        self._load()

    def _load(self, **event_args):
        d = state.call("list_maintenance")
        if not d:
            return
        self.d = d
        mine = d["mode"] == "mine"
        self.windows_panel.items = d["windows"]
        self.empty.visible = not d["windows"]
        self.sample_note.visible = not mine
        self.add_button.visible = mine and bool(d["sites"])

    def _edit(self, window, **event_args):
        if plan_work(self.d, window):
            state.toast("Saved", "ok")
            self._load()

    @handle("add_button", "click")
    def add_button_click(self, **event_args):
        if plan_work(self.d):
            state.toast("Planned. The robots know.", "ok")
            self._load()
