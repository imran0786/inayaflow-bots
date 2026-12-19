import datetime, json, os, shutil, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
for _k in ("DRY_RUN", "LOGS_DIR", "GENIE_MAIN_DIR", "REQ_GAP"):
    os.environ.pop(_k, None)
import badge_watchdog as bw  # noqa: E402

T = datetime.date(2026, 12, 13)

FEATURED = """export const FEATURED_ON: FeaturedBadge[] = [
  {
    primary: true,
    name: 'Fazier',
    href: 'https://fazier.com',
    img: 'https://fazier.com/badge.svg',
  },
  {
    name: 'Nick Launches (follower checker)',
    href: 'https://nicklaunches.com/products/a/',
    img: 'x',
  },
  {
    name: 'Nick Launches',
    href: "https://nicklaunches.com/?ref=badge",
    img: 'x',
  },
  {
    name: 'The App Tools',
    href: 'https://theapptools.com/ai/inayaflow',
    img: 'x',
  },
]
"""
ROW = """
            {primary.map((b) => <Badge key={b.href} b={b} />)}
            <a href={b.href} rel={b.rel ?? 'dofollow'}>x</a>
            <a href="https://topaihubs.com" className="hover:text-[#22C55E] transition">TopAIHubs</a>
            <a href="https://inayaflow.ai/featured" className="x">Our page</a>
"""


def obs(state, rel="", noindex=False, http=200, why=""):
    return {"state": state, "rel": rel, "noindex": noindex, "http": http, "why": why}


class Source(unittest.TestCase):
    def test_badges_and_text_links(self):
        bl = bw.badges_from_source(FEATURED, ROW)
        self.assertEqual([b["name"] for b in bl], ["Fazier", "Nick Launches (follower checker)", "Nick Launches", "The App Tools", "TopAIHubs"])
        self.assertEqual([b["kind"] for b in bl][-1], "text")

    def test_own_links_and_dynamic_hrefs_left_out(self):
        hrefs = [b["href"] for b in bw.badges_from_source(FEATURED, ROW)]
        self.assertFalse(any("inayaflow.ai" in h for h in hrefs))
        self.assertFalse(any("{" in h for h in hrefs))

    def test_sites_group_by_domain(self):
        s = bw.sites(bw.badges_from_source(FEATURED, ROW))
        self.assertEqual(len(s), 4)
        self.assertEqual(len(s["nicklaunches.com"]["hrefs"]), 2)


class Verdict(unittest.TestCase):
    E = {"listings": ["https://a.com/p"]}

    def test_one_followed_listing_wins(self):
        self.assertEqual(bw.site_verdict([obs("NOFOLLOW", "nofollow"), obs("FOLLOWED")], self.E, T)[0], "FOLLOWED")

    def test_nofollow(self):
        st, det = bw.site_verdict([obs("NOFOLLOW", "nofollow", noindex=True)], self.E, T)
        self.assertEqual(st, "NOFOLLOW")
        self.assertIn("NOINDEX", det)

    def test_pending_before_launch_date_even_without_url(self):
        self.assertEqual(bw.site_verdict([obs("NOT_FOUND", http=404)], dict(self.E, check_after="2026-12-27"), T)[0], "PENDING")
        self.assertEqual(bw.site_verdict([], {"listings": [], "check_after": "2027-01-21"}, T)[0], "PENDING")

    def test_after_launch_date_judged_normally(self):
        self.assertEqual(bw.site_verdict([obs("NOT_FOUND", http=404)], dict(self.E, check_after="2026-12-12"), T)[0], "NOT_LISTED")

    def test_followed_before_launch_date_is_followed(self):
        self.assertEqual(bw.site_verdict([obs("FOLLOWED")], dict(self.E, check_after="2027-01-01"), T)[0], "FOLLOWED")

    def test_no_url(self):
        self.assertEqual(bw.site_verdict([], {}, T)[0], "NO_URL")

    def test_bot_wall_is_blocked_not_bad(self):
        self.assertEqual(bw.site_verdict([obs("BLOCKED"), obs("UNREACHABLE", http=0)], self.E, T)[0], "BLOCKED")

    def test_unsure_is_not_listed_with_reason(self):
        st, det = bw.site_verdict([obs("UNSURE", why="no link to us in the page code")], self.E, T)
        self.assertEqual(st, "NOT_LISTED")
        self.assertIn("no link to us", det)


