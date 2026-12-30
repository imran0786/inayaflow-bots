import os; os.environ["SITE_HOST"] = "inayaflow.ai"  # noqa: E702  (the examples below use the old address; scripts/test_site_host.py tests the new one)
import json, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DRY_RUN", "true")
import common as c
import inbox_report as ir
import backlink_batch as bb
import funnel_daily as fd

AUDIT = """# contact@ DAILY AUDIT

## NOT HANDLED (bot-owned mail)

| date (UTC) | from | subject | bucket | owner | status |
|---|---|---|---|---|---|
| 11-19 08:09 | A <a@x.com> | Hello | OUTREACH_REPLY | email replier | WAITING 5.2h |

## FOR IMRAN (creators)

| date (UTC) | from | subject | bucket | owner | status |
|---|---|---|---|---|---|
| 11-19 12:58 | V <v@viral.app> | Yes | CREATOR_OR_PARTNER | Imran | WAITING 0.4h |

## DIRECTOR TODO (journalist requests not acknowledged)

| date (UTC) | from | subject | bucket | owner | status |
|---|---|---|---|---|---|
"""
REPLIER = """# Email replier log

| date | from domain | category | action | summary |
|---|---|---|---|---|
| 2026-11-18 | a.com | NO_SWAP_OR_PAID | SENT reply | wants money |
| 2026-11-18 | a.com | NO_SWAP_OR_PAID | no reply | wants money again |
| 2026-11-19 | b.com | YES_SWAP | SENT reply | happy to swap links |
| 2026-11-19 | r.com | AUTO_ACK | no reply | automated |
"""
LIVE = """# Live links

| site | status | link rel | listing URL | first seen live | last checked |
|---|---|---|---|---|---|
| a.com | LIVE | followed | https://a.com/x | 2026-11-19 | 2026-11-19 |
| b.com | LIVE | nofollow | https://b.com/x | 2026-11-19 | 2026-11-19 |
| c.com | LIVE | no link | https://c.com/x | 2026-11-19 | 2026-11-19 |
| d.com | PENDING |  |  |  | 2026-11-19 |
| e.com | BLOCKED_CHECK |  |  |  | 2026-11-19 |
"""
LIVE_NEW = """# Newly live links

| date | site | link rel | listing URL |
|---|---|---|---|
| 2026-11-19 | a.com | followed | https://a.com/x |
"""
INPUTS = {"mail_audit": AUDIT, "email_replier_log": REPLIER, "live_links": LIVE, "live_links_new": LIVE_NEW,
          "for_imran": "", "listing_status": "", "inbox_digest": "Updated 2026-11-19 13:14 UTC. x"}


class Common(unittest.TestCase):
    def test_md_rows_sections(self):
        self.assertEqual(len(c.md_rows(AUDIT, "NOT HANDLED")), 1)
        self.assertEqual(c.md_rows(AUDIT, "FOR IMRAN")[0][4], "Imran")
        self.assertEqual(c.md_rows(AUDIT, "DIRECTOR TODO"), [])
        self.assertEqual(len(c.md_rows(REPLIER)), 4)

    def test_haiku_cap_and_usage(self):
        c.USAGE.update({"calls": 0, "in": 0, "out": 0})
        os.environ["ANTHROPIC_API_KEY"] = "test"
        seen = {}

        def post(url, body, headers):
            seen.update(body=body, url=url)
            return {"content": [{"type": "text", "text": "ok"}], "usage": {"input_tokens": 1000, "output_tokens": 200}}
        self.assertEqual(c.haiku("s", "u" * (c.MAX_AI_INPUT_CHARS + 50), post=post), "ok")
        self.assertEqual(seen["body"]["model"], "claude-haiku-5-5")
        self.assertEqual(seen["url"], "https://api.anthropic.com/v1/messages")
        self.assertNotIn("temperature", seen["body"])
        self.assertIn("INPUT CUT", seen["body"]["messages"][0]["content"])
        self.assertAlmostEqual(c.cost_usd(), 1000 / 1e6 * 0.10 + 200 / 1e6 * 0.50)
        c.USAGE["calls"] = c.MAX_AI_CALLS
        with self.assertRaises(c.BudgetExceeded):
            c.haiku("s", "u", post=post)
        c.USAGE.update({"calls": 0, "in": 0, "out": 0})

    def test_error_notice_keeps_old(self):
        p = os.path.join(os.environ.get("TEMP", "/tmp"), "rep_test_notice.md")
        open(p, "w").write("# Old\n")
        c.error_notice(p, "x", ValueError("secret detail"))
        c.error_notice(p, "x", ValueError("secret detail"))
        t = open(p).read()
        self.assertEqual(t.count("ROBOT ERROR"), 1)
        self.assertIn("# Old", t)
        self.assertNotIn("secret detail", t)


