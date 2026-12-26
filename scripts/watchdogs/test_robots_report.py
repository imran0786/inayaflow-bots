import datetime, json, os, re, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
for _k in ("DRY_RUN", "PRINT_REPORT", "FIXTURE_DIR"):
    os.environ.pop(_k, None)
import robots_report as rr  # noqa: E402

UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 12, 13, 7, 30, tzinfo=UTC)
DAY = datetime.date(2026, 12, 12)


def ts(y, m, d, h=12):
    return int(datetime.datetime(y, m, d, h, tzinfo=UTC).timestamp())


GITLOG = "\n".join([
    "@@%d|SEO new guide: best TikTok caption generators (2026)" % ts(2026, 12, 12, 22),
    "A\tcontent/blog/best-tiktok-caption-generators.mdx",
    "",
    "@@%d|SEO upgrade: best TikTok script generators, add rows" % ts(2026, 12, 12, 23),
    "M\tcontent/blog/best-tiktok-script-generators.mdx",
    "",
    "@@%d|SEO upgrades: exact searches as H3 on views, disclosure, fyp guides" % ts(2026, 12, 12, 18),
    "M\tcontent/blog/views.mdx",
    "M\tcontent/blog/disclosure.mdx",
    "M\tcontent/blog/best-tiktok-caption-generators.mdx",     # added the same day: a new guide, not an upgrade
    "",
    "@@%d|Hashtag generators guide: link the renamed SEO tools guide" % ts(2026, 12, 12, 21),
    "M\tcontent/blog/hashtag.mdx",                                # not an "SEO upgrade" commit: not counted
    "",
    "@@%d|robot: robot/2026-12-12-tool-pages-up-1b (cloud code job)" % ts(2026, 12, 12, 20),
    "M\tapp/tools/tiktok-engagement-rate-calculator/page.tsx",
    "M\tlib/engagementRateCopy.ts",
    "M\ttests/toolPagesUp1b.test.mjs",
    "",
    "@@%d|Guide bar: scroll fix" % ts(2026, 12, 12, 19),
    "M\tlib/captionGeneratorCopy.ts",                             # subject is not about tools/buyer pages: not counted
    "",
    "@@%d|SEO new guide: older one" % ts(2026, 12, 11, 12),
    "A\tcontent/blog/older.mdx",
])


def run(mins_ago, conclusion="success", status="completed"):
    t = NOW - datetime.timedelta(minutes=mins_ago)
    return {"created_at": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "status": status, "conclusion": conclusion}


class Guides(unittest.TestCase):
    def test_counts(self):
        g = rr.guide_counts(rr.parse_git_log(GITLOG), DAY)
        self.assertEqual(g["new"], ["best-tiktok-caption-generators"])
        self.assertEqual(sorted(g["upgrades"]), ["best-tiktok-script-generators", "disclosure", "views"])
        self.assertEqual(sorted(g["buyer"]), ["copy:engagementRate", "tool:tiktok-engagement-rate-calculator"])

    def test_other_day_not_counted(self):
        g = rr.guide_counts(rr.parse_git_log(GITLOG), datetime.date(2026, 12, 11))
        self.assertEqual(g["new"], ["older"])

    def test_commit_time_is_utc(self):
        c = rr.parse_git_log("@@%d|x" % ts(2026, 12, 12, 23))[0]
        self.assertEqual(c["t"].tzinfo, UTC)
        self.assertEqual(c["t"].date(), DAY)

    def test_target_lines(self):
        self.assertEqual(rr.target_line("New guides", 4, 5, "")["status"], "RED")
        self.assertEqual(rr.target_line("New guides", 5, 5, "")["status"], "GREEN")


