import json

import anvil.js
from anvil import *
from anvil.js import window

from ._anvil_designer import ServerRoomTemplate

SHORT = ("id", "name", "status", "cells")


def blade(s):
    """One site of get_console as a blade: what the 3D room needs, with the reason to worry in words."""
    warn = []
    if s.get("ssl_error"):
        warn.append("certificate problem")
    elif s.get("ssl_days") is not None and s["ssl_days"] <= 14:
        warn.append("certificate: %d days left" % s["ssl_days"])
    if s.get("domain_days") is not None and s["domain_days"] <= 30:
        warn.append("domain: %d days left" % s["domain_days"])
    st = "paused" if s.get("paused") else "maintenance" if s.get("work") and s["status"] in ("up", "slow", "pending") else s["status"]
    d = {k: s.get(k) for k in SHORT}
    d.update(status=st, ms=s.get("last_ms"), code=s.get("last_code"), warn=", ".join(warn),
             note=(s.get("last_error") or "") if st in ("down", "retrying", "slow", "blocked") else "")
    return d


class ServerRoom(ServerRoomTemplate):
    """The 3D server room (theme/assets/vr-nd.js): one cabinet per real server, one blade per site.
    show(racks, on_pick) draws it, or updates it in place; focus(rack key) brings a cabinet to the middle."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self._last = None

    def show(self, racks, on_pick=None):
        """racks: [{key, name, shared, sites: [blade]}]. on_pick(site id) runs on a click."""
        self._last = (json.dumps({"racks": racks}), anvil.js.report_exceptions(on_pick) if on_pick else None)
        window.VRROOM.show(self.dom_nodes["room"], *self._last)

    def focus(self, key):
        window.VRROOM.focus(self.dom_nodes["room"], key)
