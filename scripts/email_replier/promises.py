"""PROMISES + SENT LEDGER for every mail contact@ sends (18 Dec 2026, board row 720).

Imran 18 Dec ~01:00 UK: "... it emailed him and then said 'We are going to get back to you.' Did it give us a follow up?
No. What is the SOP for that? ... Did anyone do a proper scrutiny audit of the emails that it is sending?"

What this module does (pure functions, unit-tested in test_promises.py; no network, no IMAP):
  1. sent_ledger(sent, ...)  -> rows of EVERY mail in our Sent folder (robot replies, outbox mails, Director mails), newest first.
     Our own text only. Written by the replier to the PRIVATE ops-email-logs branch (ops/sent_ledger.json + ops/sent_ledger.md),
     so an audit never again depends on reading the mailbox by hand.
  2. find_promises(text)     -> every sentence in OUR mail where we promised something ("we will check", "come back to you", "our
     team will ...", "we will send ..."), with its kind and owner.
  3. promise_rows(...)       -> one row per promise: who, what, owner, due = sent + PROMISE_DAYS (2 days), status:
       OPEN        not due yet
       DUE         past due, nothing of ours went to that address / thread since  -> pipeline row + Director's list
       FOLLOWED_UP a later mail of ours went to the same address or thread
       PROVED      a check_listing promise whose listing the link checker sees LIVE (the robot may send ONE fixed follow-up)
       DONE        closed by hand (ops/promises_done.md line with the promise id)
  4. followup_text(kind)     -> the ONLY automatic follow-up text, and only for check_listing promises with proof that the listing is
     LIVE (live_links). Every other DUE promise needs a person's deliverable (an article, a badge, a claim), so the robot does not mail
     an empty "still working on it": it raises the promise to the Director / pipeline instead (CORE_RULES §5: one telling is enough).
"""
import datetime as dt
import hashlib
import re

PROMISE_DAYS = 2
LEDGER_DAYS = 21
MAX_TEXT = 1200

# (kind, owner, regex). Order matters: the first kind that matches a sentence wins.
KINDS = [
    ("write_article", "Director -> Imran (article)",
     re.compile(r"\b(?:we|our team)\b[^.?!\n]{0,40}\b(?:will|'ll|shall)\b[^.?!\n]{0,60}\b(?:article|piece|column|draft|guest post|summary|write)\b"
                r"|\bread the guidelines\b|\bwith the draft\b", re.I)),
    ("check_listing", "Director (Chrome backlinks run)",
     re.compile(r"\b(?:we|our team)\b[^.?!\n]{0,40}\b(?:will|'ll)\b[^.?!\n]{0,30}\b(?:check|look at|review|confirm)\b[^.?!\n]{0,60}"
                r"\b(?:listing|details|entry|page|profile|submission|link|records)\b", re.I)),
    ("do_step", "Director (Chrome backlinks run)",
     re.compile(r"\b(?:we|our team)\b[^.?!\n]{0,40}\b(?:will|'ll)\b[^.?!\n]{0,40}\b(?:claim|verify|add|place|put|resubmit|submit|"
                r"complete|finish|fix|update|do it|do that|take care)\b", re.I)),
    ("send_item", "Director",
     re.compile(r"\b(?:we|our team)\b[^.?!\n]{0,40}\b(?:will|'ll)\b[^.?!\n]{0,20}\b(?:send|share|forward|provide)\b", re.I)),
    ("come_back", "Director",
     re.compile(r"\b(?:come|get) back to you\b|\bbe in touch\b|\blet you know\b|\breply (?:to this thread|again)\b|"
                r"\bwe will (?:reply|answer|respond)\b", re.I)),
]
# a promise is only a promise when it is about US doing something later; these are not ("let us know", "if you ...", questions)
NOT_PROMISE_RE = re.compile(r"^\s*(?:if|when|once|should)\b|\blet us know\b|\?\s*$", re.I)
SENT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def norm_addr(a):
    return (a or "").strip().lower()


