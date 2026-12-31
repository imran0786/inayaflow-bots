import os; os.environ["SITE_HOST"] = "inayaflow.ai"  # noqa: E702  (the examples below use the old address; scripts/test_site_host.py tests the new one)
import datetime, importlib, json, os, shutil, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# The workflow job sets these for the real run (DRY_RUN=false on the daily schedule). The tests must not inherit
# them: each test sets exactly the switches it means. 9 Dec 2026 fix: every real (non-dry) run failed its own tests.
ENV_SWITCHES = ("DRY_RUN", "WATCHDOG_FOLLOWUPS", "LOGS_DIR", "OUTBOX_DIR", "REQ_GAP")
for _k in ENV_SWITCHES:
    os.environ.pop(_k, None)

import watchdog as w

T = datetime.date(2026, 12, 9)


def obs(state, rel="", target="", noindex=False, http=200):
    return {"state": state, "rel": rel, "target": target, "noindex": noindex, "http": http}


def dump(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def step(e, prev, o, today=T):
    """One run as main() does it: carry the miss counter, then the rules."""
    o = w.carry(prev, o, e, today.isoformat())
    return o, [c for c, _ in w.issues_for(e, prev, o, today)]


def codes(e, prev, o, today=T):
    return [c for c, _ in w.issues_for(e, prev, o, today)]


class RelParser(unittest.TestCase):
    def test_followed_when_no_blocking_token(self):
        for rel in ("", "noopener", "noopener noreferrer", "dofollow noopener", "external"):
            self.assertEqual(w.rel_kind(rel), "followed", rel)

    def test_nofollow_ugc_sponsored(self):
        self.assertEqual(w.rel_kind("noopener nofollow"), "nofollow")
        self.assertEqual(w.rel_kind("UGC"), "ugc")
        self.assertEqual(w.rel_kind("sponsored nofollow"), "sponsored")

    def test_page_one_followed_link_wins_and_target(self):
        html = ('<a href="https://inayaflow.ai/tools/x?ref=a" rel="nofollow">a</a>'
                '<a href="https://www.inayaflow.ai/analyze/" rel="noopener">b</a><a href="https://other.com">c</a>')
        p = w.parse_page(html, {}, "https://site.com/p")
        self.assertEqual((p["rel"], p["target"], p["n_links"]), ("followed", "/analyze", 2))

    def test_viralrocket_counts_and_relative_links_do_not(self):
        p = w.parse_page('<a href="https://viralrocket.ai/" rel="ugc">x</a><a href="/inayaflow.ai">y</a>', {}, "https://site.com/")
        self.assertEqual(p["rel"], "ugc")
        self.assertEqual(p["n_links"], 1)

    def test_page_level_nofollow_or_none_makes_every_link_nofollow(self):
        link = '<a href="https://inayaflow.ai/" rel="noopener">x</a>'
        for meta in ('<meta name="robots" content="nofollow">', '<meta name="robots" content="index, nofollow">',
                     '<meta name="robots" content="none">', '<meta name="googlebot" content="NONE">'):
            self.assertEqual(w.parse_page(meta.lower() + link)["rel"], "nofollow", meta)
            self.assertEqual(w.classify(200, meta + link, {}, False)["state"], "NOFOLLOW", meta)
        self.assertEqual(w.parse_page(link, {"X-Robots-Tag": "nofollow"})["rel"], "nofollow")
        self.assertTrue(w.parse_page('<meta name="robots" content="none">' + link)["noindex"])
        self.assertEqual(w.parse_page('<meta name="robots" content="index, follow">' + link)["rel"], "followed")

    def test_noindex_meta_and_header(self):
        self.assertTrue(w.parse_page('<meta name="robots" content="noindex, follow"><a href="https://inayaflow.ai">x</a>')["noindex"])
        self.assertTrue(w.parse_page('<a href="https://inayaflow.ai">x</a>', {"X-Robots-Tag": "noindex"})["noindex"])
        self.assertFalse(w.parse_page('<meta name="robots" content="index,follow">')["noindex"])

    def test_no_link(self):
        self.assertIsNone(w.parse_page('<a href="https://example.com">x</a> inayaflow.ai text only')["rel"])

    def test_classify(self):
        self.assertEqual(w.classify(200, '<a href="https://inayaflow.ai">x</a>', {}, False)["state"], "FOLLOWED")
        self.assertEqual(w.classify(200, '<a href="https://inayaflow.ai" rel="nofollow">x</a>', {}, False)["state"], "NOFOLLOW")
        self.assertEqual(w.classify(200, "<p>nothing</p>", {}, False)["state"], "UNSURE")
        r = w.classify(200, '<a href="/out?url=https%3A%2F%2Finayaflow.ai%2F">x</a>', {}, False)
        self.assertEqual((r["state"], r["why"]), ("UNSURE", "link goes through a redirect"))
        r = w.classify(200, '<div id="app" data-name="InayaFlow"></div>', {}, False)
        self.assertIn("JavaScript", r["why"])
        self.assertEqual(w.classify(404, "", {}, False)["state"], "NOT_FOUND")
        self.assertEqual(w.classify(403, "", {}, True)["state"], "BLOCKED")
        self.assertEqual(w.classify(0, "", {}, False)["state"], "UNREACHABLE")

    def test_outbound_badges(self):
        html = ('<a href="https://launchbuck.com/p/inayaflow"><img src="b.svg"></a><a href="https://x.com/InayaFlow">x</a>'
                '<a href="https://inayaflow.ai/tools">t</a><a href="https://toolindex.net/?ref=listed" rel="nofollow noopener">t</a>')
        b = w.outbound_badges(html, "https://inayaflow.ai/")
        self.assertEqual(sorted(b), ["launchbuck.com", "toolindex.net"])
        self.assertTrue(b["launchbuck.com"]["img"])


class Rules(unittest.TestCase):
    E = {"domain": "s.com", "expected": "LIVE", "expected_rel": "followed"}

    def test_lost_needs_two_misses_in_a_row(self):
        day1 = w.carry(None, obs("FOLLOWED"), self.E, "2026-12-07")
        o2, c2 = step(self.E, day1, obs("NOT_FOUND", http=404))
        self.assertEqual((o2["misses"], c2), (1, ["MISSING"]))                           # first miss: re-check, no LOST
        o3, c3 = step(self.E, o2, obs("NOT_FOUND", http=404))
        self.assertIn("LOST", c3)
        self.assertEqual(o3["misses"], 2)
        o4, c4 = step(self.E, dict(o3, lost_since="2026-12-09"), obs("NOT_FOUND", http=404))
        self.assertIn("LOST", c4)                                                        # stays open while gone
        _o, c5 = step(self.E, o3, obs("FOLLOWED"))
        self.assertNotIn("LOST", c5)
        # a miss, then the page is back, then a miss again: the counter starts over
        back = w.carry(o2, obs("FOLLOWED"), self.E, "2026-12-09")
        self.assertEqual(step(self.E, back, obs("NOT_FOUND", http=404))[1], ["MISSING"])

    def test_page_ok_without_link_is_unsure_never_lost(self):
        day1 = w.carry(None, obs("FOLLOWED"), self.E, "2026-12-07")
        o2, c2 = step(self.E, day1, obs("UNSURE"))
        o3, c3 = step(self.E, o2, obs("UNSURE"))
        self.assertEqual((c2, c3), (["UNSURE"], ["UNSURE"]))
        self.assertEqual(o3["misses"], 0)

    def test_never_lost_on_the_first_check_of_a_row(self):
        self.assertEqual(step(self.E, None, obs("UNSURE"))[1], ["UNSURE"])
        self.assertEqual(step(self.E, None, obs("NOT_FOUND", http=404))[1], ["MISSING"])
        self.assertEqual(step(dict(self.E, own=True), None, obs("UNSURE"))[1], [])
        self.assertEqual(step(dict(self.E, expected_rel="nofollow"), None, obs("UNSURE"))[1], [])
        self.assertEqual(step(self.E, None, obs("BLOCKED"))[1], [])

    def test_not_checked_raises_no_scheduled_passed(self):
        e = {"domain": "s.com", "expected": "SCHEDULED", "live_date": "2026-12-01"}
        self.assertNotIn("SCHEDULED_PASSED", codes(e, None, obs("NOT_CHECKED", http=0)))
        self.assertIn("SCHEDULED_PASSED", codes(e, None, obs("NOT_FOUND", http=404)))

    def test_turned_nofollow_not_double_counted(self):
        c = codes(self.E, obs("FOLLOWED"), obs("NOFOLLOW", "nofollow"))
        self.assertIn("TURNED_NOFOLLOW", c)
        self.assertNotIn("NOFOLLOW_BUT_PROMISED", c)

    def test_nofollow_but_promised_only_after_launch(self):
        e = dict(self.E, live_date="2027-01-01")
        self.assertNotIn("NOFOLLOW_BUT_PROMISED", codes(e, obs("NOFOLLOW", "nofollow"), obs("NOFOLLOW", "nofollow")))
        self.assertIn("NOFOLLOW_BUT_PROMISED", codes(self.E, obs("NOFOLLOW", "nofollow"), obs("NOFOLLOW", "nofollow")))

    def test_new_followed(self):
        pend = {"domain": "s.com", "expected": "PENDING"}
        self.assertIn("NEW_FOLLOWED", codes(pend, obs("NO_LINK"), obs("FOLLOWED", target="/")))
        self.assertIn("NEW_FOLLOWED", codes(pend, None, obs("FOLLOWED")))            # pending one is live on the first look
        self.assertNotIn("NEW_FOLLOWED", codes(self.E, None, obs("FOLLOWED")))       # already-live one: baseline, no alert
        self.assertNotIn("NEW_FOLLOWED", codes(self.E, obs("FOLLOWED"), obs("FOLLOWED")))

    def test_scheduled_passed_with_grace(self):
        e = {"domain": "s.com", "expected": "SCHEDULED", "live_date": "2026-12-07"}
        self.assertIn("SCHEDULED_PASSED", codes(e, None, obs("NO_URL", http=0)))            # 2 days late
        self.assertNotIn("SCHEDULED_PASSED", codes(dict(e, live_date="2026-12-08"), None, obs("NO_URL", http=0)))
        self.assertNotIn("SCHEDULED_PASSED", codes(e, None, obs("FOLLOWED")))
        self.assertNotIn("SCHEDULED_PASSED", codes(e, None, obs("BLOCKED")))

    def test_review_overdue(self):
        e = {"domain": "s.com", "expected": "PENDING", "submitted": "2026-11-10"}
        self.assertIn("REVIEW_OVERDUE", codes(e, None, obs("NO_URL", http=0)))
        self.assertNotIn("REVIEW_OVERDUE", codes(dict(e, submitted="2026-11-30"), None, obs("NO_URL", http=0)))
        self.assertNotIn("REVIEW_OVERDUE", codes(dict(e, submitted=""), None, obs("NO_URL", http=0)))
        self.assertNotIn("REVIEW_OVERDUE", codes(e, None, obs("NOFOLLOW", "nofollow")))

    def test_noindex_and_target_changed(self):
        self.assertIn("PAGE_NOINDEX", codes(self.E, None, obs("FOLLOWED", noindex=True)))
        self.assertIn("TARGET_CHANGED", codes(self.E, obs("FOLLOWED", target="/"), obs("FOLLOWED", target="/analyze")))

    def test_followup_kind_priority(self):
        self.assertEqual(w.followup_kind(["REVIEW_OVERDUE", "LOST"]), "LOST")
        self.assertIsNone(w.followup_kind(["NEW_FOLLOWED", "PAGE_NOINDEX"]))


class Limits(unittest.TestCase):
    def test_gap_and_max(self):
        self.assertTrue(w.may_follow_up({}, T)[0])
        self.assertFalse(w.may_follow_up({"followups": ["2026-12-07"]}, T)[0])       # 2 days ago
        self.assertTrue(w.may_follow_up({"followups": ["2026-12-06"]}, T)[0])        # 3 days ago (15 Dec: gap 6 -> 3 days)
        ok, why = w.may_follow_up({"followups": ["2026-11-01", "2026-11-10", "2026-11-20"]}, T)
        self.assertFalse(ok)
        self.assertIn("needs Director", why)

    def test_recent_outbox_mail(self):
        tmp = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(tmp, "outbox", "sent"))
            os.makedirs(os.path.join(tmp, "outbox", "failed"))
            dump({"to": ["Hello@Site.com"], "sent_at": "20261207T101010Z"}, os.path.join(tmp, "outbox", "sent", "a.json"))
            dump({"error": "x", "failed_at": "20261101T000000Z", "job": {"to": ["x@old.com"]}},
                 os.path.join(tmp, "outbox", "failed", "b.json"))
            self.assertTrue(w.recent_outbox_mail(tmp, "site.com", T))
            self.assertFalse(w.recent_outbox_mail(tmp, "old.com", T))
            self.assertFalse(w.recent_outbox_mail(tmp, "none.com", T))
            self.assertFalse(w.recent_outbox_mail("", "site.com", T))
        finally:
            shutil.rmtree(tmp)