class Runs(unittest.TestCase):
    def test_not_run_is_red(self):
        self.assertEqual(rr.run_verdict("x.yml", [run(60 * 30)], NOW)[0], "RED")
        self.assertEqual(rr.run_verdict("x.yml", [], NOW)[0], "RED")

    def test_newest_failed_is_red(self):
        st, why, _ = rr.run_verdict("x.yml", [run(30, "failure"), run(90)], NOW)
        self.assertEqual(st, "RED")
        self.assertIn("FAILED", why)

    def test_some_failures_amber(self):
        self.assertEqual(rr.run_verdict("x.yml", [run(30), run(90, "failure")], NOW)[0], "AMBER")

    def test_green(self):
        self.assertEqual(rr.run_verdict("x.yml", [run(30), run(90)], NOW)[0], "GREEN")

    def test_paused_is_off_not_red(self):
        self.assertEqual(rr.run_verdict("hunter.yml", [], NOW, paused={"hunter.yml"})[0], "OFF")

    def test_cancelled_and_skipped_do_not_count_as_runs(self):
        self.assertEqual(rr.run_verdict("x.yml", [run(30, "cancelled"), run(40, "skipped")], NOW)[0], "RED")

    def test_running_now_with_good_history(self):
        self.assertEqual(rr.run_verdict("x.yml", [run(1, None, "in_progress"), run(60)], NOW)[0], "GREEN")


INPUTS = {
    "commits": rr.parse_git_log(GITLOG),
    "runs": {"email-replier.yml": [run(5), run(10)], "outbox.yml": [run(5)], "inbox-digest.yml": [run(30)],
             "link-checker.yml": [run(600)], "hunter.yml": [], "mail-router.yml": []},
    "replier_log": "| date | from domain | category | action | summary |\n|---|---|---|---|---|\n"
                   "| 2026-12-12 | a.com | YES_SWAP | SENT reply | x |\n| 2026-12-12 | b.com | AUTO_ACK | no reply | y |\n"
                   "| 2026-12-11 | c.com | YES_SWAP | SENT reply | z |\n",
    "for_imran": "| date | from domain | category | summary |\n|---|---|---|---|\n| 2026-12-12 | v.com | MONEY_DEAL_OTHER | offer |\n",
    "actions_open": "Counts: FOR IMRAN 13, OPEN 15, REPLIED 3.",
    "router_log": "| date (UTC) | from | subject | bucket | reason | who acts |\n|---|---|---|---|---|---|\n| 12-12 23:36 | x | y | B | r | Imran |\n",
    "inbox_digest": "Updated 2026-12-13 06:43 UTC. Last 72 hours.",
    "live_links": "# Live links check (last run 2026-12-11)",
    "live_links_new": "| date | site | link rel | listing URL |\n|---|---|---|---|\n| 2026-12-12 | a.com | followed | u |\n| 2026-12-12 | b.com | no link | u |\n",
    "watchdog_section": "## BACKLINKS (watchdog 2026-12-12, ...)\n- Outside sites with a live FOLLOWED link now: **21** (vs yesterday +0, vs 7 days n/a).",
    "badge_json": json.dumps({"date": "2026-12-13", "counts": {"sites": 30, "followed": 20, "nofollow": 2, "not_listed": 3, "pending": 5, "blocked": 0, "unknown_url": 0},
                              "not_followed_names": ["The App Tools", "AIXList"]}),
    "outbox_sent": {"outbox/sent/a.json": json.dumps({"sent_at": "20261212T101010Z"}), "outbox/sent/b.json": json.dumps({"sent_at": "20261211T101010Z"})},
    "outbox_failed": {},
    "outbox_pending_n": 0,
    "social": {"source": "repo", "seo_report": "## 06:07 run\n## 12:07 run\n## 18:07 run\n",
               "today_md": "## PIPELINE: DO FIRST (2026-12-12 19:15 UTC)\n", "accounts": "## Scheduled run 2026-12-12 20:00 UK (ran)\n"},
}
ROBOTS = [("email-replier.yml", 5, {}), ("outbox.yml", 10, {}), ("inbox-digest.yml", 60, {}), ("link-checker.yml", 1440, {}),
          ("hunter.yml", 180, {}), ("mail-router.yml", 10, {}), ("robots-report.yml", 1440, {})]


