#!/usr/bin/env python3
"""Daily USER JOURNEY report (06:30 UK). READ-ONLY. No AI call. No database key here.

Asks the website for the ready-made report: GET https://inayaflow.ai/api/ops/journey-report with
"Authorization: Bearer <JOURNEY_REPORT_TOKEN>" (a token ONLY for this read-only report; the website builds it
from its own database with anonymous ids). Saves it on the PRIVATE branch ops-reports:
  ops/journey_daily.md               (the latest; the Director reads it each morning)
  ops/history/journey_<date>.md      (one per day)
Safety: refuses to save an answer that looks like it holds personal data (an e-mail address, a user id
(UUID), a funnel session id, a Stripe id, a TikTok @handle, an IP address) and writes "BLOCKED" instead. Public log: counts only.
Needs (GitHub Actions secrets): JOURNEY_REPORT_TOKEN, GENIE_LOGS_TOKEN. Missing token = "NOT SET UP".
"""
import os, re, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

OUT = "ops/journey_daily.md"
HIST = "ops/history/journey_%s.md"
URL = os.environ.get("JOURNEY_REPORT_URL", "https://inayaflow.ai/api/ops/journey-report")

PERSONAL = [
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),                       # e-mail address
    re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I),  # user id
    re.compile(r"\bfs_[A-Za-z0-9_-]{22}\b"),                                                # funnel session id
    re.compile(r"\b(cus|cs_live|cs_test|pi|ch|sub)_[A-Za-z0-9]{8,}\b"),                     # Stripe ids
    re.compile(r"(?<![A-Za-z0-9_.])@[A-Za-z0-9_.]{2,30}"),                                  # @handle
    re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)"),                              # IPv4 address
]


def fetch(token, opener=urllib.request.urlopen):
    req = urllib.request.Request(URL, headers={"Authorization": "Bearer " + token, "User-Agent": "inayaflow-ops-robot"})
    with opener(req, timeout=90) as r:
        return r.read(2_000_000).decode("utf-8", "replace")


def check(md):
    """None when the report is safe to save, else the reason (a short label, never the content)."""
    if not md.lstrip().startswith("# User journey report"):
        return "not_a_report"
    for i, rx in enumerate(PERSONAL):
        if rx.search(md):
            return "personal_data_pattern_%d" % i
    return None


def not_set_up():
    return "\n".join(["# User journey report", "",
                      "NOT SET UP (%s UTC). The journey robot ran but has no JOURNEY_REPORT_TOKEN yet." % c.now().strftime("%Y-%m-%d %H:%M"), "",
                      "Steps: the same long random token in Vercel (env JOURNEY_REPORT_TOKEN, production) and in this repo's",
                      "GitHub secrets (JOURNEY_REPORT_TOKEN). See docs/genie/ROBOTS_REPORTS_HOWTO.md in the inayaflow-social project.", ""])


def main():
    work = c.clone()
    path = os.path.join(work, OUT)
    tok = os.environ.get("JOURNEY_REPORT_TOKEN", "").strip()
    try:
        if not tok:
            c.write_text(path, not_set_up())
            c.commit_push("ops: journey robot not set up")
            print("journey: NOT SET UP")
            return
        md = fetch(tok)
        why = check(md)
        if why:
            c.write_text(path, "# User journey report\n\nBLOCKED %s UTC: the answer was not saved (%s). Nothing personal is stored here.\n"
                         % (c.now().strftime("%Y-%m-%d %H:%M"), why))
            c.commit_push("ops: journey report blocked")
            print("journey: BLOCKED %s" % why)
            sys.exit(1)
        c.write_text(path, md)
        c.write_text(os.path.join(work, HIST % c.today()), md)
        saved = c.commit_push("ops: daily user journey report")
        print("journey: lines=%d sections=%d saved=%s" % (md.count("\n"), md.count("\n## "), saved))
    except SystemExit:
        raise
    except Exception as e:
        print("journey: FAILED %s %s" % (type(e).__name__, getattr(e, "code", "")))
        try:
            c.error_notice(path, "daily user journey report", e)
            c.commit_push("ops: journey error notice")
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
