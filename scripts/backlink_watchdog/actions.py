"""BACKLINK ACTIONS (13 Dec 2026): listing / badge mails -> tracked actions, shared by the email replier and the backlink watchdog.

Imran, 13 Dec 2026 ~17:05 UK: "now we received the emails from the badges platforms, who will reply them and who will follow up
with it, the email replier needs to either get connected with the backlink helper or the helper who is checking the backlinks
where is the backlinks watchdog, they need to be connected with one another".

The file ops/backlink_actions.md lives ONLY in the PRIVATE repo (imran0786/genie, branch ops-directory-logs). One row per mail:
  | date (UTC) | site | kind | what they ask / say | message-id | status | proof / note |
  kind   ACTION_NEEDED (they ask us to do something: resubmit, add a badge or link, press "check now", finish the profile...)
         BOUNCE        (15 Dec: our chase mail to this site was not delivered; OPEN = the watchdog never mails it again, Chrome job instead)
         STATUS_DONE   (they say it is live / fixed / dofollow now)
  status OPEN (robots work it) | DONE (the watchdog saw the followed link) | anything else typed by hand (e.g. CLOSED): left alone.
Writers: the email replier APPENDS rows (never edits); the watchdog only changes OPEN rows. Both write through merge() on a FRESH
copy of the branch (CLI below), so the two robots never hit a git conflict.
Classification is plain rules (no AI, $0), sentence by sentence: a sentence with money words (paid publish, fast track, premium...)
never makes an action (those mails stay drafts for Imran as before); e-mail confirm / sign-in / code sentences belong to the
directory-verify robot and are ignored here. Nothing in this file holds an address, a name or real mail text.
"""
import hashlib, json, re, sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from watchdog import reg_domain, is_own, parse_live_links, MONEY_RE  # noqa: E402  (same domain rules as the watchdog)

ACTION, DONE_KIND, INFO = "ACTION_NEEDED", "STATUS_DONE", "INFO"
KINDS = (ACTION, DONE_KIND)
BOUNCE = "BOUNCE"                 # 15 Dec: a chase mail to this site came back; the watchdog stops mailing it (Chrome job: contact form)
ROW_KINDS = KINDS + (BOUNCE,)
OPEN, DONE = "OPEN", "DONE"
DIRECTOR_DAYS = 3                 # an OPEN row older than this goes to "needs Director" in the daily section
ASK_WORDS = 20
HEADER = ("# Backlink actions (from listing / badge mails)\n\n"
          "Written by the email replier (new rows) and the backlink watchdog (OPEN -> DONE with proof). Type any other status by hand "
          "(e.g. CLOSED) to stop the robots working a row.\n\n"
          "| date (UTC) | site | kind | what they ask / say | message-id | status | proof / note |\n|---|---|---|---|---|---|---|\n")

OBJ = r"(?:badge|back-?link|link|listing|submission|profile|product|tool|logo|screenshot|website|site|domain|dashboard|page|embed|widget|launch)"
ACTION_RES = [re.compile(p, re.I) for p in (
    r"\bre-?submit", r"\bsubmit\b.{0,30}\bagain\b",
    r"\b(?:add|place|put|insert|embed|display|show)\b.{0,40}\b(?:badge|back-?link|widget|embed code|link (?:to|back to) (?:us|our))",
    r"\blink back\b", r"\breciprocal\b", r"\b(?:press|click|hit|tap)\b.{0,40}\b(?:check|verify|re-?check|re-?scan|validate)\b",
    r"\bcheck now\b", r"\bverify (?:the |your |our )?(?:badge|back-?link|link|listing|website|site|domain|ownership)",
    r"\b(?:finish|complete|fill (?:in|out)|update)\b.{0,25}\b(?:profile|listing|submission|details|form|page)\b",
    r"\bmissing (?:information|details|fields?|logo|screenshots?|description)", r"\bchanges (?:are )?requested\b",
    r"\b(?:needs?|requires?)\b.{0,20}\b(?:changes|edits|a back-?link|our badge|a badge|a link)",
    r"\bupload\b.{0,20}\b(?:logo|screenshot|image|icon)", r"\baction (?:is )?(?:required|needed)\b",
    r"\bplease (?:add|update|upload|provide|complete|fix|resubmit|re-submit|verify|edit|change)\b")]