class Email(unittest.TestCase):
    def setUp(self):
        self.subj, self.body, self.counts = rr.build(INPUTS, NOW, ROBOTS, {"hunter.yml"})

    def test_subject_has_counts_and_date(self):
        self.assertTrue(self.subj.startswith("ViralRocket robots report 2026-12-12:"))
        self.assertIn("%d RED" % self.counts["RED"], self.subj)

    def test_guide_lines(self):
        self.assertRegex(self.body, r"RED  +New guides: 1 of 5")
        self.assertRegex(self.body, r"RED  +Guide upgrades: 3 of 6")
        self.assertRegex(self.body, r"GREEN +Buyer / tool page upgrades: 2 of 2")

    def test_robot_lines(self):
        self.assertRegex(self.body, r"GREEN +Email replier .*2 mails handled, 1 replies sent")
        self.assertRegex(self.body, r"OFF  +Prospect hunter: paused on purpose")
        self.assertRegex(self.body, r"RED  +Link checker .*old \(last 2026-12-11\)")       # ran, but its file is from the day before
        self.assertRegex(self.body, r"RED  +Mail router .*did not run")
        self.assertNotIn("This daily report", self.body)

    def test_red_first_block(self):
        i, j = self.body.index("RED first:"), self.body.index("GUIDES AND TOOL PAGES")
        self.assertLess(i, j)

    def test_emails_backlinks_badges_offline(self):
        self.assertIn("Replies sent by the robots yesterday: 1", self.body)
        self.assertIn("Waiting for Imran: 13 mails (new yesterday: 1)", self.body)
        self.assertRegex(self.body, r"RED  +New outside FOLLOWED links found yesterday: 1 \(target 5-10\)")
        self.assertRegex(self.body, r"AMBER +Badges on the homepage \(2026-12-13\): 30 sites; FOLLOWED 20, NOT followed 2, NOT listed 3")
        self.assertRegex(self.body, r"GREEN +SEO routine \(claude.ai\): report for 2026-12-12 has 3 runs")
        self.assertRegex(self.body, r"GREEN +Pipeline routine \(claude.ai\): last DO FIRST block 2026-12-12 19:15")
        self.assertRegex(self.body, r"GREEN +Chrome task .*2026-12-12")

    def test_no_email_address_anywhere(self):
        self.assertNotRegex(self.body, r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}")


class Missing(unittest.TestCase):
    def test_nothing_readable_is_never_green(self):
        subj, body, counts = rr.build({"commits": None, "runs": {}, "social": {}}, NOW, [("email-replier.yml", 5, {})], set())
        self.assertIn("genie main history not readable", body)
        self.assertIn("run list not readable", body)
        self.assertIn("no badge watchdog report yet", body)
        self.assertIn("evidence files not readable", body)
        self.assertEqual(counts["GREEN"], 0)

    def test_missing_workflow_is_red(self):
        lines = rr.robot_lines({"runs": {"x.yml": rr.MISSING}}, NOW, [("x.yml", 60, {})], set())
        self.assertEqual(lines[0]["status"], "RED")
        self.assertIn("not found", lines[0]["text"])

    def test_one_badge_line_from_the_backlink_watchdog(self):
        sec = ("## BACKLINKS (watchdog 2026-12-15, follow-ups ON)\n\n- BADGES: 41 shown / 26 followed / 6 wait for launch (next: nicklaunches.com re-read 2026-12-21) / "
               "3 need us / 2 no answer (chasing 2, 3 mails sent 0) / 4 unchecked. Changed since the last run: aixlist.com chase -> followed.\n")
        L = rr.badge_one_line({"watchdog_section": sec})
        self.assertEqual(L[0]["status"], rr.AMBER)
        self.assertIn("41 shown / 26 followed / 6 wait for launch", L[0]["text"])
        self.assertIn("aixlist.com chase -> followed", L[0]["text"])
        ok = rr.badge_one_line({"watchdog_section": sec.replace("3 need us", "0 need us").replace("2 no answer", "0 no answer")})
        self.assertEqual(ok[0]["status"], rr.GREEN)
        self.assertEqual(rr.badge_one_line({"watchdog_section": None}), [])
        self.assertEqual(rr.badge_lines({"watchdog_section": sec, "badge_json": None}, None)[0]["text"][:11], "Badge sites")

    def test_old_badge_report_red(self):
        inp = dict(INPUTS, badge_json=json.dumps({"date": "2026-12-10", "counts": {"sites": 1}}))
        self.assertEqual(rr.badge_lines(inp, DAY)[0]["status"], "RED")

    def test_pipeline_old_is_red(self):
        inp = {"social": {"source": "repo", "today_md": "## PIPELINE: DO FIRST (2026-12-10 19:15 UTC)", "seo_report": "", "accounts": ""}}
        lines = rr.offline_lines(inp, NOW)
        self.assertEqual([x["status"] for x in lines], ["RED", "RED", "RED"])

    def test_bad_chrome_date_is_red_not_a_crash(self):
        inp = {"social": dict(INPUTS["social"], accounts="## Scheduled run 2026-13-45 20:00 UK")}
        self.assertEqual(rr.offline_lines(inp, NOW)[2]["status"], "RED")

    def test_snapshot_source_is_named(self):
        inp = {"social": dict(INPUTS["social"], source="docs copy up to 2026-12-12")}
        self.assertIn("source: the job runner", rr.offline_lines(inp, NOW)[0]["text"])

    def test_outbox_failure_is_red(self):
        inp = dict(INPUTS, outbox_failed={"outbox/failed/x.json": json.dumps({"failed_at": "20261212T090000Z"})})
        lines = rr.robot_lines(inp, NOW, [("outbox.yml", 10, {})], set())
        self.assertEqual(lines[0]["status"], "RED")
        self.assertIn("1 failed", lines[0]["text"])


