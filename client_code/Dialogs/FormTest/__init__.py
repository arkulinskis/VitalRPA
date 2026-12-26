import anvil.server
from anvil import *

from ._anvil_designer import FormTestTemplate
from ... import state


class FormTest(FormTestTemplate):
    """The weekly contact form test: where the form is, what the robot sees there (nothing is sent), own values for its fields. Closes with its id."""

    def __init__(self, site, journey=None, **properties):
        super().__init__(**properties)
        self.site, self.j = site, journey
        st: dict = (journey or {}).get("settings") or {}
        self.path_box.text = st.get("path") or "/contact"
        self.extra_box.text, self.thanks_box.text, self.link_box.checked = st.get("extra") or "", st.get("thanks") or "", bool(st.get("link", True))
        self.seen.visible = False
        state.live(self.message, urgent=True)

    def _say(self, text):
        self.message.text, self.message.visible = text or "", bool(text)

    @handle("look_button", "click")
    def look_button_click(self, **event_args):
        self._say("")
        self.look_button.enabled = False
        try:
            r = anvil.server.call("look_at_form", self.site["id"], self.path_box.text or "/")
        finally:
            self.look_button.enabled = True
        self.seen.visible = bool(r.get("ok"))
        if not r.get("ok"):
            self._say(r.get("error"))
            return
        self.seen.text = "Found the form. It asks for: %s.%s" % (", ".join(f["name"] + (" (required)" if f["required"] else "") for f in r["fields"]),
                                                               " It has no address of its own, so JavaScript may do the real sending: watch the first test closely." if r["js"] else "")

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        self.save_button.enabled = False
        try:
            r = anvil.server.call("save_form_test", {"id": self.j["id"] if self.j else None, "site_id": self.site["id"], "path": self.path_box.text or "/", "extra": self.extra_box.text or "",
                                                     "thanks": self.thanks_box.text or "", "link": bool(self.link_box.checked)})
        finally:
            self.save_button.enabled = True
        if r.get("ok"):
            self.raise_event("x-close-alert", value=r["journey"]["id"])
        else:
            self._say(r.get("error") or "That didn't work.")