class Guardrail(unittest.TestCase):
    F = {"listing_url": "https://s.com/p/inayaflow", "submitted": "2026-11-20", "live_date": "2026-12-01", "rel": "nofollow", "badge": True}

    def test_every_template_passes(self):
        for k in w.FOLLOW_KINDS:
            subj, body, bad = w.safe_mail("s.com", k, dict(self.F))
            self.assertEqual(bad, [], k)
            self.assertIn("The InayaFlow team", body)
            self.assertRegex(body.lower(), r"\b(we|us|our)\b")
            self.assertEqual(w.FIRST_PERSON_RE.findall(body), [])

    def test_blocks_money_first_person_and_foreign_links(self):
        self.assertIn("money word", w.guardrail("x", "Our premium plan costs $9", "s.com"))
        self.assertIn("first person", w.guardrail("x", "I would like my link", "s.com"))
        self.assertIn("link to evil.com", w.guardrail("x", "see https://evil.com/x", "s.com"))
        self.assertEqual(w.guardrail("x", "see https://s.com/p and https://inayaflow.ai/", "s.com"), [])
        self.assertIn("too long", w.guardrail("x", "a" * 1500, "s.com"))

    def test_bad_promise_is_dropped_not_sent(self):
        subj, body, bad = w.safe_mail("s.com", "NOFOLLOW_BUT_PROMISED", dict(self.F, promise="Dofollow links on all paid plans ($9)"))
        self.assertEqual(bad, [])
        self.assertNotIn("$", body)
        subj, body, bad = w.safe_mail("s.com", "LOST", dict(self.F, listing_url="https://evil.com/x"))
        self.assertIsNone(body)

    def test_good_promise_is_quoted(self):
        _s, body, _b = w.safe_mail("s.com", "SCHEDULED_PASSED", dict(self.F, promise="Every listing gets a dofollow link"))
        self.assertIn('"Every listing gets a dofollow link"', body)


