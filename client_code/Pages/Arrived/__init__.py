import anvil.server
from anvil import *

from ._anvil_designer import ArrivedTemplate
from ... import state


class Arrived(ArrivedTemplate):
    """#arrived/<token>: the link inside a contact form test message. Whoever can press the button has received the message.
    A button, because mail programs open links by themselves to look for viruses."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        state.heading(self.title, 1)
        self.token = args[0] if args else ""

    @handle("yes_button", "click")
    def yes_button_click(self, **event_args):
        r = anvil.server.call("confirm_arrival", self.token)
        self.yes_button.visible = False
        self.title.text = "Thank you" if r.get("ok") else "That link is too old"
        self.dom_nodes["text"].textContent = "The contact form of %s works, and its messages arrive. That's all, you can close this page." % r["host"] if r.get("ok") else r.get("error") or ""
