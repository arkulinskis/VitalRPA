import anvil.js
from anvil import *
from anvil.js import window

from ._anvil_designer import LandingTemplate
from ... import lifetime, router, state
from ..Checkup import clean_host

# The app's video on the Addanapp YouTube channel (APP_MAKER/youtube/manifest.json), shown in the Watch section.
YT_VIDEO = "W0yKLujjtPk"
# The step-by-step how-to video (APP_MAKER/youtube/watch_both.py), the second frame in the Watch section.
YT_HOWTO = "zGPIe-mdamg"

# The example fleet of the hero: (server, really shared, [(id, name, state, reason to worry)]).
FLEET = (
    ("cPanel box 3", True, (("dental", "Harbor Dental", "up", ""), ("realty", "Pinecrest Realty", "up", ""), ("bakery", "Rue Bakery", "up", ""))),
    ("Hetzner web-1", True, (("shop", "Northwind Shop", "up", ""), ("law", "Oak & Lane Law", "up", "certificate: 6 days left"),
                             ("fern", "Little Fern", "up", ""), ("staging", "Staging", "maintenance", ""))),
    ("AWS us-east-1", True, (("api", "Atlas Freight API", "up", ""), ("track", "Atlas Tracking", "slow", ""))),
)
BOX = ("dental", "realty", "bakery")
# What the robots do about it: (after ms, clock, kind, what, more, {site: new state}).
PLUG = (
    (0, "14:05", "warn", "Three sites stop answering", "Before anyone is called, the robot checks its own line. It is fine.", dict.fromkeys(BOX, "retrying")),
    (2600, "14:07", "bad", "Second look: still down", "Now it counts as an outage.", dict.fromkeys(BOX, "down")),
    (4600, "14:07", "bad", "All three live on cPanel box 3", "So it is the server. Call the host, not your developers.", {}),
    (6600, "14:07", "good", "One message sent, not three", "It names the server and the sites on it.", {}),
)
ONE = (
    (0, "09:12", "warn", "Little Fern answers with a database error", "The page says 200 OK, but there is no shop on it.", {"fern": "retrying"}),
    (2600, "09:14", "bad", "Second look: same error", "Its neighbours on Hetzner web-1 are fine, so it is the site itself.", {"fern": "down"}),
    (4600, "09:14", "good", "The message says what is on the page", "\u201cError establishing a database connection\u201d.", {}),
)
BACK = ((0, "now", "good", "Everything answers again", "The all-clear is one message too, with how long it lasted.", {}),)


class Landing(LandingTemplate):
    """#landing (Persuade), also "About" for members: the promise, the 3D server room with an example fleet a visitor can
    break (FLEET, PLUG, ONE), how it works, what the robots check, a client's status page, why the beacon is light, questions,
    the Watch section. Static copy lives in the template."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        me = state.me()
        self.guest_cta.visible = not me
        self.member_cta.visible = bool(me)
        if me:
            state.set_attr(self.band_link, "href", "#home")
            self.dom_nodes["band_text"].textContent = "Open the console"
        self.dom_nodes["yt_cover"].addEventListener("click", self._play)
        self.dom_nodes["yt_cover_howto"].addEventListener("click", self._play_howto)
        state.set_control_attr(self.check_box, "aria-label", "Website address to check")
        state.set_control_attr(self.check_box, "inputmode", "url")
        state.set_control_attr(self.check_box, "autocomplete", "off")

        if lifetime.gate_on():
            self.dom_nodes["price_text"].textContent = (
                "10 sites, every check, every alert and one status page are free. The Agency pack is one payment of $%s: 50 sites, "
                "25 status pages, 25 journeys, 50 watched pages and your own name on every report." % lifetime.status().get("price", 49))
        self._timers = []
        self._fleet = {}
        self._reset()
        self._log("", "", "The robot walks its round", "Nine sites on three servers. Each blade is a website, with its own light.")

    # ---- the example fleet
    def _reset(self):
        self._fleet = {i: st for _, _, sites in FLEET for i, _, st, _ in sites}
        self._draw()

    def _draw(self):
        self.back_button.enabled = any(st == "down" for st in self._fleet.values())
        self.room.show([{"key": name, "name": name, "shared": shared, "sites": [
            {"id": i, "name": label, "status": self._fleet[i], "ms": None if self._fleet[i] in ("down", "retrying") else 210, "code": 200,
             "warn": warn, "note": "", "cells": []} for i, label, _, warn in sites]} for name, shared, sites in FLEET], on_pick=self._picked)

    def _picked(self, site_id):
        """A click on a blade breaks that server or that site, like the buttons."""
        self._play_story(PLUG if site_id in BOX else ONE, "cPanel box 3" if site_id in BOX else "Hetzner web-1")

    def _log(self, clock, kind, what, more):
        li = window.document.createElement("li")
        li.className = kind
        for tag, text in (("time", clock), ("span", "")):
            el = window.document.createElement(tag)
            el.textContent = text
            li.appendChild(el)
        said = el
        for tag, text in (("b", what), ("small", more)):
            el = window.document.createElement(tag)
            el.textContent = text
            said.appendChild(el)
        self.dom_nodes["log"].appendChild(li)

    def _stop(self):
        for t in self._timers:
            window.clearTimeout(t)
        self._timers = []

    def _play_story(self, steps, rack=None):
        self._stop()
        self._reset()
        self.dom_nodes["log"].replaceChildren()
        self.room.focus(rack)
        for wait, clock, kind, what, more, states in steps:
            def step(clock=clock, kind=kind, what=what, more=more, states=states):
                self._log(clock, kind, what, more)
                if states:
                    self._fleet.update(states)
                    self._draw()
            if wait:
                self._timers.append(window.setTimeout(anvil.js.report_exceptions(step), wait))
            else:
                step()

    @handle("plug_button", "click")
    def plug_button_click(self, **event_args):
        self._play_story(PLUG, "cPanel box 3")

    @handle("one_button", "click")
    def one_button_click(self, **event_args):
        self._play_story(ONE, "Hetzner web-1")

    @handle("back_button", "click")
    def back_button_click(self, **event_args):
        self._play_story(BACK)

    @handle("", "hide")
    def form_hide(self, **event_args):
        self._stop()

    def _check(self):
        host = clean_host(self.check_box.text)
        router.go("checkup", host) if host else router.go("checkup")

    @handle("check_button", "click")
    def check_button_click(self, **event_args):
        self._check()

    @handle("check_box", "pressed_enter")
    def check_box_pressed_enter(self, **event_args):
        self._check()

    def _play(self, event):
        """Swap the video's cover for YouTube's player (privacy-enhanced); nothing loads from YouTube before this click."""
        self.dom_nodes["yt_frame"].innerHTML = (
            '<iframe src="https://www.youtube-nocookie.com/embed/' + YT_VIDEO + '?autoplay=1&rel=0&playsinline=1" '
            'title="VitalRPA video" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe>')


    def _play_howto(self, event):
        """Swap the how-to video's cover for YouTube's player (privacy-enhanced); nothing loads from YouTube before this click."""
        self.dom_nodes["yt_frame_howto"].innerHTML = (
            '<iframe src="https://www.youtube-nocookie.com/embed/' + YT_HOWTO + '?autoplay=1&rel=0&playsinline=1" '
            'title="VitalRPA how-to video" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe>')