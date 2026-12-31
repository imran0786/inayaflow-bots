#!/usr/bin/env python3
"""PROSPECT HUNTER (23 Nov 2026): queues ONE research job for the cloud job runner every 3 hours, 24/7.

Imran: "One agent helper should 24/7 be building the links, the backlinks, the list of directories, the list of backlinks,
platforms that can give us backlinks."

What it does: writes jobs/pending/<id>.md on the PRIVATE branch imran0786/genie ops-jobs (same brief format as
scripts/submit-job.mjs in the project folder). The job runner (job-runner.yml, every 10 minutes) runs it on Claude Sonnet with web
search and writes jobs/done/<id>.md: strict JSON lines of VERIFIED prospects. The next backlink-batch run reads new results
(scripts/reports/hunter_ingest.py) and adds them to the prospect list and the directory candidates.

Rotation: 8 slots a day (every 3 hours) walk through the 11 target pages and the 5 prospect types so every page gets every type.
It sends nothing, signs up nowhere, spends only through the job runner's own caps (max_cost per job, daily cap).
PUBLIC repo: prints the job id and counts only.
"""
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reports"))
import common as c
import targets as tg   # QUICK_WIN_PATHS: the one shared quick-win list (Director updates weekly from Search Console; last 24 Nov 2026)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import site_host as SH  # noqa: E402  (30 Dec 2026: the one setting for our website's address, data/site.json)

BRANCH = "ops-jobs"
WORK = os.environ.get("HUNTER_WORK", "/tmp/ops_jobs_hunter")
MAX_COST = float(os.environ.get("HUNTER_MAX_COST", "0.60"))       # job-runner ceiling is $1; Director budget 23 Nov: 8 jobs a day at $0.60
MAX_SEARCHES = int(os.environ.get("HUNTER_MAX_SEARCHES", "10"))   # job-runner ceiling is 10
JOBS_PER_RUN = int(os.environ.get("HUNTER_JOBS_PER_RUN", "2"))     # 23 Nov: 2 research jobs per 3-hour run (was 1): 16 a day at $0.60 max
DAILY_CAP = float(os.environ.get("HUNTER_DAILY_CAP", "3.0"))          # 24 Nov: was 4.5, 6.0 before ($1.50 more moved to the list-builder robot; sum stays $14.98). Hunter total stop per UTC day: queued jobs x their max cost may not pass this (max 5 jobs a day)
MAX_WAITING = int(os.environ.get("HUNTER_MAX_WAITING", "6"))      # never pile up more hunter jobs than the runner can clear

