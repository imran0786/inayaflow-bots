import io, os, sys, unittest, contextlib, datetime
sys.path.insert(0, os.path.dirname(__file__))
import router as R
import unittest.mock

DIRS = {"agenthunter.io", "aidirs.best", "indiehunt.io", "earlyhunt.com", "buildlist.io", "launchingnext.com",
        "tinylaunch.com", "sideprojectors.com"}
OUTR = {"blogsite-example.com"}
SENT = {"<sent1@inayaflow.ai>"}


def boom(_):
    raise AssertionError("Claude must not be called")


def run(frm, subj, body="", irt="", refs="", unsub=False, ai=boom):
    return R.classify(frm, subj, body, irt, refs, DIRS, OUTR, SENT, unsub, ai=ai)


class T(unittest.TestCase):
    def test_verify(self):
        for frm, s in [("noreply@agenthunter.io", "Confirm your email"), ("support@aidirs.best", "Confirm your email"),
                       ("hi@indiehunt.io", "Your IndieHunt sign-in link"), ("hi@earlyhunt.com", "Sign in to EarlyHunt"),
                       ("hello@buildlist.io", "Confirm your Buildlist subscription")]:
            self.assertEqual(run(frm, s)[0], "DIRECTORY_VERIFY", s)

    def test_status(self):
        for frm, s in [("approvals@launchingnext.com", "InayaFlow submission, plus get published in 1 day"),
                       ("launches@updates.tinylaunch.com", "Launch Scheduled!"),
                       ("hello@sideprojectors.com", "Your project has been received!")]:
            self.assertEqual(run(frm, s)[0], "DIRECTORY_STATUS", s)

    def test_outreach_by_domain_and_thread(self):
        self.assertEqual(run("lee@blogsite-example.com", "Re: Your article about TikTok views...")[0], "OUTREACH_REPLY")
        self.assertEqual(run("x@unknown.example", "Re: hi", irt="<sent1@inayaflow.ai>")[0], "OUTREACH_REPLY")

    def test_ai_used_for_rest(self):
        ai = lambda u: '{"bucket":"JOURNALIST_REQUEST","reason":"SOS digest","action":"review"}'
        self.assertEqual(run("desk@sourceofsources.com", "[SOS] Tuesday Afternoon Media Queries", ai=ai)[0], "JOURNALIST_REQUEST")
        ai = lambda u: '{"bucket":"PLATFORM_ACCOUNT","reason":"google notice","action":"none"}'
        self.assertEqual(run("noreply-accounts@google.com", "You shared some Google Account data with X", ai=ai)[0], "PLATFORM_ACCOUNT")
        ai = lambda u: '{"bucket":"NEWSLETTER_PROMO","reason":"newsletter","action":"skip"}'
        self.assertEqual(run("hello@deeperlearning.producthunt.com", "This week in AI", unsub=True, ai=ai)[0], "NEWSLETTER_PROMO")

    def test_ai_failure_never_drops(self):
        self.assertEqual(run("a@b.example", "hello", ai=boom)[0], "OTHER_NEEDS_IMRAN")
        self.assertEqual(run("a@b.example", "hello", ai=lambda u: '{"bucket":"NOPE"}')[0], "OTHER_NEEDS_IMRAN")
        self.assertEqual(run("a@b.example", "hello", ai=lambda u: "not json")[0], "OTHER_NEEDS_IMRAN")

    def test_directory_newsletter_not_rule(self):
        d = R.classify_det("hello@buildlist.io", "Weekly picks", "great tools", "", "", DIRS, OUTR, SENT, True)
        self.assertIsNone(d)

    def test_audit(self):
        now = datetime.datetime(2026, 11, 18, 12, tzinfo=datetime.timezone.utc)
        h = lambda n: now - datetime.timedelta(hours=n)
        items = [{"date": h(5), "frm": "a@x", "subj": "old", "bucket": "OUTREACH_REPLY", "flags": []},
                 {"date": h(5), "frm": "b@x", "subj": "done", "bucket": "OUTREACH_REPLY", "flags": ["IFBotHandled"]},
                 {"date": h(1), "frm": "c@x", "subj": "fresh", "bucket": "DIRECTORY_VERIFY", "flags": []},
                 {"date": h(30), "frm": "d@x", "subj": "ancient", "bucket": "OTHER_NEEDS_IMRAN", "flags": []},
                 {"date": h(3), "frm": "e@x", "subj": "promo", "bucket": "NEWSLETTER_PROMO", "flags": []}]
        out = R.build_audit(items, now)
        top = out.split("## Counts")[0]
        self.assertIn("old", top)
        for s in ("done", "fresh", "ancient"):
            self.assertNotIn(s, top)
        self.assertIn("completed in 24 h: 1", out)
        self.assertNotIn("promo", out)

    def test_audit_done_sources_and_legacy(self):
        now = datetime.datetime(2026, 11, 18, 12, tzinfo=datetime.timezone.utc)
        h = lambda n: now - datetime.timedelta(hours=n)
        gl = now - datetime.timedelta(hours=9)
        items = [{"date": h(5), "frm": "A <a@x.org>", "subj": "thread", "bucket": "OUTREACH_REPLY", "flags": [], "mid": "<m1@x>"},
                 {"date": h(6), "frm": "B <b@acked.org>", "subj": "Re: Pay me", "bucket": "OUTREACH_REPLY", "flags": []},
                 {"date": h(12), "frm": "C <c@x.org>", "subj": "old", "bucket": "OUTREACH_REPLY", "flags": []},
                 {"date": h(4), "frm": "D <d@x.org>", "subj": "missed", "bucket": "OUTREACH_REPLY", "flags": []}]
        acks = [("acked.org :: pay me", h(6).strftime("%m-%d %H:%M"))]
        out = R.build_audit(items, now, {"<m1@x>"}, acks, gl)
        top = out.split("## LEGACY")[0]
        self.assertIn("missed", top)
        for s in ("thread", "Pay me", "old"):
            self.assertNotIn(s, top)
        self.assertIn("old", out.split("## LEGACY")[1].split("## Counts")[0])

    def test_dir_extra_domain(self):
        d = R.classify_det("hello@sideprojectors.com", "Your project has been received!", "", "", "",
                           DIRS | {"sideprojectors.com"}, OUTR | {"sideprojectors.com"}, SENT)
        self.assertEqual(d[0], "DIRECTORY_STATUS")

    def test_customer_is_never_a_newsletter(self):
        """28 Dec 2026: a person who wants to go viral / grow is a customer, also with one line in another language."""
        ai = lambda u: '{"bucket":"NEWSLETTER_PROMO","reason":"promo","action":"none"}'
        for subj in ("Moi vouloir être viral sur TikTok", "Viral", "Quiero más seguidores"):
            self.assertEqual(run("pat@mail-example.org", subj, ai=ai)[0], "OTHER_NEEDS_IMRAN", subj)
        self.assertEqual(run("pat@mail-example.org", "Viral", unsub=True, ai=ai)[0], "NEWSLETTER_PROMO")            # a real newsletter
        self.assertEqual(run("pat@mail-example.org", "We help brands go viral", ai=ai)[0], "NEWSLETTER_PROMO")      # a seller

    def test_own_mail_skipped(self):
        d = R.classify_det("InayaFlow Team <contact@inayaflow.ai>", "watchdog all clear", "", "", "", DIRS, OUTR, SENT)
        self.assertEqual(d[0], "NEWSLETTER_PROMO")

    def test_status_words(self):
        self.assertEqual(R.status_word("InayaFlow submission, plus get published in 1 day"), "upsell")
        self.assertEqual(R.status_word("Launch Scheduled!"), "scheduled")
        self.assertEqual(R.status_word("Your project has been received!"), "received")
        self.assertEqual(R.status_word("Your listing was approved"), "approved")
        self.assertEqual(R.status_word("Submission rejected"), "rejected")

    def test_sections(self):
        now = datetime.datetime(2026, 11, 18, 12, tzinfo=datetime.timezone.utc)
        h = lambda n: now - datetime.timedelta(hours=n)
        mk_ = lambda n, b, subj: {"date": h(n), "frm": "x <x@y.org>", "subj": subj, "bucket": b, "flags": []}
        items = [mk_(5, "DIRECTORY_VERIFY", "verifyme"), mk_(5, "CREATOR_OR_PARTNER", "creatorx"),
                 mk_(5, "JOURNALIST_REQUEST", "sosdigest"), mk_(5, "DIRECTORY_STATUS", "statusmail")]
        out = R.build_audit(items, now, frozenset(), (), now - datetime.timedelta(hours=9))
        p = {k: out.split("## " + k)[1].split("\n## ")[0] for k in ("NOT HANDLED", "FOR IMRAN", "DIRECTOR TODO")}
        self.assertIn("verifyme", p["NOT HANDLED"]); self.assertNotIn("creatorx", p["NOT HANDLED"])
        self.assertIn("creatorx", p["FOR IMRAN"])
        self.assertIn("sosdigest", p["DIRECTOR TODO"])
        self.assertNotIn("statusmail", out)

    def test_listing_log(self):
        import tempfile
        p = os.path.join(tempfile.mkdtemp(), "ls.md")
        it = [{"date": datetime.datetime(2026, 11, 18, 1, tzinfo=datetime.timezone.utc), "frm": "a <a@tinylaunch.com>", "subj": "Launch Scheduled!"}]
        self.assertEqual(R.log_listing_status(it, p), 1)
        self.assertEqual(R.log_listing_status(it, p), 0)
        self.assertIn("scheduled", open(p).read())

    def test_stdout_has_no_sender_or_subject(self):
        buf = io.StringIO()
        saved = os.environ.pop("CONTACT_EMAIL_PASSWORD", None)
        with contextlib.redirect_stdout(buf):
            R.main()
        if saved:
            os.environ["CONTACT_EMAIL_PASSWORD"] = saved
        out = buf.getvalue()
        for s in ["agenthunter", "@", "Confirm your email"]:
            self.assertNotIn(s, out)