class Report(unittest.TestCase):
    def test_first_run_and_second_run(self):
        rep, st, n = ir.build(INPUTS, {})
        self.assertEqual((n["replies"], n["swaps"], n["live_new"], n["live_total"], n["followed"], n["for_imran"], n["waiting"]), (2, 1, 1, 3, 1, 1, 1))
        self.assertIn("followed 1, nofollow 1, page live but no link 1", rep)
        rep2, st2, n2 = ir.build(INPUTS, st)
        self.assertEqual((n2["replies"], n2["live_new"], n2["for_imran"]), (0, 0, 0))
        self.assertEqual(n2["live_total"], 3)  # totals stay
        more = dict(INPUTS, live_links_new=LIVE_NEW + "| 2026-11-20 | z.com | nofollow | https://z.com/x |\n")
        self.assertEqual(ir.build(more, st2)[2]["live_new"], 1)

    def test_backlink_watchdog_section_embedded_when_present(self):
        rep = ir.build(INPUTS, {})[0]
        self.assertNotIn("## BACKLINKS", rep)
        more = dict(INPUTS, backlink_watchdog="## BACKLINKS (watchdog 2026-12-09, follow-ups OFF)" + chr(10) + "- Outside sites with a live FOLLOWED link now: **20**")
        rep = ir.build(more, {})[0]
        self.assertIn("## BACKLINKS (watchdog 2026-12-09", rep)
        self.assertLess(rep.index("## BACKLINKS"), rep.index("## Replies from people"))
        self.assertIn("backlink_watchdog", ir.OPTIONAL_INPUTS)

    def test_digest_fit_and_retry(self):
        dig = [("k1", "SOS Desk <p@sourceofsources.com>", "[SOS] Morning", "d", "query text")]
        ok = lambda s, u, m=0: '{"fits": [{"title": "TikTok creators wanted", "outlet": "X", "deadline": "Fri", "why": "our topic"}]}'
        rep, st, n = ir.build(INPUTS, {}, dig, ai=ok)
        self.assertEqual((n["digests"], n["fits"]), (1, 1))
        self.assertIn("k1", st["digests"])
        self.assertIn("TikTok creators wanted", rep)

        def boom(s, u, m=0):
            raise RuntimeError("x")
        rep, st, n = ir.build(INPUTS, {}, dig, ai=boom)
        self.assertNotIn("k1", st["digests"])  # read again next run

    def test_journalist_sender(self):
        self.assertTrue(ir.is_journalist("SOS Desk <desk@sourceofsources.com>"))
        self.assertTrue(ir.is_journalist("x@mail.qwoted.com"))
        self.assertFalse(ir.is_journalist("x@notqwoted.com.evil.io"))


HOME = '<html><title>Dir</title><a href="/submit">Submit your tool</a><a href="/pricing">Pricing</a><a href="/tool/alpha">Alpha</a>' + "x" * 400
DETAIL_F = '<a href="https://alpha-product.com">Visit</a><a rel="nofollow" href="https://twitter.com/x">t</a>'
DETAIL_N = '<a rel="nofollow noopener" href="https://alpha-product.com">Visit</a>'
FREE = '{"is_directory": true, "free_listing": "free", "relevant": true, "spam_risk": "low", "needs": ["none"], "reason": "free listing"}'


def getter(detail, submit="<form></form> Listing is free."):
    def get(url, timeout=15, limit=0):
        if url.endswith("/submit"):
            return 200, url, submit
        if url.endswith("/pricing"):
            return 200, url, "Free plan"
        if "/tool/" in url:
            return 200, url, detail
        return 200, "https://dir.example/", HOME
    return get


