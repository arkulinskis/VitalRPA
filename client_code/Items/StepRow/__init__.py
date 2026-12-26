from anvil import *

from ._anvil_designer import StepRowTemplate
from ... import state

HINT = {"open": "/ or /menu", "follow": "Text of the link, like Our menu", "fill": "Name = Test visitor\nGuests = 2", "press": "Text of the button (empty = the form's own)", "expect": "Text that must be there", "absent": "Text that must not be there"}


class StepRow(StepRowTemplate):
    """Journey editor: one step (what to do, with what), up, down, away. Raises x-move / x-drop on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        s = self.item
        self.do_box.items = s["_do"]
        self.do_box.selected_value = s["do"]
        self.dom_nodes["n"].textContent = str(s["_n"] + 1)
        self.line_box.text = s["what"] if s["do"] != "fill" else ""
        self.area_box.text = s["what"] if s["do"] == "fill" else ""
        self.up_button.enabled, self.down_button.enabled = s["_n"] > 0, s["_n"] < s["_of"] - 1
        self.drop_button.enabled = s["_of"] > 1
        label = "Step %d" % (s["_n"] + 1)
        state.set_control_attr(self.do_box, "aria-label", label + ": what to do")
        for box in (self.line_box, self.area_box):
            state.set_control_attr(box, "aria-label", label + ": with what")
        for button, word in ((self.up_button, "Move up"), (self.down_button, "Move down"), (self.drop_button, "Remove")):
            state.set_control_attr(button, "aria-label", "%s step %d" % (word, s["_n"] + 1))
        self._show()

    def _show(self):
        do = self.do_box.selected_value
        self.line_box.visible, self.area_box.visible = do != "fill", do == "fill"
        self.line_box.placeholder = HINT.get(str(do), "")
        self.area_box.placeholder = HINT["fill"]

    def value(self):
        do = self.do_box.selected_value
        return {"do": do, "what": (self.area_box.text if do == "fill" else self.line_box.text) or ""}

    def focus(self):
        state.focus(self.area_box if self.do_box.selected_value == "fill" else self.line_box)

    @handle("do_box", "change")
    def do_box_change(self, **event_args):
        self._show()

    @handle("up_button", "click")
    def up_button_click(self, **event_args):
        self.parent.raise_event("x-move", n=self.item["_n"], by=-1)

    @handle("down_button", "click")
    def down_button_click(self, **event_args):
        self.parent.raise_event("x-move", n=self.item["_n"], by=1)

    @handle("drop_button", "click")
    def drop_button_click(self, **event_args):
        self.parent.raise_event("x-drop", n=self.item["_n"])
