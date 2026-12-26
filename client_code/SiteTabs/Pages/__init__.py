from anvil import *

from ._anvil_designer import PagesTemplate
from ... import state, vr
from ...Dialogs.PageForm import PageForm


class Pages(PagesTemplate):
    """Site -> Pages: single pages watched for two things a "200 OK" hides: they suddenly look different, or they got slow."""

    def __init__(self, site, page, **properties):
        super().__init__(**properties)
        self.s, self.page, self.d, self._timer, self._wait = site, page, {}, None, None
        for name, fn in (("x-changed", self._load), ("x-edit", self._edit), ("x-look", self._look)):
            self.list_panel.add_event_handler(name, fn)
        self._load()

    def _load(self, **event_args):
        d = state.call_quiet("get_pages", self.s["id"])
        if not d or not d.get("ok"):
            return
        self.d = d
        self.new_button.visible = d["can_edit"]
        self.list_panel.items = [dict(p, _busy=bool(self._wait and self._wait["id"] == p["id"]), _script=d["has_script"]) for p in d["pages"]]
        self.empty.visible = not d["pages"]
        fresh = next((p for p in d["pages"] if p["state"] == "new" and not p["error"] and p["enabled"] and not p["demo"]), None)
        if fresh and not self._timer:
            self._watch(fresh)

    def _watch(self, p):
        self._wait = {"id": p["id"], "before": p.get("latest_at"), "error": p.get("error"), "left": 30}
        vr.stop(self._timer)
        self._timer = vr.repeat(self._ask, 2000)

    def _ask(self):
        w = self._wait
        if not w:
            return self._stop()
        w["left"] -= 1
        d = state.call_quiet("get_pages", self.s["id"])
        p = next((x for x in (d or {}).get("pages", []) if x["id"] == w["id"]), None)
        if w["left"] <= 0 or (p and (p.get("latest_at") != w["before"] or p.get("error") != w["error"])) or (d and not p):
            self._wait = None
            self._stop()
            self._load()

    def _stop(self):
        vr.stop(self._timer)
        self._timer = None

    @handle("new_button", "click")
    def new_button_click(self, **event_args):
        self._open(PageForm(self.d, self.s))

    def _edit(self, page, **event_args):
        self._open(PageForm(self.d, self.s, page))

    def _open(self, dialog):
        if alert(dialog, buttons=[], role="app-dialog", dismissible=True):
            state.toast("Saved", "ok")
            self._load()

    def _look(self, page, **event_args):
        if state.call("look_now", page["id"]):
            self._watch(page)
            self._load()

    @handle("", "hide")
    def form_hide(self, **event_args):
        self._stop()
