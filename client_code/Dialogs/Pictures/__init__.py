from anvil import *

from ._anvil_designer import PicturesTemplate
from ... import vr


class Pictures(PicturesTemplate):
    """Two pictures of a page side by side; what differs is marked on the new one."""

    def __init__(self, r, **properties):
        super().__init__(**properties)
        n, shots = self.dom_nodes, r["shots"]
        n["title"].textContent = r["name"]
        n["line"].textContent = "%s%% changed. The marks show where." % vr._trim(r["share"]) if r.get("share") is not None else "The first picture. The next one is compared with it."
        for key in ("baseline", "latest"):
            x = shots.get(key)
            n[key].hidden = not x
            if x:
                n[key + "_img"].setAttribute("src", x["src"])
                n[key + "_when"].textContent = "%s, %s UTC" % ("As it should be" if key == "baseline" else "Now", vr.stamp(x["at"]))
        rows = (shots.get("latest") or {}).get("rows") or 1
        for cell in r["cells"][:3000]:
            mark = vr.el("i")
            mark.setAttribute("style", "left:%.3f%%;top:%.3f%%;width:%.3f%%;height:%.3f%%" % (100.0 * (cell % r["cols"]) / r["cols"], 100.0 * (cell // r["cols"]) / rows, 100.0 / r["cols"], 100.0 / rows))
            n["marks"].append(mark)

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)
