"""Walker: walks a real journey through a website over HTTP, the way a visitor clicks: open a page, follow a link, fill in a
form, press its button, look for a text. Cookies and hidden form fields are kept from step to step. No tables here.

    walk(start_url, steps, allowed, allow_order=False)  -> {"state", "note", "ms", "steps": [...], "js", "home"}
    steps = [{"do": "open" | "follow" | "fill" | "press" | "expect" | "absent", "what": text}]

Rules it never breaks:
  - only the hosts in `allowed` (sites whose owner has proven control), checked again on every redirect and every form address;
    and Probe's guard against private networks, at connection time
  - it stops in front of a button that pays, orders or books, unless the owner allowed that journey to order;
    a form with card fields is never sent, whatever is allowed
  - it says it is a robot (user agent + X-VitalRPA header)
It has no browser: what a page builds with JavaScript is invisible to it, and it says so ("js") instead of guessing.
"""
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, NoReturn
import http.cookiejar

from . import PageRead, Probe

UA = "Mozilla/5.0 (compatible; VitalRPA-Bot/1.0; journey check)"
KINDS = ("open", "follow", "fill", "press", "expect", "absent")
MAX_STEPS = 15
MAX_BYTES = 2 * 1024 * 1024
MAX_S = 60

# Words on a button that spend money or take a real place. Checked on form buttons; links (GET) only stop at the strong ones.
STRONG = (r"place (my |the |your )?order|confirm (and |& )?(my |the |your )?(order|payment|purchase|booking|reservation)|pay\b|pay now|complete (my |the |your )?(order|purchase|payment|booking)"
          r"|submit (my |the |your )?order|buy now|commander et payer|payer|passer (la |ma )?commande|valider (la |ma )?commande|jetzt kaufen|zahlungspflichtig|kostenpflichtig|bezahlen|kaufen"
          r"|pagar|realizar pedido|finalizar compra|paga ora|acquista|\u043e\u043f\u043b\u0430\u0442\w*|\u043e\u0444\u043e\u0440\u043c\u0438\u0442\u044c \u0437\u0430\u043a\u0430\u0437|apmaks\u0101t|maks\u0101t")
WEAK = (r"order|buy|purchase|book|reserve|subscribe and pay|commander|r[\u00e9e]server|acheter|bestellen|buchen|reservieren|comprar|pedir|reservar|ordina|prenota|compra"
        r"|\u0437\u0430\u043a\u0430\u0437\w*|\u043a\u0443\u043f\u0438\u0442\u044c|\u0437\u0430\u0431\u0440\u043e\u043d\w*|pas\u016bt\u012bt|pirkt|rezerv\u0113t")
_strong, _weak = re.compile(r"(?i)(?<!\w)(%s)(?!\w)" % STRONG), re.compile(r"(?i)(?<!\w)(%s)(?!\w)" % WEAK)
CARD = re.compile(r"(?i)card.?(number|no\b|num)|cc.?(num|number|csc|exp)|cvc|cvv|creditcard|credit.card|iban")


class Stop(Exception):
    """The journey ends here. state: failed | stopped (on purpose) | blocked | refused"""
    def __init__(self, state, note, js=False):
        Exception.__init__(self, note)
        self.state, self.note, self.js = state, note, js