def sentences(text):
    """Our text without the signature block and quoted lines, split into sentences."""
    out = []
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith(">"):
            break                                   # quoted original below our text
        if re.match(r"^On .{5,120} wrote:$", s) or re.match(r"^-{2,}\s*Original Message", s, re.I) or s.startswith("From: "):
            break
        out.append(line)
    body = "\n".join(out)
    return [s.strip() for s in SENT_RE.split(body) if s and s.strip()]


def find_promises(text):
    """-> [(kind, owner, sentence)] for every sentence of OUR text that promises something. Pure."""
    found = []
    for s in sentences(text):
        if NOT_PROMISE_RE.search(s):
            continue
        for kind, owner, rx in KINDS:
            if rx.search(s):
                found.append((kind, owner, s[:300]))
                break
    return found


def promise_id(mid, i):
    return hashlib.sha1(("%s|%d" % (mid or "", i)).encode("utf-8")).hexdigest()[:10]


def _day(ts):
    return dt.datetime.fromtimestamp(ts or 0, dt.timezone.utc).strftime("%Y-%m-%d")


def thread_of(mid, s):
    return ({mid} if mid else set()) | set(s.get("parents") or set())


def followed_up(mid, s, sent):
    """True when a LATER mail of ours went to the same address, or sits in the same thread."""
    ts = s.get("ts") or 0.0
    to = set(s.get("to_addrs") or set())
    th = thread_of(mid, s)
    for oid, o in (sent or {}).items():
        if oid == mid or (o.get("ts") or 0.0) <= ts:
            continue
        if to & set(o.get("to_addrs") or set()) or (th & thread_of(oid, o)):
            return True
    return False


FREE_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "me.com", "aol.com",
             "proton.me", "protonmail.com", "gmx.com", "zoho.com", "yandex.com", "mail.com"}


def promise_rows(sent, now_ts, done_ids=(), live_domains=(), days=LEDGER_DAYS, reg=None, followed_ids=()):
    """One row per promise in our sent mail of the last `days` days. `sent` = {message_id: {text, ts, to_addrs, to_dom, subject,
    parents}} (the replier's load_sent). `done_ids` = promise ids closed by hand. `live_domains` = registered domains whose listing the
    link checker shows LIVE: a set, or {domain: last checked "YYYY-MM-DD"} (Fable 18 Dec: the check must be on or after the promise day).
    `followed_ids` = promise ids the robot already followed up (persisted on the private branch: never a second follow-up even when the
    Sent-folder copy of the first one is missing). Newest first."""
    followed_ids = set(followed_ids or ())
    reg = reg or (lambda d: d)
    done_ids = set(done_ids or ())
    live = live_domains if isinstance(live_domains, dict) else set(live_domains or ())
    rows = []
    for mid, s in (sent or {}).items():
        ts = s.get("ts") or 0.0
        if now_ts - ts > days * 86400:
            continue
        for i, (kind, owner, sentence) in enumerate(find_promises(s.get("text") or "")):
            pid = promise_id(mid, i)
            due_ts = ts + PROMISE_DAYS * 86400
            dom = reg(s.get("to_dom") or "")
            checked = live.get(dom, "") if isinstance(live, dict) else ("9999" if dom in live else "")
            if pid in done_ids:
                status = "DONE"
            elif pid in followed_ids or followed_up(mid, s, sent):
                status = "FOLLOWED_UP"
            elif (kind == "check_listing" and now_ts >= due_ts and dom and dom not in FREE_MAIL and checked
                  and checked >= _day(ts) and len(s.get("to_addrs") or ()) == 1):
                status = "PROVED"                   # due, ONE recipient at the listing's own domain, the link checker saw it live since
            elif now_ts >= due_ts:
                status = "DUE"
            else:
                status = "OPEN"
            rows.append({"id": pid, "sent": _day(ts), "due": _day(due_ts), "to_dom": dom,
                         "to": sorted(s.get("to_addrs") or [])[:3], "subject": (s.get("subject") or "")[:120],
                         "kind": kind, "owner": owner, "promise": sentence, "status": status, "message_id": mid, "ts": ts})
    rows.sort(key=lambda r: -r["ts"])
    return rows