class DailyAiCap(unittest.TestCase):
    def setUp(self):
        self._ok = os.environ.get("AI_COUNTER_OK")
        os.environ["AI_COUNTER_OK"] = "true"

    def tearDown(self):
        if self._ok is None:
            os.environ.pop("AI_COUNTER_OK", None)
        else:
            os.environ["AI_COUNTER_OK"] = self._ok

    def test_fails_closed_when_the_counter_was_not_restored(self):
        import tempfile
        os.environ.pop("AI_COUNTER_OK", None)
        p = os.path.join(tempfile.mkdtemp(), "ops", "ai_calls_router.json")
        self.assertFalse(R.ai_take_call(p, "2026-11-23"))
        self.assertFalse(os.path.exists(p))

    def test_workflow_serialises_runs_and_retries_the_push(self):
        w = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows", "mail-router.yml"), encoding="utf8").read()
        self.assertIn("group: mail-router", w)
        self.assertIn("cancel-in-progress: false", w)
        self.assertIn("for i in 1 2 3 4; do", w)                         # the push is retried (with a rebase); if it still fails the job goes red
        self.assertIn("git pull -q --rebase origin ops-mail-router", w)
        self.assertIn('[ "$ok" = "1" ] ||', w)

    def test_workflow_restores_sets_the_flag_and_pushes_the_counter(self):
        w = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows", "mail-router.yml"), encoding="utf8").read()
        restore = w.split('echo "log branch restored"', 1)[1].split("else", 1)[0]
        self.assertIn("AI_COUNTER_OK=true", restore)               # only on the branch that really restored the log branch
        self.assertIn("ROUTER_OUT_DIR: /tmp/push/ops", w)          # the counter lives in the restored folder
        self.assertIn("listing_status.md ai_calls_router.json; do", w)   # 19 Dec (row 777): saved one file per git add
        self.assertIn('[ -f "ops/$f" ] && git add "ops/$f" || true', w)

    def test_daily_cap_counts_and_resets(self):
        import tempfile
        p = os.path.join(tempfile.mkdtemp(), "ops", "ai_calls_router.json")
        self.assertEqual(R.AI_CALLS_PER_DAY, 150)
        for _ in range(R.AI_CALLS_PER_DAY):
            self.assertTrue(R.ai_take_call(p, "2026-11-23"))
        self.assertFalse(R.ai_take_call(p, "2026-11-23"))
        self.assertEqual(R.ai_calls_today(p, "2026-11-23"), 150)
        self.assertTrue(R.ai_take_call(p, "2026-11-24"))

    def test_main_loop_defers_when_the_daily_cap_is_used(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "router.py"), encoding="utf8").read()
        self.assertIn("if ai_used >= MAX_AI or not ai_take_call():", src)          # the check sits BEFORE the model call
        self.assertLess(src.index("not ai_take_call()"), src.index("bucket, reason, _how = classify("))

    def test_workflow_saves_the_counter(self):
        w = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows", "mail-router.yml"), encoding="utf8").read()
        self.assertIn("listing_status.md ai_calls_router.json; do", w)   # 19 Dec (row 777): saved one file per git add
        self.assertIn('[ -f "ops/$f" ] && git add "ops/$f" || true', w)