class Contacts(unittest.TestCase):
    def test_pick_email_own_domain_only(self):
        texts = ['<a href="mailto:noreply@site.com">x</a> founder@site.com hello@gmail.com support@www.site.com logo@site.com.png']
        self.assertEqual(w.pick_email(texts, "site.com"), "support@www.site.com")
        self.assertEqual(w.pick_email(["nothing here"], "site.com"), "")

    def test_find_promise(self):
        self.assertIn("do-follow", w.find_promise(["<p>All approved tools get a <b>do-follow</b> backlink.</p>"]))
        self.assertEqual(w.find_promise(["<p>nothing</p>"]), "")


class Watch(unittest.TestCase):
    def test_build_watch_merges_link_checker(self):
        wl = {"entries": [{"domain": "a.com", "target": "/", "expected": "PENDING", "submitted": "2026-11-01"},
                          {"domain": "blogspot.com", "listing_url": "https://x.blogspot.com/p", "expected": "LIVE"}]}
        live = w.parse_live_links("| site | status | link rel | listing URL | first | last | page |\n|---|---|---|---|---|---|---|\n"
                                  "| a.com | LIVE | followed | https://a.com/t/inayaflow | 2026-12-01 | 2026-12-08 | / |\n"
                                  "| b.com | PENDING |  |  |  | 2026-12-08 |  |\n")
        es = w.build_watch(wl, live)
        a = [e for e in es if e["domain"] == "a.com"]
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0]["listing_url"], "https://a.com/t/inayaflow")
        self.assertTrue(any(e["domain"] == "b.com" and e["expected"] == "PENDING" for e in es))
        self.assertTrue([e for e in es if e["domain"] == "blogspot.com"][0]["own"])

    def test_totals_count_outside_sites_once(self):
        es = [{"domain": "a.com", "listing_url": "1"}, {"domain": "a.com", "listing_url": "2"},
              {"domain": "b.com", "listing_url": "3"}, {"domain": "medium.com", "listing_url": "4", "own": True}]
        o = {"1": obs("FOLLOWED"), "2": obs("NOFOLLOW"), "3": obs("NOFOLLOW"), "4": obs("FOLLOWED")}
        t = w.totals(es, o)
        self.assertEqual((t["followed_sites"], t["nofollow_sites"], t["own_followed"]), (1, 1, 1))


