"""PageRead: what one HTML page is made of, read the same way for everybody who needs it (no tables, no network):
journeys (links, forms), the look and speed watch (text blocks, structure, files), the free check-up and "names filled in".

    p = read(html, base_url, ignore=["cookie-bar"])
    p.title p.site_name p.text p.links p.forms p.scripts p.styles p.images p.frames p.blocks p.skeleton p.needs_js()

It reads the HTML the server sends. Nothing runs, so whatever a page builds with JavaScript afterwards isn't there:
needs_js() says when that is most of the page.
"""
import re
from typing import Any
import urllib.parse
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
SILENT = {"script", "style", "noscript", "template", "svg", "head", "title"}
BLOCKS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "td", "th", "a", "button", "label", "blockquote", "figcaption", "dt", "dd",
          "div", "section", "article", "header", "footer", "main", "aside", "nav", "span", "strong", "em", "b", "i", "small", "summary", "pre", "address"}
INLINE = {"a", "span", "strong", "em", "b", "i", "small", "button", "label"}
MAX_BLOCKS, MAX_TOKENS = 500, 400
APP_ROOTS = ("root", "app", "__next", "__nuxt", "___gatsby", "svelte", "app-root")


def squash(s):
    return re.sub(r"\s+", " ", s or "").strip()


