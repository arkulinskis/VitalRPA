"""How much one account may use. Checks cost server time, so even the paid pack has fixed numbers (never "unlimited").

Free while payments are off: everything below at its highest. With payments on:
  new free accounts    FREE_SITES sites, one status page
  the Agency pack      MAX_SITES sites (FAST_SITES of them faster than every 15 minutes), MAX_PAGES status pages, own branding
  accounts from before payments keep 50 sites at any rhythm (was_free)
"""
from . import common as C
from . import Lifetime

MAX_SITES, FREE_SITES = 50, 10
FAST_SITES, FAST_MIN = 10, 15
MAX_PAGES, FREE_PAGES = 25, 1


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


def summary(user, have):
    cap = sites(user)
    return {"have": have, "max": cap, "left": max(0, cap - have), "more": 0 if cap == MAX_SITES else MAX_SITES}
