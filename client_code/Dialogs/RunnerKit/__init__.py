from anvil import *

from ._anvil_designer import RunnerKitTemplate
from ... import state, vr


class RunnerKit(RunnerKitTemplate):
    """The ready browser script of a journey: the script, the GitHub Actions file, and the secret address they report to."""

    def __init__(self, kit, journey, **properties):
        super().__init__(**properties)
        self.kit, self.j = kit, journey
        n = self.dom_nodes
        n["script"].textContent, n["flow"].textContent = kit["script"], kit["workflow"]
        n["script_name"].textContent, n["flow_name"].textContent = kit["script"].split("\n", 1)[0].split()[1], kit["workflow"].split("\n", 1)[0].split()[1]
        n["secret"].textContent = kit["workflow"].split("secrets.", 1)[1].split(" ", 1)[0]
        n["pics"].textContent = "It also takes a picture of the %s you watch for changes." % state.plural(kit["pictures"], "page") if kit["pictures"] else "Watch pages under the Pages tab, and it takes pictures of them too."
        self._address()

    def _address(self):
        self.dom_nodes["report"].textContent = self.kit["report"]

    def _copy(self, text):
        state.toast("Copied" if vr.copy(text) else "Select the text and copy it by hand", "ok")

    @handle("script_copy", "click")
    def script_copy_click(self, **event_args):
        self._copy(self.kit["script"])

    @handle("flow_copy", "click")
    def flow_copy_click(self, **event_args):
        self._copy(self.kit["workflow"])

    @handle("report_copy", "click")
    def report_copy_click(self, **event_args):
        self._copy(self.kit["report"])

    @handle("rotate_button", "click")
    def rotate_button_click(self, **event_args):
        if confirm("The old address stops working at once.", title="Make a new address?", buttons=[("Cancel", False), ("New address", True)], role="app-dialog"):
            r = state.call("new_journey_token", self.j["id"])
            if r:
                self.kit["report"] = self.kit["report"].split("?t=")[0] + "?t=" + r["journey"]["token"]
                self._address()

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)