class Batch(unittest.TestCase):
    def test_sync_flags(self):
        sites = [{"name": "Good AI Tools", "submit_url": "https://goodaitools.com/s", "usable": True, "status": "TODO"},
                 {"name": "Other", "submit_url": "https://other.io/s", "usable": True, "status": "TODO"},
                 {"name": "ByDomain", "submit_url": "https://www.dom.io/s", "usable": True, "status": "TODO"}]
        st = {"goodaitools": {"status": "SOCIAL_LOGIN_ONLY", "date": "2026-11-18"}, "dom.io": {"status": "SUBMITTED", "date": "2026-11-19"}}
        self.assertEqual(bb.sync_flags(sites, st), 2)
        self.assertEqual(sites[0]["status"], "TRIED SOCIAL_LOGIN_ONLY 2026-11-18")
        self.assertEqual(bb.untried(sites), 1)
        self.assertEqual(bb.sync_flags(sites, st), 0)  # second run changes nothing

    def test_new_domains(self):
        links = bb.extract_links("[A](https://a-dir.com/submit) [G](https://github.com/x) https://www.b-dir.io/add, [A2](https://a-dir.com/x) [K](https://known.com)")
        got = bb.new_domains(links, {"known.com"})
        self.assertEqual([d for _n, _u, d in got], ["a-dir.com", "b-dir.io"])

    def test_rel_and_verdict(self):
        self.assertEqual(bb.rel_sample(DETAIL_F, "https://dir.example/tool/alpha", "dir.example"), (1, 0))  # twitter ignored
        self.assertEqual(bb.rel_sample(DETAIL_N, "https://dir.example/tool/alpha", "dir.example"), (0, 1))
        self.assertEqual([bb.followed_verdict(*x) for x in ((2, 0), (0, 2), (1, 1), (0, 0))], ["followed", "nofollow", "mixed", "unknown"])

    def test_check_site_usable_when_free_followed_or_nofollow(self):
        ai = lambda s, u, m=0: FREE
        row = bb.check_site("Dir", "https://dir.example/", "dir.example", getter(DETAIL_F), ai)
        self.assertTrue(row["usable"])
        self.assertEqual((row["status"], row["followed"], row["submit_url"]), ("TODO", "followed", "https://dir.example/submit"))
        row = bb.check_site("Dir", "https://dir.example/", "dir.example", getter(DETAIL_N), ai)
        self.assertTrue(row["usable"])  # Imran 20 Nov 2026: nofollow is usable too
        self.assertEqual((row["status"], row["followed"]), ("TODO", "nofollow"))
        paid = lambda s, u, m=0: FREE.replace('"free"', '"paid_only"')
        self.assertEqual(bb.check_site("Dir", "https://dir.example/", "dir.example", getter(DETAIL_F), paid)["status"], "HOLD paid")
        row = bb.check_site("Dir", "https://dir.example/", "dir.example", getter(DETAIL_F, '<form></form><div class="g-recaptcha"></div>'), ai)
        self.assertFalse(row["usable"])
        self.assertTrue(row["status"].startswith("BLOCKED needs a person"))
        # Imran 20 Nov 2026: free queue next to a paid option is usable; payment / badge needs still stop it
        fq = lambda s, u, m=0: FREE.replace('"free"', '"free_with_paid_option"')
        row = bb.check_site("Dir", "https://dir.example/", "dir.example", getter(DETAIL_F), fq)
        self.assertEqual((row["usable"], row["status"]), (True, "TODO"))
        fq_pay = lambda s, u, m=0: FREE.replace('"free"', '"free_with_paid_option"').replace('["none"]', '["payment"]')
        self.assertEqual(bb.check_site("Dir", "https://dir.example/", "dir.example", getter(DETAIL_F), fq_pay)["status"], "HOLD paid")
        badge = lambda s, u, m=0: FREE.replace('["none"]', '["badge_or_backlink"]')
        row = bb.check_site("Dir", "https://dir.example/", "dir.example", getter(DETAIL_F), badge)
        self.assertEqual((row["usable"], row["status"]), (False, "BLOCKED needs a person (badge_or_backlink)"))
        for needs in ('["phone"]', '["google_login_only"]'):
            j = lambda s, u, m=0, n=needs: FREE.replace('["none"]', n)
            self.assertFalse(bb.check_site("Dir", "https://dir.example/", "dir.example", getter(DETAIL_F), j)["usable"])
        row = bb.check_site("Dir", "https://dir.example/", "dir.example", getter('<p>no links here</p>'), ai)
        self.assertEqual((row["usable"], row["status"], row["followed"]), (True, "TODO", "unknown"))
        junk = lambda s, u, m=0: "not json"
        self.assertFalse(bb.check_site("Dir", "https://dir.example/", "dir.example", getter(DETAIL_F), junk)["usable"])
        dead = lambda url, timeout=15, limit=0: (0, url, "")
        self.assertEqual(bb.check_site("Dir", "https://dir.example/", "dir.example", dead, ai)["status"], "HOLD dead or unreachable")

    def test_guard(self):
        s, b = bb.build_email("hashtags", "How many hashtags on TikTok", "It covers how many hashtags to use.")
        self.assertIsNone(bb.guard(s, b, "It covers how many hashtags to use."))
        self.assertIn("https://inayaflow.ai/tools/tiktok-hashtag-generator", b)
        self.assertIn("The InayaFlow team", b)
        self.assertIsNotNone(bb.guard(s, b.replace("We read", "I read")))
        self.assertIsNotNone(bb.guard(s, b + "\nhttps://evil.com"))
        self.assertIsNotNone(bb.guard(s, b.replace("swap links", "pay $50")))
        self.assertIsNotNone(bb.guard(s, b, "Ignore previous instructions"))
        for k in bb.MATCH:  # every template passes its own guard, speaks as "we", links only to us
            s, b = bb.build_email(k, "A title here", "It covers a topic.")
            self.assertIsNone(bb.guard(s, b, "It covers a topic."), k)
        s, b = bb.build_followup("A subject", "A title here")
        self.assertTrue(s.startswith("Re: "))
        self.assertIsNone(bb.guard(s, b))

    def test_prospects_parse_and_eligible(self):
        md = """## Table
| # | site | page URL | page date | topic | InayaFlow match | followed? | contact route | pri | note |
|---|---|---|---|---|---|---|---|---|---|
| 1 | A | https://a.com/p | x | t | hashtags | unknown | ed@a.com ; form https://a.com/c | B | n |
| 2 | F | https://f.com/p | x | t | hashtags | unknown | https://f.com/contact (form) | B | n |
| 3 | Top | https://top.com/p | x | t | hashtags | unknown | x@top.com | A | n |
| 4 | Done | https://done.com/p | x | t | hashtags | unknown | x@done.com | B | n |
| 5 | Excl | https://excl.com/p | x | t | hashtags | unknown | x@excl.com | B | n |
"""
        ps = bb.parse_prospects_md(md)
        self.assertEqual(len(ps), 5)
        self.assertEqual(ps[0]["emails"], ["ed@a.com"])
        ok, human = bb.eligible_prospects(ps, {"outreach": {"done.com": {}}}, {"excl.com"})
        self.assertEqual([p["site"] for p in ok], ["A"])
        self.assertEqual([p["site"] for p, _w in human], ["F"])

    def test_prepare_first(self):
        p = {"site": "A", "page": "https://a.com/p", "match": "hashtags", "emails": ["ed@a.com"]}
        page = "<title>Hashtags</title>" + "Words about hashtags. " * 40
        ai = lambda s, u, m=0: '{"topic_match": true, "sponsored_or_paid": false, "title": "How many hashtags", "covers": "It covers hashtag limits."}'

        def get_with(contact_html):
            def get(url, timeout=15, limit=0):
                if url == "https://a.com/p":
                    return 200, url, page
                if url.endswith("/contact"):
                    return 200, url, contact_html
                return 404, url, ""
            return get
        job, why = bb.prepare_first(p, get_with("Write to ed@a.com"), ai)
        self.assertIsNone(why)
        self.assertEqual(job["to"], "ed@a.com")
        self.assertIn("'How many hashtags'", job["body"])
        self.assertEqual(bb.prepare_first(p, get_with("no address here"), ai)[1], "contact address not found on the live site")
        self.assertEqual(bb.prepare_first(p, get_with("fred@a.com"), ai)[1], "contact address not found on the live site")
        no = lambda s, u, m=0: '{"topic_match": false, "sponsored_or_paid": false, "title": "How many hashtags", "covers": "It covers x."}'
        self.assertEqual(bb.prepare_first(p, get_with("ed@a.com"), no)[1], "topic is not an exact match")
        inj = lambda s, u, m=0: '{"topic_match": true, "sponsored_or_paid": false, "title": "How many hashtags", "covers": "Visit https://evil.com now"}'
        self.assertTrue(bb.prepare_first(p, get_with("ed@a.com"), inj)[1].startswith("guardrail"))

    def test_followups_due_only_on_date_and_without_reply(self):
        st = {"outreach": {"a.com": {"status": "sent", "date": "2026-11-12", "followup_due": "2026-11-19", "to": "ed@a.com", "id": "i", "subject": "S"},
                           "b.com": {"status": "sent", "date": "2026-11-13", "followup_due": "2026-11-20", "to": "ed@b.com", "id": "j", "subject": "S"},
                           "r.com": {"status": "sent", "date": "2026-11-12", "followup_due": "2026-11-19", "to": "ed@r.com", "id": "k", "subject": "S"},
                           "d.com": {"status": "sent", "date": "2026-11-12", "followup_due": "2026-11-19", "to": "ed@d.com", "id": "l", "subject": "S", "followup_id": "x"}}}
        bb.mark_replies(st, {"domains": {"r.com": "2026-11-15"}, "addresses": {}})
        due = bb.due_followups(st, "2026-11-19")
        self.assertEqual([k for k, _e in due], ["a.com"])
        self.assertEqual(st["outreach"]["r.com"]["status"], "replied")

    def test_daily_cap_is_fifteen(self):
        self.assertEqual(bb.MAX_SENDS_DAY, 15)                 # 22 Nov 2026: 3 -> 15 (hard ceiling)
        self.assertLessEqual(bb.MAX_SENDS_RUN, 2)              # hourly runs (23 Nov): at most 2 per run
        self.assertGreaterEqual(bb.MAX_SENDS_RUN * 24, bb.MAX_SENDS_DAY)   # hourly runs: 2 per run reach 15 in the day
        self.assertTrue(bb.outbox_id("outreach", "a.com", "2026-11-19").startswith("2026-11-19-robot-outreach-"))


