import anvil.server
from anvil import *

from ._anvil_designer import ImportTemplate
from ... import lifetime, router, state, vr


class Import(ImportTemplate):
    """#import: add many sites from a pasted list or a CSV file. Read (server preview, nothing saved), untick, add."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        state.heading(self.title, 1)
        state.live(self.count_line)
        state.set_control_attr(self.interval_box, "aria-label", "Check every")
        self.text = ""
        self.result.visible = False
        self.rows_panel.add_event_handler("x-tick", self._count)
        d: dict = state.call("bulk_limits") or {"have": 0, "max": 0, "left": 0, "more": 0, "intervals": [60]}
        self.interval_box.items = [(vr.every(m), m) for m in d["intervals"]]
        self.interval_box.selected_value = 60
        self._plan(d)

    def _plan(self, p):
        self.plan_line.text = "You watch %d of %d sites, so %d more fit." % (p["have"], p["max"], p["left"])
        self.more_link.visible = bool(p.get("more")) and lifetime.gate_on()

    def more_click(self, event):
        event.preventDefault()
        lifetime.offer("More than 10 sites")

    @handle("file_loader", "change")
    def file_loader_change(self, file=None, **event_args):
        if file is None:
            return
        raw = file.get_bytes()
        self.file_loader.clear()
        if len(raw) > 200000:
            self._say("That file is too big for a list of addresses.")
            return
        try:
            self.list_box.text = raw.decode("utf-8")
        except UnicodeDecodeError:
            self.list_box.text = raw.decode("latin-1")
        self.read_button_click()

    @handle("read_button", "click")
    def read_button_click(self, **event_args):
        self.message.visible = False
        self.text = self.list_box.text or ""
        r = anvil.server.call("bulk_preview", self.text)
        if not r.get("ok"):
            self.result.visible = False
            self._say(r.get("error") or "We couldn't read that list.")
            return
        self.rows_panel.items = r["rows"]
        self.skipped = {k: r["count"][k] for k in ("dup", "bad", "over")}
        self.result.visible = True
        self._plan(r["plan"])
        self._count()
        self.result.scroll_into_view()

    def _left_out(self):
        return [getattr(c, "item")["line"] for c in self.rows_panel.get_components() if getattr(c, "left_out")()]

    def _count(self, **event_args):
        n = sum(1 for r in self.rows_panel.items if r["state"] == "ok") - len(self._left_out())
        parts = ["%s to add" % state.plural(n, "site")]
        for k, word in (("dup", "already on your list"), ("bad", "not a web address"), ("over", "over your limit")):
            if self.skipped[k]:
                parts.append("%d %s" % (self.skipped[k], word))
        self.count_line.text = ", ".join(parts)
        self.add_button.text = "Add %s" % state.plural(n, "site")
        self.add_button.enabled = n > 0

    @handle("add_button", "click")
    def add_button_click(self, **event_args):
        self.add_button.enabled = False
        try:
            r = state.call("bulk_add", self.text, self.interval_box.selected_value or 60, self.tag_box.text or "", self._left_out())
        finally:
            self.add_button.enabled = True
        if r:
            state.toast("%s added. The robots visit them within a few minutes." % state.plural(r["added"], "site"), "ok")
            router.go("home")

    def _say(self, text):
        self.message.text, self.message.visible = text, True