DONE_RES = [re.compile(p, re.I) for p in (
    r"\b(?:is|are|has been|have been|was|were|got)\s+(?:now\s+|successfully\s+)?(?:live|approved|published|listed|verified|fixed|"
    r"updated|switched|changed|added|featured|accepted)\b",
    r"\bnow (?:live|do-?follow|followed|listed|online|published)\b", r"\b(?:switched|changed|updated|set|made)\b.{0,30}\bdo-?follow\b",
    r"\b(?:went|gone|go(?:es)?) live\b", r"\bfinished\b", r"\ball (?:set|done)\b", r"\bcongratulations\b", r"\bcongrats\b")]
# not ours to act on (directory-verify robot), or not a done-statement (future / pending / conditional)
VERIFY_MAIL_RE = re.compile(r"(?:confirm|verify|verification).{0,20}e-?mail|e-?mail.{0,20}(?:confirm|verif)|verification code|one-?time (?:code|password)|"
                            r"magic link|sign-?in link|log-?in link|reset (?:your )?password|activate your account|\botp\b", re.I)
NOT_YET_RE = re.compile(r"\bwill\b|\bonce\b|\bafter\b|\bwhen\b|\buntil\b|\bpending\b|\bin review\b|\bunder review\b|\bqueue\b|\bif\b|"
                        r"\bnot (?:yet )?(?:live|approved|published|listed|verified)\b|\bisn'?t\b|\bnot\b.{0,15}\bdo-?follow", re.I)
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
FREE_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "me.com",
             "proton.me", "protonmail.com", "aol.com", "gmx.com", "zoho.com", "yandex.com", "mail.com"}
OURS = ("inayaflow.ai", "viralrocket.ai")


# ---------- which mails count ----------
def watch_domains(watchlist, live_text):
    """Registered domains of every watched listing (curated watch list + link checker), own platforms left out."""
    out = set()
    for e in (watchlist or {}).get("entries", []) if isinstance(watchlist, dict) else []:
        if isinstance(e, dict):
            for v in (e.get("domain"), e.get("listing_url")):
                dm = reg_domain(v or "")
                if dm:
                    out.add(dm)
    for r in parse_live_links(live_text or ""):
        dm = reg_domain(r["url"] if r["url"].startswith("http") else r["site"])
        if dm:
            out.add(dm)
    return {x for x in out if x not in OURS and not is_own(x)}


def pick_site(sender_domain, text, watch):
    """The listing site a mail is about: the sender's domain; only for a free-mail sender (gmail...) a watched domain linked in it."""
    sd = reg_domain(sender_domain or "")
    if sd in watch or sd not in FREE_MAIL:
        return sd
    for u in URL_RE.findall(text or ""):
        dm = reg_domain(u)
        if dm in watch:
            return dm
    return sd


# ---------- classification (pure, no AI) ----------
def sentences(subject, text):
    parts = [subject or ""] + re.split(r"(?<=[.!?])\s+|\n+", text or "")
    return [re.sub(r"\s+", " ", p).strip() for p in parts if p and p.strip()]


def clean_ask(s):
    s = URL_RE.sub("", s)
    s = EMAIL_RE.sub("", s)
    s = re.sub(r"\s+", " ", s.replace("|", "/")).strip(" -:;,")
    w = s.split()
    return " ".join(w[:ASK_WORDS]) + (" ..." if len(w) > ASK_WORDS else "")


def classify(subject, text):
    """-> (kind, ask). kind: ACTION_NEEDED (some sentence asks us to do something free), STATUS_DONE (some sentence says it is
    live / fixed / dofollow now, and none asks anything), else INFO. ask = that sentence, <= 20 words, no links or addresses."""
    action = done = ""
    for s in sentences(subject, text):
        if MONEY_RE.search(s) or VERIFY_MAIL_RE.search(s):
            continue                                       # paid offers stay drafts for Imran; e-mail confirms are the verify robot's
        if not action and any(p.search(s) for p in ACTION_RES):
            action = s
        if not done and not NOT_YET_RE.search(s) and any(p.search(s) for p in DONE_RES) and re.search(OBJ + r"|\blive\b|do-?follow", s, re.I):
            done = s
    if action:
        return ACTION, clean_ask(action)
    if done:
        return DONE_KIND, clean_ask(done)
    return INFO, ""