class EndToEnd(unittest.TestCase):
    """main() with fake pages: follow-ups stay OFF by default; when ON + not dry, one job file per site and memory saved."""

    PAGES = {
        "https://lost.com/p": (200, "<p>gone</p>"),
        "https://late.com/p": (404, ""),
        "https://late.com/": (200, "<p>Mail support@late.com. Every listing gets a dofollow link.</p>"),
        "https://nomail.com/p": (200, '<a href="https://inayaflow.ai/" rel="nofollow">x</a>'),
        "https://inayaflow.ai/": (200, '<a href="https://late.com"><img></a><a href="https://lost.com">b</a>'),
        "https://inayaflow.ai/featured": (200, ""),
        "https://gone.com/p": (404, ""),
        "https://gone.com/": (200, "<p>Questions? hello@gone.com</p>"),
    }
    GONE = {"domain": "gone.com", "listing_url": "https://gone.com/p", "expected": "LIVE", "expected_rel": "followed"}

    def run_main(self, env, prev_state=None, outbox=True, extra=(), outbox_files=None, badge_map=None, actions_text=""):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        ops = os.path.join(tmp, "logs", "ops")
        os.makedirs(ops)
        wl = {"entries": [
            {"domain": "lost.com", "listing_url": "https://lost.com/p", "expected": "LIVE", "expected_rel": "followed"},
            {"domain": "late.com", "listing_url": "https://late.com/p", "expected": "SCHEDULED", "expected_rel": "followed",
             "live_date": "2026-11-20"},
            {"domain": "nomail.com", "listing_url": "https://nomail.com/p", "expected": "LIVE", "expected_rel": "followed"}] + list(extra)}
        dump(wl, os.path.join(ops, "backlink_watchlist.json"))
        if badge_map is not None:
            dump(badge_map, os.path.join(ops, "badge_listings.json"))
        if actions_text:
            with open(os.path.join(ops, "backlink_actions.md"), "w", encoding="utf-8") as f:
                f.write(actions_text)
        if prev_state:
            dump(prev_state, os.path.join(ops, "backlink_watchdog_state.json"))
        ob = os.path.join(tmp, "outbox")
        os.makedirs(os.path.join(ob, "outbox", "pending"))
        for rel, job in (outbox_files or {}).items():
            os.makedirs(os.path.dirname(os.path.join(ob, rel)), exist_ok=True)
            dump(job, os.path.join(ob, rel))
        for k in ENV_SWITCHES:
            os.environ.pop(k, None)
        os.environ.update({"LOGS_DIR": os.path.join(tmp, "logs"), "OUTBOX_DIR": ob if outbox else "", "REQ_GAP": "0"})
        os.environ.update(env)
        mod = importlib.reload(w)

        def fake(url):
            st, body = self.PAGES.get(url, (404, ""))
            return st, body, {}, False
        mod.fetch = fake
        mod.main()
        return mod, ops, ob

    def tearDown(self):
        for k in ("LOGS_DIR", "OUTBOX_DIR", "REQ_GAP", "DRY_RUN", "WATCHDOG_FOLLOWUPS"):
            os.environ.pop(k, None)
        importlib.reload(w)

    PREV = {"obs": {"https://lost.com/p": {"state": "FOLLOWED", "rel": "followed", "target": "/", "noindex": False, "http": 200}}}

    def test_default_is_off_and_dry(self):
        mod, ops, ob = self.run_main({}, self.PREV)
        self.assertEqual(os.listdir(os.path.join(ob, "outbox", "pending")), [])
        self.assertFalse(os.path.exists(os.path.join(ops, "backlink_watchdog_state.json")) and
                         "sites" in load(os.path.join(ops, "backlink_watchdog_state.json")))
        with open(os.path.join(ops, "backlink_watchdog.md"), encoding="utf-8") as f:
            rep = f.read()
        self.assertIn("| UNSURE | lost.com", rep)              # page loads, no link: browser check, never LOST
        self.assertNotIn("| LOST |", rep)
        self.assertIn("SCHEDULED_PASSED", rep)
        self.assertIn("nomail.com", rep)                    # NOFOLLOW_BUT_PROMISED, no e-mail on site -> Chrome job
        with open(os.path.join(ops, "backlink_watchdog_section.md"), encoding="utf-8") as f:
            sec = f.read()
        self.assertTrue(sec.startswith("## BACKLINKS"))

    def test_on_queues_once_per_site_and_respects_gap(self):
        env = {"DRY_RUN": "false", "WATCHDOG_FOLLOWUPS": "1"}
        mod, ops, ob = self.run_main(env, self.PREV)
        jobs = sorted(os.listdir(os.path.join(ob, "outbox", "pending")))
        self.assertEqual(len(jobs), 1)                       # late.com has support@; lost.com + nomail.com have none
        job = load(os.path.join(ob, "outbox", "pending", jobs[0]))
        self.assertEqual(job["to"], ["support@late.com"])
        self.assertEqual(w.guardrail(job["subject"], job["body"], "late.com"), [])
        st = load(os.path.join(ops, "backlink_watchdog_state.json"))
        self.assertEqual(st["sites"]["late.com"]["followups"], ["%s" % datetime.datetime.now(datetime.timezone.utc).date()])
        # second run the same day: the 6-day gap holds it
        mod, ops2, ob2 = self.run_main(env, st)
        self.assertEqual(os.listdir(os.path.join(ob2, "outbox", "pending")), [])

    def test_unsure_and_first_miss_go_to_chrome_never_mail(self):
        env = {"DRY_RUN": "false", "WATCHDOG_FOLLOWUPS": "1"}
        prev = {"obs": dict(self.PREV["obs"], **{"https://gone.com/p": {"state": "FOLLOWED", "rel": "followed", "target": "/",
                                                                          "noindex": False, "http": 200, "last_followed": "2026-12-01"}})}
        mod, ops, ob = self.run_main(env, prev, extra=[self.GONE])
        jobs = [load(os.path.join(ob, "outbox", "pending", f))["to"][0] for f in os.listdir(os.path.join(ob, "outbox", "pending"))]
        self.assertEqual(jobs, ["support@late.com"])        # no mail to lost.com (UNSURE) or gone.com (first miss)
        with open(os.path.join(ops, "backlink_watchdog.md"), encoding="utf-8") as f:
            rep = f.read()
        chrome = rep.split("## Chrome jobs")[1].split("##")[0]
        self.assertIn("| lost.com | UNSURE", chrome)
        self.assertIn("| gone.com | MISSING", chrome)
        st = load(os.path.join(ops, "backlink_watchdog_state.json"))
        self.assertEqual(st["obs"]["https://gone.com/p"]["misses"], 1)
        # next run: second miss in a row -> LOST, and only now a mail
        mod, ops2, ob2 = self.run_main(env, st, extra=[self.GONE])
        jobs2 = [load(os.path.join(ob2, "outbox", "pending", f)) for f in os.listdir(os.path.join(ob2, "outbox", "pending"))]
        self.assertEqual([j["to"] for j in jobs2], [["hello@gone.com"]])
        self.assertEqual(jobs2[0]["kind"], "LOST")

    def test_outbox_jobs_count_even_when_memory_was_lost(self):
        env = {"DRY_RUN": "false", "WATCHDOG_FOLLOWUPS": "1"}
        files = {"outbox/sent/watchdog-late-com-2026-11-0%d.json" % i: {"to": ["support@late.com"], "source": "backlink-watchdog"}
                 for i in (1, 2, 3)}
        self.assertEqual(sorted(w.outbox_followup_dates(None, "late.com")), [])
        mod, ops, ob = self.run_main(env, self.PREV, outbox_files=files)
        self.assertEqual(sorted(mod.outbox_followup_dates(ob, "late.com")), ["2026-11-01", "2026-11-02", "2026-11-03"])
        self.assertEqual(os.listdir(os.path.join(ob, "outbox", "pending")), [])    # max 3 holds without memory
        with open(os.path.join(ops, "backlink_watchdog.md"), encoding="utf-8") as f:
            rep = f.read()
        self.assertIn("| late.com | SCHEDULED_PASSED | needs Director", rep)

    def test_on_but_dry_sends_nothing(self):
        mod, ops, ob = self.run_main({"DRY_RUN": "true", "WATCHDOG_FOLLOWUPS": "1"}, self.PREV)
        self.assertEqual(os.listdir(os.path.join(ob, "outbox", "pending")), [])