class Page(HTMLParser):
    def __init__(self, base_url, ignore=()):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.base = base_url
        self.ignore = {x.lower().lstrip(".#") for x in ignore if x}
        self.title = self.site_name = self.description = self.robots = self.generator = ""
        self.links: list = []      # {"text", "href"}
        self.forms: list = []      # {"action", "method", "id", "multipart", "js", "fields": [...], "buttons": [...]}
        self.scripts: list = []
        self.styles: list = []
        self.images: list = []
        self.frames: list = []
        self.preloads: list = []
        self.metas: dict = {}
        self.blocks: list = []     # (path, text)
        self.skeleton: dict = {}   # "div.card" -> how many
        self.inline_scripts: list = []
        self.captcha = ""
        self.noscript = ""
        self.app_root = False      # <div id="root"> and friends: where a JavaScript app draws itself
        self._labels: dict = {}
        self._stack: list = []     # (tag, token, skipped)
        self._words: list = []
        self._text: list = []
        self._form: Any = None
        self._link: Any = None
        self._button: Any = None
        self._field: Any = None         # an open textarea / select
        self._option: Any = None
        self._label: Any = None
        self._raw: Any = None           # script / style / noscript / title text

    # ---- small helpers
    def url(self, href):
        try:
            return urllib.parse.urljoin(self.base, (href or "").strip())
        except ValueError:
            return ""

    def _skipped(self):
        return bool(self._stack) and self._stack[-1][2]

    def _path(self):
        return ">".join(t for _, t, _ in self._stack[-6:] if t not in ("html", "body"))

    def _flush(self):
        text = squash("".join(self._words))
        self._words = []
        if text and len(self.blocks) < MAX_BLOCKS and not self._skipped():
            self.blocks.append((self._path(), text[:300]))

    # ---- parsing
    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        has = {k.lower() for k, _ in attrs}
        classes = [c for c in a.get("class", "").split() if c]
        names = {c.lower() for c in classes} | ({a["id"].lower()} if a.get("id") else set())
        if tag == "base" and a.get("href"):
            self.base = self.url(a["href"])
        if tag in BLOCKS or tag == "body":      # </head> may be left out
            self._stack = [x for x in self._stack if x[0] != "head"]
            self.app_root = self.app_root or (tag == "div" and a.get("id", "").lower() in APP_ROOTS)
        if tag not in INLINE and tag in BLOCKS:
            self._flush()
        token = tag + ("." + ".".join(sorted(classes)[:2]) if classes else "")
        token = re.sub(r"\d+", "#", token)
        skipped = self._skipped() or bool(names & self.ignore)
        if tag not in VOID:
            self._stack.append((tag, token, skipped or tag in SILENT and tag != "head"))
        if not skipped and tag in BLOCKS and tag not in INLINE and (token in self.skeleton or len(self.skeleton) < MAX_TOKENS):
            self.skeleton[token] = self.skeleton.get(token, 0) + 1
        self._start(tag, a, has, skipped)

    def _start(self, tag, a, has, skipped):
        if tag in ("title", "noscript"):
            self._raw = []
        elif tag == "script":
            self._raw = []
            if a.get("src"):
                self.scripts.append(self.url(a["src"]))
                low = a["src"].lower()
                for word, name in (("recaptcha", "reCAPTCHA"), ("hcaptcha", "hCaptcha"), ("turnstile", "Turnstile")):
                    if word in low:
                        self.captcha = name
        elif tag == "style":
            self._raw = []
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "stylesheet" in rel and a.get("href") and "disabled" not in has:
                self.styles.append(self.url(a["href"]))
            elif "preload" in rel or "modulepreload" in rel:
                self.preloads.append(self.url(a.get("href")))
        elif tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name:
                self.metas.setdefault(name, a.get("content", ""))
        elif tag == "img" and not skipped:
            src = a.get("src") or a.get("data-src") or ""
            if src and not src.startswith("data:"):
                self.images.append(self.url(src))
            if self._link is not None and a.get("alt"):
                self._link["_t"].append(a["alt"])
        elif tag == "iframe" and a.get("src"):
            self.frames.append(self.url(a["src"]))
            if "captcha" in a["src"].lower():
                self.captcha = self.captcha or "a CAPTCHA"
        elif tag == "a" and "href" in has:
            self._link = {"href": self.url(a["href"]), "_t": [a.get("aria-label", "")], "raw": a["href"]}
        elif tag == "label":
            self._label = {"for": a.get("for", ""), "_t": [], "fields": []}
        elif tag == "form":
            self._form = {"action": self.url(a.get("action") or self.base), "method": (a.get("method") or "get").lower(), "id": a.get("id", ""),
                          "multipart": "multipart" in a.get("enctype", "").lower(), "js": not a.get("action") and (a.get("method") or "").lower() != "post",
                          "fields": [], "buttons": []}
            self.forms.append(self._form)
        elif tag in ("input", "textarea", "select", "button"):
            self._control(tag, a, has)
        elif tag == "option" and self._field is not None and self._field["tag"] == "select":
            self._close_option()
            self._option = {"value": a.get("value") if "value" in has else None, "_t": [], "selected": "selected" in has}
        if any(w in a.get("class", "").lower() for w in ("g-recaptcha", "h-captcha", "cf-turnstile")):
            self.captcha = self.captcha or "a CAPTCHA"

    def _form_of(self, a):
        if a.get("form"):
            hit = next((f for f in self.forms if f["id"] == a["form"]), None)
            if hit:
                return hit
        return self._form

    def _control(self, tag, a, has):
        form = self._form_of(a)
        kind = (a.get("type") or ("submit" if tag == "button" else "text")).lower() if tag in ("input", "button") else tag
        hint = " ".join((a.get("class", ""), a.get("name", ""), a.get("id", ""))).lower()
        style = a.get("style", "").replace(" ", "").lower()
        f = {"tag": tag, "type": kind, "name": a.get("name", ""), "id": a.get("id", ""), "value": a.get("value", ""), "label": a.get("aria-label", ""),
             "placeholder": a.get("placeholder", ""), "checked": "checked" in has, "disabled": "disabled" in has, "autocomplete": a.get("autocomplete", "").lower(),
             "required": "required" in has, "options": [], "_t": [],
             "trap": kind != "hidden" and ("honeypot" in hint or "display:none" in style or a.get("tabindex") == "-1" or "hidden" in has or "left:-" in style)}
        if kind in ("submit", "image") or tag == "button" and kind != "button" and kind != "reset":
            self._button = f if tag == "button" else None
            if form is not None:
                form["buttons"].append(f)
            return
        if tag == "button" or kind in ("reset", "button"):
            self._button = f if tag == "button" else None
            return
        if form is not None:
            form["fields"].append(f)
        if self._label is not None:
            self._label["fields"].append(f)
        if tag in ("textarea", "select"):
            self._field = f

    def _close_option(self):
        o, self._option = self._option, None
        if o is not None and self._field is not None:
            text = squash("".join(o["_t"]))
            self._field["options"].append({"value": text if o["value"] is None else o["value"], "text": text, "selected": o["selected"]})

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self._raw is not None:
            self._raw.append(data)
            return
        if self._option is not None:
            self._option["_t"].append(data)
            return
        if self._field is not None:
            self._field["_t"].append(data)
            return
        for x in (self._link, self._button, self._label):
            if x is not None:
                x["_t"].append(data)
        if any(t in SILENT for t, _, _ in self._stack):
            return
        if not self._skipped():
            self._words.append(data)
        self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "title":
            self.title = self.title or squash("".join(self._raw or []))[:200]
        elif tag == "noscript":
            self.noscript += squash("".join(self._raw or []))[:400]
        elif tag == "script":
            code = "".join(self._raw or [])
            if code.strip():
                self.inline_scripts.append(code)
        if tag in ("title", "noscript", "script", "style"):
            self._raw = None
        if tag == "option":
            self._close_option()
        elif tag == "textarea" and self._field is not None:
            self._field["value"] = "".join(self._field["_t"]).lstrip("\n")
            self._field = None
        elif tag == "select" and self._field is not None:
            self._close_option()
            self._field = None
        elif tag == "a" and self._link is not None:
            x, self._link = self._link, None
            self.links.append({"text": squash(" ".join(x["_t"])), "href": x["href"], "raw": x["raw"]})
        elif tag == "button" and self._button is not None:
            self._button["text"] = squash("".join(self._button["_t"]))
            self._button = None
        elif tag == "label" and self._label is not None:
            x, self._label = self._label, None
            text = squash("".join(x["_t"]))
            if x["for"]:
                self._labels[x["for"]] = text
            for f in x["fields"]:
                f["label"] = f["label"] or text
        elif tag == "form":
            self._form = None
        if tag in BLOCKS and tag not in INLINE:
            self._flush()
            self._text.append(" ")
        if any(t == tag for t, _, _ in self._stack):
            while self._stack and self._stack.pop()[0] != tag:
                pass

    def finish(self):
        self._flush()
        for form in self.forms:
            for f in form["fields"]:
                f["label"] = f["label"] or self._labels.get(f["id"], "")
            for b in form["buttons"]:
                b["text"] = b.get("text") or b["value"] or b["label"] or ""
        self.text = squash("".join(self._text))
        self.site_name = squash(self.metas.get("og:site_name", ""))[:80]
        self.description = squash(self.metas.get("description", ""))
        self.robots = self.metas.get("robots", "").lower()
        self.generator = self.metas.get("generator", "")
        return self

    # ---- questions
    def needs_js(self):
        """Is this only the shell of a page that JavaScript builds?"""
        if not (self.scripts or self.inline_scripts):
            return False
        words = len(self.text)
        return words < 60 or (words < 500 and (self.app_root or "javascript" in self.noscript.lower()))

    def requests(self):
        """The files the HTML itself asks for: {kind: count} (scripts add their own later, which can't be seen here)."""
        n = {"scripts": len(set(self.scripts)), "styles": len(set(self.styles)), "images": len(set(self.images)), "frames": len(set(self.frames)),
             "other": len(set(self.preloads) - set(self.scripts) - set(self.styles) - set(self.images))}
        n["all"] = sum(n.values()) + 1   # + the page
        return n


