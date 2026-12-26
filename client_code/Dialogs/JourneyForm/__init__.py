import anvil.server
from anvil import *
from anvil.js import window

from ._anvil_designer import JourneyFormTemplate
from ... import state, vr


class JourneyForm(JourneyFormTemplate):
    """New / edit journey: name, the steps, where it runs, how often, whether it may really order. Closes with the journey's id when saved."""

    def __init__(self, d, site, journey=None, **properties):
        super().__init__(**properties)
        self.j, self.site, self.do = journey, site, [(label, key) for key, label in d["do"]]
        j: dict = journey or {"name": "", "steps": [{"do": "open", "what": "/"}, {"do": "follow", "what": ""}, {"do": "expect", "what": ""}], "mode": "robot", "every_min": 60, "allow_order": False}
        self.heading.text = "Edit journey" if journey else "New journey"
        self.name_box.text = j["name"]
        self.every_box.items = [("Every " + vr.every(m), m) for m in d["every"]]
        self.every_box.selected_value = j["every_min"]
        self.where_box.items = [("By our robot (no browser)", "robot"), ("In a real browser on your side", "browser")]
        self.where_box.selected_value = j["mode"]
        self.order_box.checked = j["allow_order"]
        self.steps_panel.add_event_handler("x-move", self._move)
        self.steps_panel.add_event_handler("x-drop", self._drop)
        state.set_control_attr(self.every_box, "aria-label", "How often")
        state.set_control_attr(self.where_box, "aria-label", "Where it runs")
        self._draw(j["steps"])
        self._where()

    def _draw(self, steps):
        self.steps_panel.items = [dict(st, _n=i, _of=len(steps), _do=self.do) for i, st in enumerate(steps)]
        self.add_button.enabled = len(steps) < 15

    def _steps(self):
        return [getattr(c, "value")() for c in self.steps_panel.get_components()]

    def _where(self):
        robot = self.where_box.selected_value == "robot"
        self.dom_nodes["where"].textContent = (
            "The robot reads pages, follows links, sends forms and keeps cookies. It can't run JavaScript, and says so when a page needs it." if robot else
            "You get a ready script for your own GitHub Actions or server. It uses a real browser, reports every step here, and takes pictures of the pages you watch.")

    @handle("where_box", "change")
    def where_box_change(self, **event_args):
        self._where()

    @handle("add_button", "click")
    def add_button_click(self, **event_args):
        steps = self._steps()
        self._draw(steps + [{"do": "expect" if steps else "open", "what": ""}])
        boxes = list(getattr(window.Array, "from")(self.dom_nodes["main"].querySelectorAll(".jy-row select")))
        boxes[-1].focus()

    def _move(self, n, by, **event_args):
        steps = self._steps()
        if 0 <= n + by < len(steps):
            steps[n], steps[n + by] = steps[n + by], steps[n]
            self._draw(steps)
            self.steps_panel.get_components()[n + by].focus()

    def _drop(self, n, **event_args):
        steps = self._steps()
        steps.pop(n)
        self._draw(steps)
        state.focus(self.add_button)

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        data = {"id": self.j["id"] if self.j else None, "site_id": self.site["id"], "name": self.name_box.text or "", "steps": self._steps(), "mode": self.where_box.selected_value,
                "every_min": self.every_box.selected_value, "allow_order": bool(self.order_box.checked)}
        self.save_button.enabled = False
        try:
            r = anvil.server.call("save_journey", data)
        finally:
            self.save_button.enabled = True
        if r.get("ok"):
            self.raise_event("x-close-alert", value=r["journey"]["id"])
        else:
            self.message.text, self.message.visible = r.get("error") or "That didn't work.", True
