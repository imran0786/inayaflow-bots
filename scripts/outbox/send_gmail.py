"""OUTBOX-GMAIL: sends the JSON files in ops-outbox outbox_gmail/pending/ through Gmail SMTP
(a Google app password), 20 per run. Sender address and password come from secrets only.
Public repo: stdout prints counts only (never recipients, subjects, bodies or the sender)."""
import json, os, re, smtplib, ssl, sys
from email.message import EmailMessage
from email.utils import make_msgid, formatdate, parseaddr
import common as c

MAX_SENDS = 20
ADDR = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$")
REPLY_TO = "contact@inayaflow.ai"


def validate(job, root):
    if not isinstance(job, dict) or not c.safe_id(job.get("id")):
        return "bad id"
    to = job.get("to")
    if not isinstance(to, list) or len(to) != 1 or not ADDR.match(parseaddr(to[0])[1] or to[0]):
        return "exactly one recipient"
    if not isinstance(job.get("subject"), str) or not job["subject"].strip() or "\n" in job["subject"]:
        return "bad subject"
    if not isinstance(job.get("body"), str) or not job["body"].strip():
        return "empty body"
    if os.path.exists(os.path.join(root, "outbox_gmail", "sent", job["id"] + ".json")):
        return "duplicate id (already sent)"
    return None


def main():
    user = os.environ.get("GMAIL_SENDER")
    pw = os.environ.get("GMAIL_APP_PASSWORD")
    if not user or not pw:
        print("outbox-gmail: not set up (no sender/app password) - nothing sent")
        return 0
    c.clone()
    root = c.WORK
    pend = os.path.join(root, "outbox_gmail", "pending")
    files = sorted(f for f in os.listdir(pend) if f.endswith(".json")) if os.path.isdir(pend) else []
    if not files:
        print("outbox-gmail: pending=0")
        return 0
    for d in ("sent", "failed"):
        os.makedirs(os.path.join(root, "outbox_gmail", d), exist_ok=True)
    sent = failed = 0
    for fn in files[:MAX_SENDS]:
        path = os.path.join(pend, fn)
        try:
            job = json.load(open(path, encoding="utf-8"))
        except Exception:
            job, bad = None, "invalid JSON"
        else:
            bad = validate(job, root)
        if bad:
            json.dump({"error": bad, "failed_at": c.stamp(), "job": job},
                      open(os.path.join(root, "outbox_gmail", "failed", fn), "w", encoding="utf-8"), indent=1)
            os.remove(path)
            failed += 1
            c.commit_push("outbox-gmail: failed")
            continue
        m = EmailMessage()
        m["From"] = "InayaFlow <%s>" % user
        m["To"] = job["to"][0]
        m["Reply-To"] = REPLY_TO
        m["Subject"] = job["subject"].strip()
        m["Date"] = formatdate(localtime=False)
        m["Message-ID"] = make_msgid(domain="inayaflow.ai")
        m["List-Unsubscribe"] = "<mailto:%s?subject=STOP>" % REPLY_TO
        m.set_content(job["body"])
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=60) as s:
                s.login(user, pw)
                s.send_message(m)
        except Exception as e:
            # Stop the whole run on a send error (Gmail limit or block): keep the file pending.
            print("outbox-gmail: STOPPED on %s after sent=%d" % (type(e).__name__, sent))
            break
        job.update({"sent_at": c.stamp()})
        json.dump(job, open(os.path.join(root, "outbox_gmail", "sent", fn), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        os.remove(path)
        sent += 1
        c.commit_push("outbox-gmail: sent")
    left = len([f for f in os.listdir(pend) if f.endswith(".json")]) if os.path.isdir(pend) else 0
    print("outbox-gmail: sent=%d failed=%d left=%d" % (sent, failed, left))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("outbox-gmail: ERROR %s" % type(e).__name__)
        sys.exit(0)
