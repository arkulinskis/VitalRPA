import anvil.server
from anvil import *
from anvil.js import window

from ._anvil_designer import StatusPageTemplate
from ... import lifetime, router, state, vr

STATES = ["investigating", "identified", "monitoring", "resolved", "notice"]


class StatusPage(StatusPageTemplate):
    """#statuspage: your status pages (one per client). #statuspage/new and #statuspage/<id>: write updates, set the page
    up, share it (badge, feed). The page itself is #status/<slug>."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        state.heading(self.title, 1)
        self.updates_panel.add_event_handler("x-next", self._continue)
        self.updates_panel.add_event_handler("x-changed", self._load_public)
        self.d: dict = state.call("list_status_pages") or {"pages": [], "sites": [], "tags": [], "suggest": {"slug": "", "title": ""}, "max_pages": 1}
        self.pub: dict = {}
        self.page, self.up, self.up_state = None, None, "investigating"
        want = args[0] if args else ""
        if want:
            self.page = next((p for p in self.d["pages"] if p["id"] == want), None)
        editing = want == "new" or self.page is not None
        self.list_part.visible, self.edit_part.visible, self.back_link.visible = not editing, editing, editing
        self.open_link.visible = self.page is not None
        self.new_link.visible = not editing and bool(self.d["pages"])
        if editing:
            self._edit(args)
        else:
            self.pages_panel.items = self.d["pages"]
            self.empty.visible = not self.d["pages"]
            self.sample_link.visible = bool(self.d.get("sample_slug"))
            self.dom_nodes["lead"].textContent = "One page per client, or one for everything. Customers look here before they write to you."

    def new_click(self, event):
        if len(self.d["pages"]) >= self.d["max_pages"] and lifetime.gate_on() and not lifetime.unlocked():
            event.preventDefault()
            lifetime.offer("One status page per client")

    # ---- the editor
    def _edit(self, args=()):
        d, p = self.d, self.page
        v_: dict = p or {"slug": d["suggest"]["slug"] if not d["pages"] else "", "title": d["suggest"]["title"] if not d["pages"] else "", "intro": "", "tag": "",
                        "site_ids": [s["id"] for s in d["sites"]] if not d["pages"] else [], "public": False, "hide_brand": False}
        v = v_
        self.title.text = p["title"] if p else "New status page"
        self.dom_nodes["lead"].textContent = "" if p else "Pick the sites, save, and share the link."
        if p:
            state.set_attr(self.open_link, "href", router.href("status", p["slug"]))
        self.title_box.text, self.slug_box.text, self.intro_box.text = v["title"], v["slug"], v["intro"]
        state.set_control_attr(self.slug_box, "aria-label", "Address")
        self.tag_box.items = [("No, I tick the sites below", "")] + [("#" + t, t) for t in d["tags"]]
        self.tag_box.selected_value = v["tag"] if v["tag"] in d["tags"] else ""
        state.set_control_attr(self.tag_box, "aria-label", "Sites with this tag")
        self.picks_panel.items = [dict(s, on=s["id"] in v["site_ids"]) for s in d["sites"]]
        self.no_sites.visible = not d["sites"]
        self.public_box.checked, self.brand_box.checked = v["public"], v["hide_brand"]
        self.brand_lock.visible = bool(lifetime.badge())
        self.delete_button.visible = self.news_part.visible = self.share_part.visible = p is not None
        if p:
            self._load_public()
            self._share()
            if len(args) > 2 and args[1] == "about":   # from an incident: a first message, not published yet
                r = state.call("draft_for_incident", args[2])
                if r:
                    self.up_title.text, self.up_text.text = r["title"], r["text"]
                    self.write_head.text = "A first message, ready to edit. Nobody sees it until you publish."

    @handle("brand_box", "change")
    def brand_box_change(self, **event_args):
        if self.brand_box.checked and not (self.page or {}).get("hide_brand") and not lifetime.gate("Your own name on status pages"):
            self.brand_box.checked = False

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        ids = [getattr(c, "item")["id"] for c in self.picks_panel.get_components() if getattr(c, "picked")()]
        data = {"id": self.page["id"] if self.page else None, "slug": (self.slug_box.text or "").strip().lower(), "title": self.title_box.text or "",
                "intro": self.intro_box.text or "", "site_ids": ids, "tag": self.tag_box.selected_value or "",
                "public": bool(self.public_box.checked), "hide_brand": bool(self.brand_box.checked)}
        r = state.call("save_status_page", data)
        if r:
            state.toast("Saved", "ok")
            router.go("statuspage", r["id"])

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        if self.page and confirm("The link, the badge and the feed stop working. Your sites stay.", title="Delete “%s”?" % self.page["title"],
                                 buttons=[("Cancel", False), ("Delete", True)], role="app-dialog"):
            if state.call("delete_status_page", self.page["id"]):
                state.toast("Deleted", "ok")
                router.go("statuspage")

    # ---- updates
    def _load_public(self, **event_args):
        if not self.page:
            return
        r = anvil.server.call("get_status_page", self.page["slug"])
        self.pub = r.get("page") or {}
        self.updates_panel.items = [dict(u, edit=True) for u in self.pub.get("updates") or []]
        self._write(None)

    def _write(self, update):
        """The box writes a new update (None) or the next entry of an open one."""
        self.up = update
        self.write_head.text = "Next word on “%s”" % update["title"] if update else "Write a new update"
        self.up_title_part.visible, self.up_cancel.visible = not update, bool(update)
        self.up_text.text = ""
        if not update:
            self.up_title.text = ""
        order = STATES[:4]
        self._set_state(order[min(order.index(update["state"]) + 1, 3)] if update and update["state"] in order else "investigating")
        self.st_notice.visible = not update

    def _continue(self, update, **event_args):
        self._write(update)
        self.news_part.scroll_into_view()
        self.up_text.focus()

    def _set_state(self, st):
        self.up_state = st
        for key in STATES:
            getattr(self, "st_" + key).classes["on"] = key == st

    def state_click(self, event):
        self._set_state(event.currentTarget.getAttribute("data-st"))

    @handle("up_cancel", "click")
    def up_cancel_click(self, **event_args):
        self._write(None)

    @handle("up_button", "click")
    def up_button_click(self, **event_args):
        if not self.page:
            return
        data = {"id": self.up["id"] if self.up else None, "title": self.up_title.text or "", "state": self.up_state, "text": self.up_text.text or ""}
        if state.call("post_status_update", self.page["id"], data):
            state.toast("Published on the page and in the feed" if self.page["public"] else "Saved. People see it once the page is public.", "ok")
            self._load_public()

    # ---- badge + feed
    def _share(self):
        if not self.page:
            return
        live = bool(self.page["public"])
        self.share_wait.visible, self.share_live.visible = not live, live
        if live:
            self.badge_box.items = [("The whole page", "")] + [(s["name"], s["ref"]) for s in self.pub.get("sites") or []]
            state.set_control_attr(self.badge_box, "aria-label", "What the badge shows")
            self.dom_nodes["rss_url"].textContent = "%sstatus.rss?p=%s" % (self.pub.get("api") or "", self.page["slug"])
            self._badge()

    @handle("badge_box", "change")
    def badge_box_change(self, **event_args):
        self._badge()

    def _badge(self):
        p = self.page or {}
        api, one = self.pub.get("api") or "", self.badge_box.selected_value
        src = "%sbadge.svg?p=%s%s" % (api, p.get("slug"), "&s=" + one if one else "")
        link = str(window.location.href).split("#")[0] + "#status/" + str(p.get("slug"))
        self.dom_nodes["badge_img"].setAttribute("src", src)
        self.dom_nodes["badge_code"].textContent = '<a href="%s"><img src="%s" alt="Service status" height="24"></a>' % (link, src.replace("&", "&amp;"))

    def _copy(self, node):
        state.toast("Copied" if vr.copy(str(self.dom_nodes[node].textContent)) else "Select the text and copy it by hand.", "ok")

    @handle("copy_badge", "click")
    def copy_badge_click(self, **event_args):
        self._copy("badge_code")

    @handle("copy_rss", "click")
    def copy_rss_click(self, **event_args):
        self._copy("rss_url")