class HaikuRoom26Nov(unittest.TestCase):
    def test_room_effort_and_one_retry_that_takes_its_own_counted_call(self):
        sent, took = [], []
        replies = [{"content": [], "stop_reason": "max_tokens", "usage": {"input_tokens": 500, "output_tokens": 4000}},
                   {"content": [{"type": "text", "text": '{"bucket": "OTHER_NEEDS_IMRAN"}'}], "stop_reason": "end_turn", "usage": {}}]
        with unittest.mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}), contextlib.redirect_stdout(io.StringIO()) as out:
            t = R.ai_call("u", post=lambda b, k: sent.append(b) or replies[len(sent) - 1], take=lambda: took.append(1) or True)
        self.assertIn("OTHER_NEEDS_IMRAN", t)
        self.assertEqual([b["max_tokens"] for b in sent], [4000, 8000])
        self.assertEqual(sent[0]["output_config"], {"effort": "low"})
        self.assertEqual(len(took), 1)                    # the retry took one call from the daily counter
        self.assertIn("stop=max_tokens", out.getvalue())

    def test_no_retry_when_the_daily_cap_is_used_up(self):
        sent = []
        with unittest.mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}), contextlib.redirect_stdout(io.StringIO()):
            t = R.ai_call("u", post=lambda b, k: sent.append(b) or {"content": [], "stop_reason": "max_tokens"}, take=lambda: False)
        self.assertEqual((t, len(sent)), ("", 1))


    # ---- 12 Dec 2026: store notices, AI directory guard, platform action notices, bounces ----
    def test_store_review_goes_to_imran_by_rule_before_ai(self):
        # the 11 Dec Apple rejection was filed DIRECTORY_STATUS by the AI and counted done
        for frm, s, body in [("App Store Connect <no_reply@email.apple.com>", "We noticed an issue with your submission.",
                              "Your app submission has been rejected. Guideline 2.1. Resolution Center."),
                             ("App Store Connect <no_reply@email.apple.com>", "The status of your iOS app, ViralRocket, is now Rejected", ""),
                             ("Apple Developer <developer@insideapple.apple.com>", "Review of your app is complete", ""),
                             ("Google Play Console <noreply-play-console@google.com>", "Action required: your app has been rejected",
                              "Google Play Console policy review"),
                             ("OpenAI <noreply@tm.openai.com>", "Your app submission was reviewed", "ChatGPT apps review")]:
            self.assertEqual(run(frm, s, body), ("OTHER_NEEDS_IMRAN", "app store / platform review or account notice", "rule"), s)

    def test_store_rule_beats_directory_rule(self):
        dirs = DIRS | {"apple.com"}
        d = R.classify_det("no_reply@email.apple.com", "Your submission has been received", "app review", "", "", dirs, OUTR, SENT)
        self.assertEqual(d[0], "OTHER_NEEDS_IMRAN")

    def test_google_without_play_stays_with_ai(self):
        self.assertIsNone(R.classify_det("sc-noreply@google.com", "New reason preventing your pages from being indexed",
                                         "Search Console account", "", "", DIRS, OUTR, SENT))

    def test_ai_directory_answer_without_directory_domain_goes_to_imran(self):
        for b in ("DIRECTORY_STATUS", "DIRECTORY_VERIFY"):
            ai = lambda u, b=b: '{"bucket":"%s","reason":"listing","action":"none"}' % b
            got = run("hello@unknown-site.example", "Your product is now live", "see https://unknown-site.example/p/1", ai=ai)
            self.assertEqual(got[0], "OTHER_NEEDS_IMRAN", b)
            self.assertEqual(got[2], "ai-guard")

    def test_ai_directory_answer_with_directory_link_is_kept(self):
        ai = lambda u: '{"bucket":"DIRECTORY_STATUS","reason":"listing","action":"none"}'
        got = run("team@mailer.example", "Weekly update", "your page https://indiehunt.io/p/inayaflow", unsub=True, ai=ai)
        self.assertEqual(got[0], "DIRECTORY_STATUS")

    def test_ai_guard_off_when_directory_lists_did_not_load(self):
        ai = lambda u: '{"bucket":"DIRECTORY_STATUS","reason":"listing","action":"none"}'
        self.assertEqual(R.classify("a@new.example", "Approved", "", "", "", set(), OUTR, SENT, ai=ai)[0], "DIRECTORY_STATUS")

    def test_prompt_says_store_reviews_are_never_directory(self):
        self.assertIn("NEVER DIRECTORY_", R.SYSTEM)
        self.assertIn("App Store", R.SYSTEM)

    def test_platform_account_needing_action_reaches_for_imran(self):
        now = datetime.datetime(2026, 12, 12, 12, tzinfo=datetime.timezone.utc)
        h = lambda n: now - datetime.timedelta(hours=n)
        mk_ = lambda subj, flags=(): {"date": h(2), "frm": "x <no-reply@platform.example>", "subj": subj, "bucket": "PLATFORM_ACCOUNT", "flags": list(flags)}
        items = [mk_("Action required: verify your business"), mk_("Your account has been suspended"),
                 mk_("Welcome to Platform!"), mk_("You shared some Google Account data with X"),
                 mk_("Security alert: unusual sign-in", ["IFDirHandled"])]
        out = R.build_audit(items, now)
        imran = out.split("## FOR IMRAN")[1].split("\n## ")[0]
        self.assertIn("Action required: verify your business", imran)
        self.assertIn("Your account has been suspended", imran)
        self.assertNotIn("Welcome to Platform", out)
        self.assertNotIn("shared some Google", out)
        self.assertNotIn("unusual sign-in", imran)             # handled by a robot: counted done
        self.assertIn("PLATFORM_ACCOUNT", R.ACTION)

    def test_directory_status_still_counts_done(self):
        now = datetime.datetime(2026, 12, 12, 12, tzinfo=datetime.timezone.utc)
        it = [{"date": now - datetime.timedelta(hours=1), "frm": "a@tinylaunch.com", "subj": "Launch Scheduled!", "bucket": "DIRECTORY_STATUS", "flags": []}]
        self.assertIn("completed in 24 h: 1", R.build_audit(it, now))

    def test_bounce_is_a_rule_bucket(self):
        for frm, s in [("Mail Delivery System <MAILER-DAEMON@bounces.jellyfish.systems>", "Undelivered Mail Returned to Sender"),
                       ("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "Delivery Status Notification (Failure)"),
                       ("postmaster@outlook.com", "Undeliverable: Quick question about your guide")]:
            self.assertEqual(run(frm, s)[0], "BOUNCE", s)
        self.assertIsNone(R.classify_det("jo@site.com", "Re: delivery of the guide", "", "", "", DIRS, OUTR, SENT))   # a person, not a bounce

    def test_bounce_details_from_postfix_and_dsn(self):
        import email
        from email.message import EmailMessage
        from bounce import bounce_details, dsn_text
        postfix = ("This is the mail system at host mta.jellyfish.systems.\n\nI'm sorry to have to inform you that your message could not\n"
                   "be delivered to one or more recipients.\n\n<editor@gone-site.example>: host mx.gone-site.example[1.2.3.4] said: 550\n"
                   "    5.1.1 <editor@gone-site.example>: Recipient address rejected: User unknown in virtual mailbox table\n")
        rcpt, reason = bounce_details(postfix, sender_domain="bounces.jellyfish.systems")
        self.assertEqual(rcpt, "editor@gone-site.example")
        self.assertIn("5.1.1", reason)
        raw = ("From: Mail Delivery System <MAILER-DAEMON@bounces.jellyfish.systems>\nTo: contact@inayaflow.ai\n"
               "Subject: Undelivered Mail Returned to Sender\nMIME-Version: 1.0\n"
               'Content-Type: multipart/report; report-type=delivery-status; boundary="B"\n\n'
               "--B\nContent-Type: text/plain\n\nYour message could not be delivered.\n\n"
               "--B\nContent-Type: message/delivery-status\n\nReporting-MTA: dns; mta.jellyfish.systems\n\n"
               "Final-Recipient: rfc822; owner@dead-domain.example\nAction: failed\nStatus: 5.4.4\n"
               "Diagnostic-Code: X-Postfix; Host or domain name not found\n\n--B--\n")
        from email import policy
        m = email.message_from_string(raw, policy=policy.default)
        rcpt, reason = bounce_details(dsn_text(m), sender_domain="bounces.jellyfish.systems")
        self.assertEqual(rcpt, "owner@dead-domain.example")
        self.assertIn("Host or domain name not found", reason)
        self.assertEqual(bounce_details("nothing useful here"), ("", "delivery failed"))
        self.assertEqual(bounce_details("from contact@inayaflow.ai via mailer-daemon@x.example")[0], "")

    def test_bounce_listed_for_imran_once_until_acknowledged(self):
        now = datetime.datetime(2026, 12, 12, 12, tzinfo=datetime.timezone.utc)
        b = {"date": now - datetime.timedelta(hours=1), "frm": "MAILER-DAEMON@bounces.jellyfish.systems", "subj": "Undelivered Mail",
             "bucket": "BOUNCE", "flags": [], "rcpt": "editor@gone-site.example", "reason": "550 5.1.1 User unknown"}
        imran = R.build_audit([b], now).split("## FOR IMRAN")[1].split("\n## ")[0]
        self.assertIn("NOT DELIVERED to editor@gone-site.example: 550 5.1.1 User unknown", imran)
        self.assertIn("| BOUNCE | Imran |", imran)
        listed = dict(b, flags=["IFBotHandled"])                 # the replier already wrote it to ops/for_imran.md
        self.assertNotIn("gone-site", R.build_audit([listed], now))
        acks = [("MAILER-DAEMON :: Undelivered", "")]
        self.assertNotIn("gone-site", R.build_audit([b], now, acks=acks).split("## FOR IMRAN")[1].split("\n## ")[0])

    def test_prior_directory_mail_is_rechecked(self):
        dir_d = DIRS
        self.assertTrue(R.store_notice("no_reply@email.apple.com", "We noticed an issue with your submission.", ""))
        self.assertFalse(R.has_dir_domain("no_reply@email.apple.com", "https://appstoreconnect.apple.com/apps", dir_d))
        self.assertTrue(R.has_dir_domain("x@mail.example", "https://www.indiehunt.io/p/1", dir_d))
        self.assertTrue(R.has_dir_domain("hi@news.tinylaunch.com", "", dir_d))
    def test_odd_bounce_mail_never_crashes(self):
        import unittest.mock as mock
        from bounce import dsn_text
        class Bad:
            def walk(self):
                raise ValueError("broken MIME")
        self.assertEqual(dsn_text(Bad()), "")
        class Part:
            def __init__(self, boom): self.boom = boom
            def get_content_type(self):
                if self.boom:
                    raise LookupError("bad charset")
                return "text/plain"
            def is_attachment(self): return False
            def get_content(self): return "<a@b.example>: 550 5.1.1 User unknown"
        class Msg:
            def walk(self): return [Part(True), Part(False)]
        self.assertIn("User unknown", dsn_text(Msg()))
        with mock.patch.object(R, "bounce_details", side_effect=ValueError("odd")):
            self.assertEqual(R.bounce_fields(Msg(), "MAILER-DAEMON@x.example", "BOUNCE"),
                             {"rcpt": "", "reason": "delivery failed (details unreadable)"})
        self.assertEqual(R.bounce_fields(Msg(), "a@b", "OTHER_NEEDS_IMRAN"), {})

    def test_contact_form_is_a_persons_mail(self):
        from contact_form import form_sender
        ours, subj = '"ViralRocket" <creators@inayaflow.ai>', "New contact message (general) from Pat.Doe@example.com"
        self.assertEqual(run(ours, subj, "Name: Pat")[:2], ("OTHER_NEEDS_IMRAN", "our contact form: a person wrote"))
        self.assertEqual(form_sender(ours, subj, "pat@example.org"), "pat@example.org")       # Reply-To first
        self.assertEqual(form_sender(ours, subj), "pat.doe@example.com")
        self.assertEqual(form_sender(ours, "New contact message"), "")                       # still a person's mail
        self.assertEqual(form_sender(ours, subj, "creators@inayaflow.ai"), "pat.doe@example.com")
        for frm, s in ((ours, "Your weekly tips"), (ours, "Re: " + subj), ("x@shop.example", subj), ("x@notinayaflow.ai", subj)):
            self.assertIsNone(form_sender(frm, s))
        self.assertEqual(run("InayaFlow <contact@inayaflow.ai>", "robots report")[0], "NEWSLETTER_PROMO")

    def test_tikhub_alert_from_our_own_app_is_important(self):
        ours, subj = '"ViralRocket alerts" <creators@inayaflow.ai>', "TikHub alert: only $0.80 left, top up now"
        want = ("OTHER_NEEDS_IMRAN", "our own alert: TikHub balance or spending")
        self.assertEqual(run(ours, subj)[:2], want)                                           # by rule: `run` fails when the AI is asked
        self.assertEqual(run(ours, "TikHub alert: $6.10 spent today, more than normal")[:2], want)
        for frm, s in ((ours, "Re: " + subj), (ours, "Your TikHub alert"), (ours, "TikHub alerting")):
            self.assertEqual(run(frm, s)[0], "NEWSLETTER_PROMO", s)
        ai = lambda u: '{"bucket":"NEWSLETTER_PROMO","reason":"promo","action":"none"}'
        self.assertEqual(run("x@notinayaflow.ai", subj, ai=ai)[0], "NEWSLETTER_PROMO")         # a stranger's mail with our words

    def test_contact_form_reaches_imran_with_the_persons_address(self):
        """The whole run on a made-up mailbox: one new mail, one that was filed as a newsletter before the fix, one of our own notices."""
        import tempfile
        from email.utils import format_datetime
        when = format_datetime(datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1))
        def raw(n, subj, reply):
            return ("From: ViralRocket <creators@inayaflow.ai>\r\nTo: contact@inayaflow.ai\r\nReply-To: %s\r\nSubject: %s\r\nDate: %s\r\n"
                    "Message-ID: <%s@mail.example>\r\n\r\nSECRETTEXT\r\n" % (reply, subj, when, n)).encode()
        box = {b"1": (b"", raw("a", "New contact message (general) from new@example.com", "new@example.com")),
               b"2": (b"IFRouted IFRoute_NEWSLETTER_PROMO", raw("b", "New contact message (bug) from old@example.com", "old@example.com")),
               b"3": (b"", raw("c", "Your weekly plan", "contact@inayaflow.ai")),
               b"4": (b"", raw("d", "TikHub alert: $4.20 left, top up soon", "")),
               b"5": (b"IFRouted IFRoute_NEWSLETTER_PROMO", raw("e", "TikHub alert: only $0.80 left, top up now", ""))}
        stored = {}
        class Imap:
            def __init__(self, *a): pass
            def login(self, *a): pass
            def logout(self): pass
            def list(self): return "OK", []
            def select(self, *a, **k): return "OK", [b"3"]
            def uid(self, cmd, *a):
                if cmd == "SEARCH":
                    return "OK", [b" ".join(box)]
                if cmd == "STORE":
                    stored[a[0]] = a[2]
                    return "OK", []
                f, r = box[a[0]]
                return "OK", [(b"1 (UID " + a[0] + b" FLAGS (" + f + b") BODY[] {1}", r), b")"]
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(R.imaplib, "IMAP4_SSL", Imap), \
                unittest.mock.patch.object(R, "OUT_DIR", d), unittest.mock.patch.dict(os.environ, {"CONTACT_EMAIL_PASSWORD": "x"}), \
                contextlib.redirect_stdout(out):
            self.assertEqual(R.main(), 0)
            audit, log = (open(os.path.join(d, f), encoding="utf-8").read() for f in ("mail_audit.md", "mail_router_log.md"))
        imran = audit.split("## FOR IMRAN")[1].split("\n## ")[0]
        self.assertIn("| new@example.com (our contact form) | New contact message (general)", imran)
        self.assertIn("| old@example.com (our contact form) |", imran)
        self.assertNotIn("weekly plan", imran)
        for left in ("$4.20 left, top up soon", "only $0.80 left, top up now"):               # our own alerts, the already filed one too
            self.assertRegex(imran, r"TikHub alert: %s \| OTHER_NEEDS_IMRAN \| Imran \| WAITING" % left.replace("$", r"\$").replace(".", r"\."))
        self.assertIn("| OTHER_NEEDS_IMRAN | our contact form: a person wrote | Imran |", log)
        self.assertEqual(stored, {b"1": "(IFRouted IFRoute_OTHER_NEEDS_IMRAN)", b"3": "(IFRouted IFRoute_NEWSLETTER_PROMO)",
                                  b"4": "(IFRouted IFRoute_OTHER_NEEDS_IMRAN)"})
        self.assertNotIn("SECRETTEXT", audit + log)
        self.assertNotIn("@", out.getvalue())                    # the public log: counts only


if __name__ == "__main__":
    unittest.main()
