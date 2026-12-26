"""What lifetime access means in THIS app (Lifetime.py is the same in every app; this file is the app's own).

    APP_NAME   shown on the offer and on the Stripe receipt
    FREE       what everyone gets (shown on the offer, so people see what they keep)
    PAID       what the one-time price unlocks (shown on the offer); keep each line short
    PRICE      the one-time price in US dollars
    CAPS       fair-use limits for lifetime buyers per month, e.g. {"scans": 20} (check with Lifetime.within_cap)
    FREE_CAPS  the same limits for free users, e.g. {"scans": 3}
Written by tools/lifetime_rollout.py from APP_MAKER/money/lifetime/plan.json; edit freely afterwards.
"""
APP_NAME = "VitalRPA Agency pack"
FREE = [
    "10 sites, every check and every alert",
    "Planned work, server room, bulk add, client reports",
    "One public status page with updates, feed and badge",
    "False alarm guard, quiet hours, on-call, rollback button",
    "2 journeys, 1 form test, 5 watched pages, 1 branded report",
]
PAID = [
    "50 sites instead of 10 (10 of them every 5 minutes)",
    "25 status pages: one per client",
    "Your own name on them: the VitalRPA line goes away",
    "25 journeys, 10 form tests, 50 watched pages",
    "Your name, colour and logo on every client report",
]
PRICE = 49
CAPS = {}
FREE_CAPS = {}