# ----------------------------------------------------------------------------------------------- the connection
class Session:
    """A visitor's session: one cookie jar, every address checked before it is contacted. Redirects are followed by hand so each
    one goes through the same checks."""

    def __init__(self, allowed=None, timeout=12, max_s=MAX_S, agent=UA):
        self.allowed, self.timeout, self.end, self.agent = allowed, timeout, time.monotonic() + max_s, agent
        self.jar = http.cookiejar.CookieJar()

    def _check(self, url):
        host = Probe.host_of(url)
        if not url.startswith(("http://", "https://")) or not host:
            raise Stop("refused", "That is not a web address: %s" % url[:120])
        if Probe._private_ip(host) or not Probe.normalize_url(url) or not Probe._resolves_public(host):
            raise Stop("refused", "Blocked: that address is inside a private network")
        if self.allowed is not None and host not in self.allowed:
            raise Stop("refused", "It leads to %s, a site you haven't proven is yours. The robot stopped there." % host)

    def open(self, url, data=None, content_type=None, max_bytes=MAX_BYTES):
        """{code, url, html, ms, ttfb, bytes, headers, redirects, error}"""
        t0, first, hops = time.monotonic(), None, 0
        opener = Probe._opener(Probe._NoRedirects(), {})
        opener.add_handler(urllib.request.HTTPCookieProcessor(self.jar))
        while True:
            self._check(url)
            left = self.end - time.monotonic()
            if left <= 0:
                raise Stop("failed", "It took longer than %d seconds" % MAX_S)
            head = {"User-Agent": self.agent, "X-VitalRPA": "automated check", "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                    "Accept-Encoding": "identity", "Cache-Control": "no-cache"}
            if data is not None and content_type:
                head["Content-Type"] = content_type
            req = urllib.request.Request(_ascii(url), data=data, headers=head, method="POST" if data is not None else "GET")
            try:
                resp = opener.open(req, timeout=min(self.timeout, max(1, left)))
            except urllib.error.HTTPError as e:
                resp = e
            except Exception as e:  # noqa: BLE001 - no answer is a result here, not a crash
                return {"code": None, "url": url, "html": "", "ms": _ms(t0), "ttfb": None, "bytes": 0, "headers": {}, "redirects": hops, "error": Probe._why(e)}
            first = first or _ms(t0)
            code = int(getattr(resp, "code", None) or 0)
            hdrs = {k.lower(): v for k, v in (resp.headers.items() if resp.headers else [])}
            if code in (301, 302, 303, 307, 308) and hdrs.get("location"):
                resp.close()
                hops += 1
                if hops > 8:
                    return {"code": code, "url": url, "html": "", "ms": _ms(t0), "ttfb": first, "bytes": 0, "headers": hdrs, "redirects": hops, "error": "More than 8 redirects"}
                url = urllib.parse.urldefrag(urllib.parse.urljoin(url, hdrs["location"]))[0]
                if code not in (307, 308):
                    data = None
                continue
            body, error = self._read(resp, max_bytes)
            charset = (resp.headers.get_content_charset() if resp.headers else None) or "utf-8"
            try:
                html = body.decode(charset, "replace")
            except LookupError:
                html = body.decode("utf-8", "replace")
            return {"code": code or None, "url": url, "html": html, "ms": _ms(t0), "ttfb": first, "bytes": len(body), "headers": hdrs, "redirects": hops, "error": error, "body": body}

    def _read(self, resp, max_bytes):
        """Read at most max_bytes and never past the journey's own deadline (a page that drips would hold a robot for hours)."""
        got, size = [], 0
        read = getattr(resp, "read1", None) or resp.read
        try:
            while size < max_bytes:
                if time.monotonic() > self.end:
                    return b"".join(got), "The page didn't finish loading"
                part = read(65536)
                if not part:
                    break
                got.append(part)
                size += len(part)
        except Exception as e:  # noqa: BLE001
            return b"".join(got), "The page broke off (%s)" % Probe._why(e)
        finally:
            resp.close()
        return b"".join(got)[:max_bytes], None


def _ms(t0):
    return int((time.monotonic() - t0) * 1000)


def _ascii(url):
    """Links may hold spaces and letters such as é: percent-encode them, keep what is encoded already."""
    u = urllib.parse.urlsplit(url)
    host = u.netloc
    try:
        host.encode("ascii")
    except UnicodeEncodeError:
        host = host.encode("idna").decode("ascii")
    return urllib.parse.urlunsplit((u.scheme, host, urllib.parse.quote(u.path or "/", safe="/%:@!$&'()*+,;=~-._"), urllib.parse.quote(u.query, safe="=&%/:?@!$'()*+,;~-._[]"), ""))


# ----------------------------------------------------------------------------------------------- forms
def _low(s):
    return PageRead.squash(s).lower().rstrip(" :*")


def pairs(text):
    """"Name = Test" lines -> [(name, value)]; ":" works too."""
    out = []
    for line in (text or "").split("\n"):
        m = re.match(r"\s*(.+?)\s*[=:]\s*(.*?)\s*$", line)
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def find_field(page, key):
    """(form, field) whose name, id, label or placeholder is `key`; exact matches first, then "starts with", then "contains"."""
    want = _low(key)
    every = [(form, f) for form in page.forms for f in form["fields"] if f["type"] != "hidden" and not f["disabled"]]
    names = lambda f: [_low(x) for x in (f["name"], f["id"], f["label"], f["placeholder"]) if x]
    for test in (lambda n: n == want, lambda n: n.startswith(want), lambda n: want in n):
        for form, f in every:
            if any(test(n) for n in names(f)):
                return form, f
    return None, None


def set_field(f, value):
    """Put a value in a field like a visitor would. Returns an error text or None."""
    if f["type"] == "file":
        return "it is a file upload, and the robot doesn't send files"
    if f["type"] == "checkbox":
        f["checked"] = _low(value) not in ("no", "off", "false", "0", "")
    elif f["type"] == "select":
        hit = next((o for o in f["options"] if _low(value) in (_low(o["value"]), _low(o["text"]))), None)
        if hit is None:
            return "it has no choice \u201c%s\u201d (choices: %s)" % (value, ", ".join(o["text"] for o in f["options"][:6]) or "none")
        for o in f["options"]:
            o["selected"] = o is hit
    else:
        f["value"] = value
    return None


def form_data(form, button=None):
    """What a browser would send for this form."""
    out = []
    for f in form["fields"]:
        if not f["name"] or f["disabled"] or f["type"] in ("file", "reset", "button", "image"):
            continue
        if f["type"] in ("checkbox", "radio"):
            if f["checked"]:
                out.append((f["name"], f["value"] or "on"))
        elif f["type"] == "select":
            o = next((o for o in f["options"] if o["selected"]), None) or (f["options"][0] if f["options"] else None)
            if o is not None:
                out.append((f["name"], o["value"]))
        else:
            out.append((f["name"], f["value"]))
    if button is not None and button["name"]:
        out.append((button["name"], button["value"]))
    return out


def encode(form, data):
    """(body, content type) for a POST."""
    if not form["multipart"]:
        return urllib.parse.urlencode(data).encode("ascii"), "application/x-www-form-urlencoded"
    edge = "----VitalRPA7d1f3c9b2a"
    parts = "".join("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (edge, n.replace('"', "%22"), v) for n, v in data)
    return (parts + "--%s--\r\n" % edge).encode("utf-8"), "multipart/form-data; boundary=" + edge


def order_reason(form, button_text, allow_order):
    """Why this form must not be sent, or None."""
    for f in form["fields"]:
        if f["autocomplete"].startswith("cc-") or CARD.search(" ".join((f["name"], f["id"], f["label"], f["placeholder"]))):
            return "This form asks for a payment card, so the robot never sends it."
    if allow_order:
        return None
    text = button_text or ""
    hit = _strong.search(text) or (_weak.search(text) if form["method"] == "post" else None)
    if hit is None and form["method"] == "post":
        hit = re.search(r"(?i)place.?order|/pay(ment)?(/|$|\?)|order-received|process.?payment", form["action"])
    return "The button \u201c%s\u201d would order or pay for real, so the robot stopped here as told." % (text or hit.group(0)) if hit else None


# ----------------------------------------------------------------------------------------------- the walk
class _Walk:
    def __init__(self, start, allowed, allow_order, max_s):
        self.s = Session(allowed, max_s=max_s)
        self.start, self.allow_order = start, allow_order
        self.page: Any = None
        self.at = start
        self.filled: Any = None     # the form somebody is filling in
        self.code = None
        self.html = ""

    def load(self, url, data=None, ctype=None):
        r = self.s.open(url, data, ctype)
        self.code, self.at = r["code"], r["url"]
        self.filled = None
        if not r["code"]:
            raise Stop("noanswer", r["error"] or "No answer")
        h = r["headers"]
        if "challenge" in (h.get("cf-mitigated") or "").lower() or "challenge" in (h.get("x-vercel-mitigated") or "").lower():
            raise Stop("blocked", "The site's firewall asked the robot to prove it's human. Allow the user agent VitalRPA-Bot there.")
        self.html = r["html"]
        self.page = PageRead.read(r["html"], r["url"])
        if r["code"] >= 400:
            why = Probe.reason(r["code"])
            raise Stop("failed", "The page answered HTTP %d%s" % (r["code"], " " + why if why else ""))
        broken = Probe.broken_text(r["html"])
        if broken:
            raise Stop("failed", "The page answers, but it shows \u201c%s\u201d" % broken)
        return r

    def need_page(self):
        if self.page is None:
            self.load(self.start)
        return self.page

    def missing(self, text) -> NoReturn:
        js = self.page.needs_js()
        raise Stop("failed", text + (". This page is built by JavaScript, which the robot can't run: use the browser script for this journey" if js else ""), js)

    def do_open(self, what):
        r = self.load(urllib.parse.urljoin(self.start, what or "/"))
        return "Opened, HTTP %d" % r["code"]

    def do_follow(self, what):
        page, want = self.need_page(), _low(what)
        real = [x for x in page.links if not x["raw"].lower().startswith(("javascript:", "mailto:", "tel:", "#"))]
        hit = next((x for x in real if _low(x["text"]) == want), None) or next((x for x in real if want and want in _low(x["text"])), None) \
            or next((x for x in real if want and "/" in want and want in x["raw"].lower()), None)
        if hit is None:
            if any(want and want in _low(x["text"]) for x in page.links):
                raise Stop("failed", "The link \u201c%s\u201d only works with JavaScript, which the robot can't run: use the browser script" % what, True)
            if any(want and want in _low(b["text"]) for f in page.forms for b in f["buttons"]):
                raise Stop("failed", "\u201c%s\u201d is a button here, not a link: use the step \u201cPress the button\u201d" % what)
            self.missing("There is no link \u201c%s\u201d on the page" % what)
        if _strong.search(hit["text"]) and not self.allow_order:
            raise Stop("stopped", "The link \u201c%s\u201d would order or pay for real, so the robot stopped here as told." % hit["text"])
        self.load(urllib.parse.urldefrag(hit["href"])[0])
        return "Followed to %s" % (urllib.parse.urlsplit(self.at).path or "/")

    def do_fill(self, what):
        page, n = self.need_page(), 0
        for key, value in pairs(what):
            if value.startswith("$"):
                raise Stop("failed", "Only the browser script can read the secret %s" % value)
            form, f = find_field(page, key)
            if f is None:
                self.missing("There is no field \u201c%s\u201d on the page" % key)
            if f["type"] == "radio":
                group = [x for x in form["fields"] if x["type"] == "radio" and x["name"] == f["name"]]
                hit = next((x for x in group if _low(value) in (_low(x["value"]), _low(x["label"]))), None)
                if hit is None:
                    raise Stop("failed", "\u201c%s\u201d has no choice \u201c%s\u201d" % (key, value))
                for x in group:
                    x["checked"] = x is hit
            else:
                why = set_field(f, value)
                if why:
                    raise Stop("failed", "The field \u201c%s\u201d: %s" % (key, why))
            self.filled = form
            n += 1
        if not n:
            raise Stop("failed", "Write one field per line, like \u201cName = Test visitor\u201d")
        return "Filled in %d field%s" % (n, "" if n == 1 else "s")

    def do_press(self, what):
        page, want = self.need_page(), _low(what)
        order = ([self.filled] if self.filled else []) + [f for f in page.forms if f is not self.filled]
        form = button = None
        for f in order:
            b = next((b for b in f["buttons"] if not want or _low(b["text"]) == want), None) or next((b for b in f["buttons"] if want and want in _low(b["text"])), None)
            if b is not None or not want:
                form, button = f, b
                break
        if form is None:
            if any(want and want in _low(x["text"]) for x in page.links):
                return self.do_follow(what)
            self.missing("There is no button \u201c%s\u201d on the page" % what if what else "There is no form on the page")
        return self.send(form, button)

    def send(self, form, button):
        text = button["text"] if button else ""
        why = order_reason(form, text, self.allow_order)
        if why:
            raise Stop("stopped", why)
        captcha = self.page.captcha
        if captcha and form["method"] == "post":
            raise Stop("failed", "The page protects its form with %s, so a robot can't send it. Test this form by hand." % captcha)
        data = form_data(form, button)
        url = urllib.parse.urldefrag(form["action"])[0]
        if form["method"] == "post":
            body, ctype = encode(form, data)
            r = self.load(url, body, ctype)
        else:
            u = urllib.parse.urlsplit(url)
            r = self.load(urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, urllib.parse.urlencode(data), "")))
        return "Sent, HTTP %d%s" % (r["code"], ". The form has no address of its own, so JavaScript may do the real sending" if form["js"] else "")

    def do_expect(self, what):
        page = self.need_page()
        if _low(what) not in page.text.lower():
            self.missing("The text \u201c%s\u201d is not on the page" % what)
        return "The text is there"

    def do_absent(self, what):
        page = self.need_page()
        if _low(what) in page.text.lower():
            raise Stop("failed", "The page shows \u201c%s\u201d" % what)
        return "The text is not there, as it should be"


