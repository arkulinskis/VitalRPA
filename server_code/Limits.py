"""How much one account may use. Checks cost server time, so even the paid pack has fixed numbers (never "unlimited").

Free while payments are off: everything below at its highest. With payments on:
  new free accounts    FREE_SITES sites, one status page
  the Agency pack      MAX_SITES sites (FAST_SITES of them faster than every 15 minutes), MAX_PAGES status pages, own branding,
                       MAX_JOURNEYS journeys, MAX_FORMS form tests, MAX_WATCHED watched pages, every client report branded
  accounts from before payments keep 50 sites at any rhythm (was_free)
"""
from . import common as C
from . import Lifetime

MAX_SITES, FREE_SITES = 50, 10
FAST_SITES, FAST_MIN = 10, 15
MAX_PAGES, FREE_PAGES = 25, 1
MAX_JOURNEYS, FREE_JOURNEYS = 25, 2        # journeys walk every hour or slower: they cost server time
MAX_FORMS, FREE_FORMS = 10, 1              # weekly contact form tests
MAX_WATCHED, FREE_WATCHED = 50, 5          # pages watched for looks and speed
MAX_BRANDED, FREE_BRANDED = 40, 1          # client reports with the owner's own name, colour and logo


def sites(owner):
    return MAX_SITES if Lifetime.unlocked(owner, was_free=True) else FREE_SITES


def sites_error(owner, have):
    """None, or why no more sites fit."""
    cap = sites(owner)
    if have < cap:
        return None
    if cap == MAX_SITES:
        return "You're watching %d sites already, the most one account can have." % MAX_SITES
    return "The free plan watches %d sites. The Agency pack takes it to %d for one payment." % (FREE_SITES, MAX_SITES)


def fast_error(owner, others, interval):
    """others = the owner's other sites."""
    if interval >= FAST_MIN or not Lifetime.gate_on() or Lifetime.early(owner) or C.is_admin(owner):
        return None
    fast = sum(1 for s in others if (s["interval_min"] or 60) < FAST_MIN)
    if fast < FAST_SITES:
        return None
    return "%d sites can be checked faster than every %d minutes. Pick 15 minutes or slower for this one." % (FAST_SITES, FAST_MIN)


def pages(owner):
    return MAX_PAGES if Lifetime.unlocked(owner) else FREE_PAGES


def journeys(owner):
    return MAX_JOURNEYS if Lifetime.unlocked(owner) else FREE_JOURNEYS


def form_tests(owner):
    return MAX_FORMS if Lifetime.unlocked(owner) else FREE_FORMS


def watched(owner):
    return MAX_WATCHED if Lifetime.unlocked(owner) else FREE_WATCHED


def branded(owner):
    return MAX_BRANDED if Lifetime.unlocked(owner) else FREE_BRANDED


def more(what, have, cap):
    """Why one more doesn't fit, in one sentence. The pack is only mentioned when it would help."""
    top = {"journeys": MAX_JOURNEYS, "form tests": MAX_FORMS, "watched pages": MAX_WATCHED, "branded reports": MAX_BRANDED}[what]
    if cap >= top:
        return "You have %d %s already, the most one account can have." % (have, what)
    word = what[:-1] if cap == 1 else what
    return "The free plan has %d %s. The Agency pack takes it to %d for one payment." % (cap, word, top)


def summary(user, have):
    cap = sites(user)
    return {"have": have, "max": cap, "left": max(0, cap - have), "more": 0 if cap == MAX_SITES else MAX_SITES}