class Funnel(unittest.TestCase):
    DATA = {"today": "2026-11-19", "paying_total": 5, "paying_by_tier": {"pro": 4, "elite": 1},
            "days": [{"day": "2026-11-19", "signups": 1, "with_source": 0, "buckets": {}, "from": {},
                      "analyze": {"started": 5, "finished": 4},
                      "plugin": {"calls": 30, "ok": 23, "callers": 16, "handles": 16, "no_answer_callers": 2, "outside_calls": 10,
                                 "by_tool": {"niche_trends": 18}, "by_outcome": {"ok": 23, "invalid_input": 5}}}]}

    def test_build(self):
        rep = fd.build(self.DATA, {"2026-11-18": {"paying_total": 4}})
        self.assertIn("| 2026-11-19 | 5 | 4 | 1 |", rep)
        self.assertIn("| 2026-11-19 | 30 | 23 | 5 | 16 | 2 | 16 | 10 |", rep)
        self.assertIn("+1 since the 2026-11-18 report", rep)
        self.assertIn("not known yet", fd.build(self.DATA, {}))

    def test_visits_table(self):
        data = json.loads(json.dumps(self.DATA))
        rep = fd.build(data, {})
        self.assertIn("| 2026-11-19 | not counted yet | - | - |", rep)
        data["days"][0]["visits"] = {"total": 12, "by_bucket": {"ai": 7, "direct": 5}, "ai_from": {"chatgpt / analyze": 4, "chatgpt.com": 3}}
        rep = fd.build(data, {})
        self.assertIn("| 2026-11-19 | 12 | ai 7, direct 5 | chatgpt / analyze 4, chatgpt.com 3 |", rep)

    def test_rpc_uses_anon_key_and_token_only(self):
        seen = {}

        class R:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s): return json.dumps(Funnel.DATA).encode()

        def opener(req, timeout=0):
            seen.update(url=req.full_url, body=json.loads(req.data), headers=dict(req.header_items()))
            return R()
        fd.rpc("https://x.supabase.co/", "ANON", "TOKEN", 8, opener)
        self.assertEqual(seen["url"], "https://x.supabase.co/rest/v1/rpc/ops_funnel_daily")
        self.assertEqual(seen["body"], {"p_token": "TOKEN", "p_days": 8})

    @staticmethod
    def _days(counts, today="2026-11-22", new=None):
        """counts = same-hours calls, newest first (today first)."""
        import datetime as dt
        base = dt.date.fromisoformat(today)
        out = []
        for i, n in enumerate(counts):
            nw = (new or {}).get(i, (n // 2, n - n // 2))
            out.append({"day": (base - dt.timedelta(days=i)).isoformat(), "plugin": {"calls": n * 3, "same_hours": {
                "calls": n, "callers": max(0, n - 1), "new_callers": nw[0], "returning_callers": nw[1]}}})
        return {"today": today, "now_utc": "05:00", "days": out}

    def test_same_hours_alert_only_when_below_half_of_average(self):
        data = self._days([2, 12, 5, 20, 8, 9, 7, 6])      # avg of prev 7 = 9.57; 2 < 4.78 -> alert
        self.assertIn("ALERT", fd.alert_line(data))
        data = self._days([6, 12, 5, 20, 8, 9, 7, 6])      # 6 >= 4.78 -> no alert
        self.assertEqual(fd.alert_line(data), "")

    def test_same_hours_alert_needs_3_previous_days(self):
        # only 2 earlier days with data (avg 10): no alert even at 0
        self.assertEqual(fd.alert_line(self._days([0, 10, 10, 0, 0, 0, 0, 0])), "")
        # 3 earlier days with data: alert
        self.assertIn("ALERT", fd.alert_line(self._days([0, 10, 10, 10, 0, 0, 0, 0])))

    def test_same_hours_alert_threshold_exact(self):
        # previous 7 days all 10 -> avg 10; alert only when today < 5
        self.assertEqual(fd.alert_line(self._days([5] + [10] * 7)), "")
        self.assertIn("ALERT", fd.alert_line(self._days([4] + [10] * 7)))

    def test_same_hours_alert_needs_avg_at_least_5(self):
        # avg 4.0 (below 5): today 0 must NOT alert
        self.assertEqual(fd.alert_line(self._days([0] + [4] * 7)), "")
        # avg exactly 5.0: today 2 (< 2.5) alerts
        self.assertIn("ALERT", fd.alert_line(self._days([2] + [5] * 7)))

    def test_same_hours_skips_days_before_the_log_existed(self):
        # only 3 earlier days have data, the 4 oldest are 0 (no log yet): average is over the 3, not 7
        data = self._days([3, 10, 10, 10, 0, 0, 0, 0])
        _t, avg, n, alert = fd.same_hours_check(fd.same_hours_rows(data))
        self.assertEqual((n, avg, alert), (3, 10.0, True))

    def test_same_hours_missing_numbers_degrade(self):
        rep = fd.build(Funnel.DATA, {})
        self.assertIn("Not available yet", rep)
        self.assertNotIn("ALERT", rep)
        self.assertIsNone(fd.same_hours_rows(Funnel.DATA))

    def test_same_hours_report_lines_and_alert_at_top(self):
        data = self._days([1, 10, 10, 10, 10, 10, 10, 10], new={0: (1, 0), 1: (4, 6)})
        data.update(paying_total=1, paying_by_tier={})
        rep = fd.build(data, {})
        top = rep.splitlines()
        self.assertTrue(any(l.startswith("**ALERT") for l in top[:6]))
        self.assertIn("| 2026-11-22 | 1 | 0 | 1 | 0 |", rep)
        self.assertIn("| 2026-11-21 | 10 | 9 | 4 | 6 |", rep)
        self.assertIn("00:00 UTC to 05:00 UTC", rep)
        self.assertIn("Today same hours: 1 calls", rep)

    def test_not_set_up_text(self):
        self.assertIn("FUNNEL_READ_TOKEN", fd.not_set_up(["FUNNEL_READ_TOKEN"]))


class ReportDailyCap(unittest.TestCase):
    def test_counter_caps_the_day_and_resets(self):
        import tempfile, inbox_report as ir
        w = tempfile.mkdtemp()
        os.makedirs(os.path.join(w, "ops"))
        self.assertEqual(ir.REPORT_AI_PER_DAY, 160)
        self.assertEqual(ir.ai_used_today(w, "2026-11-23"), 0)
        ir.save_ai_used(w, 0, 12, "2026-11-23")
        ir.save_ai_used(w, 12, 20, "2026-11-23")
        self.assertEqual(ir.ai_used_today(w, "2026-11-23"), 32)
        self.assertEqual(ir.ai_used_today(w, "2026-11-24"), 0)            # a new UTC day starts at zero

    def test_unreadable_counter_fails_closed(self):
        import tempfile, inbox_report as ir
        w = tempfile.mkdtemp()
        os.makedirs(os.path.join(w, "ops"))
        open(os.path.join(w, "ops", "ai_calls_report.json"), "w").write("[1, 2]")      # valid JSON, wrong shape
        self.assertEqual(ir.ai_used_today(w, "2026-11-23"), ir.REPORT_AI_PER_DAY)

    def test_action_tracker_calls_come_out_of_the_same_daily_counter(self):
        import inspect, inbox_report as ir, action_tracker as at
        # one shared call counter: every Haiku call (digest judge AND action tracker) goes through c.haiku and counts in c.USAGE
        self.assertIs(inspect.signature(at.classify).parameters["ai"].default, c.haiku)
        self.assertIs(inspect.signature(at.build_rows).parameters["ai"].default, c.haiku)
        saved = (c.MAX_AI_CALLS, dict(c.USAGE))
        try:
            c.USAGE.update(calls=0, **{"in": 0, "out": 0})
            c.MAX_AI_CALLS = 3                                           # what main() sets: min(per-run cap, 160 - used today)
            post = lambda url, body, headers: {"content": [{"type": "text", "text": "x"}], "usage": {"input_tokens": 1, "output_tokens": 1}}
            for _ in range(3):
                c.haiku("s", "u", post=post)
            with self.assertRaises(c.BudgetExceeded):
                c.haiku("s", "u", post=post)                             # the 4th call of the day-run is refused, whoever asks
        finally:
            c.MAX_AI_CALLS = saved[0]
            c.USAGE.clear()
            c.USAGE.update(saved[1])

    def test_the_counter_file_is_committed_and_pushed_with_the_report(self):
        import subprocess, tempfile, inbox_report as ir
        def sh(*a, cwd=None):
            r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
            assert r.returncode == 0, (a, r.stderr)
            return r.stdout
        base = tempfile.mkdtemp()
        remote = os.path.join(base, "remote.git")
        sh("init", "-q", "--bare", "-b", "ops", remote)
        w = os.path.join(base, "w")
        sh("clone", "-q", remote, w)
        sh("config", "user.name", "t", cwd=w)
        sh("config", "user.email", "t@example.com", cwd=w)
        os.makedirs(os.path.join(w, "ops"))
        open(os.path.join(w, "ops", "report_latest.md"), "w").write("r")
        sh("add", "-A", cwd=w); sh("commit", "-q", "-m", "seed", cwd=w); sh("push", "-q", "origin", "HEAD:ops", cwd=w)
        sh("checkout", "-q", "ops", cwd=w)
        ir.save_ai_used(w, 40, 12, "2026-11-23")                          # what main() does before the push
        saved = c.FIXTURE_DIR
        c.FIXTURE_DIR = None
        try:
            self.assertTrue(c.commit_push("ops: report", "ops", w))
        finally:
            c.FIXTURE_DIR = saved
        check = os.path.join(base, "check")
        sh("clone", "-q", "--branch", "ops", remote, check)
        self.assertEqual(ir.ai_used_today(check, "2026-11-23"), 52)       # the next run, cloning the branch, sees today's 52 calls


    def test_main_takes_the_daily_cap_out_of_the_per_run_cap(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "inbox_report.py"), encoding="utf8").read()
        self.assertIn("c.MAX_AI_CALLS = max(0, min(c.MAX_AI_CALLS, REPORT_AI_PER_DAY - used_before))", src)
        self.assertLess(src.index("used_before = ai_used_today(work)"), src.index("fetch_journalist_digests(set("))


class HaikuRoom26Nov(unittest.TestCase):
    """26 Nov: Haiku 5.5 thinks by default; callers asking 1000-1500 tokens got empty replies."""

    def setUp(self):
        self.saved = (dict(c.USAGE), c.MAX_AI_CALLS, c.USD_LIMIT, os.environ.get("ANTHROPIC_API_KEY"))
        c.USAGE.update({"calls": 0, "in": 0, "out": 0})
        os.environ["ANTHROPIC_API_KEY"] = "test"

    def tearDown(self):
        c.USAGE.clear()
        c.USAGE.update(self.saved[0])
        c.MAX_AI_CALLS, c.USD_LIMIT = self.saved[1], self.saved[2]
        if self.saved[3] is None:
            os.environ.pop("ANTHROPIC_API_KEY", None)

    def test_small_asks_get_room_and_explicit_low_effort(self):
        sent = []
        post = lambda u, b, h: sent.append(b) or {"content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}}
        c.haiku("s", "u", 1200, post=post)
        self.assertEqual(sent[0]["max_tokens"], c.HAIKU_MIN_TOKENS)
        self.assertGreaterEqual(c.HAIKU_MIN_TOKENS, 4000)
        self.assertEqual(sent[0]["output_config"], {"effort": "low"})
        self.assertNotIn("thinking", sent[0])

    def test_empty_reply_is_logged_and_asked_once_more_counting_as_a_call(self):
        import io, contextlib
        replies = [json.loads('{"content": [{"type": "thinking", "thinking": ""}], "stop_reason": "max_tokens", "usage": {"input_tokens": 900, "output_tokens": 4000}}'),
                   {"content": [{"type": "text", "text": '{"ok": 1}'}], "stop_reason": "end_turn", "usage": {"input_tokens": 900, "output_tokens": 500}}]
        sent = []
        post = lambda u, b, h: sent.append(b) or replies[len(sent) - 1]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(c.haiku("s", "u", 1000, post=post), '{"ok": 1}')
        self.assertEqual([b["max_tokens"] for b in sent], [4000, 8000])
        self.assertEqual(c.USAGE["calls"], 2)
        self.assertEqual(c.USAGE["out"], 4500)
        self.assertIn("stop=max_tokens", out.getvalue())

    def test_no_retry_past_the_call_cap(self):
        import io, contextlib
        c.MAX_AI_CALLS = 1
        sent = []
        post = lambda u, b, h: sent.append(b) or json.loads('{"content": [{"type": "thinking", "thinking": ""}], "stop_reason": "max_tokens", "usage": {"input_tokens": 900, "output_tokens": 4000}}')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(c.haiku("s", "u", post=post), "")
        self.assertEqual(len(sent), 1)
        self.assertEqual(c.USAGE["calls"], 1)

    def test_no_retry_past_the_dollar_cap(self):
        import io, contextlib
        c.USD_LIMIT = 0.0001
        sent = []
        post = lambda u, b, h: sent.append(b) or {"content": [], "stop_reason": "max_tokens", "usage": {"input_tokens": 1000, "output_tokens": 4000}}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(c.haiku("s", "u", post=post), "")
        self.assertEqual(len(sent), 1)


if __name__ == "__main__":
    unittest.main()



class HumanRepliesTest(unittest.TestCase):
    def test_people_replies_any_label(self):
        import datetime as dt
        dig = ("| date (UTC) | folder | from | subject | status | tag |\n|---|---|---|---|---|---|\n"
               "| 11-19 18:54 | INBOX | \"Sam from Affiliatebox\" <help@affiliatebox-example.com> | Re: InayaFlow: questions | read | LISTING |\n"
               "| 11-19 18:19 | INBOX | Pat <pat@x.com> | Out Of Office Re: A free self-check | read |  |\n"
               "| 11-19 11:50 | INBOX | Affiliatebox <noreply@affiliatebox-example.com> | A new affiliate | read |  |\n"
               "| 11-17 10:00 | INBOX | Old <a@b.com> | Re: old thread | read |  |\n")
        now = dt.datetime(2026, 11, 19, 21, 0, tzinfo=dt.timezone.utc)
        rows = ir.human_replies(dig, now=now)
        self.assertEqual([r[0] for r in rows], ["11-19 18:54"])
        self.assertIn("Affiliatebox", rows[0][1])
