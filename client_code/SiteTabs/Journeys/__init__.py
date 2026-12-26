from anvil import *

from ._anvil_designer import JourneysTemplate
from ... import state, vr
from ...Dialogs.JourneyForm import JourneyForm
from ...Dialogs.FormTest import FormTest


class Journeys(JourneysTemplate):
    """Site -> Journeys: what a visitor has to be able to do, walked for real. First the owner shows the site is theirs (a file, a tag or
    the beacon), then journeys and the weekly contact form test. "Try it now" runs in the background: the tab asks for the result."""

    def __init__(self, site, page, **properties):
        super().__init__(**properties)
        self.s, self.page, self.d, self._timer, self._wait = site, page, {}, None, None
        state.live(self.message, urgent=True)
        for name, fn in (("x-changed", self._load), ("x-edit", self._edit), ("x-run", self._run)):
            self.list_panel.add_event_handler(name, fn)
        self._load()

    def _load(self, **event_args):
        d = state.call_quiet("get_journeys", self.s["id"])
        if not d or not d.get("ok"):
            return
        self.d = d
        can, proof = d["can_edit"], d["proof"]
        self.proof_part.visible = can and not proof["proven"]
        self.new_button.visible = can and proof["proven"]
        self.form_button.visible = can and proof["proven"] and not any(j["kind"] == "form" for j in d["journeys"])
        n = self.dom_nodes
        if can:
            n["file"].textContent, n["code"].textContent, n["tag"].textContent = proof["file"], proof["code"], proof["tag"]
            n["how"].textContent = "Shown to be yours by %s." % proof["how"] if proof["proven"] and proof.get("how") else ""
        self.list_panel.items = [dict(j, _busy=bool(self._wait and self._wait["id"] == j["id"])) for j in d["journeys"]]
        self.empty.visible = not d["journeys"] and (proof["proven"] or not can)

    @handle("look_button", "click")
    def look_button_click(self, **event_args):
        self.message.visible = False
        self.look_button.enabled = False
        try:
            r = state.call("prove_site", self.s["id"])
        finally:
            self.look_button.enabled = True
        if r:
            state.toast("Found it. This site is yours.", "ok")
            self._load()

    def copy_code(self, event):
        state.toast("Copied" if vr.copy(self.d["proof"]["code"]) else "Select the text and copy it by hand", "ok")

    def copy_tag(self, event):
        state.toast("Copied" if vr.copy(self.d["proof"]["tag"]) else "Select the text and copy it by hand", "ok")

    @handle("new_button", "click")
    def new_button_click(self, **event_args):
        self._open(JourneyForm(self.d, self.s))

    @handle("form_button", "click")
    def form_button_click(self, **event_args):
        self._open(FormTest(self.s))

    def _edit(self, journey, **event_args):
        self._open(FormTest(self.s, journey) if journey["kind"] == "form" else JourneyForm(self.d, self.s, journey))

    def _open(self, dialog):
        saved = alert(dialog, buttons=[], role="app-dialog", large=True, dismissible=True)
        if saved:
            state.toast("Saved", "ok")
            self._load()
            j = next((x for x in self.d["journeys"] if x["id"] == saved), None)
            if j and j["mode"] == "robot" and j["kind"] == "journey":
                self._run(journey=j)

    # ---- "Try it now": start it, then ask every 2 seconds until the last run has changed
    def _run(self, journey, **event_args):
        r = state.call("run_journey", journey["id"])
        if not r:
            return
        self._wait = {"id": journey["id"], "before": journey.get("last_run"), "left": 45}
        self._load()
        vr.stop(self._timer)
        self._timer = vr.repeat(self._ask, 2000)

    def _ask(self):
        w = self._wait
        if not w:
            return self._stop()
        w["left"] -= 1
        d = state.call_quiet("get_journeys", self.s["id"])
        j = next((x for x in (d or {}).get("journeys", []) if x["id"] == w["id"]), None)
        if w["left"] <= 0 or (j and j.get("last_run") != w["before"]) or (d and not j):
            self._wait = None
            self._stop()
            self._load()

    def _stop(self):
        vr.stop(self._timer)
        self._timer = None

    @handle("", "hide")
    def form_hide(self, **event_args):
        self._stop()
