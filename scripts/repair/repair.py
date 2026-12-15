#!/usr/bin/env python3
"""REPAIR ROBOT (15 Dec 2026, board row 660). Imran: "ok build the repair robot" / "it will run on the cloud ... if the pc is off then it
will still keep the other robots working". Design: Fable, approved by Imran. Hourly GitHub Actions job, no AI, $0.

SAFE REPAIRS (nothing else):
  1. A scheduled robot whose newest finished run FAILED (within 24 h, nothing newer running or passed) -> re-run its failed jobs.
     At most MAX_RERUNS_DAY (2) re-runs per robot per UTC day.
  2. A robot GitHub switched off (state "disabled_inactivity") -> switch it back on. A robot switched off BY HAND ("disabled_manually")
     is NEVER switched on: it is either on the ONE paused list (scripts/keepalive/paused.json: shows PAUSED) or reported as "left alone".
  3. Stale locks: the robots keep no lock files (checked 15 Dec: no lock/claim file in any robot's code). The real lock is a run stuck
     queued / in progress for hours: it holds the robot's concurrency group and blocks every later run. Such a run (older than STUCK_MIN,
     the heartbeat's own long limit respected) is cancelled; still stuck at the next try = force-cancelled once.
  4. A robot whose REAL output (the daily robots report's own counters, scripts/watchdogs/robots_report.py robot_outputs) is RED while its
     runs did not fail -> started once more (workflow_dispatch, the keep-alive check's inputs) at most once per robot per UTC day.
  5. Still RED after those tries -> one record per robot in the PRIVATE file ops-reports ops/repair_open_items.md, a GitHub issue in this
     repo when issues are switched on (one per robot, updated, never a duplicate), and ONE short alert mail per run to Imran's existing
     report address (the private config ops-reports ops/report_recipients.json, key "daily_robots_report"), at most one per robot per day.
Every repair is written to ops-reports ops/repair_log.md; ops/repair_state.json holds the day's counters and the still-RED list. The daily
07:30 robots report shows both in its REPAIRS section.

NEVER: send switches (JOURNALIST_SEND, REPLIER_FOUNDER_LIVE, ...), caps, budgets, secrets, prompts, models, merges, genie main, mail to
anyone but the report address, money, the paused robots. Token: the workflow's own GITHUB_TOKEN (actions + issues write) and the existing
GENIE_LOGS_TOKEN for the private state/log/outbox files. REPAIR_DRY=true: prints the plan, changes and writes nothing.
Public stdout: robot file names, actions and counts only.
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(HERE, "..", "reports"))
sys.path.insert(0, os.path.join(HERE, "..", "keepalive"))
sys.path.insert(0, os.path.join(HERE, "..", "watchdogs"))
import common as c          # noqa: E402
import keepalive as ka      # noqa: E402

UTC = dt.timezone.utc
REPO = os.environ.get("GITHUB_REPOSITORY", "imran0786/inayaflow-bots")
WF_DIR = os.path.join(ROOT, ".github", "workflows")
SELF = "repair-robot.yml"
DRY = os.environ.get("REPAIR_DRY", "false").strip().lower() == "true"
MAX_RERUNS_DAY = 2
MAX_DISPATCH_DAY = 1
STUCK_MIN = 360                       # 6 h
FAILED = ("failure", "timed_out", "startup_failure")
STATE_FILE = "ops/repair_state.json"
LOG_FILE = "ops/repair_log.md"
OPEN_FILE = "ops/repair_open_items.md"
WORK = os.environ.get("REPAIR_WORK", "/tmp/repair_state")
READ_WORK = os.environ.get("REPAIR_READ_WORK", "/tmp/repair_read")
OUTBOX_WORK = os.environ.get("REPAIR_OUTBOX_WORK", "/tmp/repair_outbox")
MAX_ALERT_ITEMS_DAY = 8
OUTPUT_NOT_RESTARTED = {"outbox.yml"}  # outbox RED = mails that FAILED to send: a re-start does not fix a bad address, a person must look
LOG_HEAD = "| time UTC | robot | action | result | why |\n|---|---|---|---|---|\n"


def parse_time(s):
    try:
        return dt.datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)
    except Exception:
        return None


def scheduled_workflows(wf_dir=WF_DIR):
    """Workflow files with a cron schedule that the repair robot may look after: not paused, not on the never-touch list."""
    out = []
    for f in sorted(os.listdir(wf_dir)):
        if not f.endswith((".yml", ".yaml")) or f in ka.PAUSED or f in ka.NEVER_TOUCH:
            continue
        if re.search(r"^\s+- cron:", open(os.path.join(wf_dir, f), encoding="utf-8").read(), re.M):
            out.append(f)
    return out


def new_state(state, now):
    """Day counters reset at the start of each UTC day; the still-RED list and per-run marks carry over."""
    st = dict(state or {})
    day = now.strftime("%Y-%m-%d")
    if st.get("day") != day:
        st.update({"day": day, "reruns": {}, "dispatches": {}, "alerted": {}, "issue_touched": {}})
    for k in ("reruns", "dispatches", "alerted", "issue_touched", "cancel_tried"):
        st.setdefault(k, {})
    st.setdefault("still_red", [])
    return st


def busy(runs):
    return [r for r in runs if r.get("status") in ka.BUSY]


def stuck_limit(wf):
    return max(STUCK_MIN, ka.BUSY_MAX_OVERRIDE.get(wf, 0) + 30)


def plan(now, wf_states, runs_by_wf, state, output_red=None):
    """Pure. -> (actions, still_red, left_alone). actions: dicts kind rerun / rerun_all / enable / cancel / force_cancel / dispatch.
    still_red: [{"wf", "why", "run"}] = the robot needs a person (after the tries above). `output_red` = {wf: text} from the report's counters."""
    output_red = output_red or {}
    acts, red, left = [], [], []
    for wf, st in sorted(wf_states.items()):
        if wf in ka.PAUSED or wf in ka.NEVER_TOUCH:
            continue
        if st == "disabled_inactivity":
            acts.append({"kind": "enable", "wf": wf, "why": "GitHub switched it off (60 days without activity)"})
        elif st == "disabled_manually":
            left.append(wf)
    for wf, runs in sorted(runs_by_wf.items()):
        if wf in ka.PAUSED or wf in ka.NEVER_TOUCH or wf == SELF or runs is None:
            continue
        # 3) stuck runs (the "lock")
        stuck = False
        for r in busy(runs):
            t = parse_time(r.get("created_at"))
            if t and (now - t).total_seconds() > stuck_limit(wf) * 60:
                stuck = True
                rid = str(r.get("id"))
                kind = "force_cancel" if rid in state["cancel_tried"] else "cancel"
                if kind == "force_cancel" and state["cancel_tried"][rid] == "force":
                    red.append({"wf": wf, "why": "a run stuck for %d h could not be cancelled" % ((now - t).total_seconds() // 3600), "run": rid})
                else:
                    acts.append({"kind": kind, "wf": wf, "run": rid, "why": "run stuck %s for %d h (holds the robot's queue)" % (
                        r.get("status"), (now - t).total_seconds() // 3600)})
        if stuck or busy(runs):
            continue                                       # a fresh busy run: wait for it
        done = sorted([r for r in runs if r.get("status") == "completed" and r.get("conclusion") not in ("skipped", "cancelled")],
                      key=lambda r: r.get("created_at", ""))
        if not done:
            continue
        newest = done[-1]
        t = parse_time(newest.get("created_at"))
        # 1) newest finished run failed
        if newest.get("conclusion") in FAILED and t and (now - t).total_seconds() <= 24 * 3600:
            n = state["reruns"].get(wf, 0)
            if n < MAX_RERUNS_DAY and int(newest.get("run_attempt") or 1) <= MAX_RERUNS_DAY:
                acts.append({"kind": "rerun_all" if newest.get("conclusion") == "startup_failure" else "rerun", "wf": wf,
                             "run": str(newest.get("id")), "why": "newest run %s (try %d of %d today)" % (newest.get("conclusion"), n + 1, MAX_RERUNS_DAY)})
            else:
                red.append({"wf": wf, "why": "still failing after %d re-runs today (newest run %s)" % (n, newest.get("conclusion")),
                            "run": str(newest.get("id"))})
            continue
        # 4) runs fine but the real output is RED
        if wf in output_red and wf not in OUTPUT_NOT_RESTARTED and newest.get("conclusion") == "success":
            sent = state["dispatches"].get(wf)
            if not sent:
                acts.append({"kind": "dispatch", "wf": wf, "why": "runs pass but output is RED: %s" % output_red[wf]})
            else:
                ds = parse_time(sent)
                after = [r for r in done if ds and (parse_time(r.get("created_at")) or ds) > ds]
                if after:                                  # the extra run finished and the output is still RED
                    red.append({"wf": wf, "why": "output still RED after a re-start today: %s" % output_red[wf], "run": str(newest.get("id"))})
    return acts, red, left


# ---------- GitHub API (the workflow's own token) ----------

def api(method, path, token, body=None):
    return ka.api(method, path, token, body)


def wf_states(token):
    out, page = {}, 1
    while True:
        d = api("GET", "/repos/%s/actions/workflows?per_page=100&page=%d" % (REPO, page), token)
        for w in d.get("workflows", []):
            out[os.path.basename(w.get("path", ""))] = w.get("state")
        if len(d.get("workflows", [])) < 100:
            return out
        page += 1


def run_url(rid):
    return "https://github.com/%s/actions/runs/%s" % (REPO, rid)


def execute(a, token, state, now):
    """Do one action. -> result text. Counters go up only when GitHub accepted the call."""
    wf, kind = a["wf"], a["kind"]
    if kind == "enable":
        api("PUT", "/repos/%s/actions/workflows/%s/enable" % (REPO, wf), token)
        return "switched back on"
    if kind in ("rerun", "rerun_all"):
        api("POST", "/repos/%s/actions/runs/%s/%s" % (REPO, a["run"], "rerun-failed-jobs" if kind == "rerun" else "rerun"), token)
        state["reruns"][wf] = state["reruns"].get(wf, 0) + 1
        return "re-run started"
    if kind in ("cancel", "force_cancel"):
        api("POST", "/repos/%s/actions/runs/%s/%s" % (REPO, a["run"], "cancel" if kind == "cancel" else "force-cancel"), token)
        state["cancel_tried"][a["run"]] = "force" if kind == "force_cancel" else now.strftime("%Y-%m-%dT%H:%M:%S")
        return "cancelled"
    if kind == "dispatch":
        inputs = next((x[2] for x in ka.ROBOTS if x[0] == wf), {})
        ka.dispatch(token, wf, inputs, REPO)
        state["dispatches"][wf] = now.strftime("%Y-%m-%dT%H:%M:%S")
        return "started once more"
    return "unknown action"


# ---------- still RED: issue + alert mail ----------

REDACT = [(re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "[address]"), (re.compile(r"x-access-token:[^@\s]+"), "x-access-token:[hidden]"),
          (re.compile(r"\b(gh[pousr]_|github_pat_|sk-ant-|sk-)[A-Za-z0-9_\-]{8,}"), "[hidden]"), (re.compile(r"\b[A-Za-z0-9+/_\-]{40,}\b"), "[hidden]")]


def redact(text):
    for rx, sub in REDACT:
        text = rx.sub(sub, text)
    return text


def log_tail(token, rid, lines=30):
    """Last lines of the failed job's log (public repo: the log is public already; addresses and token-like strings are hidden anyway)."""
    try:
        jobs = api("GET", "/repos/%s/actions/runs/%s/jobs?filter=latest" % (REPO, rid), token).get("jobs", [])
        job = next((j for j in jobs if j.get("conclusion") in FAILED), jobs[0] if jobs else None)
        if not job:
            return ""

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        req = urllib.request.Request(ka.API + "/repos/%s/actions/jobs/%s/logs" % (REPO, job["id"]), headers={
            "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json", "User-Agent": "inayaflow-repair"})
        try:
            urllib.request.build_opener(NoRedirect).open(req, timeout=30)
            return ""
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location") if e.code in (301, 302, 307) else None
        if not loc:
            return ""
        with urllib.request.urlopen(urllib.request.Request(loc, headers={"User-Agent": "inayaflow-repair"}), timeout=30) as r:
            text = r.read(2000000).decode("utf-8", "replace")
        tail = [re.sub(r"^\S+Z ", "", x) for x in text.splitlines() if x.strip()][-lines:]
        return redact("\n".join(tail))
    except Exception as e:
        return "(log not readable: %s)" % type(e).__name__


def issue_title(wf):
    return "Repair robot: %s is still RED" % wf


def find_issue(token, wf):
    for i in api("GET", "/repos/%s/issues?state=open&per_page=100" % REPO, token) or []:
        if i.get("title") == issue_title(wf):
            return i.get("number")
    return None


def touch_issue(token, item, tail, now):
    """Open (or comment on the one open) issue for this robot. -> issue number, or None when issues are switched off on the repo."""
    body = "%s UTC: %s\n\nRun: %s\n\nLast log lines:\n```\n%s\n```\nThe repair robot changes nothing else; a person must look." % (
        now.strftime("%Y-%m-%d %H:%M"), item["why"], run_url(item.get("run", "")), tail or "(none)")
    try:
        num = find_issue(token, item["wf"])
        if num:
            api("POST", "/repos/%s/issues/%s/comments" % (REPO, num), token, {"body": body})
            return num
        return api("POST", "/repos/%s/issues" % REPO, token, {"title": issue_title(item["wf"]), "body": body}).get("number")
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):          # issues switched off on this repo: the private open-items file is the record
            return None
        raise


def alert_job(day, hour, items, recipients):
    lines = ["Robots that are still RED after the repair robot's tries (%s %02d:00 UTC):" % (day, hour), ""]
    for x in items:
        lines.append("- %s: %s" % (x["wf"], x["why"]))
        if x.get("run"):
            lines.append("  run: %s" % run_url(x["run"]))
    lines += ["", "The repair robot re-ran / re-started them and changed nothing else (no switches, caps, secrets or code).",
              "Full list: genie ops-reports ops/repair_open_items.md. The Director fixes them; the 07:30 robots report lists them under REPAIRS."]
    return {"id": "repair-alert-%s-%02d" % (day.replace("-", ""), hour), "to": list(recipients),
            "subject": "ViralRocket robots: %d still RED after repair (%s)" % (len(items), ", ".join(x["wf"] for x in items)[:120]),
            "body": "\n".join(lines) + "\n", "kind": "robots_alert"}


def merge_still_red(old, new, now):
    since = {x.get("wf"): x.get("since") for x in old or []}
    stamp = now.strftime("%Y-%m-%d %H:%M")
    return [dict(x, since=since.get(x["wf"]) or stamp) for x in new]


def log_rows(done, now):
    t = now.strftime("%Y-%m-%d %H:%M")
    return "".join("| %s | %s | %s | %s | %s |\n" % (t, a["wf"], a["kind"], res, a["why"].replace("|", "/")) for a, res in done)


def output_red(now):
    """{workflow: text} for robots whose REAL output is RED, with the daily robots report's own reader and counters."""
    import robots_report as rr
    inp = rr.read_private(rr.PrivateReader(READ_WORK))
    inp["outreach_off"] = ka.outreach_off()
    out = {}
    for wf, (st, text) in rr.robot_outputs(inp, rr.day_of(now), now).items():
        if st == rr.RED:
            out[wf] = text
    return out


def main(now=None):
    now = now or dt.datetime.now(UTC)
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("repair: no token")
        return 1
    have_private = bool(os.environ.get("GENIE_LOGS_TOKEN"))
    states = wf_states(token)
    runs = {}
    for wf in scheduled_workflows():
        try:
            runs[wf] = ka.fetch_runs(token, wf, REPO)
        except Exception as e:
            runs[wf] = None
            print("repair: %s runs not readable (%s)" % (wf, type(e).__name__))
    try:
        ored = output_red(now) if have_private else {}
    except Exception as e:
        ored = {}
        print("repair: output check not readable (%s)" % type(e).__name__)
    work = None
    state = {}
    if have_private:
        work = c.clone(c.REPORT_BRANCH, WORK)
        state = c.read_json(os.path.join(work, STATE_FILE), {})
    state = new_state(state, now)
    acts, red, left = plan(now, states, runs, state, ored)
    if not have_private:
        acts = []                    # no private state = no day counters: never act blind (print only)
        print("repair: no GENIE_LOGS_TOKEN, plan printed, nothing done")
    done = []
    for a in acts:
        if DRY:
            print("repair: [dry] %s %s" % (a["kind"], a["wf"]))
            continue
        try:
            res = execute(a, token, state, now)
        except Exception as e:
            res = "FAILED (%s)" % type(e).__name__
            red.append({"wf": a["wf"], "why": "the repair robot's %s was refused (%s)" % (a["kind"], type(e).__name__), "run": a.get("run", "")})
        done.append((a, res))
        print("repair: %s %s -> %s" % (a["kind"], a["wf"], res))
    print("repair: actions=%d still_red=%d left_alone=%d dry=%s" % (len(acts), len(red), len(left), DRY))
    if DRY or not have_private:
        for x in red:
            print("repair: still RED %s" % x["wf"])
        return 0
    state["still_red"] = merge_still_red(state.get("still_red"), red, now)
    state["left_alone"] = left
    state["last_run"] = now.strftime("%Y-%m-%d %H:%M")
    fresh = []
    for x in red:
        key = x["wf"]
        if state["issue_touched"].get(key) != state["day"]:
            tail = log_tail(token, x["run"]) if x.get("run") else ""
            try:
                num = touch_issue(token, x, tail, now)
                x["issue"] = num
            except Exception as e:
                print("repair: issue for %s not written (%s)" % (key, type(e).__name__))
            state["issue_touched"][key] = state["day"]
        if state["alerted"].get(key) != state["day"] and len(state["alerted"]) < MAX_ALERT_ITEMS_DAY:
            fresh.append(x)
    p = os.path.join(work, LOG_FILE)
    prev = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    body = prev.split("|---|---|---|---|---|\n", 1)[-1] if "|---|" in prev else ""
    c.write_text(p, "# Repair robot log (newest first)\n\n" + LOG_HEAD + log_rows(done, now) + "\n".join(body.splitlines()[:600]) + "\n")
    c.write_text(os.path.join(work, OPEN_FILE), "# Robots still RED after the repair robot's tries (made %s UTC)\n\n" % state["last_run"] + (
        "".join("- %s: %s (since %s; run %s)\n" % (x["wf"], x["why"], x["since"], run_url(x.get("run", ""))) for x in state["still_red"]) or "None.\n"))
    queued = False
    if fresh:
        from robots_report import valid_recipients, RECIPIENTS_FILE
        rcpt = valid_recipients(c.read_json(os.path.join(work, RECIPIENTS_FILE), {}))
        if rcpt:
            job = alert_job(state["day"], now.hour, fresh, rcpt)
            ob = c.clone("ops-outbox", OUTBOX_WORK)
            if not any(os.path.exists(os.path.join(ob, "outbox", d, job["id"] + ".json")) for d in ("pending", "sent", "failed")):
                c.write_json(os.path.join(ob, "outbox", "pending", job["id"] + ".json"), job)
                c.commit_push("outbox: repair robot alert", "ops-outbox", ob)
                queued = True
            for x in fresh:
                state["alerted"][x["wf"]] = state["day"]
        else:
            print("repair: no recipient in the private config, alert NOT queued")
    c.write_json(os.path.join(work, STATE_FILE), state)
    c.commit_push("ops: repair robot %s" % state["last_run"], c.REPORT_BRANCH, work)
    print("repair: alert queued=%s" % queued)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("repair: ERROR %s" % type(e).__name__)
        sys.exit(1)
