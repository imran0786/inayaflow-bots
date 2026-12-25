"""Our own contact form's notice mail: a PERSON wrote it (25 Dec 2026, board row 1003).

The form on inayaflow.ai/contact sends "New contact message (<category>) from <their address>" to contact@ from our own sender, with
Reply-To = the person. The mail router filed every mail from our own domain as NEWSLETTER_PROMO, so a real message was never shown or
answered. Shared by the mail router and the action tracker (scripts/reports). No network, prints nothing.
"""
import re
from email.utils import parseaddr

OURS = ("inayaflow.ai", "viralrocket.ai")
SUBJECT_RE = re.compile(r"^\s*new contact message\b", re.I)
ADDR_RE = re.compile(r"[^\s@<>()\",;:]+@[^\s@<>()\",;:]+\.[a-z0-9-]{2,}", re.I)
REASON = "our contact form: a person wrote"      # the reason column of mail_router_log.md; the 07:30 report counts by it


def ours(addr):
    d = addr.rsplit("@", 1)[-1].lower().strip(" >")
    return any(d == o or d.endswith("." + o) for o in OURS)


def form_sender(frm, subject, reply_to=""):
    """None = not a mail of our contact form. Else the address of the person who wrote ("" when none can be read)."""
    if not ours(parseaddr(frm or "")[1]) or not SUBJECT_RE.match(subject or ""):
        return None
    for a in [parseaddr(reply_to or "")[1]] + ADDR_RE.findall((subject or "").rpartition(" from ")[2]):
        if ADDR_RE.fullmatch(a or "") and not ours(a):
            return a.lower()
    return ""