PAGES = [  # (slug used in the job id and the result's "page" field, URL, what it is, topic words the prospect must be about)
    ("homepage", "https://inayaflow.ai/", "InayaFlow, an AI TikTok agent for creators: each morning it delivers ready-to-film ideas, hooks, scripts, trending sounds and posting times",
     "TikTok growth, TikTok analytics or AI tools for TikTok creators"),
    ("hashtag-strategy", "https://inayaflow.ai/blog/tiktok-hashtag-strategy", "our guide: how many hashtags on TikTok (the limit is 5 per post), length, order and strategy",
     "how many hashtags to use on TikTok / TikTok hashtag strategy"),
    ("follower-checker", "https://inayaflow.ai/tools/tiktok-follower-count-checker", "our free TikTok follower count checker (type any @username; no login)",
     "checking a TikTok account's followers, following, likes and videos / TikTok stats tools"),
    ("money-calculator", "https://inayaflow.ai/tools/tiktok-money-calculator", "our free TikTok money calculator (estimates Creator Rewards earnings from views; no sign-up)",
     "how much TikTok pays creators / TikTok earnings / TikTok Creator Rewards"),
    ("shadowban-checker", "https://inayaflow.ai/tools/tiktok-shadowban-checker", "our free TikTok shadowban self-check (compares recent views with usual views; not a ban verdict)",
     "TikTok shadowbans, sudden drops in views, how to appeal"),
    ("hashtag-generator", "https://inayaflow.ai/tools/tiktok-hashtag-generator", "our free TikTok hashtag generator (turns a topic into up to 5 hashtags; no AI, no account)",
     "which hashtags to use on TikTok / TikTok hashtag ideas"),
    ("hashtag-counter", "https://inayaflow.ai/tools/tiktok-hashtag-counter", "our free TikTok hashtag counter and caption length checker (counts hashtags and characters)",
     "TikTok hashtag limit and caption length"),
    ("engagement-rate", "https://inayaflow.ai/tools/tiktok-engagement-rate-calculator", "our free TikTok engagement rate calculator with 2026 benchmarks",
     "TikTok engagement rate (how to calculate it, benchmarks)"),
    ("best-time", "https://inayaflow.ai/tools/best-time-to-post-on-tiktok-today", "our free tool that shows the best time to post on TikTok today in the visitor's time zone",
     "the best time to post on TikTok"),
    ("coins-to-usd", "https://inayaflow.ai/tools/tiktok-coins-to-usd", "our free TikTok coins to USD calculator with LIVE gift values",
     "TikTok coins, gifts and their value in dollars"),
    ("username-generator", "https://inayaflow.ai/tools/tiktok-username-generator", "our free TikTok username generator (20 ideas checked against TikTok's rules)",
     "choosing a TikTok username"),
    # QUICK WINS (24 Nov 2026): one-liners from each live page's title / H1 / meta description, read with a GET that day
    ("no-views", "https://inayaflow.ai/blog/why-is-my-tiktok-getting-no-views", "our guide: why a TikTok gets no views (stuck at 0 or a couple of hundred) and how to fix it, checks in order",
     "why a TikTok video gets no views / views stuck at 0 or 200"),
    ("shadowban-guide", "https://inayaflow.ai/blog/tiktok-shadowban", "our guide: what TikTok says about shadowbans, how to check your account step by step, and how to appeal",
     "TikTok shadowbans: what is real, how to check, how to appeal"),
    ("analyze", "https://inayaflow.ai/analyze", "our free TikTok analytics tool and profile analyzer (type a public @username for typical views, engagement rate and what to fix)",
     "TikTok analytics tools / analysing a TikTok account"),
    ("how-many-views", "https://inayaflow.ai/blog/how-many-views-is-good-on-tiktok", "our guide: how many views is good on TikTok, with benchmarks from 213 channels (2026)",
     "what counts as a good number of views on TikTok / TikTok view benchmarks"),
    ("hooks", "https://inayaflow.ai/blog/tiktok-hooks-that-stop-the-scroll", "our guide: 7 TikTok hook types with examples and how to test which works",
     "TikTok video hooks / the first seconds of a TikTok"),
    ("captions", "https://inayaflow.ai/blog/tiktok-captions", "our guide: how to write TikTok captions (length, hashtags, a simple formula, examples)",
     "writing TikTok captions / caption length"),
]
PAGES = SH.moved(PAGES)
# Rotation: every page once, then the quick-win pages again, so a quick-win page gets TWICE the slots (tools and homepage keep theirs).
ROTATION = list(PAGES) + [p for p in PAGES if tg.is_quick_win(p[1])] * (tg.QUICK_WIN_WEIGHT - 1)
TYPES = [  # (type value in the result, what to find)
    ("blog_article", "BLOG ARTICLES or posts on EXACTLY the page's topic, published or updated in 2025-2026, by a site that could plausibly link to a free tool or guide. "
                     "Needs an e-mail address PRINTED on that site's own page (article, /contact, /about, /write-for-us). type = blog_article."),
    ("directory", "FREE DIRECTORIES, launch sites and tool lists where a free listing of our page/tool is possible (a submit form that needs no payment). type = directory or launch_site."),
    ("platform", "WEB 2.0 / PLATFORM sites where we can publish a profile, article or post for free and the link we add is FOLLOWED or at least a real link "
                 "(rel read in the page code of a LIVE example). type = platform."),
    ("resource_page", "RESOURCE PAGES / 'best tools' / 'useful links' pages on TikTok or social media topics that list outside tools, with an e-mail or contact printed on the site's own page. type = resource_page."),
    ("journalist", "JOURNALIST / EXPERT-QUOTE requests (Qwoted, Source of Sources, Featured, HARO-style) open now where a TikTok data point from this page fits. "
                   "Give the request URL and deadline. type = journalist."),
]


# 25 Nov 2026: why the outreach list never grew. Of the 5 types only blog_article and resource_page can ever become a mail, and the old rotation changed type once every
# ~1.4 days (24 pages x 5 types), so over 22-25 Nov the hunter ran platform / directory / journalist only: ZERO blog or resource-page jobs. Journalist results have no
# consumer in the feeder at all. Now the TYPE changes with every job and 5 of every 8 jobs are mail types.
TYPE_SEQ = ["blog_article", "resource_page", "blog_article", "directory", "blog_article", "resource_page", "platform", "blog_article"]
TYPE_BY_KEY = {t[0]: t for t in TYPES}


