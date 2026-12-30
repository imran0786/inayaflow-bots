#!/usr/bin/env python3
"""CHATGPT PROBE (30 Dec 2026, domain move, social board row 1052). Is the way from ChatGPT to us open? Three looks, no AI, $0:
  1. POST tools/list to our ChatGPT server: 200, no redirect, our 7 tools.
  2. The token page OpenAI checks: 200, no redirect, plain text, the known token.
  3. A report link in the shape our tool gives: at most ONE redirect, ends with 200 on one of our two addresses, everything after "?" kept.
No tools/call and no JavaScript: no TikTok look-up, no report is started, no visit is counted.

A fault = this run ends red. The mail goes out at the 2nd red run in a row (then every 3 hours while it stays red): GitHub's own list of
runs is the memory, nothing is stored. Mail like the repair robot's: one job file in the private outbox, recipient from the private config.
SWITCHED OFF: no schedule of its own; the heartbeat starts it every 10 minutes only when the repo variable CHATGPT_PROBE_ON is "true".
Public log: which look failed and a status code only. PROBE_DRY=true: never mails.
"""
import datetime as dt
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
WF = "chatgpt-probe.yml"
REPO = os.environ.get("GITHUB_REPOSITORY", "imran0786/inayaflow-bots")
ORIGIN = "https://inayaflow.ai"             # the ChatGPT tool stays on this address also after the domain move
OURS = ("inayaflow.ai", "viralrocket.ai")
TOOLS = {"get_tiktok_script_and_hook_inputs", "get_tiktok_niche_trends", "get_tiktok_posting_times", "get_tiktok_trending_hashtags",
         "check_tiktok_account", "get_tiktok_growth_plan", "check_tiktok_view_drop"}
