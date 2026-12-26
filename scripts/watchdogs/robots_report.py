#!/usr/bin/env python3
"""DAILY ROBOTS REPORT EMAIL (13 Dec 2026, board row 607).

Imran 13 Dec ~00:05-00:10 UTC: "which other helpers have we set on auto so i can have its watchdog report on my email so i know it is
working / yes the guides watchdog who writes guides and upgrades on guides and tools too / it should come to my personal email".

ONE plain-English email a day (~07:30 UTC), one RED / AMBER / GREEN line per item:
  (a) guides yesterday (UTC day) from genie main commits: new guides (target 5), guide upgrades (6), buyer/tool page upgrades (2)
  (b) every robot workflow of this repo: did it run in the last 24 h, did it fail, and its OUTPUT where one can be counted
  (c) emails: messages from our own contact form, replies the robots sent yesterday, items waiting for Imran
  (d) backlinks: new outside FOLLOWED links found yesterday (target 5-10)
  (e) badges: followed / not followed / not listed (badge watchdog)
  (f) the jobs GitHub cannot see (claude.ai SEO routine, pipeline routine, the PC Chrome task): their evidence files
A robot that did not run, failed, or produced 0 where it must produce something = RED with the reason.

Delivery: a job file in the PRIVATE repo (imran0786/genie, branch ops-outbox, outbox/pending/robots-report-<date>.json); the outbox robot
sends it from contact@ via Namecheap. The recipient list lives ONLY in the private config file ops-reports ops/report_recipients.json
(key "daily_robots_report"). No address is written in this public repo, its tests or its logs. A copy of the report is saved on
ops-reports (ops/robots_report_latest.md + ops/history/robots_report_<date>.md). One email per UTC day (state + outbox id guard).

Public stdout: counts only. Local preview (never in CI): PRINT_REPORT=1 prints the rendered email (no address in it).
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "reports"))
sys.path.insert(0, os.path.join(HERE, "..", "keepalive"))
sys.path.insert(0, os.path.join(HERE, "..", "mail_router"))
import common as c          # noqa: E402
import keepalive as ka      # noqa: E402
import output_alarms as oa  # noqa: E402
from contact_form import ALERT_REASON, REASON as FORM_REASON  # noqa: E402

UTC = dt.timezone.utc
REPO = os.environ.get("GITHUB_REPOSITORY", "imran0786/inayaflow-bots")
SOCIAL_REPO = "imran0786/inayaflow-social"
GENIE_MAIN_DIR = os.environ.get("GENIE_MAIN_DIR", "/tmp/genie_main_report")
GENIE_MAIN_REF = os.environ.get("GENIE_MAIN_REF", "HEAD")
SOCIAL_DIR = os.environ.get("SOCIAL_DIR", "/tmp/social_report")
RECIPIENTS_FILE = "ops/report_recipients.json"
RECIPIENTS_KEY = "daily_robots_report"
STATE_FILE = "ops/robots_report_state.json"
LATEST_FILE = "ops/robots_report_latest.md"
OUTBOX_BRANCH = "ops-outbox"
OUTBOX_WORK = os.environ.get("ROBOTS_REPORT_OUTBOX_WORK", "/tmp/robots_report_outbox")
DRY = os.environ.get("DRY_RUN", "false").strip().lower() == "true"

TARGET_NEW, TARGET_UPG, TARGET_BUYER = 5, 6, 2
TARGET_BACKLINKS = (5, 10)

RED, AMBER, GREEN, OFF = "RED", "AMBER", "GREEN", "OFF"

# plain names for the robot files (anything missing here is shown by its file name)
LABELS = {
    "email-replier.yml": "Email replier (answers mail)",
    "mail-router.yml": "Mail router (sorts every mail)",
    "outbox.yml": "Outbox (sends our mail from contact@)",
    "reader.yml": "Reader (reads a mail on request)",
    "job-runner.yml": "Job runner (cloud helper jobs)",
    "directory-verify.yml": "Directory verify (confirm links, codes)",
    "inbox-digest.yml": "Inbox digest (list of new mail)",
    "backlink-batch.yml": "Backlink batch (outreach mails)",
    "hunter.yml": "Prospect hunter",
    "list-builder.yml": "List builder (Sonnet)",
    "list-builder-deepseek.yml": "List builder (DeepSeek)",
    "directory-agent.yml": "Directory agent (submissions)",
    "ops-report.yml": "Inbox + backlinks report (3-hourly)",
    "heartbeat.yml": "Heartbeat (restarts robots)",
    "funnel-daily.yml": "Daily funnel numbers",
    "link-checker.yml": "Link checker (are listings live)",
    "backlink-watchdog.yml": "Backlink watchdog",
    "platform-poster.yml": "Platform poster (WordPress, Blogger, Notion)",
    "dev-poster.yml": "DEV poster",
    "badge-watchdog.yml": "Badge watchdog (homepage badges)",
    "journalist-responder.yml": "Journalist responder (SOS answers)",
    "robots-report.yml": "This daily report",
    "journey-daily.yml": "Daily user journey report",
    "repair-robot.yml": "Repair robot (re-runs, re-starts, alarms)",
}
MISSING = "MISSING"      # the workflow file is not on main (404): RED
PAUSED_WHY = "paused on purpose 30 Nov (API credit), switched back on only with Imran's yes"


# ---------- small helpers ----------

def day_of(now):
    """The UTC day this report is about: yesterday."""
    return (now - dt.timedelta(days=1)).date()


def mark(status, text):
    return {"status": status, "text": text}


def parse_iso(s):
    try:
        return dt.datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)
    except Exception:
        return None


def first_date(text, pattern):
    m = re.search(pattern, text or "")
    if not m:
        return None
    try:
        return dt.date.fromisoformat(m.group(1))
    except Exception:
        return None


# ---------- (a) guides from genie main commits ----------

def parse_git_log(text):
    """`git log --no-merges --name-status --format=@@%ct|%s` -> [{"t": UTC datetime, "subject": str, "files": [(status, path)]}]."""
    out, cur = [], None
    for line in (text or "").splitlines():
        if line.startswith("@@"):
            t, _, subj = line[2:].partition("|")
            try:
                when = dt.datetime.fromtimestamp(int(t), UTC)
            except Exception:
                when = None
            cur = {"t": when, "subject": subj.strip(), "files": []}
            out.append(cur)
        elif cur is not None and line.strip():
            parts = line.split("\t")
            if len(parts) >= 2:
                cur["files"].append((parts[0][:1], parts[-1]))
    return out


GUIDE_RE = re.compile(r"^content/blog/[^/]+\.mdx$")
UPGRADE_SUBJ = re.compile(r"^SEO upgrades?\b", re.I)
NOT_TOOL_COPY = {"funnelBar", "guideBar", "nav", "footer"}     # copy files that are not a tool / buyer page
TOOL_SUBJ = re.compile(r"tool|buyer|alternative|analyze|pillar", re.I)


def tool_item(path):
    """Which buyer/tool page a file belongs to, or None. A tool page = app/tools/<slug>/, a lib/<name>Copy.ts copy file,
    lib/analyzePillar.ts, or an alternatives page (content/alternatives/<x>.json, app/alternatives/...)."""
    m = re.match(r"^app/tools/([^/]+)/", path)
    if m:
        return "tool:" + m.group(1)
    m = re.match(r"^lib/([A-Za-z0-9]+)Copy\.ts$", path)
    if m and m.group(1) not in NOT_TOOL_COPY:
        return "copy:" + m.group(1)
    if path == "lib/analyzePillar.ts":
        return "page:analyze"
    m = re.match(r"^content/alternatives/([^/]+)\.json$", path) or re.match(r"^app/alternatives/([^/]+)/", path)
    if m:
        return "alt:" + m.group(1)
    return None


def guide_counts(commits, day):
    """{"new": [...guide slugs], "upgrades": [...], "buyer": [...]} for commits on `day` (UTC). New guide = a content/blog/*.mdx ADDED.
    Upgrade = a content/blog/*.mdx changed in a commit whose subject starts "SEO upgrade(s)" (not one added the same day).
    Buyer/tool upgrade = a tool / copy / alternatives page changed in a commit whose subject talks about tools, buyer pages, alternatives
    or /analyze (robot code jobs "tool-pages-up", "buyer-pages", "Tool copy ...")."""
    new, upg, buyer = [], [], []
    for cm in commits:
        if cm["t"] is None or cm["t"].date() != day:
            continue
        for st, path in cm["files"]:
            if GUIDE_RE.match(path):
                slug = path.rsplit("/", 1)[-1][:-4]
                if st == "A" and slug not in new:
                    new.append(slug)
                elif st == "M" and UPGRADE_SUBJ.search(cm["subject"]) and slug not in upg:
                    upg.append(slug)
            item = tool_item(path)
            if item and st in ("A", "M") and TOOL_SUBJ.search(cm["subject"]) and item not in buyer:
                buyer.append(item)
    upg = [s for s in upg if s not in new]
    return {"new": new, "upgrades": upg, "buyer": buyer}


def target_line(label, got, target, what):
    st = GREEN if got >= target else RED
    return mark(st, "%s: %d of %d %s" % (label, got, target, what))


# ---------- (b) robots: runs in the last 24 h + output ----------

def runs_last_24h(runs, now):
    lim = now - dt.timedelta(hours=24)
    out = []
    for r in runs or []:
        t = parse_iso(str(r.get("created_at", "")).replace("Z", ""))
        if t and t >= lim and r.get("conclusion") not in ("skipped", "cancelled"):
            out.append(r)
    return out


def run_verdict(wf, runs, now, paused=()):
    """-> (status, reason, n_runs). PAUSED = OFF. 0 runs in 24 h = RED. Newest finished run failed = RED. Some failures = AMBER."""
    if wf in paused:
        return OFF, PAUSED_WHY, 0
    r24 = runs_last_24h(runs, now)
    if not r24:
        return RED, "did not run in the last 24 h", 0
    done = sorted([r for r in r24 if r.get("status") == "completed"], key=lambda r: r.get("created_at", ""))
    fails = [r for r in done if r.get("conclusion") not in ("success", None)]
    if done and done[-1].get("conclusion") not in ("success",):
        return RED, "newest run FAILED (%d of %d runs failed in 24 h)" % (len(fails), len(done)), len(r24)
    if fails:
        return AMBER, "%d of %d runs failed in 24 h, newest run ok" % (len(fails), len(done)), len(r24)
    n = "%d%s" % (len(r24), "+" if len(r24) >= 100 else "")
    return GREEN, "ran %s time%s, no failure" % (n, "" if len(r24) == 1 else "s"), len(r24)


def md_dated_rows(text, day, col=0, fmt="%Y-%m-%d"):
    key = day.strftime(fmt)
    return [r for r in c.md_rows(text) if len(r) > col and r[col].startswith(key)]


def outbox_files_on(files, day, field):
    """Outbox JSON files whose `field` (sent_at / failed_at, form 20261212T101010Z) is on `day` -> list of base names."""
    key = day.strftime("%Y%m%d")
    out = []
    for name, text in (files or {}).items():
        try:
            v = str(json.loads(text).get(field, ""))
        except Exception:
            continue
        if v.startswith(key):
            out.append(name.rsplit("/", 1)[-1])
    return out


def unread(name):
    """13 Dec (first real run): a file the robot could not read is AMBER "could not read", never RED."""
    return AMBER, "could not read %s" % name


def freshness(text, pattern, day, label, name):
    """A daily file must be dated `day` or later. -> (status, text). Unreadable / no date = AMBER; an OLD date = RED."""
    if text is None:
        return unread(name)
    file_date = first_date(text, pattern)
    if file_date is None:
        return AMBER, "%s: no date found in %s (format changed?)" % (label, name)
    if file_date >= day:
        return GREEN, "%s dated %s" % (label, file_date.isoformat())
    return RED, "%s is old (last %s)" % (label, file_date.isoformat())


def robot_outputs(inp, day, now):
    """{workflow: (status or None, text)}: the robot's real output. status None = information only (0 can be normal).
    An input that is None could not be read: AMBER "could not read", never RED and never a silent 0."""
    o = {}
    log = inp.get("replier_log")
    if log is None:
        o["email-replier.yml"] = unread("ops-email-logs ops/email_replier_log.md")
    else:
        rows = md_dated_rows(log, day)
        sent = [r for r in rows if len(r) > 3 and r[3].upper().startswith("SENT")]
        o["email-replier.yml"] = (None, "%d mails handled, %d replies sent" % (len(rows), len(sent)))
    if inp.get("router_log") is None:
        o["mail-router.yml"] = unread("ops-mail-router ops/mail_router_log.md")
    else:
        o["mail-router.yml"] = (None, "%d mails sorted" % len(md_dated_rows(inp["router_log"], day, fmt="%m-%d")))
    if inp.get("outbox_sent") is None:
        o["outbox.yml"] = unread("ops-outbox outbox/")
    else:
        s_ = outbox_files_on(inp.get("outbox_sent"), day, "sent_at")
        f = outbox_files_on(inp.get("outbox_failed"), day, "failed_at")
        o["outbox.yml"] = (RED if f else None, "%d mails sent, %d failed, %d waiting now" % (len(s_), len(f), inp.get("outbox_pending_n", 0)))
    o["inbox-digest.yml"] = freshness(inp.get("inbox_digest"), r"Updated (\d{4}-\d\d-\d\d)", day, "digest", "ops-inbox-digest ops/inbox_digest.md")
    o["link-checker.yml"] = freshness(inp.get("live_links"), r"last run (\d{4}-\d\d-\d\d)", day, "live links check", "ops-directory-logs ops/live_links.md")
    o["backlink-watchdog.yml"] = freshness(inp.get("watchdog_section"), r"watchdog (\d{4}-\d\d-\d\d)", day, "backlink report",
                                           "ops-directory-logs ops/backlink_watchdog_section.md")
    bj = inp.get("badge_json")
    o["badge-watchdog.yml"] = freshness(None if bj is None else _badge_date(bj), r"(\d{4}-\d\d-\d\d)", day, "badge report",
                                        "ops-directory-logs ops/badge_watchdog.json")
    if inp.get("journalist_log") is None:
        o["journalist-responder.yml"] = (AMBER, "no journalist log yet (ops-email-logs ops/journalist_log.md)")
    else:
        jr = md_dated_rows(inp["journalist_log"], day)
        jsent = [r for r in jr if len(r) > 2 and r[2].upper().startswith("SENT")]
        o["journalist-responder.yml"] = (None, "%d requests read, %d answers sent" % (len(jr), len(jsent)))
    if inp.get("jobs_status") is None:
        o["job-runner.yml"] = unread("ops-jobs jobs/status.md")
    else:
        jobs = md_dated_rows(inp["jobs_status"], day)
        jdone = [r for r in jobs if len(r) > 2 and r[2].upper() == "DONE"]
        o["job-runner.yml"] = (None, "%d jobs finished, %d done" % (len(jobs), len(jdone)))
    o["funnel-daily.yml"] = freshness(inp.get("funnel"), r"Made (\d{4}-\d\d-\d\d)", day, "funnel numbers", "ops-reports ops/funnel_daily.md")
    if inp.get("batch_log") is None:
        o["backlink-batch.yml"] = unread("ops-reports ops/backlink_batch_log.md")
    else:
        ev = oa.outreach_events(inp["batch_log"], inp.get("outbox_sent") or {})
        off = inp.get("outreach_off")
        o["backlink-batch.yml"] = (None, "%d outreach mails queued or sent in 24 h%s" % (oa.within(ev, now, 24), " (%s)" % off if off else ""))
    if inp.get("platform_log") is None:
        o["platform-poster.yml"] = unread("ops-platform-poster ops/platform_poster_log.md")
    else:
        n = oa.within(oa.published_events(inp["platform_log"]), now, 24)
        o["platform-poster.yml"] = (None if inp.get("platform_off") else (GREEN if n else RED),
                                    "%d articles published in 24 h%s" % (n, " (switch PLATFORM_POSTER_LIVE is off)" if inp.get("platform_off") else ""))
    return o


def _badge_date(text):
    try:
        return str(json.loads(text).get("date", ""))
    except Exception:
        return ""


RANK = {GREEN: 0, OFF: 0, AMBER: 1, RED: 2}


def robot_lines(inp, now, robots, paused):
    out = []
    outs = robot_outputs(inp, day_of(now), now)
    for wf, _interval, _inputs in robots:
        if wf == "robots-report.yml":
            continue                                          # this run is the proof that it runs
        runs = (inp.get("runs") or {}).get(wf)
        label = LABELS.get(wf, wf)
        if runs is None and wf not in paused:
            out.append(mark(AMBER, "%s: run list not readable this time" % label))
            continue
        if runs == MISSING and wf not in paused:
            out.append(mark(RED, "%s: workflow not found on the main branch" % label))
            continue
        st, why, _n = run_verdict(wf, runs or [], now, paused)
        if st != OFF and wf in outs:
            ost, otext = outs[wf]
            why = "%s; output: %s" % (why, otext)
            if ost in (RED, AMBER) and RANK[ost] > RANK[st]:
                st = ost                                      # ran without failure but output RED / unreadable (AMBER)
        out.append(mark(st, "%s: %s" % (label, why)))
    return out


# ---------- (g) repairs (15 Dec 2026, board row 660): what the repair robot fixed, and what is still RED after its tries ----------

def repair_lines(inp, now):
    """From ops-reports ops/repair_log.md (| time UTC | robot | action | result | why |, newest first) and ops/repair_state.json."""
    log, raw = inp.get("repair_log"), inp.get("repair_state")
    if raw is None:
        return [mark(AMBER, "Repair robot: no state file yet (ops-reports ops/repair_state.json); it may not have run")]
    try:
        st = json.loads(raw)
    except Exception:
        return [mark(AMBER, "Repair robot: state file not readable")]
    L = []
    last = parse_iso(str(st.get("last_run", "")).replace(" ", "T"))
    if last is None or (now - last).total_seconds() > 3 * 3600:
        L.append(mark(RED, "Repair robot: last run %s (it runs every hour)" % (st.get("last_run") or "never")))
    lim = now - dt.timedelta(hours=24)
    rows = []
    for r in c.md_rows(log or ""):
        t = parse_iso(r[0].replace(" ", "T") + ":00") if r else None
        if t and t >= lim and len(r) >= 5:
            rows.append(r)
    kinds = {}
    for r in rows:
        kinds[r[2]] = kinds.get(r[2], 0) + 1
    L.append(mark(GREEN if not rows else AMBER, "Repairs in the last 24 h: %d%s" % (
        len(rows), (" (" + ", ".join("%s %d" % kv for kv in sorted(kinds.items())) + ")") if kinds else "")))
    for r in rows[:15]:
        L.append(mark(AMBER, "%s UTC %s: %s -> %s (%s)" % (r[0], LABELS.get(r[1], r[1]), r[2], r[3], r[4])))
    for x in st.get("still_red") or []:
        L.append(mark(RED, "STILL RED after the repair robot's tries: %s: %s (since %s; who fixes: the Director, a person must look)" % (
            LABELS.get(x.get("wf"), x.get("wf")), x.get("why", "?"), x.get("since", "?"))))
    for x in st.get("left_alone") or []:
        L.append(mark(AMBER, "Switched off by hand but NOT on the paused list: %s (left alone; the Director checks why)" % LABELS.get(x, x)))
    return L


# ---------- (c) emails, (d) backlinks, (e) badges ----------

def contact_lines(inp, day):
    """25 Dec 2026 (board row 1003): what people wrote on our contact form. Count = the rows of contact_messages (a count from the
    database, never a text); the subject lines come from the mail router's private log. This report is private; stdout has none of it."""
    log, rows = inp.get("router_log"), inp.get("contact_rows")
    mails = [r for r in md_dated_rows(log or "", day, 0, "%m-%d") if len(r) > 4 and r[4].strip() == FORM_REASON]
    n = max(len(mails), rows or 0)
    missing = [w for w, x in (("the mail router's log", log), ("the database count", rows)) if x is None]
    L = [mark(AMBER if n or missing else GREEN, "Messages from people on our contact form yesterday: %d%s" % (
        n, " (could not read %s)" % " and ".join(missing) if missing else ""))]
    L += [mark(AMBER, "Answer this person: %s" % r[2].strip()) for r in mails]
    if log is not None and (rows or 0) > len(mails):
        L.append(mark(RED, "%d contact form message(s) without a mail to contact@: read them in the database table contact_messages" % (rows - len(mails))))
    return L


def alert_lines(inp, day):
    """26 Dec 2026 (board row 1013): our own app's TikHub alerts of yesterday and this morning, first thing in EMAILS."""
    log = inp.get("router_log") or ""
    rows = [r for d in (day + dt.timedelta(days=1), day) for r in md_dated_rows(log, d, 0, "%m-%d")]
    return [mark(RED, "%s UTC: %s" % (r[0].strip(), r[2].strip())) for r in rows if len(r) > 4 and r[4].strip() == ALERT_REASON]


def email_lines(inp, day):
    L = alert_lines(inp, day) + contact_lines(inp, day)
    if inp.get("replier_log") is None:
        L.append(mark(AMBER, "Replies sent by the robots yesterday: could not read ops-email-logs ops/email_replier_log.md"))
    rows = md_dated_rows(inp.get("replier_log") or "", day)
    sent = [r for r in rows if len(r) > 3 and r[3].upper().startswith("SENT")]
    jr = md_dated_rows(inp.get("journalist_log") or "", day)
    jsent = [r for r in jr if len(r) > 2 and r[2].upper().startswith("SENT")]
    if inp.get("replier_log") is not None:
        L.append(mark(GREEN if (sent or jsent) else AMBER,
                  "Replies sent by the robots yesterday: %d (mail replies %d, journalist answers %d)" % (len(sent) + len(jsent), len(sent), len(jsent))))
    new_imran = md_dated_rows(inp.get("for_imran") or "", day)
    m = re.search(r"Counts: FOR IMRAN (\d+), OPEN (\d+)", inp.get("actions_open", "") or "")
    if m:
        fi, op = int(m.group(1)), int(m.group(2))
        L.append(mark(AMBER if fi else GREEN, "Waiting for Imran: %d mails (new yesterday: %d). Open mails nobody acted on: %d" % (fi, len(new_imran), op)))
    else:
        L.append(mark(AMBER, "Waiting for Imran: could not read ops-reports ops/actions_open.md (new rows yesterday in for_imran: %d)" % len(new_imran)))
    return L


def backlink_lines(inp, day):
    if inp.get("live_links_new") is None:
        return [mark(AMBER, "New outside FOLLOWED links: could not read ops-directory-logs ops/live_links_new.md")]
    rows = md_dated_rows(inp.get("live_links_new", ""), day)
    fol = [r for r in rows if len(r) > 2 and r[2].lower() == "followed"]
    lo, hi = TARGET_BACKLINKS
    L = [mark(GREEN if len(fol) >= lo else RED, "New outside FOLLOWED links found yesterday: %d (target %d-%d); other new live links: %d" % (
        len(fol), lo, hi, len(rows) - len(fol)))]
    m = re.search(r"FOLLOWED link now: \*\*(\d+)\*\* \(vs yesterday ([+-]?\d+|n/a)", inp.get("watchdog_section", "") or "")
    if m:
        delta = m.group(2)
        st = AMBER if delta == "n/a" else (GREEN if int(delta) >= 0 else RED)
        L.append(mark(st, "Outside sites with a live FOLLOWED link now: %s (vs the day before: %s%s)" % (
            m.group(1), delta, "; a followed link was LOST" if st == RED else "")))
    return L


def badge_one_line(inp):
    """15 Dec 2026: the ONE badge line of the backlink watchdog (shown / followed / waiting launch / needs us / no answer + what changed)."""
    m = re.search(r"^- BADGES: (.+)$", inp.get("watchdog_section") or "", re.M)
    if not m:
        return []
    waiting = re.search(r"/ [1-9]\d* need us|/ [1-9]\d* no answer", m.group(1))
    return [mark(AMBER if waiting else GREEN, "Badge sites (one list, backlink watchdog): " + m.group(1))]


def badge_lines(inp, day):
    return badge_one_line(inp) + badge_watchdog_lines(inp, day)


def badge_watchdog_lines(inp, day):
    try:
        bw = json.loads(inp.get("badge_json") or "{}")
    except Exception:
        bw = {}
    if inp.get("badge_json") is None:
        return [mark(AMBER, "Badges: could not read ops-directory-logs ops/badge_watchdog.json (no badge watchdog report yet?)")]
    if not bw.get("counts"):
        return [mark(AMBER, "Badges: badge watchdog report has no counts")]
    k = bw["counts"]
    d = first_date(str(bw.get("date", "")), r"(\d{4}-\d\d-\d\d)")
    bad = k.get("nofollow", 0) + k.get("not_listed", 0)
    st = RED if (d is None or d < day) else (AMBER if bad or k.get("unknown_url", 0) else GREEN)
    L = [mark(st, "Badges on the homepage (%s): %d sites; FOLLOWED %d, NOT followed %d, NOT listed %d, waiting for launch %d, could not check %d, listing URL unknown %d" % (
        bw.get("date", "?"), k.get("sites", 0), k.get("followed", 0), k.get("nofollow", 0), k.get("not_listed", 0), k.get("pending", 0),
        k.get("blocked", 0), k.get("unknown_url", 0)))]
    names = bw.get("not_followed_names") or []
    if names:
        L.append(mark(AMBER, "Not followed / not listed: %s (nothing is removed by the robot)" % ", ".join(names[:12])))
    return L


# ---------- (f) jobs GitHub cannot see ----------

def offline_lines(inp, now):
    day = day_of(now)
    soc = inp.get("social") or {}
    src = soc.get("source")
    if not src:
        return [mark(AMBER, "SEO routine, pipeline routine, Chrome task: evidence files not readable this run (no access to the social repo)")]
    note = " (source: inayaflow-social repo)" if src == "repo" else " (source: the job runner's %s)" % src
    L = []
    rep = soc.get("seo_report", "")
    runs = re.findall(r"^## (\d\d:\d\d) run", rep, re.M)
    if not rep:
        L.append(mark(RED, "SEO routine (claude.ai, 06:07/12:07/18:07 UTC): no report file for %s%s" % (day.isoformat(), note)))
    else:
        L.append(mark(GREEN if len(runs) >= 3 else (AMBER if runs else RED),
                      "SEO routine (claude.ai): report for %s has %d runs logged%s%s" % (
                          day.isoformat(), len(runs), (", last at %s UTC" % runs[-1]) if runs else "", note)))
    m = None
    for m in re.finditer(r"PIPELINE: DO FIRST \((\d{4}-\d\d-\d\d) (\d\d:\d\d) UTC\)", soc.get("today_md", "")):
        break
    if not m:
        L.append(mark(RED, "Pipeline routine (claude.ai, 07:15/19:15 UTC): no PIPELINE block found in TODAY.md%s" % note))
    else:
        t = dt.datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        h = (now - t).total_seconds() / 3600
        L.append(mark(GREEN if h <= 13 else (AMBER if h <= 26 else RED),
                      "Pipeline routine (claude.ai): last DO FIRST block %s %s UTC (%.0f h ago)%s" % (m.group(1), m.group(2), h, note)))
    dates = re.findall(r"^## Scheduled run (\d{4}-\d\d-\d\d)", soc.get("accounts", ""), re.M)
    if not dates:
        L.append(mark(RED, "Chrome task (this PC, 08:00 + 20:00 UK): no 'Scheduled run' section found%s" % note))
    else:
        last = max(dates)
        try:
            ld = dt.date.fromisoformat(last)
        except ValueError:
            ld = None
        L.append(mark(GREEN if ld and ld >= day else RED, "Chrome task (this PC, needs the PC on): last run written %s%s" % (last, note)))
    if src != "repo":
        # the docs copy can be days old: never call a job broken from it, only "look at it"
        L = [mark(AMBER, x["text"] + " (copy may be old: not proof of a miss)") if x["status"] == RED else x for x in L]
    return L


# ---------- the email ----------

def build(inp, now, robots=None, paused=None):
    """-> (subject, body text, counts dict)."""
    robots = robots if robots is not None else ka.ROBOTS
    paused = paused if paused is not None else ka.PAUSED
    day = day_of(now)
    g = guide_counts(inp.get("commits") or [], day)
    sections = []
    if inp.get("commits") is None:
        sec_a = [mark(RED, "Guides: genie main history not readable this run")]
    else:
        sec_a = [target_line("New guides", len(g["new"]), TARGET_NEW, "(" + (", ".join(g["new"]) or "none") + ")"),
                 target_line("Guide upgrades", len(g["upgrades"]), TARGET_UPG, "(" + (", ".join(g["upgrades"]) or "none") + ")"),
                 target_line("Buyer / tool page upgrades", len(g["buyer"]), TARGET_BUYER,
                             "(" + (", ".join(x.split(":", 1)[1] for x in g["buyer"]) or "none") + ")")]
    sections.append(("GUIDES AND TOOL PAGES (%s, counted from the live site's code history)" % day.isoformat(), sec_a))
    sections.append(("ROBOTS (last 24 h: did each one run, and what did it make)", robot_lines(inp, now, robots, paused)))
    sections.append(("EMAILS", email_lines(inp, day)))
    sections.append(("BACKLINKS", backlink_lines(inp, day)))
    sections.append(("BADGES", badge_lines(inp, day)))
    sections.append(("JOBS OUTSIDE GITHUB (evidence files)", offline_lines(inp, now)))
    sections.append(("REPAIRS (the repair robot, every hour: re-runs, re-starts, re-enables; RED = still broken after its tries)", repair_lines(inp, now)))
    counts = {RED: 0, AMBER: 0, GREEN: 0, OFF: 0}
    for _t, lines in sections:
        for x in lines:
            counts[x["status"]] += 1
    reds = [x["text"] for _t, lines in sections for x in lines if x["status"] == RED]
    L = ["ViralRocket robots report for %s (made %s UTC)" % (day.isoformat(), now.strftime("%Y-%m-%d %H:%M")), "",
         "Summary: %d RED, %d AMBER, %d GREEN, %d OFF on purpose." % (counts[RED], counts[AMBER], counts[GREEN], counts[OFF])]
    if reds:
        L += ["", "RED first:"] + ["- " + r for r in reds]
    for title, lines in sections:
        L += ["", title]
        L += ["%s  %s" % (x["status"].ljust(5), x["text"]) for x in lines]
    L += ["", "RED = needs fixing; AMBER = look at it; GREEN = fine; OFF = switched off on purpose.",
          "Made by the robots-report robot (inayaflow-bots, robots-report.yml). Full copies: genie ops-reports ops/robots_report_latest.md.",
          "The robot only reads and reports; it changes nothing on the site."]
    subj = "ViralRocket robots report %s: %d RED, %d AMBER, %d GREEN" % (day.isoformat(), counts[RED], counts[AMBER], counts[GREEN])
    return subj, "\n".join(L) + "\n", counts


def outbox_job(day, subject, body, recipients):
    return {"id": "robots-report-%s" % day.strftime("%Y%m%d"), "to": list(recipients), "subject": subject, "body": body,
            "kind": "robots_report"}


def valid_recipients(cfg):
    lst = (cfg or {}).get(RECIPIENTS_KEY) or []
    ok = [a for a in lst if isinstance(a, str) and re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+", a.strip())]
    return [a.strip() for a in ok][:3]


# ---------- reading the real sources ----------

def _gh_get(path, token):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "inayaflow-robots-report"}
    if token:
        headers["Authorization"] = "Bearer " + token
    with urllib.request.urlopen(urllib.request.Request("https://api.github.com" + path, headers=headers), timeout=30) as r:
        return json.loads(r.read() or b"{}")


def fetch_runs(robots, token, now):
    since = (now - dt.timedelta(hours=26)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {}
    for wf, _i, _x in robots:
        try:
            out[wf] = _gh_get("/repos/%s/actions/workflows/%s/runs?per_page=100&created=%%3E%%3D%s" % (REPO, wf, since), token).get("workflow_runs", [])
        except urllib.error.HTTPError as e:
            out[wf] = MISSING if e.code == 404 else None
        except Exception:
            out[wf] = None
    return out


def genie_commits(now):
    """Commits of genie main in the last 3 days (partial clone, no file content). None when unreadable."""
    d = GENIE_MAIN_DIR
    if not os.path.isdir(os.path.join(d, ".git")) and not os.path.isfile(os.path.join(d, "HEAD")):
        tok = os.environ.get("GENIE_LOGS_TOKEN")
        if not tok:
            return None
        since = (now - dt.timedelta(days=3)).strftime("%Y-%m-%d")
        r = subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", "--shallow-since=" + since, "--branch", "main",
                            "https://x-access-token:%s@github.com/imran0786/genie.git" % tok, d], capture_output=True, text=True)
        if r.returncode != 0:
            return None
    since = (now - dt.timedelta(days=3)).strftime("%Y-%m-%dT00:00:00Z")
    r = subprocess.run(["git", "-C", d, "log", GENIE_MAIN_REF, "--no-merges", "--since=" + since, "--name-status", "--format=@@%ct|%s"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return parse_git_log(r.stdout) if r.returncode == 0 else None


SOCIAL_FILES = {"today_md": "docs/board/TODAY.md", "accounts": "docs/seo/ACCOUNTS_AND_LISTINGS.md"}


class PrivateReader:
    """Reads files of the PRIVATE genie ops-* branches the same way ops-report.yml does (one clone, then a shallow fetch per branch),
    but tells "could not read" (None) apart from an empty file. 13 Dec: the first real run read nothing (no clone before the fetches)
    and called 6 healthy robots RED. Remote: REPORT_REMOTE (tests: a local file:// repo) else the GENIE_LOGS_TOKEN URL."""

    def __init__(self, work=None):
        self.work = work or c.WORK
        self.sha = {}
        url = os.environ.get("REPORT_REMOTE") or c._url()
        import shutil
        shutil.rmtree(self.work, ignore_errors=True)
        r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--no-checkout", "--branch", c.REPORT_BRANCH, url, self.work], capture_output=True, text=True)
        self.ok = r.returncode == 0

    def _branch(self, branch):
        if branch not in self.sha:
            sha = None
            if self.ok and subprocess.run(["git", "-C", self.work, "fetch", "-q", "--depth", "1", "origin", branch], capture_output=True).returncode == 0:
                sha = subprocess.run(["git", "-C", self.work, "rev-parse", "FETCH_HEAD"], capture_output=True, text=True).stdout.strip() or None
            self.sha[branch] = sha
        return self.sha[branch]

    def file(self, branch, path):
        sha = self._branch(branch)
        if not sha:
            return None
        r = subprocess.run(["git", "-C", self.work, "show", "%s:%s" % (sha, path)], capture_output=True)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None

    def tree(self, branch, prefixes):
        """{path: text} under the folders, or None when the branch could not be read."""
        sha = self._branch(branch)
        if not sha:
            return None
        out = {}
        for pre in prefixes:
            r = subprocess.run(["git", "-C", self.work, "ls-tree", "--name-only", sha, pre.rstrip("/") + "/"], capture_output=True, text=True)
            for path in r.stdout.split():
                x = subprocess.run(["git", "-C", self.work, "show", "%s:%s" % (sha, path)], capture_output=True)
                if x.returncode == 0:
                    out[path] = x.stdout.decode("utf-8", "replace")
        return out


class FixtureReader:
    """Local preview only (FIXTURE_DIR): <FIXTURE_DIR>/<branch>/<path>; a missing file = None (could not read)."""

    def __init__(self, base):
        self.base = base

    def file(self, branch, path):
        try:
            return open(os.path.join(self.base, branch, path), encoding="utf-8").read()
        except OSError:
            return None

    def tree(self, branch, prefixes):
        if not os.path.isdir(os.path.join(self.base, branch)):
            return None
        out = {}
        for pre in prefixes:
            d = os.path.join(self.base, branch, pre)
            for n in (sorted(os.listdir(d)) if os.path.isdir(d) else []):
                out[pre.rstrip("/") + "/" + n] = open(os.path.join(d, n), encoding="utf-8").read()
        return out


SOCIAL_FILES = {"today_md": "docs/board/TODAY.md", "accounts": "docs/seo/ACCOUNTS_AND_LISTINGS.md"}


def social_inputs(now, reader):
    """Evidence files of the jobs GitHub cannot see. inayaflow-social is PRIVATE (API 404 without a token), so:
    1st choice: the social repo itself with the secret SOCIAL_READ_TOKEN (read-only); 2nd: the docs copy the job runner keeps on genie
    ops-jobs (context/), with its date, read with the token the workflow already has. {} when neither can be read. "source" says which."""
    day = day_of(now)
    rep = "docs/seo/reports/%s.md" % day.isoformat()
    if os.environ.get("SOCIAL_LOCAL_DIR"):
        base = os.environ["SOCIAL_LOCAL_DIR"]
        rd = lambda p: _read(os.path.join(base, p))
        return {"source": "repo", "seo_report": rd(rep), **{k: rd(v) for k, v in SOCIAL_FILES.items()}}
    tok = os.environ.get("SOCIAL_READ_TOKEN")
    if tok:
        r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout",
                            "https://x-access-token:%s@github.com/%s.git" % (tok, SOCIAL_REPO), SOCIAL_DIR], capture_output=True, text=True)
        if r.returncode == 0:
            show = lambda p: subprocess.run(["git", "-C", SOCIAL_DIR, "show", "HEAD:" + p], capture_output=True).stdout.decode("utf-8", "replace")
            return {"source": "repo", "seo_report": show(rep), **{k: show(v) for k, v in SOCIAL_FILES.items()}}
    ctx = reader.tree("ops-jobs", ["context/docs/board", "context/docs/seo", "context/docs/seo/reports"])
    if not ctx:
        return {}
    pick = lambda p: ctx.get("context/" + p, "")
    snap = first_date(pick("docs/board/TODAY.md"), r"PIPELINE: DO FIRST \((\d{4}-\d\d-\d\d)")
    return {"source": "docs copy on genie ops-jobs" + (" up to %s" % snap.isoformat() if snap else ""), "seo_report": pick(rep),
            **{k: pick(v) for k, v in SOCIAL_FILES.items()}}


def _read(p):
    try:
        return open(p, encoding="utf-8").read()
    except OSError:
        return ""


FILES = {   # input key: (private branch, path). The badge line reads the badge watchdog's real output path.
    "replier_log": ("ops-email-logs", "ops/email_replier_log.md"),
    "for_imran": ("ops-email-logs", "ops/for_imran.md"),
    "journalist_log": ("ops-email-logs", "ops/journalist_log.md"),
    "router_log": ("ops-mail-router", "ops/mail_router_log.md"),
    "actions_open": ("ops-reports", "ops/actions_open.md"),
    "batch_log": ("ops-reports", "ops/backlink_batch_log.md"),
    "funnel": ("ops-reports", "ops/funnel_daily.md"),
    "inbox_digest": ("ops-inbox-digest", "ops/inbox_digest.md"),
    "live_links": ("ops-directory-logs", "ops/live_links.md"),
    "live_links_new": ("ops-directory-logs", "ops/live_links_new.md"),
    "watchdog_section": ("ops-directory-logs", "ops/backlink_watchdog_section.md"),
    "badge_json": ("ops-directory-logs", "ops/badge_watchdog.json"),
    "jobs_status": ("ops-jobs", "jobs/status.md"),
    "platform_log": ("ops-platform-poster", "ops/platform_poster_log.md"),
    "repair_log": ("ops-reports", "ops/repair_log.md"),
    "repair_state": ("ops-reports", "ops/repair_state.json"),
}


def contact_count(day, env=os.environ, opener=urllib.request.urlopen):
    """How many rows contact_messages got on that UTC day, or None. One read-only database function that returns ONE number
    (sql/ROBOTS_CONTACT_COUNT_v1.sql), with the public key and the read token of the funnel robot."""
    url, anon, tok = (env.get(n, "").strip() for n in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "FUNNEL_READ_TOKEN"))
    if not (url and anon and tok):
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/rest/v1/rpc/ops_contact_count",
                                     data=json.dumps({"p_token": tok, "p_day": day.isoformat()}).encode(),
                                     headers={"apikey": anon, "Authorization": "Bearer " + anon, "content-type": "application/json"})
        with opener(req, timeout=40) as r:
            return int(json.load(r))
    except Exception:
        return None


def make_reader():
    return FixtureReader(c.FIXTURE_DIR) if c.FIXTURE_DIR else PrivateReader()


def read_private(reader):
    inp = {k: reader.file(b, p) for k, (b, p) in FILES.items()}
    ob = reader.tree("ops-outbox", ["outbox/sent", "outbox/failed", "outbox/pending"])
    if ob is None:
        inp["outbox_sent"] = inp["outbox_failed"] = None
        inp["outbox_pending_n"] = 0
    else:
        inp["outbox_sent"] = {k: v for k, v in ob.items() if k.startswith("outbox/sent/")}
        inp["outbox_failed"] = {k: v for k, v in ob.items() if k.startswith("outbox/failed/")}
        inp["outbox_pending_n"] = len([k for k in ob if k.startswith("outbox/pending/")])
    return inp


def gather(now, robots):
    token = os.environ.get("GITHUB_TOKEN", "")
    reader = make_reader()
    inp = {"commits": genie_commits(now), "runs": fetch_runs(robots, token, now)}
    inp.update(read_private(reader))
    inp["contact_rows"] = contact_count(day_of(now))
    inp["social"] = social_inputs(now, reader)
    inp["outreach_off"] = ka.outreach_off()
    try:
        v = _gh_get("/repos/%s/actions/variables/PLATFORM_POSTER_LIVE" % REPO, token).get("value", "")
        inp["platform_off"] = str(v).strip().lower() != "true"
    except Exception:
        inp["platform_off"] = False
    return inp


# ---------- main ----------

def queue_email(job):
    """Write the job file to ops-outbox outbox/pending/ (the outbox robot sends it). False when this day's mail exists already."""
    work = c.clone(OUTBOX_BRANCH, OUTBOX_WORK)
    for sub in ("pending", "sent", "failed"):
        if os.path.exists(os.path.join(work, "outbox", sub, job["id"] + ".json")):
            return False
    c.write_json(os.path.join(work, "outbox", "pending", job["id"] + ".json"), job)
    c.commit_push("outbox: daily robots report", OUTBOX_BRANCH, work)
    return True


def main(now=None):
    now = now or c.now()
    robots = ka.ROBOTS
    inp = gather(now, robots)
    subj, body, counts = build(inp, now, robots, ka.PAUSED)
    if os.environ.get("PRINT_REPORT") == "1":
        print("SUBJECT: " + subj)
        print(body)
    print("robots-report: red=%d amber=%d green=%d off=%d" % (counts[RED], counts[AMBER], counts[GREEN], counts[OFF]))
    if DRY:
        print("robots-report: dry run, nothing queued or saved")
        return 0
    day = day_of(now)
    work = c.clone(c.REPORT_BRANCH)
    state = c.read_json(os.path.join(work, STATE_FILE), {})
    c.write_text(os.path.join(work, LATEST_FILE), "# " + subj + "\n\n" + body)
    c.write_text(os.path.join(work, "ops", "history", "robots_report_%s.md" % day.isoformat()), "# " + subj + "\n\n" + body)
    rcpt = valid_recipients(c.read_json(os.path.join(work, RECIPIENTS_FILE), {}))
    queued = False
    if not rcpt:
        print("robots-report: no recipient in the private config, email NOT queued")
    elif state.get("last_sent") == day.isoformat():
        print("robots-report: today's email was already queued")
    else:
        queued = queue_email(outbox_job(day, subj, body, rcpt))
        if queued:
            state["last_sent"] = day.isoformat()
    state["last_run"] = now.strftime("%Y-%m-%d %H:%M")
    c.write_json(os.path.join(work, STATE_FILE), state)
    c.commit_push("ops: daily robots report %s" % day.isoformat())
    print("robots-report: recipients=%d queued=%s" % (len(rcpt), queued))
    return 0 if rcpt else 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("robots-report: ERROR %s" % type(e).__name__)
        sys.exit(1)
