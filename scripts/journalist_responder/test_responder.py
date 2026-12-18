import datetime, json, os, re, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
for _k in ("JOURNALIST_SEND", "DRY_RUN", "FIXTURE_DIR"):
    os.environ.pop(_k, None)
import responder as jr  # noqa: E402

T = datetime.date(2026, 12, 13)
CFG = {"signature": {"name": "Test Founder", "title": "Founder, ExampleCo", "website": "https://inayaflow.ai",
                     "linkedin": "https://www.linkedin.com/in/test-founder"},
       "profile": "Test Founder runs a TikTok analytics product. It reads public TikTok numbers only, no watch time. 16 free tools at "
                  "https://inayaflow.ai/tools. Founder-led: the founder is the only full-time person; AI agents do much of the operational work."}
DIGEST = """[SOS] Saturday Morning Media Queries
1) How small brands use TikTok to find customers - Outlet: Daily Biz Example
Name: Dana. Deadline: Dec 15. Looking for founders who built a product for TikTok creators: what mistakes do small businesses make on TikTok?
Email: dana.writer@dailybiz-example.com

2) Best winter boots for hiking - Outlet: Trail Mag
We need product samples of boots. Email: boots@trailmag-example.com

3) Paid feature for AI startups - Outlet: Startup List Example
Fee: $300 for a guaranteed feature of your AI startup. Email: sales@startuplist-example.com
"""
REQ1 = {"title": "How small brands use TikTok to find customers", "outlet": "Daily Biz Example", "name": "Dana",
        "reply_to": "dana.writer@dailybiz-example.com", "deadline": "2026-12-15",
        "quote": "Looking for founders who built a product for TikTok creators: what mistakes do small businesses make on TikTok?",
        "ask": "Mistakes small businesses make on TikTok", "relevant": True, "founder_fits": True}
REQ2 = {"title": "Best winter boots for hiking", "outlet": "Trail Mag", "reply_to": "boots@trailmag-example.com", "deadline": "",
        "quote": "We need product samples of boots.", "ask": "boot samples", "relevant": False, "founder_fits": False}
REQ3 = {"title": "Paid feature for AI startups", "outlet": "Startup List Example", "reply_to": "sales@startuplist-example.com", "deadline": "",
        "quote": "Fee: $300 for a guaranteed feature of your AI startup.", "ask": "paid feature for AI startups", "relevant": True, "founder_fits": True}
OK = {"trusted": True, "junk": False}
ANSWER = ("Hi Dana, the biggest mistake we see is small businesses judging a TikTok video only by its view count. Views swing a lot from one "
          "post to the next, so one quiet video says very little. What helps more is reading the public numbers together: likes, comments, "
          "shares and saves per view, across a run of posts. Shares and saves usually tell you whether people found the video useful enough "
          "to keep or pass on, and that is the signal worth building on. The second mistake is copying trends that have nothing to do with "
          "what the business sells. It is better to pick two or three topics customers already ask about and post on those again and again. "
          "We built ViralRocket around exactly this: it reads a creator's public TikTok numbers and turns them into ideas, and there are 16 "
          "free tools at https://inayaflow.ai/tools for anyone who wants to start without an account.")


def fake_call(extract_reqs, answer=ANSWER, log=None):
    def call(model, system, user, max_tokens, effort="low"):
        if log is not None:
            log.append(model)
        if "DIGEST EMAIL" in user:
            return json.dumps({"requests": extract_reqs})
        return answer
    return call