class BadgeList(unittest.TestCase):
    """15 Dec 2026: ONE list of badge sites; a status per site; chase by mail every 3 days, max 3; the robot never removes a badge."""

    def test_map_urls_are_watched_and_fix_a_wrong_address(self):
        entries = [{"domain": "soar.com", "listing_url": "https://soar.com/product/x", "source": "watchlist"}]
        bs = w.badge_sites({"_about": "x", "www.soar.com": {"listings": ["https://soar.com/item/x", "https://soar.com/product/x/"]},
                            "nolist.com": {"listings": [], "support": "hello@nolist.com"}, "bad": "not a dict"})
        self.assertEqual(sorted(bs), ["nolist.com", "soar.com"])
        w.add_badge_entries(entries, bs)
        self.assertEqual(sorted(e["listing_url"] for e in entries), ["", "https://soar.com/item/x", "https://soar.com/product/x"])
        nol = [e for e in entries if e["domain"] == "nolist.com"][0]
        self.assertEqual((nol["support"], nol["badge"], nol["expected_rel"]), ("hello@nolist.com", True, "followed"))
        self.assertTrue(all(e["badge"] for e in entries))

    def test_status(self):
        st = w.badge_status
        nf = {"state": "NOT_FOUND", "entry": {}}
        self.assertEqual(st({"state": "FOLLOWED"}, {"needs_us": "x"}, T, 0, True), "FOLLOWED")
        self.assertEqual(st(nf, {"check_after": "2026-12-27"}, T, 0, False), "WAIT_LAUNCH")
        self.assertEqual(st({"state": "NOFOLLOW", "entry": {"live_date": "2026-12-20"}}, {}, T, 0, False), "WAIT_LAUNCH")
        self.assertEqual(st(nf, {"check_after": "2026-12-09"}, T, 0, False), "CHASE")          # the date is here: chase starts by itself
        self.assertEqual(st(nf, {"needs_us": "press Verify"}, T, 0, False), "NEEDS_US")
        self.assertEqual(st(nf, {}, T, 0, True), "NEEDS_US")                                   # they wrote to us with an ask
        self.assertEqual(st(nf, {"chrome_check": True}, T, 0, False), "UNCHECKED")
        self.assertEqual(st(None, {}, T, 0, False), "UNCHECKED")
        self.assertEqual(st(nf, {"chrome_check": True, "chrome_followed": "2026-12-05"}, T, 0, False), "FOLLOWED")    # Chrome read 4 days ago
        self.assertEqual(st(nf, {"chrome_check": True, "chrome_followed": "2026-11-20"}, T, 0, False), "UNCHECKED")   # too old: read again
        self.assertEqual(st({"state": "BLOCKED"}, {}, T, 0, False), "UNCHECKED")
        self.assertEqual(st({"state": "UNSURE", "why": "page names InayaFlow but has no direct link (maybe added by JavaScript)"}, {}, T, 0, False), "UNCHECKED")
        self.assertEqual(st({"state": "UNSURE", "why": "no link to us in the page code"}, {}, T, 1, False), "CHASE")
        self.assertEqual(st({"state": "NOFOLLOW"}, {}, T, 2, False), "CHASE")
        self.assertEqual(st({"state": "NOFOLLOW"}, {}, T, 3, False), "NO_ANSWER")
        self.assertEqual(st(nf, {"hold": "settled by hand"}, T, 0, False), "UNCHECKED")
        named = {"state": "UNSURE", "why": "page names InayaFlow but has no direct link (maybe added by JavaScript)"}
        self.assertEqual(st(named, {"chase": True}, T, 2, False), "CHASE")                      # curated: "not found" page that names us
        self.assertEqual(st({"state": "FOLLOWED"}, {"chase": True}, T, 2, False), "FOLLOWED")

    def test_line_and_template(self):
        stat = {"a.com": "FOLLOWED", "b.com": "WAIT_LAUNCH", "c.com": "NEEDS_US", "d.com": "CHASE", "e.com": "NO_ANSWER", "f.com": "UNCHECKED"}
        line = w.badge_line(stat, {"b.com": {"check_after": "2026-12-27"}}, {"a.com": "CHASE", "d.com": "CHASE"}, ["d.com"])
        self.assertTrue(line.startswith("- BADGES: 6 shown / 1 followed / 1 wait for launch (next: b.com re-read 2026-12-27) / 1 need us / "
                                        "2 no answer (chasing 1, 3 mails sent 1) / 1 unchecked."))
        self.assertIn("a.com chase -> followed", line)
        self.assertIn("chase mail queued today: d.com", line)
        for f in ({"listing_url": "https://s.com/p/inayaflow", "rel": "nofollow", "badge": True}, {"listing_url": "https://s.com/p/inayaflow", "badge": True},
                  {"listing_url": "", "badge": True}):
            subj, body, bad = w.safe_mail("s.com", w.BADGE_KIND, f)
            self.assertEqual(bad, [], body)
            self.assertIn("Your badge is live on our homepage: https://inayaflow.ai/", body)
            self.assertIn("The InayaFlow team", body)
            self.assertNotRegex(body, r"\bI\b|\bmy\b|remove")

    PAGES = dict(EndToEnd.PAGES, **{
        "https://inayaflow.ai/": (200, "".join('<a href="https://%s"><img></a>' % x for x in
                                                 ("soar.com", "dead.com", "ours.com", "soon.com", "js.com", "three.com", "bounce.com", "swap.com"))),
        "https://soar.com/product/x": (404, ""),
        "https://soar.com/item/x": (200, '<a href="https://inayaflow.ai/">InayaFlow</a>'),
        "https://dead.com/startups/inayaflow": (200, "<p>Startups</p>"),
        "https://three.com/p": (200, '<a rel="nofollow" href="https://inayaflow.ai/">x</a>'),
        "https://bounce.com/p": (200, '<a rel="nofollow" href="https://inayaflow.ai/">x</a>'),
    })
    MAP = {"soar.com": {"listings": ["https://soar.com/item/x"]},
           "dead.com": {"listings": ["https://dead.com/startups/inayaflow"], "support": "owner@gmail.com", "chased": ["2026-12-08", "2026-12-10"]},
           "ours.com": {"listings": [], "needs_us": "press Verify in their dashboard", "support": "hi@ours.com"},
           "soon.com": {"listings": [], "check_after": "2099-01-01", "support": "hi@soon.com"},
           "js.com": {"listings": ["https://js.com/?p=1"], "chrome_check": True, "support": "hi@js.com"},
           "three.com": {"listings": ["https://three.com/p"], "support": "hi@three.com", "chased": ["2026-11-01", "2026-11-05", "2026-11-09"]},
           "bounce.com": {"listings": ["https://bounce.com/p"], "support": "hi@bounce.com"}}
    ACT = ba_header = ("| date (UTC) | site | kind | what they ask / say | message-id | status | proof / note |\n|---|---|---|---|---|---|---|\n"
                       "| 2026-12-14 10:00 | bounce.com | BOUNCE | chase mail not delivered | <b1@x> | OPEN | |\n")

    def run_main(self, env):
        helper = EndToEnd("test_default_is_off_and_dry")
        helper.PAGES = self.PAGES
        self.addCleanup(helper.doCleanups)
        self.addCleanup(EndToEnd.tearDown, helper)
        extra = [{"domain": "soar.com", "listing_url": "https://soar.com/product/x", "expected": "LIVE", "expected_rel": "unknown"}]
        return helper.run_main(env, extra=extra, badge_map=self.MAP, actions_text=self.ACT)

    def test_end_to_end(self):
        mod, ops, ob = self.run_main({"DRY_RUN": "false", "WATCHDOG_FOLLOWUPS": "1"})
        with open(os.path.join(ops, "backlink_watchdog.md"), encoding="utf-8") as f:
            rep = f.read()
        jobs = sorted(os.listdir(os.path.join(ob, "outbox", "pending")))
        dead = [j for j in jobs if "dead-com" in j]
        self.assertEqual(len(dead), 1, jobs)                                         # the ONLY badge chase: 3rd and last mail to dead.com
        job = load(os.path.join(ob, "outbox", "pending", dead[0]))
        self.assertEqual((job["to"], job["kind"], job["source"]), (["owner@gmail.com"], "BADGE_NOT_FOLLOWED", "backlink-watchdog"))
        self.assertIn("We cannot find a followed link to inayaflow.ai on our listing yet (we checked https://dead.com/startups/inayaflow).", job["body"])
        for site in ("ours-com", "soon-com", "js-com", "three-com", "bounce-com", "soar-com", "swap-com"):
            self.assertFalse([j for j in jobs if site in j], site)
        self.assertIn("| soar.com | FOLLOWED |", rep)                                # false alarm gone: the map has the right address
        self.assertIn("| ours.com | BADGE: OUR STEP | press Verify in their dashboard |", rep)
        self.assertIn("| js.com | BADGE: READ IN CHROME |", rep)
        self.assertIn("| swap.com | UNCHECKED |", rep)                               # on our homepage, not on the curated list: never mailed
        self.assertIn("| soon.com | WAIT_LAUNCH |", rep)
        self.assertRegex(rep, r"\| three\.com \| \w+ \| needs Director \(3 follow-ups sent, no fix\); BADGE REMOVAL CANDIDATE: Imran decides")
        self.assertIn("our chase mail BOUNCED: use the contact form on https://bounce.com", rep)
        with open(os.path.join(ops, "backlink_watchdog_section.md"), encoding="utf-8") as f:
            sec = f.read()
        self.assertIn("- BADGES: 8 shown / 1 followed / 1 wait for launch (next: soon.com re-read 2099-01-01) / 1 need us / 3 no answer (chasing 1, 3 mails sent 2) / 2 unchecked.", sec)
        st = load(os.path.join(ops, "backlink_watchdog_state.json"))
        self.assertEqual(len(st["sites"]["dead.com"]["followups"]), 3)
        self.assertEqual(st["badge_status"]["dead.com"], "NO_ANSWER")
        # the next day: nothing more goes to dead.com (max 3), and the line says what changed
        mod2, ops2, ob2 = self.run_main({"DRY_RUN": "false", "WATCHDOG_FOLLOWUPS": "1"})
        self.assertEqual(len([j for j in os.listdir(os.path.join(ob2, "outbox", "pending")) if "dead-com" in j]), 1)

    def test_dry_run_sends_nothing(self):
        mod, ops, ob = self.run_main({"DRY_RUN": "true", "WATCHDOG_FOLLOWUPS": "1"})
        self.assertEqual(os.listdir(os.path.join(ob, "outbox", "pending")), [])
        with open(os.path.join(ops, "backlink_watchdog.md"), encoding="utf-8") as f:
            self.assertIn("| dead.com | BADGE_NOT_FOLLOWED | owner@gmail.com |", f.read())


class Workflow(unittest.TestCase):
    """QA 8 Dec item 4: memory is saved only after the outbox push, and a failed state push fails the job."""

    def test_memory_after_outbox_and_push_failure_fails(self):
        with open(os.path.join(HERE, "..", "..", ".github", "workflows", "backlink-watchdog.yml"), encoding="utf-8") as f:
            y = f.read()
        out_i, save_i = y.index("- name: Hand follow-ups to the outbox"), y.index("- name: Save results + memory")
        self.assertLess(out_i, save_i)
        save = y[save_i:y.index("- name: On failure")]
        self.assertNotIn("always()", save)
        self.assertIn('echo "state push FAILED"; exit 1', save)
        self.assertIn('echo "outbox push FAILED"; exit 1', y[out_i:save_i])
        self.assertLess(y.index("[ -d outbox/pending ] ||"), y.index("git add outbox/pending"))   # 15 Dec: no chase mail today = no crash
        fail = y[y.index("- name: On failure"):]
        self.assertIn("if: failure()", fail)
        self.assertNotIn("backlink_watchdog_state", fail)


if __name__ == "__main__":
    unittest.main(verbosity=1)