def _git(*a, cwd=None):
    import subprocess
    r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r


class CiReaders(unittest.TestCase):
    """CI-like (13 Dec, first real run read nothing): a real git remote with the private branches, NO FIXTURE_DIR, no local files.
    Every reader must get its file; a missing branch or file must come back as None (= AMBER "could not read"), never as ""."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.tmp = tempfile.mkdtemp()
        src = os.path.join(cls.tmp, "src")
        os.makedirs(src)
        _git("init", "-q", "-b", "ops-reports", cwd=src)
        _git("config", "user.email", "t@example.com", cwd=src)
        _git("config", "user.name", "t", cwd=src)
        branches = {
            "ops-reports": {"ops/actions_open.md": "Counts: FOR IMRAN 2, OPEN 4.", "ops/funnel_daily.md": "Made 2026-12-12 23:17 UTC",
                            "ops/backlink_batch_log.md": "# log"},
            "ops-email-logs": {"ops/email_replier_log.md": INPUTS["replier_log"], "ops/for_imran.md": INPUTS["for_imran"]},
            "ops-mail-router": {"ops/mail_router_log.md": INPUTS["router_log"]},
            "ops-inbox-digest": {"ops/inbox_digest.md": "Updated 2026-12-13 06:43 UTC."},
            "ops-directory-logs": {"ops/live_links.md": "# Live links check (last run 2026-12-12)", "ops/live_links_new.md": INPUTS["live_links_new"],
                                   "ops/backlink_watchdog_section.md": INPUTS["watchdog_section"], "ops/badge_watchdog.json": INPUTS["badge_json"]},
            "ops-jobs": {"jobs/status.md": "| 2026-12-12 20:13 | j1 | DONE | x |", "context/docs/board/TODAY.md": "## PIPELINE: DO FIRST (2026-12-12 19:15 UTC)",
                         "context/docs/seo/ACCOUNTS_AND_LISTINGS.md": "## Scheduled run 2026-12-12 20:00 UK",
                         "context/docs/seo/reports/2026-12-12.md": "## 06:07 run\n## 12:07 run\n## 18:07 run\n"},
            "ops-outbox": {"outbox/sent/a.json": json.dumps({"sent_at": "20261212T101010Z"}), "outbox/pending/b.json": "{}"},
        }
        first = True
        for br, files in branches.items():
            if not first:
                _git("checkout", "-q", "--orphan", br, cwd=src)
                _git("rm", "-rqf", ".", cwd=src)
            first = False
            for path, text in files.items():
                full = os.path.join(src, path)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                open(full, "w", encoding="utf-8").write(text)
            _git("add", "-A", cwd=src)
            _git("commit", "-q", "-m", br, cwd=src)
        cls.remote = "file://" + src.replace("\\", "/")
        cls.saved = (os.environ.get("REPORT_REMOTE"), rr.c.FIXTURE_DIR)
        os.environ["REPORT_REMOTE"] = cls.remote
        rr.c.FIXTURE_DIR = ""
        cls.reader = rr.PrivateReader(os.path.join(cls.tmp, "work"))

    @classmethod
    def tearDownClass(cls):
        import shutil
        if cls.saved[0] is None:
            os.environ.pop("REPORT_REMOTE", None)
        else:
            os.environ["REPORT_REMOTE"] = cls.saved[0]
        rr.c.FIXTURE_DIR = cls.saved[1]
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_every_private_reader_reads_its_file(self):
        inp = rr.read_private(self.reader)
        for k in ("replier_log", "for_imran", "router_log", "actions_open", "batch_log", "funnel", "inbox_digest", "live_links",
                  "live_links_new", "watchdog_section", "badge_json", "jobs_status"):
            self.assertTrue(inp[k], k)
        self.assertEqual(len(inp["outbox_sent"]), 1)
        self.assertEqual(inp["outbox_pending_n"], 1)

    def test_missing_branch_or_file_is_none_not_empty(self):
        inp = rr.read_private(self.reader)
        self.assertIsNone(inp["platform_log"])                    # branch ops-platform-poster does not exist here
        self.assertIsNone(inp["journalist_log"])                  # branch exists, file does not
        self.assertIsNone(self.reader.tree("ops-nothing", ["x"]))

    def test_social_falls_back_to_the_job_runner_copy_and_names_it(self):
        os.environ.pop("SOCIAL_READ_TOKEN", None)
        os.environ.pop("SOCIAL_LOCAL_DIR", None)
        soc = rr.social_inputs(NOW, self.reader)
        self.assertTrue(soc["source"].startswith("docs copy on genie ops-jobs"))
        self.assertIn("06:07 run", soc["seo_report"])

    def test_report_from_ci_reads_has_no_false_red(self):
        inp = rr.read_private(self.reader)
        inp.update({"commits": rr.parse_git_log(GITLOG), "social": rr.social_inputs(NOW, self.reader), "contact_rows": 0,
                    "runs": {w: [run(30)] for w in ("inbox-digest.yml", "funnel-daily.yml", "link-checker.yml", "backlink-watchdog.yml",
                                                     "badge-watchdog.yml", "email-replier.yml")}})
        robots = [(w, 1440, {}) for w in inp["runs"]]
        subj, body, counts = rr.build(inp, NOW, robots, set())
        for w in ("Inbox digest", "Daily funnel", "Link checker", "Backlink watchdog", "Badge watchdog"):
            line = next(l for l in body.splitlines() if w in l and "ran " in l)
            self.assertTrue(line.startswith("GREEN"), line)
        self.assertIn("Waiting for Imran: 2 mails", body)
        self.assertNotIn("could not read", body)
        self.assertNotIn("evidence files not readable", body)

    def test_unreadable_output_is_amber_never_red(self):
        inp = {"runs": {"inbox-digest.yml": [run(30)], "email-replier.yml": [run(30)], "badge-watchdog.yml": [run(30)]}}
        lines = rr.robot_lines(inp, NOW, [(w, 60, {}) for w in inp["runs"]], set())
        self.assertEqual([x["status"] for x in lines], ["AMBER"] * 3)
        self.assertTrue(all("could not read" in x["text"] for x in lines))
        self.assertEqual(rr.badge_lines({}, DAY)[0]["status"], "AMBER")
        self.assertEqual(rr.email_lines({}, DAY)[0]["status"], "AMBER")
        self.assertEqual(rr.backlink_lines({}, DAY)[0]["status"], "AMBER")

    def test_old_copy_never_red(self):
        inp = {"social": {"source": "docs copy on genie ops-jobs up to 2026-12-01", "today_md": "## PIPELINE: DO FIRST (2026-12-01 19:15 UTC)",
                          "seo_report": "", "accounts": ""}}
        self.assertEqual({x["status"] for x in rr.offline_lines(inp, NOW)}, {"AMBER"})


class ContactForm(unittest.TestCase):
    """25 Dec 2026 (board row 1003): what people wrote on our contact form is in the 07:30 report."""
    LOG = ("| date (UTC) | from | subject | bucket | reason | who acts |\n|---|---|---|---|---|---|\n"
           "| 12-12 19:26 | pat@example.com (our contact form) | New contact message (general) from pat@example.com | OTHER_NEEDS_IMRAN | our contact form: a person wrote | Imran |\n"
           "| 12-12 09:00 | x | Some other mail | OTHER_NEEDS_IMRAN | r | Imran |\n"
           "| 12-11 19:26 | y | New contact message (bug) from old@example.com | OTHER_NEEDS_IMRAN | our contact form: a person wrote | Imran |\n")

    def lines(self, **inp):
        return [(x["status"], x["text"]) for x in rr.contact_lines(inp, DAY)]

    def test_lines(self):
        first = ("AMBER", "Messages from people on our contact form yesterday: 1")
        answer = ("AMBER", "Answer this person: New contact message (general) from pat@example.com")
        self.assertEqual(self.lines(router_log=self.LOG, contact_rows=1), [first, answer])
        self.assertEqual(self.lines(router_log="", contact_rows=0), [("GREEN", "Messages from people on our contact form yesterday: 0")])
        # a row without a mail (the notice mail failed) is never silent
        lost = self.lines(router_log=self.LOG, contact_rows=3)
        self.assertEqual(lost[0][1][-3:], ": 3")
        self.assertEqual(lost[-1][0], "RED")
        self.assertIn("2 contact form message(s) without a mail", lost[-1][1])
        # not readable is said, never shown as "none"
        self.assertEqual(self.lines(router_log=self.LOG)[0][1], first[1] + " (could not read the database count)")
        self.assertEqual(self.lines()[0], ("AMBER", "Messages from people on our contact form yesterday: 0 (could not read the mail router's log and the database count)"))

    def test_in_the_email(self):
        body = rr.build(dict(INPUTS, router_log=self.LOG, contact_rows=1), NOW, ROBOTS, set())[1]
        self.assertIn("New contact message (general) from pat@example.com", body.split("\nEMAILS\n")[1].split("\n\n")[0])

    def test_tikhub_alert_is_red_and_first(self):
        row = "| 12-%s | ViralRocket alerts <creators@inayaflow.ai> | TikHub alert: %s | OTHER_NEEDS_IMRAN | our own alert: TikHub balance or spending | Imran |\n"
        log = self.LOG + row % ("12 21:05", "$4.20 left, top up soon") + row % ("13 06:05", "only $0.80 left, top up now") + row % ("11 21:05", "old one")
        L = [(x["status"], x["text"]) for x in rr.email_lines({"router_log": log, "contact_rows": 1}, DAY)]
        self.assertEqual(L[:2], [("RED", "12-13 06:05 UTC: TikHub alert: only $0.80 left, top up now"), ("RED", "12-12 21:05 UTC: TikHub alert: $4.20 left, top up soon")])
        self.assertNotIn("old one", str(L))
        self.assertEqual(rr.alert_lines({}, DAY), [])

    def test_count_reads_one_number(self):
        import io
        env = {"SUPABASE_URL": "https://db.example.com/", "SUPABASE_ANON_KEY": "k", "FUNNEL_READ_TOKEN": "t"}
        got = {}
        def opener(req, timeout):
            got.update(json.loads(req.data), url=req.full_url)
            return io.BytesIO(b"2")
        self.assertEqual(rr.contact_count(DAY, env, opener), 2)
        self.assertEqual(got, {"p_token": "t", "p_day": "2026-12-12", "url": "https://db.example.com/rest/v1/rpc/ops_contact_count"})
        def broken(req, timeout):
            raise OSError("down")
        self.assertIsNone(rr.contact_count(DAY, env, broken))
        self.assertIsNone(rr.contact_count(DAY, {}, opener))

    def test_sql_gives_a_number_only(self):
        sql = open(os.path.join(HERE, "..", "..", "sql", "ROBOTS_CONTACT_COUNT_v1.sql"), encoding="utf-8").read()
        self.assertIn("returns integer", sql)
        self.assertIn("raise exception 'not allowed'", sql)
        self.assertIn("revoke all on function public.ops_contact_count(text, date) from public, anon, authenticated;", sql)


class Delivery(unittest.TestCase):
    def test_job_shape_matches_the_outbox(self):
        saved = sys.modules.pop("common")
        sys.path.insert(0, os.path.join(HERE, "..", "outbox"))
        try:
            import send
        finally:
            sys.path.pop(0)
            sys.modules["common"] = saved
        job = rr.outbox_job(DAY, "s", "b", ["x@example.com"])
        self.assertEqual(job["id"], "robots-report-20261212")
        self.assertIsNone(send.validate(job, "/nonexistent"))

    def test_recipients_only_from_config_and_validated(self):
        self.assertEqual(rr.valid_recipients({}), [])
        self.assertEqual(rr.valid_recipients({"daily_robots_report": ["bad", "a@b.co", "c@d.com, e@f.com"]}), ["a@b.co"])

    def test_no_address_in_public_code(self):
        for f in os.listdir(HERE):
            if f.endswith((".py", ".yml")):
                text = open(os.path.join(HERE, f), encoding="utf-8").read()
                for a in re.findall(r"(?<![%\w.+-])[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}", text):
                    self.assertTrue(a.endswith(("@example.com", "@b.co", "@d.com", "@f.com", "@inayaflow.ai", "@users.noreply.github.com")) or a == "x@example.com", (f, a))

    def test_workflow(self):
        wf = open(os.path.join(HERE, "..", "..", ".github", "workflows", "robots-report.yml"), encoding="utf-8").read()
        self.assertIn('cron: "30 7 * * *"', wf)
        self.assertNotIn("PRINT_REPORT", wf)                    # the rendered email never reaches the public log
        self.assertIn("actions: read", wf)
        self.assertNotIn("contents: write", wf)



class Repairs(unittest.TestCase):
    """15 Dec 2026 (board row 660): the REPAIRS section."""

    def test_repairs_section(self):
        log = ("| time UTC | robot | action | result | why |\n|---|---|---|---|---|\n"
               "| 2026-12-13 05:29 | outbox.yml | rerun | re-run started | newest run failure (try 1 of 2 today) |\n"
               "| 2026-12-11 05:29 | reader.yml | rerun | re-run started | old |\n")
        st = json.dumps({"last_run": "2026-12-13 07:29", "still_red": [{"wf": "outbox.yml", "why": "still failing after 2 re-runs today", "since": "2026-12-13 06:29"}],
                         "left_alone": ["reader.yml"]})
        L = rr.repair_lines({"repair_log": log, "repair_state": st}, NOW)
        text = "\n".join("%s %s" % (x["status"], x["text"]) for x in L)
        self.assertIn("AMBER Repairs in the last 24 h: 1 (rerun 1)", text)
        self.assertIn("RED STILL RED after the repair robot's tries: Outbox (sends our mail from contact@): still failing", text)
        self.assertIn("NOT on the paused list: Reader", text)
        self.assertNotIn("old)", text)

    def test_repair_robot_not_running_is_red(self):
        L = rr.repair_lines({"repair_log": "", "repair_state": json.dumps({"last_run": "2026-12-12 20:00"})}, NOW)
        self.assertEqual(L[0]["status"], "RED")
        self.assertEqual(rr.repair_lines({}, NOW)[0]["status"], "AMBER")

    def test_outreach_off_is_said_on_the_batch_line(self):
        o = rr.robot_outputs({"batch_log": "", "outbox_sent": {}, "outreach_off": "outreach mails switched OFF on purpose"}, DAY, NOW)
        self.assertIn("switched OFF on purpose", o["backlink-batch.yml"][1])
        self.assertIsNone(o["backlink-batch.yml"][0])

if __name__ == "__main__":
    unittest.main()
