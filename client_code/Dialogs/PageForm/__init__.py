import anvil.server
from anvil import *

from ._anvil_designer import PageFormTemplate
from ... import state, vr


class PageForm(PageFormTemplate):
    """Watch a page / its settings: address, how picky, what to skip, the three budgets (empty = no limit). Closes with True."""

    def __init__(self, d, site, page=None, **properties):
        super().__init__(**properties)
        self.site, self.p = site, page
        p: dict = page or {"url": "/", "name": "", "every_min": 1440, "sensitivity": "normal", "ignore": "", "budget_ms": None, "budget_kb": None, "budget_requests": None}
        self.heading.text = "Edit the page watch" if page else "Watch a page"
        self.url_box.text, self.name_box.text, self.ignore_box.text = p["url"], p["name"], p["ignore"]
        self.every_box.items = [("Every " + vr.every(m), m) for m in d["every"]]
        self.every_box.selected_value = p["every_min"]
        self.sense_box.items = [(label, key) for label, key in d["senses"]]
        self.sense_box.selected_value = p["sensitivity"]
        self.budgets.visible = bool(page)
        self.later.visible = not page
        for box, key in ((self.ms_box, "budget_ms"), (self.kb_box, "budget_kb"), (self.req_box, "budget_requests")):
            box.text = str(p[key] or "")
        state.set_control_attr(self.every_box, "aria-label", "How often")
        state.set_control_attr(self.sense_box, "aria-label", "Tell me about")

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        data = {"id": self.p["id"] if self.p else None, "site_id": self.site["id"], "url": self.url_box.text or "/", "name": self.name_box.text or "", "every_min": self.every_box.selected_value,
                "sensitivity": self.sense_box.selected_value, "ignore": self.ignore_box.text or "", "budget_ms": self.ms_box.text or 0, "budget_kb": self.kb_box.text or 0, "budget_requests": self.req_box.text or 0}
        self.save_button.enabled = False
        try:
            r = anvil.server.call("save_page", data)
        finally:
            self.save_button.enabled = True
        if r.get("ok"):
            self.raise_event("x-close-alert", value=True)
        else:
            self.message.text, self.message.visible = r.get("error") or "That didn't work.", True
