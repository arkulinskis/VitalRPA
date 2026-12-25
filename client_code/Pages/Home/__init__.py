from anvil import *
import anvil.js
from anvil.js import window

from ._anvil_designer import HomeTemplate
from ... import router, state, vr
from ...Dialogs.AddSite import add_site
from ...Components.ServerRoom import blade


class Home(HomeTemplate):
    """#home, #home/sample: the Console (Operate). Every site at a glance: status light, the last 24 hours (one cell
    per hour), 30-day uptime, response time, visitors today, certificate, beacon; the robot log. On top: what matters now in one
    sentence, and the 3D server room (Components/ServerRoom) with every site on the server it really runs on. Refreshes
    itself every minute. People with no sites see the read-only sample fleet."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        state.heading(self.title, 1)
        state.set_control_attr(self.filter_box, "aria-label", "Filter sites")
        self.sample = True if args and args[0] == "sample" else None
        self.watch = args[1] if len(args) > 1 and args[0] == "watch" else ""  # back from the check-up's sign-up
        self.tag, self.query = "all", ""
        self.data: dict = {}
        self.sort = state.store_get("cn_sort", "rack")
        self.rack = None
        self.racks_panel.add_event_handler("x-rack", self._pick_rack)
        self._timer = None
        self._tick = anvil.js.report_exceptions(self._refresh_quietly)
        self.tags_panel.add_event_handler("x-tag", self._pick_tag)
        self._load(state.call("get_console", self.sample))

    # ---- data
    def _load(self, d):
        if not d:
            return
        self.data = d
        t, mine = d["totals"], d["mode"] == "mine"
        self.sub.text = "%s \u00b7 %s \u00b7 " % ("Your fleet" if mine else "Sample fleet", state.plural(t["sites"], "site")) + (
            "%s robot %s in 24 h \u00b7 %s passed" % (vr.num(t["checks24"]), "check" if t["checks24"] == 1 else "checks", vr.pct(t["up24"])) if t["checks24"] else "no checks yet")
        self.sample_banner.visible = not mine
        self.dom_nodes["sample_owner"].textContent = d.get("sample_owner") or "demo"
        self.back_link.visible = bool(d.get("has_own")) and not mine
        self._health(d)
        self._kpi("inc", str(t["incidents"]), "bad" if t["critical"] else "warn" if t["incidents"] else "good",
                  ("%d critical" % t["critical"]) if t["critical"] else "nothing urgent")
        self._kpi("vis", vr.num(t["visitors"]), "", vr.num(t["views"]) + " page views")
        self.dom_nodes["k_avg"].textContent = vr.ms(t["avg_ms"])
        soon = t["certs_soon"] + t["domains_soon"]
        self._kpi("ssl", str(soon) if soon else "OK", "warn" if soon else "good",
                  ", ".join([state.plural(n, w) for n, w in ((t["certs_soon"], "certificate"), (t["domains_soon"], "domain")) if n]) or "nothing expires soon")
        self._kpi("work", str(t["work"]) if t["work"] else "None", "", ("site in it now" if t["work"] == 1 else "sites in it now") if t["work"] else "plan some")
        self.dom_nodes["k_ssl_link"].setAttribute("href", "#renewals" if mine else "#renewals/sample")
        self.tools.visible = self.table.visible = bool(d["sites"])
        self.empty.visible = not d["sites"]
        self.log_panel.items = d["feed"]
        self.log_idle.visible = not d["feed"]
        self.updated.text = "Updated %s UTC \u00b7 refreshes every minute" % vr.hhmm(d.get("now"))
        self.sample_link.visible = mine and bool(d.get("can_sample"))
        self._draw_list()
        state.set_open(t["incidents"] if mine else 0)

    def _health(self, d):
        """The headline and the server verdict: what is wrong, and where to look first."""
        t, sites = d["totals"], d["sites"]
        down = [s for s in sites if s["status"] == "down"]
        look = [s for s in sites if s["status"] == "retrying"]
        slow = [s for s in sites if s["status"] == "slow"]
        shut = [s for s in sites if s["status"] == "blocked"]
        live = t["sites"] - t["paused"]
        if not sites:
            text = "Console"
        elif down:
            text = "%s is down" % down[0]["name"] if len(down) == 1 else "%d of %d sites are down" % (len(down), live)
        elif look:
            text = "Taking a second look at %s" % (look[0]["name"] if len(look) == 1 else "%d sites" % len(look))
        elif slow:
            text = "%s is slow" % slow[0]["name"] if len(slow) == 1 else "%d of %d sites are slow" % (len(slow), live)
        elif shut:
            text = "A firewall keeps the robots out of %s" % (shut[0]["name"] if len(shut) == 1 else "%d sites" % len(shut))
        elif live == 0:
            text = "Everything is paused"
        elif t["pending"] == live:
            text = "The robots are on their way"
        elif t["pending"]:
            text = "%d fine, %d waiting for a first visit" % (live - t["pending"], t["pending"])
        else:
            text = "All %d sites are fine" % live if live > 1 else "%s is fine" % sites[0]["name"]
        self.title.text = text
        verdicts = [r["verdict"] for r in d["racks"] if r.get("verdict")]
        verdicts.sort(key=lambda v: v["level"] != "down")
        self.verdict_part.visible = bool(verdicts)
        if verdicts:
            v = verdicts[0]
            self.dom_nodes["v_title"].textContent, self.dom_nodes["v_text"].textContent = v["title"], v["text"]
            self.dom_nodes["verdict"].className = "cn-verdict is-" + v["level"]
        by_id = {s["id"]: s for s in sites}
        self.room_part.visible = bool(sites)
        self.dom_nodes["top"].classList.toggle("is-empty", not sites)
        if sites:
            order = sorted(d["racks"], key=lambda r: (not r["down"], not r["slow"]))
            self.room.show([{"key": r["key"], "name": r["name"], "shared": r["shared"], "sites": [blade(by_id[i]) for i in r["sites"]]} for r in order],
                           on_pick=self._open_site)
            self.racks_panel.items = [dict(r, on=r["key"] == self.rack) for r in order]

    def _open_site(self, site_id):
        router.go("site", site_id)

    def _pick_rack(self, rack, **event_args):
        key = state.focus_key()
        self.rack = None if self.rack == rack else rack
        self.room.focus(self.rack)
        self.racks_panel.items = [dict(r, on=r["key"] == self.rack) for r in self.racks_panel.items]
        state.refocus(self.racks_panel, key)

    def sort_click(self, event):
        self.sort = event.currentTarget.getAttribute("data-sort")
        state.store_set("cn_sort", self.sort)
        self._draw_list()

    def _kpi(self, key, value_html, cls, sub):
        b = self.dom_nodes["k_" + key]
        b.innerHTML = value_html
        b.className = cls
        self.dom_nodes["k_%s_sub" % key].textContent = sub

    def _draw_list(self):
        d = self.data
        tags = ["all"] + list(d["tags"])
        if self.tag not in tags:
            self.tag = "all"
        self.tags_panel.items = [{"tag": g, "on": g == self.tag} for g in tags]
        q = self.query
        rows = [s for s in d["sites"] if (self.tag == "all" or self.tag in s["tags"])
                and (not q or q in (s["name"] + " " + s["host"]).lower())]
        self.sort_rack.classes["on"], self.sort_state.classes["on"] = self.sort == "rack", self.sort != "rack"
        if self.sort == "rack":
            place = {r["key"]: i for i, r in enumerate(sorted(d["racks"], key=lambda r: (not r["down"], not r["slow"])))}
            rows = sorted(rows, key=lambda s: place.get(s["rack"], 99))
            last = None
            for i, s in enumerate(rows):
                rows[i] = dict(s, head=s["rack_name"] if s["rack"] != last else None)
                last = s["rack"]
        self.sites_panel.items = rows
        self.no_match.visible = bool(d["sites"]) and not rows
        mine = d.get("mode") == "mine"
        self.report_bar.visible = self.tag != "all" or not mine
        if mine:
            self.dom_nodes["report_text"].textContent = "Client report for #%s: a private monthly link to send them" % self.tag
            self.report_button.text = "Client report for #%s" % self.tag
        else:
            self.dom_nodes["report_text"].textContent = "Agencies send each client a monthly report link"
            self.report_button.text = "See the sample client report"

    # ---- filters
    @handle("filter_box", "change")
    def filter_box_change(self, **event_args):
        self.query = (self.filter_box.text or "").strip().lower()
        self._draw_list()

    def _pick_tag(self, tag, **event_args):
        key = state.focus_key()
        self.tag = tag
        self._draw_list()
        state.refocus(self.tags_panel, key)

    # ---- buttons
    @handle("report_button", "click")
    def report_button_click(self, **event_args):
        if self.data.get("mode") != "mine":
            router.go("report", "sample")
            return
        r = state.call("report_for_tag", self.tag)
        if r:
            router.go("reports", r["report"]["id"])

    @handle("refresh_button", "click")
    def refresh_button_click(self, **event_args):
        self._load(state.call("get_console", self.sample))

    @handle("add_button", "click")
    def add_button_click(self, **event_args):
        add_site()

    @handle("add_first_button", "click")
    def add_first_button_click(self, **event_args):
        add_site()

    @handle("empty_add_button", "click")
    def empty_add_button_click(self, **event_args):
        add_site()

    # ---- the minute refresh (stops when the page is left)
    def _refresh_quietly(self, *args):
        if window.document.hidden or window.document.querySelector(".modal.in, .anvil-modal.in, .modal-backdrop"):
            return
        d = state.call_quiet("get_console", self.sample)
        if d:
            self._load(d)

    @handle("", "show")
    def form_show(self, **event_args):
        if self.watch:
            host, self.watch = self.watch, ""
            router.replace("home")
            add_site("https://%s/" % host)
        if self._timer is None:
            self._timer = window.setInterval(self._tick, 60000)

    @handle("", "hide")
    def form_hide(self, **event_args):
        self.leave()

    def leave(self):
        if self._timer is not None:
            window.clearInterval(self._timer)
            self._timer = None
