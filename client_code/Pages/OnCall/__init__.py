from anvil import *
from anvil.js import window

from ._anvil_designer import OnCallTemplate
from ... import state, vr


def zones(current):
    """Every time zone this browser knows, the current one first."""
    try:
        names = [str(z) for z in window.Intl.supportedValuesOf("timeZone")]
    except Exception:  # noqa: BLE001 - an old browser: the common ones are enough
        names = ["UTC", "Europe/Riga", "Europe/London", "Europe/Paris", "America/Toronto", "America/New_York", "America/Los_Angeles", "Asia/Tokyo", "Australia/Sydney"]
    return [current] + [z for z in ["UTC"] + names if z != current and z] if current else ["UTC"] + names


class OnCall(OnCallTemplate):
    """#oncall: quiet hours (when alerts wait, which sites may still wake somebody) and who has the phone from when to when."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        state.heading(self.title, 1)
        for panel, name, fn in ((self.people_panel, "x-remove", self._remove_person), (self.shifts_panel, "x-remove", self._remove_shift)):
            panel.add_event_handler(name, fn)
        self.hours = [("%02d:%02d" % (h, m), "%02d:%02d" % (h, m)) for h in range(24) for m in (0, 30)]
        self.d: dict = {}
        d = state.call("get_duty")
        if d:
            self._draw(d)

    def _draw(self, d):
        self.d = d
        r, n = d["rules"], self.dom_nodes
        self.on_box.checked = r["on"]
        self.from_box.items = self.to_box.items = self.hours
        self.from_box.selected_value, self.to_box.selected_value = r["from"], r["to"]
        tz = r["tz"] or window.VR.tz() or "UTC"
        self.tz_box.items = [(z.replace("_", " "), z) for z in zones(tz)]
        self.tz_box.selected_value = tz
        self.weekend_box.checked, self.journeys_box.checked = r["weekend"], r["journeys"]
        self.scope_box.items = [("Any site", "all"), ("Only the sites I tick", "sites")] + [("Only sites tagged #" + t, "tag:" + t) for t in d["tags"]]
        self.scope_box.selected_value = "tag:" + r["tag"] if r["scope"] == "tag" and r["tag"] in d["tags"] else r["scope"] if r["scope"] in ("all", "sites") else "all"
        self.picks_panel.items = [dict(s, on=s["id"] in r["site_ids"]) for s in d["sites"]]
        self.escalate_box.items = [("after " + vr.dur(m).strip(), m) for m in d["escalate"]]
        self.escalate_box.selected_value = r["escalate"]
        self.people_panel.items = d["people"]
        self.shifts_panel.items = d["shifts"]
        self.who_box.items = [("You", "")] + [(p["name"], p["id"]) for p in d["people"] if p["state"] == "ready"]
        n["starts"].value, n["ends"].value = window.VR.toLocal(None), ""
        self.no_shifts.visible = not d["shifts"]
        quiet = "Quiet now, until %s." % window.VR.localTime(d["quiet_until"]) if d["quiet_until"] else "Quiet hours are set, and it isn't quiet now." if r["on"] else "No quiet hours: every alert goes out at once."
        n["now"].textContent = "%s %s the phone.%s" % (quiet, d["now"] + " has" if d["now"] else "You have", " %s waiting for the end." % state.plural(d["waiting"], "message is", "messages are") if d["waiting"] else "")
        n["me"].textContent = d["me"]
        self.shift_part.visible = bool(d["people"])
        for box, label in ((self.from_box, "From"), (self.to_box, "To"), (self.tz_box, "Time zone"), (self.scope_box, "Who may wake you"), (self.escalate_box, "Any other site that stays down"), (self.who_box, "Who"),
                           (self.person_box, "Name of a colleague")):
            state.set_control_attr(box, "aria-label", label)
        self._show()

    def _show(self):
        self.quiet_part.visible = bool(self.on_box.checked)
        self.picks_part.visible = self.scope_box.selected_value == "sites"
        self.rest_part.visible = self.scope_box.selected_value != "all"

    @handle("on_box", "change")
    def on_box_change(self, **event_args):
        self._show()

    @handle("scope_box", "change")
    def scope_box_change(self, **event_args):
        self._show()

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        scope = str(self.scope_box.selected_value or "all")
        r = state.call("save_quiet", {"on": bool(self.on_box.checked), "from": self.from_box.selected_value, "to": self.to_box.selected_value, "tz": self.tz_box.selected_value, "weekend": bool(self.weekend_box.checked),
                                      "scope": scope.split(":")[0], "tag": scope[4:] if scope.startswith("tag:") else "", "journeys": bool(self.journeys_box.checked), "escalate": self.escalate_box.selected_value,
                                      "site_ids": [getattr(c, "item")["id"] for c in self.picks_panel.get_components() if getattr(c, "picked")()]})
        if r:
            state.toast("Saved", "ok")
            self._draw(r["duty"])

    @handle("person_box", "pressed_enter")
    def person_box_pressed_enter(self, **event_args):
        self.person_button_click()

    @handle("person_button", "click")
    def person_button_click(self, **event_args):
        r = state.call("add_person", self.person_box.text or "")
        if r:
            self.person_box.text = ""
            self._draw(r["duty"])
            state.toast("Now send them their link, so they can agree", "ok")

    def _remove_person(self, person, **event_args):
        if confirm("Their hand-overs go too, and the phone comes back to you.", title="Remove %s?" % person["name"], buttons=[("Cancel", False), ("Remove", True)], role="app-dialog"):
            r = state.call("remove_person", person["id"])
            if r:
                self._draw(r["duty"])

    @handle("shift_button", "click")
    def shift_button_click(self, **event_args):
        r = state.call("add_shift", self.who_box.selected_value or "", self.dom_nodes["starts"].value, self.dom_nodes["ends"].value)
        if r:
            state.toast("Handed over", "ok")
            self._draw(r["duty"])

    def _remove_shift(self, shift, **event_args):
        r = state.call("remove_shift", shift["id"])
        if r:
            self._draw(r["duty"])