class Checks(unittest.TestCase):
    def test_good_request(self):
        self.assertEqual(jr.check_request(REQ1, DIGEST, T), (True, "ok"))

    def test_address_and_quote_must_be_in_the_digest_word_for_word(self):
        self.assertEqual(jr.check_request(dict(REQ1, reply_to="dana@other-example.com"), DIGEST, T)[1], "reply address not in the digest")
        self.assertEqual(jr.check_request(dict(REQ1, quote="Looking for founders who built a product for Instagram creators today now"), DIGEST, T)[1],
                         "quote not found in the digest")

    def test_off_topic_unfit_and_money_skipped(self):
        self.assertFalse(jr.check_request(REQ2, DIGEST, T)[0])
        self.assertEqual(jr.check_request(REQ3, DIGEST, T)[1], "request mentions money")
        self.assertEqual(jr.check_request(dict(REQ1, founder_fits=False), DIGEST, T)[1], "founder does not fit")

    def test_platform_and_own_addresses_never_used(self):
        body = DIGEST + "\nreply via sos@sourceofsources.com or contact@inayaflow.ai"
        self.assertEqual(jr.check_request(dict(REQ1, reply_to="sos@sourceofsources.com"), body, T)[1], "platform or own address")
        self.assertEqual(jr.check_request(dict(REQ1, reply_to="contact@inayaflow.ai"), body, T)[1], "platform or own address")

    def test_answer_guardrails(self):
        self.assertIsNone(jr.check_answer(ANSWER, CFG, REQ1))
        self.assertIn("number", jr.check_answer(ANSWER.replace("16 free tools", "40,000 users and 16 free tools"), CFG, REQ1))
        self.assertIn("too short", jr.check_answer("Hi Dana, short.", CFG, REQ1))
        self.assertIn("money", jr.check_answer(ANSWER + " Pro costs a little.", CFG, REQ1))
        self.assertIn("foreign link", jr.check_answer(ANSWER + " See https://example.org/x.", CFG, REQ1))

    def test_compose_late_apology_and_signature(self):
        subj, body, late = jr.compose(dict(REQ1, deadline="2026-12-12"), ANSWER, CFG, T)
        self.assertTrue(late)
        self.assertTrue(body.startswith("Sorry this is a little after your deadline"))
        self.assertTrue(body.rstrip().endswith("LinkedIn: https://www.linkedin.com/in/test-founder"))
        self.assertEqual(subj, "Re: How small brands use TikTok to find customers")
        self.assertFalse(jr.compose(REQ1, ANSWER, CFG, T)[2])

    def test_job_is_valid_for_the_outbox(self):
        sys.path.insert(0, os.path.join(HERE, "..", "outbox"))
        saved = sys.modules.pop("common")
        try:
            import send
        finally:
            sys.path.pop(0)
            sys.modules["common"] = saved
        subj, body, _ = jr.compose(REQ1, ANSWER, CFG, T)
        job = jr.outbox_job(REQ1, subj, body, CFG)
        self.assertIsNone(send.validate(job, "/nonexistent"))
        self.assertEqual(send.build(job)[0]["From"], "Test Founder <contact@inayaflow.ai>")
        self.assertEqual(send.validate(dict(job, from_name="Evil\nBcc: x@y.z"), "/nonexistent"), "bad from_name")
        self.assertEqual(send.build(dict(job, from_name=None))[0]["From"], "InayaFlow <contact@inayaflow.ai>")


class Process(unittest.TestCase):
    def setUp(self):
        jr.SPEND["usd"] = 0.0
        self.digests = [("d1", "[SOS] Saturday", DIGEST, OK)]

    def test_send_switch_on_queues_one_answer_only_for_the_fit(self):
        queued, state = [], {}
        rows, drafts, st = jr.process(self.digests, state, CFG, T, call=fake_call([REQ1, REQ2, REQ3]), queue=lambda j: queued.append(j) or True, send=True)
        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0]["to"], ["dana.writer@dailybiz-example.com"])
        self.assertEqual(st["queued"], 1)
        self.assertTrue(any("SENT" in r for r in rows))
        self.assertTrue(any("request mentions money" in r for r in rows))
        self.assertIn("d1", state["digests"])

    def test_switch_off_makes_drafts_only(self):
        queued = []
        rows, drafts, st = jr.process(self.digests, {}, CFG, T, call=fake_call([REQ1]), queue=lambda j: queued.append(j) or True, send=False)
        self.assertEqual(queued, [])
        self.assertEqual(st["drafts"], 1)
        self.assertIn("DRAFT", drafts[0])

    def test_never_twice(self):
        state, queued = {}, []
        q = lambda j: queued.append(j) or True
        jr.process(self.digests, state, CFG, T, call=fake_call([REQ1]), queue=q, send=True)
        jr.process([("d2", "[SOS] again", DIGEST, OK)], state, CFG, T, call=fake_call([REQ1]), queue=q, send=True)
        self.assertEqual(len(queued), 1)

    def test_blocked_answer_is_not_queued(self):
        queued = []
        rows, drafts, st = jr.process(self.digests, {}, CFG, T, call=fake_call([REQ1], answer=ANSWER + " We have 90,000 users."),
                                      queue=lambda j: queued.append(j) or True, send=True)
        self.assertEqual(queued, [])
        self.assertEqual(st["blocked"], 1)
        self.assertIn("BLOCKED", drafts[0])

    def test_daily_cap(self):
        many = [dict(REQ1, title="How small brands use TikTok %d" % i) for i in range(8)]
        queued = []
        state = {}
        jr.process(self.digests, state, CFG, T, call=fake_call(many), queue=lambda j: queued.append(j) or True, send=True)
        self.assertEqual(len(queued), jr.MAX_PER_DAY)
        self.assertNotIn("d1", state["digests"])                       # requests left over: the digest is read again tomorrow

    def test_spend_cap_stops_model_calls(self):
        calls = []
        state = {"day": {"date": T.isoformat(), "sent": 0, "usd": jr.DAY_USD_CAP}}
        jr.process(self.digests, state, CFG, T, call=fake_call([REQ1], log=calls), queue=lambda j: True, send=True)
        self.assertEqual(calls, [])

    def test_unreadable_model_answer_keeps_digest_unseen(self):
        state = {}
        rows, _, _ = jr.process(self.digests, state, CFG, T, call=lambda *a, **k: "not json", queue=lambda j: True, send=True)
        self.assertEqual(state["digests"], [])
        self.assertTrue(any("ERROR" in r for r in rows))

    def test_writer_is_sonnet_and_reader_is_haiku(self):
        calls = []
        jr.process(self.digests, {}, CFG, T, call=fake_call([REQ1], log=calls), queue=lambda j: True, send=True)
        self.assertEqual(calls, ["claude-haiku-5-5", "claude-sonnet-5-5"])