def site_link(text, site):
    """First link in the mail that points at the site itself (its dashboard / listing): shown to the Director."""
    for u in URL_RE.findall(text or ""):
        auth = re.sub(r"^https?://", "", u).split("/", 1)[0]
        if "\\" in u or "@" in auth:
            continue                                   # QA 13 Dec: no backslash tricks, no user@host links
        if reg_domain(u) == site:
            u = u.rstrip(".,;:")
            return u if len(u) <= 150 else u[:150]
    return ""


# ---------- the file ----------
def cell(s, n=200):
    s = re.sub(r"\s+", " ", str(s or "")).replace("|", "/").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def row_key(r):
    """Built from the SAME normalised values the file stores (cell()), so a key survives the write -> read round trip
    (QA 13 Dec: a long or |-containing Message-ID was added again every run)."""
    mid = cell(r.get("mid"))
    if mid:
        return mid.lower()
    return "noid:%s:%s:%s" % (cell(r.get("date"))[:10], cell(r.get("site")), hashlib.sha1(cell(r.get("ask")).encode()).hexdigest()[:10])


def parse_rows(text):
    rows = []
    for line in (text or "").splitlines():
        if not line.startswith("|"):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) < 6 or c[0].startswith("date") or set(c[0]) <= {"-"}:
            continue
        rows.append({"date": c[0], "site": c[1], "kind": c[2], "ask": c[3], "mid": c[4], "status": c[5],
                     "note": c[6] if len(c) > 6 else ""})
    return rows


def render(rows):
    return HEADER + "".join("| %s |\n" % " | ".join(cell(r.get(k, "")) for k in ("date", "site", "kind", "ask", "mid", "status", "note"))
                            for r in rows)


def merge(text, new_rows=(), updates=None):
    """-> file text. New rows are added once (key = message-id); updates {key: {status, note}} change OPEN rows only
    (a status typed by hand is never overwritten). Order of existing rows is kept."""
    rows = parse_rows(text)
    have = {row_key(r) for r in rows}
    for r in new_rows or ():
        k = row_key(r)
        if k not in have and r.get("kind") in ROW_KINDS:
            have.add(k)
            rows.append(dict(r, status=r.get("status") or OPEN))
    for r in rows:
        u = (updates or {}).get(row_key(r))
        if u and r.get("status", "").upper() == OPEN:
            r.update({k: v for k, v in u.items() if k in ("status", "note")})
    return render(rows)


def open_rows(rows):
    return [r for r in rows if r.get("status", "").upper() == OPEN and r.get("kind") in KINDS]


# ---------- the watchdog's side (pure) ----------
NOT_FOLLOWED_KNOWN = ("NOFOLLOW", "UNSURE", "NOT_FOUND")    # an ACTION row auto-closes only from one of these baselines
RANK = {"FOLLOWED": 0, "NOFOLLOW": 1, "UNSURE": 2, "NOT_FOUND": 3, "NO_URL": 4}
HUMAN = {"FOLLOWED": "followed link", "NOFOLLOW": "link is not followed", "UNSURE": "page loads but no direct link (browser check)",
         "NOT_FOUND": "listing page not found", "NO_URL": "no listing page known yet", "NONE": "site not on the watch list"}


def best(entries, obs, key_fn, last_known=False):
    """Best observation over a site's listings -> (state, obs, entry). Today (last_known=False): a bot wall / no answer is
    NOT_CHECKED and never proves a fix. Baseline (last_known=True): a carried observation counts with its LAST KNOWN state
    (QA 13 Dec: a saved FOLLOWED + could_not_check must stay FOLLOWED, or the next followed day would close the row)."""
    top = ("NONE", {}, {})
    for e in entries:
        o = obs.get(key_fn(e)) or {}
        st = o.get("state", "NO_URL")
        if o.get("could_not_check") and not last_known:
            st = "NOT_CHECKED"
        if top[0] == "NONE" or RANK.get(st, 9) < RANK.get(top[0], 9):
            top = (st, o, e)
    return top


