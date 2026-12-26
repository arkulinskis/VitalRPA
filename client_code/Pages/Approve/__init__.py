import anvil.server
from anvil import *
from anvil.js import window

from ._anvil_designer import ApproveTemplate
from ... import state, vr


class Approve(ApproveTemplate):
    """#approve/<token> (the person on call, from their mail): roll back or not. One tap, once; then the page shows how it goes."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        state.heading(self.title, 1)
        self.token, self._timer = args[0] if args else "", None
        self._draw(anvil.server.call("get_approval", self.token))

    def _draw(self, r):
        ok, n = bool(r.get("ok")), self.dom_nodes
        self.missing.visible, self.main.visible = not ok, ok
        if not ok:
            self.missing_text.text = r.get("error") or ""
            return
        a = r["approval"]
        st = a["state"]
        waiting = st == "waiting"
        self.title.text = "Roll back %s?" % a["site"] if waiting else a["state_label"]
        n["what"].textContent = a["title"]
        n["detail"].textContent, n["detail"].hidden = a["detail"], not a["detail"]
        n["from"].textContent, n["to"].textContent = a["from_version"] or "not reported", a["to_version"] or "whatever your server calls the last good one"
        n["until"].textContent, n["until_box"].hidden = window.VR.localTime(a["expires"]), not waiting
        n["by"].textContent, n["by_box"].hidden = "%s, %s" % (a["by"], window.VR.localTime(a["approved_at"])) if a["by"] else "", not a["by"]
        self.buttons.visible = waiting
        n["result"].textContent = a["result"] or ("The site came back by itself. Nothing was touched." if st == "not_needed" else "")
        steps = n["steps"]
        steps.textContent = ""
        for s in a["steps"]:
            li = vr.el("li")
            li.append(vr.el("time", "", window.VR.localTime(s["at"]).split(", ")[-1]), " " + s["text"])
            steps.append(li)
        if st == "running" and not self._timer:
            self._timer = vr.repeat(self._ask, 5000)
        elif st != "running":
            self.leave()

    def _ask(self):
        r = state.call_quiet("get_approval", self.token)
        if r:
            self._draw(r)

    def _answer(self, yes):
        self.yes_button.enabled = self.no_button.enabled = False
        try:
            r = state.call("answer_approval", self.token, yes)
        finally:
            self.yes_button.enabled = self.no_button.enabled = True
        if r:
            if not r["mine"] and r["approval"]["by"]:
                state.toast("%s was faster." % r["approval"]["by"], "ok")
            self._draw(r)

    @handle("yes_button", "click")
    def yes_button_click(self, **event_args):
        self._answer(True)

    @handle("no_button", "click")
    def no_button_click(self, **event_args):
        self._answer(False)

    @handle("", "hide")
    def form_hide(self, **event_args):
        self.leave()

    def leave(self):
        vr.stop(self._timer)
        self._timer = None