class SafetyFixes13Dec(unittest.TestCase):
    """Fable QA 13 Dec must-fixes 3-6 + optional items."""
    def setUp(self):
        jr.SPEND["usd"] = 0.0

    def test_wide_money_words_in_requests(self):
        for w in ("What are your rates?", "We charge brands", "How much do you make", "in USD", "500 dollars", "GBP 20", "ten euros",
                  "a subscription", "buy a feature", "purchase options", "compensation offered", "money talk", "fees apply",
                  "a sponsored slot", "paid feature", "get a quote for the work"):
            self.assertTrue(jr.REQUEST_MONEY_RE.search(w), w)
        self.assertFalse(jr.REQUEST_MONEY_RE.search("We want a quote from founders about TikTok"))

    def test_money_in_the_requests_own_block_blocks_it(self):
        body = DIGEST.replace("Email: dana.writer@dailybiz-example.com", "Contributors receive $50.\nEmail: dana.writer@dailybiz-example.com")
        self.assertEqual(jr.check_request(REQ1, body, T)[1], "request mentions money")

    def test_money_in_another_request_does_not_block(self):
        self.assertEqual(jr.check_request(REQ1, DIGEST, T), (True, "ok"))           # request 3 ($300) is its own block

    def test_address_needs_boundaries(self):
        body = DIGEST.replace("dana.writer@dailybiz-example.com", "xdana.writer@dailybiz-example.com.evil")
        self.assertEqual(jr.check_request(REQ1, body, T)[1], "reply address not in the digest")
        self.assertTrue(jr.addr_in("a@b.com", "Email: a@b.com."))
        self.assertFalse(jr.addr_in("a@b.com", "Email: a@b.com.au"))
        self.assertFalse(jr.addr_in("a@b.com", "Email: ba@b.com"))

    def test_authentication(self):
        frm = "SOS Desk <desk@sourceofsources.com>"
        self.assertTrue(jr.auth_ok(["mx.example; dkim=pass header.d=sourceofsources.com; spf=fail"], frm))
        self.assertTrue(jr.auth_ok(["mx.example; spf=pass smtp.mailfrom=bounce@mail.sourceofsources.com"], frm))
        self.assertFalse(jr.auth_ok(["mx.example; dkim=pass header.d=evil-example.com; spf=pass smtp.mailfrom=x@evil-example.com"], frm))
        self.assertFalse(jr.auth_ok(["mx.example; dkim=fail header.d=sourceofsources.com"], frm))
        self.assertFalse(jr.auth_ok([], frm))
        # only the TOPMOST header (our own server's) counts: a forged lower header does not help
        self.assertFalse(jr.auth_ok(["mx.example; dkim=none", "forged; dkim=pass header.d=sourceofsources.com"], frm))

    def test_unauthenticated_digest_is_never_used(self):
        queued, calls = [], []
        rows, _, st = jr.process([("d1", "[SOS]", DIGEST, {"trusted": False})], {}, CFG, T, call=fake_call([REQ1], log=calls),
                                 queue=lambda j: queued.append(j) or True, send=True)
        self.assertEqual((queued, calls), ([], []))
        self.assertTrue(any("not authenticated" in r for r in rows))

    def test_junk_folder_digest_is_draft_only(self):
        queued = []
        rows, drafts, st = jr.process([("d1", "[SOS]", DIGEST, {"trusted": True, "junk": True})], {}, CFG, T, call=fake_call([REQ1]),
                                      queue=lambda j: queued.append(j) or True, send=True)
        self.assertEqual(queued, [])
        self.assertIn("Junk/Spam", drafts[0])

    def test_queue_crash_is_logged_not_marked_and_state_kept(self):
        def boom(j):
            raise RuntimeError("push failed")
        state = {}
        rows, _, st = jr.process([("d1", "[SOS]", DIGEST, OK)], state, CFG, T, call=fake_call([REQ1]), queue=boom, send=True)
        self.assertTrue(any("hand-over to the outbox failed" in r for r in rows))
        self.assertEqual([k for k, v in state["answered"].items()], [])                  # tried again next run
        self.assertGreaterEqual(state["day"]["usd"], 0.0)

    def test_state_saved_even_when_processing_raises(self):
        state, rows = {}, []
        def bad_call(*a, **k):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            jr.process([("d1", "[SOS]", DIGEST, OK)], state, CFG, T, call=bad_call, queue=lambda j: True, send=True, rows=rows)
        self.assertIn("answered", state)
        self.assertIn("day", state)

    def test_outbox_files_are_the_truth_for_the_daily_count(self):
        import tempfile
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "outbox", "pending"))
        os.makedirs(os.path.join(d, "outbox", "sent"))
        open(os.path.join(d, "outbox", "pending", "journalist-a.json"), "w").write("{}")
        json.dump({"sent_at": "20261213T090000Z"}, open(os.path.join(d, "outbox", "sent", "journalist-b.json"), "w"))
        json.dump({"sent_at": "20261212T090000Z"}, open(os.path.join(d, "outbox", "sent", "journalist-c.json"), "w"))
        json.dump({"sent_at": "20261213T090000Z"}, open(os.path.join(d, "outbox", "sent", "outreach-x.json"), "w"))
        self.assertEqual(jr.outbox_sent_today(d, T), 2)

    def test_subject_only_from_digest_words_and_no_links(self):
        self.assertEqual(jr.safe_title(REQ1, DIGEST), REQ1["title"])
        self.assertEqual(jr.safe_title(dict(REQ1, title="Click https://evil.example now"), DIGEST + " Click https://evil.example now"), "your media request")
        self.assertEqual(jr.safe_title(dict(REQ1, title="Invented title not in the mail"), DIGEST), "your media request")

    def test_waiting_row_once_a_day(self):
        many = [dict(REQ1, title="How small brands use TikTok %d" % i) for i in range(7)]
        state = {"day": {"date": T.isoformat(), "sent": jr.MAX_PER_DAY, "usd": 0.0}}
        r1, _, _ = jr.process([("d1", "[SOS]", DIGEST, OK)], state, CFG, T, call=fake_call(many), queue=lambda j: True, send=True)
        r2, _, _ = jr.process([("d1", "[SOS]", DIGEST, OK)], state, CFG, T, call=fake_call(many), queue=lambda j: True, send=True)
        self.assertEqual(sum("WAITING" in r for r in r1), 7)
        self.assertEqual(sum("WAITING" in r for r in r2), 0)


class Public(unittest.TestCase):
    def test_no_founder_identity_or_address_in_code(self):
        t = open(os.path.join(HERE, "responder.py"), encoding="utf-8").read().lower()
        self.assertNotIn("javaid", t)
        self.assertNotIn("linkedin.com/in/", t)
        addrs = set(re.findall(r"(?<![%\w.+-])[a-z0-9._+-]+@[a-z0-9.-]+\.[a-z]{2,}", t)) - {"contact@inayaflow.ai"}
        self.assertEqual(addrs, set())

    def test_workflow(self):
        wf = open(os.path.join(HERE, "..", "..", ".github", "workflows", "journalist-responder.yml"), encoding="utf-8").read()
        self.assertIn("JOURNALIST_SEND: ${{ vars.JOURNALIST_SEND", wf)
        self.assertIn("founder_config.json", wf)
        self.assertIn("test_responder.py", wf)
        self.assertIn('cron: "47 * * * *"', wf)


if __name__ == "__main__":
    unittest.main()