def day(s):
    import datetime
    try:
        return datetime.date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def review(rows, entries, obs, prev_obs, mem, today, key_fn):
    """Works every OPEN row against today's checks. -> dict(updates, chrome, director, mem, stats, table).
    STATUS_DONE: DONE as soon as today's check (not a bot wall) shows a followed link.
    ACTION_NEEDED: DONE when the listing TURNS followed (it was not followed when the watchdog first saw the ask); if it was already
    followed, the robot cannot tell whether the ask was done: it stays OPEN for the Director (set DONE by hand)."""
    by_dom = {}
    for e in entries:
        by_dom.setdefault(e["domain"], []).append(e)
    t_iso = today.isoformat()
    updates, chrome_a, chrome_d, director, table, newmem = {}, [], [], [], [], {}
    stats = {"open": 0, "action": 0, "said_done": 0, "done_now": 0, "director": 0}
    for r in open_rows(rows):
        k, site = row_key(r), r.get("site", "")
        es = by_dom.get(site, [])
        st, o, e = best(es, obs, key_fn)
        pst = best(es, prev_obs, key_fn, last_known=True)[0] if es else "NONE"
        m = dict(mem.get(k) or {"first_seen": t_iso, "baseline": pst})
        newmem[k] = m
        if st == "FOLLOWED" and (r["kind"] == DONE_KIND or m.get("baseline") in NOT_FOLLOWED_KNOWN):
            proof = "DONE %s: followed link on %s (to %s), checked by the watchdog" % (t_iso, e.get("listing_url") or site, o.get("target") or "/")
            updates[k] = {"status": DONE, "note": proof}
            stats["done_now"] += 1
            table.append([r["date"], site, r["kind"], r["ask"], "DONE (proof: %s)" % proof[5:]])
            continue
        stats["open"] += 1
        stats["action" if r["kind"] == ACTION else "said_done"] += 1
        if st == "FOLLOWED":
            check = ("listing was already followed before the ask" if m.get("baseline") == "FOLLOWED" else
                     "listing state before the ask is unknown (%s)" % m.get("baseline")) + ": do it, then set the row DONE by hand"
        elif st == "NOT_CHECKED":
            check = "bot wall / no answer today, last state: %s" % HUMAN.get(o.get("state"), o.get("state", "?"))
        else:
            check = HUMAN.get(st, st.lower())
            if st == "NONE":
                check += " (add its listing URL to ops/backlink_watchlist.json)"
        where = re.sub(r"^link: ", "", r.get("note") or "") if (r.get("note") or "").startswith("link: ") else ""
        where = where or (e.get("dashboard") or e.get("listing_url") or "https://" + site)
        age = (today - (day(r["date"]) or today)).days
        if r["kind"] == ACTION:
            chrome_a.append([site, "MAIL ASK %s" % r["date"][:10], "%s | our check: %s" % (r["ask"], check), where])
        else:
            chrome_d.append([site, "THEY SAY DONE %s" % r["date"][:10], "they say: %s | our check: %s" % (r["ask"], check), where])
        table.append([r["date"], site, r["kind"], r["ask"], "OPEN %d days; %s" % (age, check)])
        if age > DIRECTOR_DAYS:
            stats["director"] += 1
            director.append("%s: %s \"%s\" open %d days (%s)" % (site, "asks" if r["kind"] == ACTION else "says done", r["ask"], age, check))
    return {"updates": updates, "chrome": chrome_a + chrome_d, "director": director, "mem": newmem, "stats": stats, "table": table,
            "sites": {r.get("site", "") for r in open_rows(rows) if row_key(r) not in updates}}


# ---------- CLI (used by both workflows on a FRESH checkout of ops-directory-logs) ----------
def _cli(argv):
    """python actions.py merge <ops/backlink_actions.md> [--new rows.json] [--updates updates.json]. Prints counts only."""
    if len(argv) < 2 or argv[0] != "merge":
        print("usage: actions.py merge <file> [--new rows.json] [--updates updates.json]")
        return 2
    path, new, upd = argv[1], [], {}
    if "--new" in argv:
        try:
            new = json.load(open(argv[argv.index("--new") + 1], encoding="utf-8"))
        except Exception:
            new = []
    if "--updates" in argv:
        try:
            upd = json.load(open(argv[argv.index("--updates") + 1], encoding="utf-8"))
        except Exception:
            upd = {}
    try:
        old = open(path, encoding="utf-8").read()
    except OSError:
        old = ""
    out = merge(old, new, upd)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(out)
    print("backlink actions: rows=%d new_in=%d updates_in=%d" % (len(parse_rows(out)), len(new or []), len(upd or {})))
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