def ledger_rows(sent, now_ts, days=LEDGER_DAYS, reg=None):
    """Every mail of ours of the last `days` days (newest first): our text only, cut to MAX_TEXT characters."""
    reg = reg or (lambda d: d)
    rows = []
    for mid, s in (sent or {}).items():
        ts = s.get("ts") or 0.0
        if now_ts - ts > days * 86400:
            continue
        rows.append({"date": dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%d %H:%M"), "to_dom": reg(s.get("to_dom") or ""),
                     "to": sorted(s.get("to_addrs") or [])[:3], "subject": (s.get("subject") or "")[:150], "is_reply": bool(s.get("is_reply")),
                     "text": "\n".join(sentences(s.get("text") or ""))[:MAX_TEXT], "message_id": mid,
                     "promises": len(find_promises(s.get("text") or "")), "ts": ts})
    rows.sort(key=lambda r: -r["ts"])
    return rows


def _cell(s, n=200):
    return re.sub(r"\s+", " ", str(s or "")).replace("|", "/")[:n]


def promises_md(rows, now_str):
    """The private list the Director and the pipeline routine read (ops-email-logs ops/promises_open.md). DUE first."""
    order = {"DUE": 0, "PROVED": 1, "OPEN": 2, "FOLLOWED_UP": 3, "DONE": 4}
    rows = sorted(rows, key=lambda r: (order.get(r["status"], 9), -r["ts"]))
    n = {k: sum(1 for r in rows if r["status"] == k) for k in order}
    out = ["# Promises in our sent mail (last %d days)\n" % LEDGER_DAYS,
           "Updated %s (UTC day) by the email replier. Every sentence where we promised something is a row; due = sent + %d days. "
           "DUE = nothing of ours went to that address or thread since: the Director (or the pipeline routine) must deliver it or "
           "answer honestly. Close a row by hand: add a line `<id> DONE <what was done>` to ops/promises_done.md on this branch.\n"
           % (now_str, PROMISE_DAYS),
           "Counts: DUE %d, PROVED %d, OPEN %d, FOLLOWED_UP %d, DONE %d.\n" % (n["DUE"], n["PROVED"], n["OPEN"], n["FOLLOWED_UP"], n["DONE"]),
           "| id | status | sent | due | to | subject | kind | owner | our promise |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (r["id"], r["status"], r["sent"], r["due"], _cell(r["to_dom"], 60),
                                                                      _cell(r["subject"], 90), r["kind"], r["owner"], _cell(r["promise"], 220)))
    return "\n".join(out) + "\n"


def ledger_md(rows, now_str):
    out = ["# Every mail we sent from contact@ (last %d days, from the Sent folder)\n" % LEDGER_DAYS,
           "Updated %s (UTC day) by the email replier. Our own text only (signature and quotes cut). %d mails.\n" % (now_str, len(rows)),
           "| date (UTC) | to | reply? | subject | promises | our text |", "|---|---|---|---|---|---|"]
    for r in rows:
        out.append("| %s | %s | %s | %s | %d | %s |" % (r["date"], _cell(r["to_dom"], 60), "yes" if r["is_reply"] else "no",
                                                        _cell(r["subject"], 90), r["promises"], _cell(r["text"], 600)))
    return "\n".join(out) + "\n"


def done_ids_from(text):
    """ops/promises_done.md lines: `<id> DONE <note>` -> {id}."""
    return {m.group(1) for m in re.finditer(r"(?m)^\s*([0-9a-f]{10})\s+DONE\b", text or "")}


FOLLOWUP_LISTING = ("Hello,\n\nA short follow-up: we checked the listing on our side and it is live. "
                    "Thank you again for adding ViralRocket.")


def followup_text(row):
    """The ONLY automatic follow-up text: a PROVED row (check_listing promise, listing seen LIVE by the link checker, nothing of ours
    sent since). Every other row -> None (a person must deliver; the row goes to the Director / pipeline)."""
    if row.get("status") == "PROVED" and row.get("kind") == "check_listing":
        return FOLLOWUP_LISTING
    return None