def walk(start, steps, allowed, allow_order=False, max_s=MAX_S):
    """state: ok | failed | stopped | blocked | refused | noanswer. Steps after the end are "skipped"."""
    w, out, state, note, js, t0 = _Walk(start, set(allowed), allow_order, max_s), [], "ok", "", False, time.monotonic()
    for i, st in enumerate(steps[:MAX_STEPS]):
        row = {"n": i + 1, "do": st["do"], "what": shown(st), "state": "skipped", "note": "", "ms": None, "path": ""}
        out.append(row)
        if state != "ok":
            continue
        t = time.monotonic()
        try:
            row["note"], row["state"] = getattr(w, "do_" + st["do"])(st.get("what") or ""), "ok"
        except Stop as e:
            state, note, js = e.state, e.note, e.js
            row["note"], row["state"] = e.note, "stopped" if e.state == "stopped" else "failed"
        except Exception as e:  # noqa: BLE001 - a page that breaks the reader is a failed step, not a crashed robot
            print("journey step broke: %r" % (e,))
            state, note = "failed", "The robot couldn't read this page (%s)" % type(e).__name__
            row["note"], row["state"] = note, "failed"
        row["ms"], row["path"] = _ms(t), (urllib.parse.urlsplit(w.at).path or "/")[:120]
    if state == "ok":
        note = "Every step worked"
    return {"state": state, "note": note, "ms": _ms(t0), "steps": out, "js": js}


