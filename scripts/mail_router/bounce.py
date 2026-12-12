"""Delivery-failure (bounce) notices: detect them and read the failed recipient + reason. No network, stdlib only.

12 Dec 2026: bounces from mailer-daemon@bounces.jellyfish.systems were filed AUTO_ACK by the replier and dropped.
Used by the mail router (bucket BOUNCE, listed in the audit's FOR IMRAN table) and the email replier (ops/for_imran.md).
"""
import re
from email.utils import parseaddr

BOUNCE_LOCAL_RE = re.compile(r"^(mailer-?daemon|postmaster)$", re.I)
BOUNCE_NAME_RE = re.compile(r"mail delivery (subsystem|system)", re.I)
BOUNCE_SUBJ_RE = re.compile(r"^\s*(undeliver(ed|able)\b|delivery status notification \(failure\)|mail delivery (failed|failure)|"
                            r"returned mail\b|failure notice\b|delivery failure\b|message not delivered|delivery has failed|"
                            r"undelivered mail returned)", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SKIP_LOCAL_RE = re.compile(r"^(mailer-?daemon|postmaster|no-?reply|bounces?)\b", re.I)
REASON_RES = (
    re.compile(r"Diagnostic-Code:\s*(?:smtp;\s*)?([^\r\n]+)", re.I),
    re.compile(r"\b([45]\d\d[ -][45]\.\d{1,3}\.\d{1,3}\b[^\r\n]*)"),
    re.compile(r"\b([45]\.\d{1,3}\.\d{1,3}\b[^\r\n]*)"),
    re.compile(r"((?:user|mailbox|recipient|address|domain|host)[^\r\n.]{0,40}(?:unknown|not found|does not exist|doesn'?t exist|"
               r"unavailable|full|disabled|rejected|couldn'?t be found)[^\r\n]*)", re.I),
)


def is_bounce(frm, subject=""):
    """True for a delivery-failure notice: sender mailer-daemon/postmaster, 'Mail Delivery Subsystem', or a bounce subject."""
    name, addr = parseaddr(frm or "")
    local = addr.split("@", 1)[0] if "@" in addr else addr
    return bool(BOUNCE_LOCAL_RE.match(local or "") or BOUNCE_NAME_RE.search(name or "") or BOUNCE_SUBJ_RE.match(subject or ""))


def dsn_text(msg):
    """Body text plus the machine-readable delivery-status part (Final-Recipient, Diagnostic-Code), when there is one."""
    out = []
    try:
        parts = list(msg.walk())
    except Exception:
        return ""
    for part in parts:
        try:                                   # one odd part (bad charset, broken MIME) never stops the run
            ct = part.get_content_type()
            if ct == "message/delivery-status":
                out.append(part.as_string())
            elif ct == "text/plain" and not part.is_attachment():
                out.append(part.get_content())
        except Exception:
            continue
    return "\n".join(str(x) for x in out)


def _clean(s, n=100):
    return re.sub(r"\s+", " ", str(s or "")).replace("|", "/").strip(" :;-")[:n]


def bounce_details(text, own_domain="inayaflow.ai", sender_domain=""):
    """(recipient, reason) from a bounce body. Recipient '' when none is found; reason 'delivery failed' when none is found."""
    text = text or ""
    rcpt = ""
    m = re.search(r"(?:Final|Original)-Recipient:\s*(?:rfc822;\s*)?<?([^\s<>;]+@[^\s<>;]+)>?", text, re.I)
    if m:
        rcpt = m.group(1)
    if not rcpt:
        m = re.search(r"<([^\s<>]+@[^\s<>]+)>\s*:", text)                       # Postfix: <x@y.com>: host mx said: 550 ...
        if m:
            rcpt = m.group(1)
    if not rcpt:
        for a in EMAIL_RE.findall(text):
            local, dom = a.lower().rsplit("@", 1)
            if dom == own_domain or dom.endswith("." + own_domain) or SKIP_LOCAL_RE.match(local):
                continue
            if sender_domain and (dom == sender_domain or dom.endswith("." + sender_domain)):
                continue
            rcpt = a
            break
    reason = ""
    for rx in REASON_RES:
        m = rx.search(text)
        if m:
            reason = m.group(1)
            break
    return _clean(rcpt.lower(), 120), _clean(reason) or "delivery failed"
