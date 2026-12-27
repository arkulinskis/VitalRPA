from anvil import *

from ._anvil_designer import PageCardTemplate
from ... import state, vr
from ...Dialogs.Pictures import Pictures

LOOK = {"new": ("", "First look on its way"), "same": ("good", "Looks as it should"), "maybe": ("warn", "Different, looking again"), "changed": ("bad", "Looks different")}
SPEED = {"ok": ("good", "Within budget"), "maybe": ("warn", "Over budget once"), "over": ("bad", "Over budget")}


class PageCard(PageCardTemplate):
    """Site -> Pages: one page: what changed in its look, the speed numbers against their budget with the likely cause, its pictures."""

    def __init__(self, **properties):
        super().__init__(**properties)
        p, n = self.item, self.dom_nodes
        n["name"].textContent = p["name"]
        n["url"].textContent = p["url"]
        n["url"].setAttribute("href", p["url"])
        n["sample"].hidden = not p["demo"]
        cls, label = LOOK.get(p["state"], ("", p["state"]))
        n["look"].className, n["look"].textContent = "ui-badge " + cls, label if p["enabled"] else "Off"
        cls, label = SPEED.get(p["speed_state"], ("", ""))
        n["fast"].className, n["fast"].textContent, n["fast"].hidden = "ui-badge " + cls, label, not label
        n["error"].textContent, n["error"].hidden = "Last try: %s." % p["error"].rstrip("."), not p["error"]
        change = p.get("change") if p["state"] in ("changed", "maybe") else None
        n["what"].hidden = not change
        for x in (change or {}).get("items", []):
            n["what"].append(vr.el("li", "big" if x["weight"] >= 3 else "", x["what"]))
        self._speed(p)
        causes = p["cause"] if p["speed_state"] in ("over", "maybe") else []
        n["why_box"].hidden = not causes
        n["why"].textContent = ". ".join(causes)
        n["js"].hidden = not p["js"]
        pics = p["pictures"]
        self.pics_part.visible = bool(pics)
        if pics:
            last = pics.get("latest") or pics.get("baseline") or {}
            n["pics"].textContent = "Picture from your script (%s), %s: %s" % (last.get("place") or "your server", state.ago(last.get("at")), "the first one, later ones are compared with it" if "latest" not in pics
                                                                              else "%s%% of it changed" % vr._trim(p["picture_share"] or 0))
        busy, can = bool(p.get("_busy")), p["can_edit"]
        self.buttons.visible = can
        self.look_button.enabled = not busy
        self.look_button.text = "Looking now" if busy else "Look now"
        self.accept_button.visible = p["state"] in ("changed", "maybe") or p["picture_changed"]
        state.set_control_attr(self.delete_button, "aria-label", "Stop watching " + p["name"])

    def _speed(self, p):
        box, v = self.dom_nodes["nums"], p.get("speed")
        box.hidden = not v
        if not v:
            self.chart.visible = False
            return
        for label, value, budget, text in (("First byte", v["ttfb"], p["budget_ms"], vr.ms), ("HTML", v["kb"], p["budget_kb"], lambda x: "%d KB" % round(x)), ("Files asked for", v["all"], p["budget_requests"], str)):
            row = vr.el("div", "over" if budget and value > budget else "")
            meter = vr.el("i", "jy-meter")
            bar = vr.el("i")
            bar.setAttribute("style", "width:%d%%" % min(100, round(100.0 * value / budget)) if budget else "width:0")
            meter.append(bar)
            row.append(vr.el("dt", "", label), vr.el("dd", "", text(value)), meter, vr.el("small", "", "budget " + text(budget) if budget else "no budget"))
            box.append(row)
        history = [h[1] for h in p["history"] if h[1] is not None]
        self.chart.visible = len(history) > 2
        if len(history) > 2:
            self.chart.show("spark", history)
            self.dom_nodes["chart_note"].textContent = "First byte, last %s" % state.plural(len(history), "look")

    @handle("look_button", "click")
    def look_button_click(self, **event_args):
        self.parent.raise_event("x-look", page=self.item)

    @handle("accept_button", "click")
    def accept_button_click(self, **event_args):
        if state.call("accept_look", self.item["id"]):
            state.toast("Noted. The robot compares with this from now on.", "ok")
            self.parent.raise_event("x-changed")

    @handle("pics_button", "click")
    def pics_button_click(self, **event_args):
        r = state.call("get_pictures", self.item["id"])
        if r:
            alert(Pictures(r), buttons=[], role="app-dialog", large=True, dismissible=True)

    @handle("edit_button", "click")
    def edit_button_click(self, **event_args):
        self.parent.raise_event("x-edit", page=self.item)

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        if confirm("What the robot remembers of this page is deleted.", title="Stop watching %s?" % self.item["name"], buttons=[("Cancel", False), ("Stop watching", True)], role="app-dialog"):
            if state.call("delete_page", self.item["id"]):
                self.parent.raise_event("x-changed")