def shown(st):
    """A step's text for people: field names only, never what was typed in."""
    if st["do"] == "fill":
        return ", ".join(k for k, _ in pairs(st.get("what")))[:160]
    return (st.get("what") or "")[:160]


# ----------------------------------------------------------------------------------------------- contact forms
GUESS = (("message", r"message|comment|enquiry|inquiry|question|nachricht|mensaje|messaggio|\u0441\u043e\u043e\u0431\u0449|zi\u0146"), ("email", r"e-?mail|courriel|correo|\u043f\u043e\u0447\u0442|epast"),
         ("phone", r"phone|tel|mobile|\u0442\u0435\u043b\u0435\u0444|t\u0101lru"), ("subject", r"subject|sujet|betreff|asunto|oggetto|\u0442\u0435\u043c\u0430|temat"),
         ("name", r"name|nom|nombre|nome|\u0438\u043c\u044f|v\u0101rds"))


def contact_form(page):
    """The form most likely to be the contact form: one with a message field, never a search box or a login."""
    best, points = None, 0
    for form in page.forms:
        real = [f for f in form["fields"] if f["type"] != "hidden" and not f["trap"]]
        if form["method"] != "post" or any(f["type"] == "password" for f in real):
            continue
        n = 3 * sum(1 for f in real if f["type"] == "textarea") + sum(1 for f in real if f["type"] == "email" or "mail" in f["name"].lower()) + (1 if len(real) > 1 else 0)
        if n > points:
            best, points = form, n
    return best


