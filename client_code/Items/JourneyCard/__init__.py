from anvil import *

from ._anvil_designer import JourneyCardTemplate
from ... import state, vr
from ...Dialogs.RunnerKit import RunnerKit

STATES = {"new": ("", "Not walked yet"), "ok": ("good", "Works"), "stopped": ("good", "Works"), "failed": ("bad", "Broken"), "blocked": ("warn", "Robots blocked"), "quiet": ("warn", "Script gone quiet"),
          "waiting": ("warn", "Sent, not confirmed"), "arrived": ("good", "Arrived"), "lost": ("bad", "Did not arrive"), "unconfirmed": ("warn", "Nobody confirmed")}
MARK = {"ok": "check", "failed": "x", "stopped": "pause", "skipped": "more"}
DO = {"open": "Open", "follow": "Follow", "fill": "Fill in", "press": "Press", "expect": "Expect", "absent": "Must not show"}


class JourneyCard(JourneyCardTemplate):
    """Site -> Journeys: one journey (or the contact form test): how the last walk went step by step, the walks before it, and for its owner
    Try it now, Edit, the browser script, on/off, Delete. A form test asks for the code from the email."""

    def __init__(self, **properties):
        super().__init__(**properties)
        j, n = self.item, self.dom_nodes
        cls, label = STATES.get(j["state"], ("", j["state"]))
        if j["kind"] == "form" and j["state"] == "new":
            label = "Nothing sent yet"
        if j["mode"] == "browser" and j["state"] == "new":
            label = "Waiting for the first report"
        n["name"].textContent = j["name"]
        n["badge"].className = "ui-badge " + ("" if not j["enabled"] else cls)
        n["badge"].textContent = "Off" if not j["enabled"] else label
        n["sample"].hidden = not j["demo"]
        when = "once a week" if j["every_min"] == 10080 else "every " + vr.every(j["every_min"])
        meta = [when, ("in your own browser" + (" (%s)" % j["place"] if j["place"] else "")) if j["mode"] == "browser" else "by our robot, without a browser"]
        if j.get("last_run"):
            meta.append("last " + state.ago(j["last_run"]))
        n["meta"].textContent = ", ".join(meta)
        told = any(st.get("note") == j["note"] and st["state"] != "ok" for st in j["last_steps"])       # the step says it already
        n["note"].textContent = "" if told else (j["note"] + ".") if j["note"] and j["note"][-1:] not in ".!?" else j["note"]
        self._steps(j["last_steps"])
        self._runs(j["runs"])
        busy, can = bool(j.get("_busy")), j["can_edit"]
        self.buttons.visible = can
        self.run_button.visible = j["mode"] == "robot"
        self.run_button.enabled = not busy
        self.run_button.text = "Walking it now" if busy else "Send a test now" if j["kind"] == "form" else "Try it now"
        self.script_button.visible = j["mode"] == "browser"
        self.toggle_button.text = "Switch off" if j["enabled"] else "Switch on"
        self.js_note.visible = can and j["js"] and j["mode"] == "robot"
        ask = can and j["kind"] == "form" and j["state"] in ("waiting", "unconfirmed", "lost") and bool(j["runs"])
        self.ask_part.visible = ask
        self.lost_button.visible = ask and j["state"] != "lost"
        state.set_control_attr(self.code_box, "aria-label", "The code from the email")
        state.set_control_attr(self.delete_button, "aria-label", "Delete " + j["name"])

    def _steps(self, steps):
        box = self.dom_nodes["steps"]
        box.hidden = not steps
        for st in steps:
            li = vr.el("li", "is-" + st["state"])
            li.append(vr.el("i", "ic ic-" + MARK.get(st["state"], "more")))
            text = vr.el("span")
            text.append(vr.el("b", "", DO.get(st["do"], st["do"])), " " + (st.get("what") or "the page"))
            if st.get("note") and st["state"] != "ok":
                text.append(vr.el("small", "", st["note"]))
            li.append(text, vr.el("time", "", vr.ms(st["ms"]) if st.get("ms") else {"skipped": "not reached"}.get(st["state"], "")))
            box.append(li)

    def _runs(self, runs):
        box = self.dom_nodes["runs"]
        box.hidden = len(runs) < 2
        good = sum(1 for r in runs if r["ok"])
        box.setAttribute("role", "img")
        box.setAttribute("aria-label", "The last %d walks: %d worked" % (len(runs), good))
        for r in reversed(runs):
            cell = vr.el("i", "ok" if r["ok"] else "bad")
            cell.setAttribute("title", "%s UTC: %s" % (vr.stamp(r["at"]), r["note"] or r["state"]))
            box.append(cell)
        box.append(vr.el("small", "", "%d of the last %d worked" % (good, len(runs))))

    @handle("run_button", "click")
    def run_button_click(self, **event_args):
        self.parent.raise_event("x-run", journey=self.item)

    @handle("edit_button", "click")
    def edit_button_click(self, **event_args):
        self.parent.raise_event("x-edit", journey=self.item)

    @handle("script_button", "click")
    def script_button_click(self, **event_args):
        r = state.call("journey_script", self.item["id"])
        if r:
            alert(RunnerKit(r, self.item), buttons=[], role="app-dialog", large=True, dismissible=True)
            self.parent.raise_event("x-changed")

    @handle("toggle_button", "click")
    def toggle_button_click(self, **event_args):
        if state.call("set_journey_enabled", self.item["id"], not self.item["enabled"]):
            self.parent.raise_event("x-changed")

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        if confirm("Its results go too.", title="Delete \u201c%s\u201d?" % self.item["name"], buttons=[("Cancel", False), ("Delete", True)], role="app-dialog"):
            if state.call("delete_journey", self.item["id"]):
                self.parent.raise_event("x-changed")

    @handle("code_box", "pressed_enter")
    def code_box_pressed_enter(self, **event_args):
        self.code_button_click()

    @handle("code_button", "click")
    def code_button_click(self, **event_args):
        if state.call("answer_form_test", self.item["runs"][0]["id"], self.code_box.text or ""):
            state.toast("It arrived. Good.", "ok")
            self.parent.raise_event("x-changed")

    @handle("lost_button", "click")
    def lost_button_click(self, **event_args):
        if confirm("Look in the spam folder first: the subject is \u201cAutomatic test, please ignore\u201d.", title="It didn't arrive?", buttons=[("Keep looking", False), ("It didn't arrive", True)], role="app-dialog"):
            if state.call("answer_form_test", self.item["runs"][0]["id"], None):
                self.parent.raise_event("x-changed")
