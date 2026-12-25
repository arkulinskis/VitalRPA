from anvil import *
from anvil.js import window

from ._anvil_designer import UpdateCardTemplate
from ... import state


class UpdateCard(UpdateCardTemplate):
    """One written update with its timeline, newest first. In the editor (item["edit"]) it can be continued or removed."""

    def __init__(self, **properties):
        super().__init__(**properties)
        u, n, doc = self.item, self.dom_nodes, window.document
        n["title"].textContent = u["title"]
        n["badge"].textContent = u["state_label"]
        n["badge"].className = "ui-badge " + ("warn" if u["open"] else "good" if u["state"] == "resolved" else "")
        n["card"].classList.toggle("is-open", u["open"])
        for e in u["entries"]:
            li, head, when, p = doc.createElement("li"), doc.createElement("b"), doc.createElement("time"), doc.createElement("p")
            li.className = "is-" + str(e.get("state"))
            head.textContent, when.textContent, p.textContent = e.get("label") or "", window.VR.localTime(e["at"]), e.get("text") or ""
            for el in (head, when, p):
                li.appendChild(el)
            n["line"].appendChild(li)
        self.acts.visible = bool(u.get("edit"))
        self.next_button.visible = u["open"]

    @handle("next_button", "click")
    def next_button_click(self, **event_args):
        self.parent.raise_event("x-next", update=self.item)

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        if confirm("It disappears from the page and the feed.", title="Remove “%s”?" % self.item["title"],
                   buttons=[("Cancel", False), ("Remove", True)], role="app-dialog"):
            if state.call("delete_status_update", self.item["id"]):
                self.parent.raise_event("x-changed")