def what_is(f):
    text = " ".join((f["name"], f["id"], f["label"], f["placeholder"], f["autocomplete"])).lower()
    if f["type"] == "textarea":
        return "message"
    if f["type"] == "email":
        return "email"
    if f["type"] == "tel":
        return "phone"
    return next((k for k, rx in GUESS if re.search(rx, text)), "")


def visible_fields(form):
    return [f for f in form["fields"] if f["type"] not in ("hidden", "file") and not f["trap"] and not f["disabled"]]


def send_contact(start, path, extra, message, email, allowed, thanks="", max_s=45):
    """One test message through the contact form at `path`. extra = the owner's own [(field, value)] lines.
    {"state": ok | failed | refused | blocked | noanswer, "note", "ms", "steps"}"""
    w, t0, steps = _Walk(start, set(allowed), False, max_s), time.monotonic(), []

    def step(do, what, fn):
        t = time.monotonic()
        row = {"n": len(steps) + 1, "do": do, "what": what, "state": "failed", "note": "", "ms": None, "path": ""}
        steps.append(row)
        try:
            row["note"], row["state"] = fn(), "ok"
        except Stop as e:
            row["note"] = e.note
            raise
        finally:
            row["ms"], row["path"] = _ms(t), (urllib.parse.urlsplit(w.at).path or "/")[:120]

    def fill():
        form = contact_form(w.page)
        if form is None:
            w.missing("There is no contact form on this page (a form with a message field that is sent by POST). If you do see one, JavaScript builds or sends it, and the robot can't use it")
        w.filled = form
        used = []
        for f in visible_fields(form):
            mine = next((v for k, v in extra if find_field_in(form, k) is f), None)
            kind = what_is(f)
            value = mine if mine is not None else {"message": message, "email": email, "name": "VitalRPA test robot", "subject": "Automatic test, please ignore",
                                                   "phone": "+1 555 010 0100"}.get(kind, "")
            if mine is None and f["type"] in ("checkbox", "radio", "select"):
                if f["required"] and f["type"] == "checkbox":
                    f["checked"] = True
                elif f["required"] and f["type"] == "select" and f["options"] and not f["value"]:
                    set_field(f, next((o["value"] for o in f["options"] if o["value"]), ""))
                continue
            if not value and f["required"] and not f["value"]:
                raise Stop("failed", "The form needs \u201c%s\u201d. Say what to write there in the test's settings" % (f["label"] or f["placeholder"] or f["name"]))
            if value:
                why = set_field(f, value)
                if why:
                    raise Stop("failed", "The field \u201c%s\u201d: %s" % (f["label"] or f["name"], why))
                used.append(f["label"] or f["placeholder"] or f["name"])
        if not any(message in (f["value"] or "") for f in form["fields"]):
            raise Stop("failed", "The form has no field for a message, so the test code has no place")
        return "Filled in " + ", ".join(used)[:140]

    def send():
        form = w.filled
        return w.send(form, form["buttons"][0] if form["buttons"] else None)

    def look():
        if _low(thanks) not in w.page.text.lower():
            raise Stop("failed", "The form was sent, but \u201c%s\u201d didn't appear afterwards" % thanks)
        return "The thank-you text is there"
    state, note, js = "ok", "The website accepted the message", False
    try:
        step("open", path or "/", lambda: w.do_open(path))
        step("fill", "the contact form", fill)
        step("press", "Send", send)
        if thanks:
            step("expect", thanks, look)
    except Stop as e:
        state, note, js = e.state, e.note, e.js
    sent = any(s["do"] == "press" and s["state"] == "ok" for s in steps)
    return {"state": state, "note": note, "ms": _ms(t0), "steps": steps, "js": js, "sent": sent}


def find_field_in(form, key):
    fake = type("P", (), {"forms": [form]})
    return find_field(fake, key)[1]


def read_form(start, path, allowed):
    """What the robot sees at a contact form's address, before anything is sent: {"ok", "fields", "note"}"""
    w = _Walk(start, set(allowed), False, 25)
    try:
        w.do_open(path)
        form = contact_form(w.page)
        if form is None:
            w.missing("There is no contact form on this page (a form with a message field that is sent by POST). If you do see one, JavaScript builds or sends it, and the robot can't use it")
        if w.page.captcha:
            raise Stop("failed", "The page protects its form with %s, so a robot can't send it. Test this form by hand." % w.page.captcha)
        host = Probe.host_of(form["action"])
        if host not in allowed:
            raise Stop("refused", "The form is sent to %s, not to your own site, so the robot won't use it." % host)
        return {"ok": True, "js": form["js"], "fields": [{"name": f["label"] or f["placeholder"] or f["name"], "kind": what_is(f), "required": f["required"]} for f in visible_fields(form)]}
    except Stop as e:
        return {"ok": False, "note": e.note, "js": e.js}