class Memory(unittest.TestCase):
    def test_bad_days_count_and_clear(self):
        st = {}
        bw.remember(st, "a.com", "NOFOLLOW", "2026-12-10")
        bw.remember(st, "a.com", "NOFOLLOW", "2026-12-13")
        self.assertEqual(bw.bad_days(st["a.com"], T), 3)
        bw.remember(st, "a.com", "FOLLOWED", "2026-12-14")
        self.assertEqual(bw.bad_days(st["a.com"], T), 0)

    def test_status_change_restarts_the_clock(self):
        st = {}
        bw.remember(st, "a.com", "NOT_LISTED", "2026-12-01")
        bw.remember(st, "a.com", "NOFOLLOW", "2026-12-12")
        self.assertEqual(bw.bad_days(st["a.com"], T), 1)


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "ops"))
        self.saved = (bw.MAP, bw.STATE, bw.REPORT, bw.JSON_OUT, bw.genie_file)
        bw.MAP, bw.STATE = os.path.join(self.tmp, "ops", "map.json"), os.path.join(self.tmp, "ops", "state.json")
        bw.REPORT, bw.JSON_OUT = os.path.join(self.tmp, "ops", "r.md"), os.path.join(self.tmp, "ops", "r.json")
        bw.genie_file = lambda p: FEATURED if p.endswith("featuredOn.ts") else ROW
        json.dump({"fazier.com": {"name": "Fazier", "listings": ["https://fazier.com/l"]},
                   "theapptools.com": {"name": "The App Tools", "listings": ["https://theapptools.com/ai/inayaflow"]},
                   "nicklaunches.com": {"listings": ["https://nicklaunches.com/p"], "check_after": "2026-12-21"}},
                  open(bw.MAP, "w", encoding="utf-8"))

    def tearDown(self):
        bw.MAP, bw.STATE, bw.REPORT, bw.JSON_OUT, bw.genie_file = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_full_run_writes_report_and_counts(self):
        pages = {"https://fazier.com/l": obs("FOLLOWED"), "https://theapptools.com/ai/inayaflow": obs("NOFOLLOW", "nofollow"),
                 "https://nicklaunches.com/p": obs("NOT_FOUND", http=404)}
        self.assertEqual(bw.main(T, observe=lambda u: pages[u]), 0)
        s = json.load(open(bw.JSON_OUT, encoding="utf-8"))
        self.assertEqual(s["counts"], {"sites": 4, "followed": 1, "nofollow": 1, "not_listed": 0, "pending": 1, "blocked": 0, "unknown_url": 1})
        self.assertEqual(s["not_followed_names"], ["The App Tools"])
        self.assertEqual(s["unknown_url_names"], ["TopAIHubs"])
        md = open(bw.REPORT, encoding="utf-8").read()
        self.assertIn("REPORT ONLY: nothing is ever removed", md)
        self.assertLess(md.index("The App Tools"), md.index("Fazier"))          # bad ones first

    def test_never_touches_the_badge_source(self):
        src = open(os.path.join(HERE, "badge_watchdog.py"), encoding="utf-8").read()
        self.assertNotIn("git push", src)
        self.assertNotIn("commit", src.split("def main", 1)[1])                 # the workflow saves only ops/ files on ops-directory-logs

    def test_empty_badge_list_is_an_error(self):
        bw.genie_file = lambda p: ""
        self.assertEqual(bw.main(T, observe=lambda u: obs("FOLLOWED")), 1)

    def test_workflow(self):
        wf = open(os.path.join(HERE, "..", "..", ".github", "workflows", "badge-watchdog.yml"), encoding="utf-8").read()
        self.assertIn('cron: "31 6 * * *"', wf)
        self.assertIn("ops-directory-logs", wf)
        self.assertIn("for f in badge_watchdog.md badge_watchdog.json badge_watchdog_state.json; do", wf)   # only its own files are saved
        self.assertIn('[ -f "ops/$f" ] && git add "ops/$f" || true', wf)   # 19 Dec (row 777): one file per git add
        self.assertNotIn("featuredOn", wf.split("Save", 1)[1])


if __name__ == "__main__":
    unittest.main()