TOKEN_SHA256 = "78ca9714a4fd27b3e79a0b589e3fc640a2cc84073cb4070fe020e14f8e7acbbf"
QUERY = "handle=nasa&from=plugin-scripts&utm_source=chatgpt&utm_medium=plugin&utm_campaign=get_tiktok_script_and_hook_inputs"
UA = "Mozilla/5.0 (compatible; our-uptime-probe/1.0)"
MAIL_AT, MAIL_EVERY = 2, 18                 # the 2nd red run in a row, then every 18 runs (3 hours)


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def http(url, body=None):
    """(status, Location, content type, text) of ONE answer; a redirect is an answer, not followed. Status 0 = no answer."""
    head = {"User-Agent": UA}
    if body is not None:
        head.update({"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    req = urllib.request.Request(url, data=body, headers=head)
    try:
        r = urllib.request.build_opener(_Stay).open(req, timeout=30)
    except urllib.error.HTTPError as e:
        r = e
    except Exception as e:
        return 0, "", "", type(e).__name__
    with r:
        return r.status, r.headers.get("Location") or "", r.headers.get("Content-Type") or "", r.read().decode("utf-8", "replace")


def look_tools(get=http):
    s, loc, _, text = get(ORIGIN + "/api/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).encode())
    if s != 200 or loc:
        return "ChatGPT server answers %s%s" % (s, " with a redirect" if loc else "")
    try:
        names = {t["name"] for t in json.loads(text)["result"]["tools"]}
    except Exception:
        return "ChatGPT server: the answer is not a tool list"
    return None if names == TOOLS else "ChatGPT server: %d of our 7 tools, %d in the answer" % (len(names & TOOLS), len(names))


def look_token(get=http):
    s, loc, ctype, text = get(ORIGIN + "/.well-known/openai-apps-challenge")
    if s != 200 or loc:
        return "token page answers %s%s" % (s, " with a redirect" if loc else "")
    if not ctype.startswith("text/plain") or hashlib.sha256(text.encode()).hexdigest() != TOKEN_SHA256:
        return "token page: not the known token as plain text"
    return None


def look_link(get=http):
    url = ORIGIN + "/analyze?" + QUERY
    s, loc, _, _ = get(url)
    if s in (301, 307, 308) and loc:
        url = urllib.parse.urljoin(url, loc)
        s, loc, _, _ = get(url)
    u = urllib.parse.urlsplit(url)
    if s != 200 or loc:
        return "report link answers %s%s" % (s, " after one redirect already" if loc else "")
    if u.scheme != "https" or u.hostname not in OURS or u.path != "/analyze" or u.query != QUERY:
        return "report link ends at the wrong address or lost a value"
    return None


def looks(get=http):
    return [x for x in (look_tools(get), look_token(get), look_link(get)) if x]


def red_before(runs, this_id):
    """How many finished runs right before this one were red, newest first. Cancelled / skipped runs say nothing and are passed over."""
    n = 0
    for r in runs:
        if str(r.get("id")) == str(this_id) or r.get("status") != "completed" or r.get("conclusion") in ("cancelled", "skipped"):
            continue
        if r.get("conclusion") == "success":
            break
        n += 1
    return n


def mail_now(in_a_row):
    return in_a_row >= MAIL_AT and (in_a_row - MAIL_AT) % MAIL_EVERY == 0


def runs_of(token):
    req = urllib.request.Request("https://api.github.com/repos/%s/actions/workflows/%s/runs?per_page=100" % (REPO, WF),
                                 headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get("workflow_runs", [])


def alert_job(faults, in_a_row, now, recipients):
    lines = ["People in ChatGPT may not reach us. Checked %d times in a row, last at %s UTC:" % (in_a_row, now.strftime("%Y-%m-%d %H:%M")), ""]
    lines += ["- " + f for f in faults]
    lines += ["", "If the domain move was just switched on: this is a reason to go back at once (docs/genie/DOMAIN_DAY_CHECKLIST.md, block ChatGPT).",
              "Otherwise: look at the Vercel deployment and its log first."]
    return {"id": "chatgpt-probe-" + now.strftime("%Y%m%d-%H%M"), "to": list(recipients),
            "subject": "RED: ChatGPT cannot reach ViralRocket (%s)" % faults[0][:80], "body": "\n".join(lines) + "\n", "kind": "robots_alert"}


def queue(faults, in_a_row, now):
    for d in ("reports", "watchdogs", "keepalive"):
        sys.path.insert(0, os.path.join(HERE, "..", d))
    import common as c
    from robots_report import RECIPIENTS_FILE, valid_recipients
    rcpt = valid_recipients(c.read_json(os.path.join(c.clone(c.REPORT_BRANCH, "/tmp/probe_reports"), RECIPIENTS_FILE), {}))
    if not rcpt:
        return False
    job = alert_job(faults, in_a_row, now, rcpt)
    ob = c.clone("ops-outbox", "/tmp/probe_outbox")
    c.write_json(os.path.join(ob, "outbox", "pending", job["id"] + ".json"), job)
    c.commit_push("outbox: ChatGPT probe alert", "ops-outbox", ob)
    return True


def main():
    faults = looks()
    if not faults:
        print("probe: all 3 looks fine")
        return 0
    print("probe: RED | " + " | ".join(faults))
    if os.environ.get("PROBE_DRY", "true").strip().lower() != "false":
        print("probe: dry run, no mail")
        return 1
    try:
        n = 1 + red_before(runs_of(os.environ.get("GITHUB_TOKEN", "")), os.environ.get("GITHUB_RUN_ID", ""))
        if mail_now(n):
            now = dt.datetime.now(dt.timezone.utc)
            for left in (2, 1, 0):          # an alarm must not get lost to one failed git push
                try:
                    print("probe: %d in a row, mail queued=%s" % (n, queue(faults, n, now)))
                    break
                except Exception:
                    if not left:
                        raise
                    time.sleep(10)
        else:
            print("probe: %d in a row, no mail now" % n)
    except Exception as e:
        print("probe: mail step failed (%s)" % type(e).__name__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
