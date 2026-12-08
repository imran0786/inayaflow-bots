import datetime, importlib, json, os, shutil, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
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

    def test_noindex_meta_and_header(self):
        self.assertTrue(w.parse_page('<meta name="robots" content="noindex, follow"><a href="https://inayaflow.ai">x</a>')["noindex"])
        self.assertTrue(w.parse_page('<a href="https://inayaflow.ai">x</a>', {"X-Robots-Tag": "noindex"})["noindex"])
        self.assertFalse(w.parse_page('<meta name="robots" content="index,follow">')["noindex"])

    def test_no_link(self):
        self.assertIsNone(w.parse_page('<a href="https://example.com">x</a> inayaflow.ai text only')["rel"])

    def test_classify(self):
        self.assertEqual(w.classify(200, '<a href="https://inayaflow.ai">x</a>', {}, False)["state"], "FOLLOWED")
        self.assertEqual(w.classify(200, '<a href="https://inayaflow.ai" rel="nofollow">x</a>', {}, False)["state"], "NOFOLLOW")
        self.assertEqual(w.classify(200, "<p>nothing</p>", {}, False)["state"], "NO_LINK")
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

    def test_lost(self):
        self.assertIn("LOST", codes(self.E, obs("FOLLOWED"), obs("NO_LINK")))
        self.assertIn("LOST", codes(self.E, obs("FOLLOWED"), obs("NOT_FOUND", http=404)))
        still = dict(obs("NO_LINK"), lost_since="2026-12-01")
        self.assertIn("LOST", codes(self.E, still, obs("NO_LINK")))                      # stays open while missing
        self.assertNotIn("LOST", codes(self.E, still, obs("FOLLOWED")))

    def test_first_check_of_a_live_followed_row_that_is_missing(self):
        self.assertIn("LOST", codes(self.E, None, obs("NO_LINK")))
        self.assertNotIn("LOST", codes(dict(self.E, own=True), None, obs("NO_LINK")))
        self.assertNotIn("LOST", codes(dict(self.E, expected_rel="nofollow"), None, obs("NO_LINK")))
        self.assertNotIn("LOST", codes(self.E, None, obs("BLOCKED")))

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
        self.assertFalse(w.may_follow_up({"followups": ["2026-12-04"]}, T)[0])       # 5 days ago
        self.assertTrue(w.may_follow_up({"followups": ["2026-12-03"]}, T)[0])        # 6 days ago
        ok, why = w.may_follow_up({"followups": ["2026-11-01", "2026-11-10", "2026-11-20"]}, T)
        self.assertFalse(ok)
        self.assertIn("needs Director", why)

    def test_recent_outbox_mail(self):
        tmp = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(tmp, "outbox", "sent"))
            os.makedirs(os.path.join(tmp, "outbox", "failed"))
            dump({"to": ["Hello@Site.com"], "sent_at": "20261205T101010Z"}, os.path.join(tmp, "outbox", "sent", "a.json"))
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
    }

    def run_main(self, env, prev_state=None, outbox=True):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        ops = os.path.join(tmp, "logs", "ops")
        os.makedirs(ops)
        wl = {"entries": [
            {"domain": "lost.com", "listing_url": "https://lost.com/p", "expected": "LIVE", "expected_rel": "followed"},
            {"domain": "late.com", "listing_url": "https://late.com/p", "expected": "SCHEDULED", "expected_rel": "followed",
             "live_date": "2026-11-20"},
            {"domain": "nomail.com", "listing_url": "https://nomail.com/p", "expected": "LIVE", "expected_rel": "followed"}]}
        dump(wl, os.path.join(ops, "backlink_watchlist.json"))
        if prev_state:
            dump(prev_state, os.path.join(ops, "backlink_watchdog_state.json"))
        ob = os.path.join(tmp, "outbox")
        os.makedirs(os.path.join(ob, "outbox", "pending"))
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
        self.assertIn("LOST", rep)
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

    def test_on_but_dry_sends_nothing(self):
        mod, ops, ob = self.run_main({"DRY_RUN": "true", "WATCHDOG_FOLLOWUPS": "1"}, self.PREV)
        self.assertEqual(os.listdir(os.path.join(ob, "outbox", "pending")), [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