def read(html, base_url, ignore=()):
    p = Page(base_url, ignore)
    try:
        p.feed(html or "")
        p.close()
    except (AssertionError, ValueError) as e:   # HTMLParser gives up on some broken declarations: keep what was read
        print("page only partly read: %r" % (e,))
    return p.finish()


def nice_name(page, host):
    """What a site calls itself: og:site_name, or the part of its title that looks like a name. "" when nothing sensible is there."""
    host = host[4:] if host.startswith("www.") else host
    word = re.sub(r"[^a-z0-9]", "", host.split(".")[0].lower())
    name = page.site_name
    if not name and page.title:
        parts = [squash(x) for x in re.split(r"\s[|\u2013\u2014\u00b7\u00bb-]\s|\s*[|\u00bb\u2014]\s*|: ", page.title) if squash(x)]
        same = [x for x in parts if word and (re.sub(r"[^a-z0-9]", "", x.lower()) in word or word in re.sub(r"[^a-z0-9]", "", x.lower()))
                and len(re.sub(r"[^a-z0-9]", "", x.lower())) > 2]
        name = min(same, key=len) if same else parts[0] if len(parts) == 1 else min((parts[0], parts[-1]), key=len) if parts else ""
    if len(name) < 2 or len(name) > 60 or re.match(r"(?i)^(home|homepage|start|index|welcome|untitled|just a moment|attention required|access denied|\d{3}\b|not found|error|forbidden)", name):
        return ""
    return name
