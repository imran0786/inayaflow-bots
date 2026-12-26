"""Our own contact form's notice mail: a PERSON wrote it (25 Dec 2026, board row 1003).

The form on inayaflow.ai/contact sends "New contact message (<category>) from <their address>" to contact@ from our own sender, with
Reply-To = the person. The mail router filed every mail from our own domain as NEWSLETTER_PROMO, so a real message was never shown or
answered. Shared by the mail router and the action tracker (scripts/reports). No network, prints nothing.
"""
import re
from email.utils import parseaddr

OURS = ("inayaflow.ai", "viralrocket.ai")
SUBJECT_RE = re.compile(r"^\s*new contact message\b", re.I)
# 26 Dec 2026 (board row 1013): the app mails contact@ when the TikHub balance is low or the day's spending is unusual. Those notices come
# from our own sender too and must be seen: the paid reader stopped on 25 Dec and nobody was told.
ALERT_RE = re.compile(r"^\s*tikhub alert\b", re.I)
ALERT_REASON = "our own alert: TikHub balance or spending"      # the reason column of mail_router_log.md; the 07:30 report shows these rows
ADDR_RE = re.compile(r"[^\s@<>()\",;:]+@[^\s@<>()\",;:]+\.[a-z0-9-]{2,}", re.I)
REASON = "our contact form: a person wrote"      # the reason column of mail_router_log.md; the 07:30 report counts by it


def ours(addr):
    d = addr.rsplit("@", 1)[-1].lower().strip(" >")
    return any(d == o or d.endswith("." + o) for o in OURS)


def own_alert(frm, subject):
    """True for a TikHub alert mail our own app sent."""
    return ours(parseaddr(frm or "")[1]) and bool(ALERT_RE.match(subject or ""))


def form_sender(frm, subject, reply_to=""):
    """None = not a mail of our contact form. Else the address of the person who wrote ("" when none can be read)."""
    if not ours(parseaddr(frm or "")[1]) or not SUBJECT_RE.match(subject or ""):
        return None
    for a in [parseaddr(reply_to or "")[1]] + ADDR_RE.findall((subject or "").rpartition(" from ")[2]):
        if ADDR_RE.fullmatch(a or "") and not ours(a):
            return a.lower()
    return ""
