from anvil import *
from anvil.js import window

from ._anvil_designer import ReportCardTemplate
from ... import state, vr


def report_link(token):
    return window.location.origin + window.location.pathname + "#report/" + token


class ReportCard(ReportCardTemplate):
    """#reports: one client report (name, tag, private link with Copy, Rename, New link, Turn off). item = report dict
    (+ "_open": show the editor, set when the Console just created it). Raises x-changed on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self._draw()
        self._edit(bool(self.item.get("_open")), focus=False)

    def _draw(self):
        r, n = self.item, self.dom_nodes
        n["title"].textContent = r.get("title") or ""
        n["meta"].textContent = "%s \u00b7 %s \u00b7 opened %s" % (
            ("#" + r["tag"]) if r.get("tag") else "all sites", state.plural(r.get("sites") or 0, "site"),
            state.plural(r.get("views") or 0, "time"))
        link = report_link(r["token"])
        n["link"].textContent = link
        state.set_attr(self.open_link, "href", "#report/" + r["token"])
        self.title_box.text = r.get("title") or ""
        self.note_box.text = r.get("note") or ""
        self.brand_box.text, self.contact_box.text = r.get("brand_name") or "", r.get("contact") or ""
        n["color"].value = r.get("brand_color") or "#0a5ce6"
        self._logo = None
        self.logo_loader.text = "Change the logo" if r.get("has_logo") else "Choose a logo"
        self.logo_off.visible = bool(r.get("has_logo"))
        self.month_box.items = [(m["label"], m["key"]) for m in r["months"]]
        self.month_box.selected_value = self.month_box.selected_value or r["months"][min(1, len(r["months"]) - 1)]["key"]
        state.set_control_attr(self.month_box, "aria-label", "Month")
        self._work()

    def _work(self):
        self.work_box.text = "\n".join(self.item["work"].get(self.month_box.selected_value) or [])

    @handle("month_box", "change")
    def month_box_change(self, **event_args):
        self._work()

    @handle("logo_loader", "change")
    def logo_loader_change(self, file=None, **event_args):
        if file is not None:
            self._logo = file
            self.logo_loader.text = file.name or "Logo chosen"

    @handle("logo_off", "click")
    def logo_off_click(self, **event_args):
        self._logo = ""
        self.logo_loader.text, self.logo_off.visible = "Choose a logo", False

    @handle("mail_button", "click")
    def mail_button_click(self, **event_args):
        """A ready message in the owner's own mail program: they send it, not the app."""
        r = self.item
        month = next((m["label"] for m in r["months"] if m["key"] == self.month_box.selected_value), "last month")
        text = "Hello,\n\nhere is the care report of your website for %s:\n%s\n\nIt opens without an account, and you can print it or save it as a PDF.\n\n%s" % (month, report_link(r["token"]), r.get("brand_name") or (state.me() or {}).get("name") or "")
        enc = window.encodeURIComponent
        window.location.href = "mailto:?subject=%s&body=%s" % (enc("%s, %s" % (r["title"], month)), enc(text))

    def _edit(self, on, focus=True):
        self.editor.visible = on
        self.save_button.visible = on
        for b in (self.edit_button, self.copy_button, self.mail_button, self.rotate_button, self.delete_button):      # editing: Save is the one thing to press
            b.visible = not on
        if on and focus:
            self.title_box.focus()

    @handle("copy_button", "click")
    def copy_button_click(self, **event_args):
        link = report_link(self.item["token"])
        state.toast("Link copied: send it to your client" if vr.copy(link) else link, "ok")

    @handle("edit_button", "click")
    def edit_button_click(self, **event_args):
        self._edit(True)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        r = state.call("save_report", {"id": self.item["id"], "title": self.title_box.text or "", "tag": self.item.get("tag") or "",
                                       "note": self.note_box.text or ""})
        if r and self._save_rest(r["report"]):
            self._draw()
            self._edit(False)
            state.toast("Saved", "ok")

    def _save_rest(self, r):
        """Brand and "what we did", each only when it was touched."""
        old, n = self.item, self.dom_nodes
        self.item = dict(r, _open=True)
        color = n["color"].value if (self.brand_box.text or self._logo or old.get("has_logo")) else ""
        brand = {"brand_name": self.brand_box.text or "", "brand_color": color, "contact": self.contact_box.text or "", "logo": self._logo}
        if self._logo is not None or any((old.get(k) or "") != brand[k] for k in ("brand_name", "brand_color", "contact")):
            x = state.call("save_report_brand", r["id"], brand)
            if not x:
                return False
            self.item = x["report"]
        month, text = self.month_box.selected_value, self.work_box.text or ""
        if text.strip() != "\n".join(old["work"].get(month) or []):
            x = state.call("save_report_work", r["id"], month, text)
            if not x:
                return False
            self.item = x["report"]
        return True

    @handle("rotate_button", "click")
    def rotate_button_click(self, **event_args):
        if confirm("Anyone with the old link sees \u201cThis report link was turned off\u201d.", title="Make a new link?",
                   buttons=[("Cancel", False), ("New link", True)], role="app-dialog"):
            r = state.call("rotate_report_link", self.item["id"])
            if r:
                self.item = r["report"]
                self._draw()
                state.toast("New link ready: copy it again", "ok")

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        if confirm("The link stops working straight away. Your sites and their history stay.", title="Turn off this report?",
                   buttons=[("Cancel", False), ("Turn off", True)], role="app-dialog"):
            if state.call("delete_report", self.item["id"]):
                state.toast("Report turned off", "ok")
                self.parent.raise_event("x-changed")
