from anvil import *

from ._anvil_designer import RollbackBoxTemplate
from ... import state, vr

RECEIVER = """<?php
// rollback.php on your own server. VitalRPA calls it once, after somebody approved.
$secret = getenv('VITALRPA_SECRET');
$body = file_get_contents('php://input');
$time = $_SERVER['HTTP_X_VITALRPA_TIMESTAMP'] ?? '0';
$want = 'sha256=' . hash_hmac('sha256', $time . '.' . $body, $secret);
if (abs(time() - (int) $time) > 300 || !hash_equals($want, $_SERVER['HTTP_X_VITALRPA_SIGNATURE'] ?? '')) { http_response_code(403); exit; }
$call = json_decode($body, true);
if ($call['event'] === 'ping') { exit('ready'); }
exec('/home/site/rollback.sh ' . escapeshellarg($call['to_version'] ?? ''), $out, $failed);   // your own way back
http_response_code($failed ? 500 : 200);"""


class RollbackBox(RollbackBoxTemplate):
    """Site -> Settings: the address a deploy script calls, the owner's own rollback address with its secret, a test, and who approved what."""

    def __init__(self, **properties):
        self.site_id, self.r = None, {}
        super().__init__(**properties)
        self.dom_nodes["receiver"].textContent = RECEIVER

    def open(self, site_id):
        self.site_id = site_id
        r = state.call_quiet("get_rollback", site_id)
        if r and r.get("ok"):
            self._draw(r["rollback"])

    def _draw(self, r):
        self.r, n = r, self.dom_nodes
        n["deploy"].textContent = 'curl -fsS "%s"' % r["deploy"]
        n["secret"].textContent = r["secret"][:4] + "\u2022" * 12
        self.url_box.text = r["url"]
        self.test_button.enabled = bool(r["url"])
        n["deploys"].textContent = "Last versions: " + ", ".join("%s (%s)" % (d["version"], state.ago(d["at"])) for d in r["deploys"]) + "." if r["deploys"] else "No deploy reported yet."
        n["log"].textContent = ""
        for a in r["log"]:
            n["log"].append(vr.el("li", "", "%s UTC: %s%s" % (vr.stamp(a["at"]), a["state_label"], ", by " + a["by"] if a["by"] else "")))
        n["log_box"].hidden = not r["log"]

    def _copy(self, text):
        state.toast("Copied" if vr.copy(text) else "Select the text and copy it by hand", "ok")

    @handle("deploy_copy", "click")
    def deploy_copy_click(self, **event_args):
        self._copy('curl -fsS "%s"' % self.r["deploy"])

    @handle("secret_copy", "click")
    def secret_copy_click(self, **event_args):
        self._copy(self.r["secret"])

    @handle("receiver_copy", "click")
    def receiver_copy_click(self, **event_args):
        self._copy(RECEIVER)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        r = state.call("save_rollback", self.site_id, self.url_box.text or "")
        if r:
            state.toast("Saved. Now add \u201cAsk for a rollback\u201d to a playbook." if r["rollback"]["url"] else "Saved", "ok")
            self._draw(r["rollback"])

    @handle("test_button", "click")
    def test_button_click(self, **event_args):
        r = state.call("test_rollback", self.site_id)
        if r:
            state.toast("Your address answered HTTP %d. Ready." % r["code"], "ok")

    @handle("new_button", "click")
    def new_button_click(self, **event_args):
        if confirm("Calls signed with the old secret stop at once, so put the new one on your server right after.", title="Make a new secret?", buttons=[("Cancel", False), ("New secret", True)], role="app-dialog"):
            r = state.call("new_rollback_secret", self.site_id)
            if r:
                self._draw(r["rollback"])