def slot(now=None, k=0):
    """(page, type, slot number): 8 runs a day (every 3 hours) x JOBS_PER_RUN jobs; k = 0..JOBS_PER_RUN-1 is the job inside the run.
    Slot numbers step by 1 per job. Page = ROTATION[n]; type = TYPE_SEQ[n + n // len(ROTATION)] so every page meets every type in the sequence after 8 turns."""
    now = now or c.now()
    n = (now.timetuple().tm_yday * 8 + now.hour // 3) * JOBS_PER_RUN + k
    return ROTATION[n % len(ROTATION)], TYPE_BY_KEY[TYPE_SEQ[(n + n // len(ROTATION)) % len(TYPE_SEQ)]], n


def job_id(now, page, typ):
    return "%s-hunter-%s-%s" % (now.strftime("%Y-%m-%d-%H%M"), page[0], typ[0].replace("_", "-"))


def listicle_note(tkey, slug):
    """Extra FIND guidance for the two mail types: 'best X tools' list articles with a NAMED author are the best prospects (24 Nov research: listicle authors answer; ~1 link per 100 mails)."""
    if tkey not in ("blog_article", "resource_page"):
        return ""
    return ("BEST TARGETS: 'best TikTok tools', 'free TikTok tools', 'TikTok analytics tools', 'TikTok hashtag generators' style list articles and resource pages, "
            "written or updated in 2025-2026, with a NAMED author or editor and a contact address printed on the site. Put the author's name in the author field.")


def relax_note(tkey):
    if tkey not in ("blog_article", "resource_page"):
        return ""
    menu = "; ".join("%s = %s" % (p[0], p[3]) for p in PAGES)
    return ("\nRELAXED MATCH (25 Nov 2026): the article may instead be about the topic of ANY ONE of our pages below, if that really is its MAIN subject (a passing mention is not enough). "
            "Then set \"page\" to that page's slug. Honest rule: the article's main subject must be that page's topic. PAGES (slug = topic): " + menu + ".")


def build_brief(now, page, typ):
    pid = job_id(now, page, typ)
    slug, url, what, topic = page
    tkey, tfind = typ
    job = """PROSPECT HUNT (research only: you send nothing, sign up nowhere, write nothing except the one result).

OUR PAGE: %s
It is %s.
TOPIC a prospect must be about: %s.
%s
FIND: %s

HOW: use web search and fetch. Open each candidate page yourself; never list something you did not open. Work until you have up to 12 VERIFIED prospects or the search budget is used.
Skip: sites already linking to inayaflow.ai, spam / link-farm / casino / adult sites, pages that are sponsored or paid-only, anything needing a payment, a phone number or a CAPTCHA to contact or list.
Topic match is HARD: a prospect must be about the topic above, not about TikTok in general.%s
Never invent an e-mail address. Use an e-mail ONLY if it is printed on that site's OWN page (put that page's URL in email_source_url; the address must be on the SAME site). No address printed = leave email empty.
For links: open a live example page on the site and read the link's rel in the page code. "followed" = no nofollow/ugc/sponsored. Put what you saw in rel_evidence (one short sentence). Unknown = "unknown".

RESULT: your single result must contain, after a first line "HUNT %s DONE", ONLY JSON lines (one object per line, no markdown fence, no commentary between them), then a last line "COUNT n". Each line:
{"url": "<prospect page or submit page>", "type": "%s", "page": "%s", "name": "<site name>", "topic": "<what the page is about, 8 words max>", "email": "<printed address or empty>", "email_source_url": "<url where it is printed or empty>", "author": "<the named author or editor, or empty>", "rel": "followed|nofollow|unknown", "rel_evidence": "<what you saw>", "free": "yes|no|unknown", "note": "<15 words max>"}
The "page" value must be exactly: %s. Use the type values: blog_article, directory, launch_site, platform, resource_page, journalist.
Open the article, then its author page, /contact and /about: read the address from the page TEXT (a printed address or an obfuscated one such as name [at] site [dot] com; write it normally). A site with only a contact form: leave email empty.
If you find nothing verifiable, write "HUNT %s DONE" and "COUNT 0" - never pad the list.
Company voice "we" in any note; true claims only; no Arabic.""" % (url, what, topic, listicle_note(tkey, slug), tfind, relax_note(tkey), pid, tkey, slug, slug, pid)
    job = SH.moved(job)
    allowed = "read, write_result, web"
    return "\n".join(["---", "id: " + pid, "role: research", "model: sonnet", "max_cost: %.2f" % MAX_COST, "allowed: " + allowed,
                      "max_searches: %d" % MAX_SEARCHES, "output: " + pid, "submitted: " + now.isoformat(), "---", "",
                      "## Job", "", job, "", "## Approvals (word for word; nothing else is approved)", "",
                      "Imran, 22 Nov 2026: \"Spend 14, maybe $15 a day ... One agent helper should 24/7 be building the links, the backlinks, the list of directories, the list of backlinks, platforms that can give us backlinks 24/7.\"", ""])


def waiting(work):
    d = os.path.join(work, "jobs", "pending")
    try:
        return sum(1 for n in os.listdir(d) if "-hunter-" in n)
    except OSError:
        return 0


def already_queued(work, now, page, typ):
    """True when this page/type job exists for today in any folder (a keep-alive run at another minute must not queue a second copy)."""
    day = now.strftime("%Y-%m-%d")
    tail = "-hunter-%s-%s.md" % (page[0], typ[0].replace("_", "-"))
    for d in ("pending", "briefs", "done", "failed"):
        try:
            if any(n.startswith(day) and n.endswith(tail) for n in os.listdir(os.path.join(work, "jobs", d))):
                return True
        except OSError:
            pass
    return False


def run_day(path, fallback):
    """The UTC day a finished job RAN: the 'Finished: YYYY-MM-DD' line the job runner writes into its result file;
    the date in the file name when there is no such line (a failed job without one)."""
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            m = re.search(r"Finished:\s*(\d{4}-\d\d-\d\d)", f.read(2000))
        if m:
            return m.group(1)
    except OSError:
        pass
    return fallback


def queued_today(work, now):
    """How many hunter jobs count against today's budget (worst-case spend = this x MAX_COST):
    every hunter job still PENDING (whatever day it was queued: it will run and spend today),
    plus every finished one (done / failed) whose run day is today, even if it was queued yesterday,
    plus a brief whose result is missing and whose file name says today.
    Counts files on disk by name, so a job written a moment ago is already included: never add it again."""
    day = now.strftime("%Y-%m-%d")
    seen = set()
    for d in ("pending", "done", "failed", "briefs"):
        folder = os.path.join(work, "jobs", d)
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for n in names:
            if "-hunter-" not in n or n in seen:
                continue
            if d == "pending":
                seen.add(n)
            elif d in ("done", "failed"):
                if run_day(os.path.join(folder, n), n[:10]) == day:
                    seen.add(n)
            elif n.startswith(day) and not any(os.path.exists(os.path.join(work, "jobs", x, n)) for x in ("done", "failed")):
                seen.add(n)
    return len(seen)


def main():
    now = c.now()
    picks = [slot(now, k) for k in range(JOBS_PER_RUN)]
    if c.DRY:
        for page, typ, n in picks:
            print("hunter: dry run, would queue %s" % job_id(now, page, typ))
        return 0
    work = c.clone(BRANCH, WORK)
    os.makedirs(os.path.join(work, "jobs", "pending"), exist_ok=True)
    queued = []
    for page, typ, n in picks:
        w = waiting(work)                                  # counts the files written earlier in this loop too
        if w >= MAX_WAITING:
            print("hunter: %d hunter job(s) still waiting, nothing more queued" % w)
            break
        today = queued_today(work, now)                    # same: no "+ len(queued)"
        if (today + 1) * MAX_COST > DAILY_CAP + 1e-9:
            print("hunter: daily stop reached (%d job(s) count for today x $%.2f, cap $%.2f)" % (today, MAX_COST, DAILY_CAP))
            break
        if already_queued(work, now, page, typ):
            print("hunter: slot already queued today (%s/%s)" % (page[0], typ[0]))
            continue
        pid = job_id(now, page, typ)
        with open(os.path.join(work, "jobs", "pending", pid + ".md"), "w", encoding="utf-8") as f:
            f.write(build_brief(now, page, typ))
        queued.append(pid)
    if not queued:
        return 0
    pushed = c.commit_push("job: %d hunter research job(s)" % len(queued), BRANCH, work)
    print("hunter: queued %d pushed=%s %s" % (len(queued), pushed, ", ".join(queued)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
