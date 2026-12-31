"""THE ONE SETTING for our website's address (30 Dec 2026, move inayaflow.ai -> viralrocket.ai).

Every robot takes the address from here. The setting is data/site.json, {"host": "inayaflow.ai"}: on the day of the move that ONE word
becomes "viralrocket.ai" (one commit), and going back is the same word again. SITE_HOST in the environment wins over the file (tests only).
Anything else than the two known names is ignored and the old address is used.

What changes with it: page links and the address in plain words. What never changes: e-mail addresses (contact@inayaflow.ai), /api/ addresses
(the ChatGPT tool, the journey report: they stay on the old address), slugs like /tool/inayaflow.
After the move a link to EITHER address counts as ours (old listings keep pointing to inayaflow.ai and are redirected).
"""
import json, os, re

OLD = "inayaflow.ai"
NEW = "viralrocket.ai"
SETTING = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "site.json")


def read_host(path=SETTING, env=None):
    """The website's host: SITE_HOST from the environment, else data/site.json, else the old address. Only the two known names count."""
    v = (os.environ.get("SITE_HOST", "") if env is None else env).strip().lower()
    if v not in (OLD, NEW):
        try:
            with open(path, encoding="utf-8") as f:
                v = str(json.load(f).get("host", "")).strip().lower()
        except Exception:
            v = OLD
    return v if v in (OLD, NEW) else OLD


HOST = read_host()
ORIGIN = "https://" + HOST
HOSTS = (OLD,) if HOST == OLD else (NEW, OLD)                      # addresses that are ours in a link
NAME = OLD if HOST == OLD else "%s (formerly %s)" % (NEW, OLD)      # the address in a sentence to somebody who still knows the old one
BRAND = "InayaFlow (%s)" % OLD if HOST == OLD else "ViralRocket (%s, formerly InayaFlow)" % NEW
IN_TEXT = r"inayaflow\.ai" if HOST == OLD else r"(?:viralrocket|inayaflow)\.ai"      # regex: our address anywhere in a text

_LINK = re.compile(r"https?://(?:www\.)?inayaflow\.ai(?![\w-]|\.\w)(?!/api/)")
_BARE = re.compile(r"(?<![@\w./=-])(?:www\.)?inayaflow\.ai(?![\w-]|\.\w)(?!/api/)")


def moved(x):
    """x with our old page address replaced by the current one: str, or tuple / list / dict of them (keys stay). x itself while nothing moved."""
    if HOST == OLD:
        return x
    if isinstance(x, str):
        return _BARE.sub(HOST, _LINK.sub(ORIGIN, x))
    if isinstance(x, dict):
        return {k: moved(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return type(x)(moved(v) for v in x)
    return x


def mentions(text):
    """True when the text (usually a link) holds one of our addresses."""
    return any(h in text for h in HOSTS)


def is_ours(host):
    """True for one of our hosts or a subdomain of it."""
    return any(host == h or host.endswith("." + h) for h in HOSTS)
