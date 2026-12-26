import anvil.server
from anvil import *
from anvil.js import window

from ._anvil_designer import DutyTemplate
from ... import state


class Duty(DutyTemplate):
    """#duty/<token> (anyone with the link): a colleague agrees to be on call. They type their own address, confirm it with a code, see their
    hand-overs, and can stop the messages at any time."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        state.heading(self.title, 1)
        self.token = args[0] if args else ""
        state.set_control_attr(self.email_box, "autocomplete", "email")
        state.set_control_attr(self.code_box, "autocomplete", "one-time-code")
        state.live(self.message, urgent=True)
        self._draw(anvil.server.call("duty_page", self.token))

    def _draw(self, r):
        ok, n = bool(r.get("ok")), self.dom_nodes
        self.missing.visible, self.main.visible = not ok, ok
        if not ok:
            self.missing_text.text = r.get("error") or ""
            return
        st = r["state"]
        self.title.text = "Hello %s" % r["name"]
        n["lead"].textContent = {"ready": "You are on call for the websites of %s when it's your turn. Alerts go to %s." % (r["owner"], r["email"]),
                                 "stopped": "You get no more messages about the websites of %s." % r["owner"]}.get(
            st, "%s would like you to look after their websites at certain times. When it's your turn and a site goes down, you get the email. Nothing is sent before you agree here." % r["owner"])
        self.mail_part.visible = st != "ready"
        self.mail_button.text = "Start again" if st == "stopped" else "Send me a code"
        self.code_part.visible = st == "waiting" and r["code_sent"]
        self.stop_part.visible = st == "ready"
        n["shifts"].textContent = ""
        for s in r["shifts"]:
            li = window.document.createElement("li")
            li.textContent = "%s to %s" % (window.VR.localTime(s["starts"]), window.VR.localTime(s["ends"]))
            n["shifts"].appendChild(li)
        self.shifts_part.visible = st == "ready" and bool(r["shifts"])

    def _call(self, fn, *args):
        self.message.visible = False
        r = anvil.server.call(fn, self.token, *args)
        if not r.get("ok"):
            self.message.text, self.message.visible = r.get("error") or "That didn't work.", True
            return None
        return r

    @handle("email_box", "pressed_enter")
    def email_box_pressed_enter(self, **event_args):
        self.mail_button_click()

    @handle("mail_button", "click")
    def mail_button_click(self, **event_args):
        r = self._call("duty_send_code", self.email_box.text or "")
        if r:
            state.toast("A code is on its way to %s" % r["email"], "ok")
            self.code_part.visible = True
            self.code_box.focus()

    @handle("code_box", "pressed_enter")
    def code_box_pressed_enter(self, **event_args):
        self.code_button_click()

    @handle("code_button", "click")
    def code_button_click(self, **event_args):
        r = self._call("duty_confirm", self.code_box.text or "")
        if r:
            self.code_box.text = ""
            state.toast("Thank you. You're ready.", "ok")
            self._draw(r)

    @handle("stop_button", "click")
    def stop_button_click(self, **event_args):
        r = self._call("duty_stop")
        if r:
            self._draw(r)
