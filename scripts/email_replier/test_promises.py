"""Tests for promises.py + the 18 Dec founder.decide rules (board row 720). Run: python3 scripts/email_replier/test_promises.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import promises as pr  # noqa: E402
import founder as fd   # noqa: E402

DAY = 86400.0
CFG = {"signature": {"name": "Sam Founder", "title": "Founder, ViralRocket", "website": "https://inayaflow.ai"},
       "profile": "ViralRocket is an AI coach for TikTok creators."}


def mail(text, ts, to="ed@pub.example", parents=(), dom="pub.example", subject="Re: Your study"):
    return {"text": text, "ts": ts, "to_addrs": {to}, "to_dom": dom, "parents": set(parents), "subject": subject, "is_reply": True}


class FindPromises(unittest.TestCase):
    def test_guest_article_reply_is_a_promise(self):
        t = "Hi Sam,\n\nThank you for the guidelines. Our team will read the guidelines and come back to you on the article."
        kinds = [k for k, _o, _s in pr.find_promises(t)]
        self.assertEqual(kinds, ["write_article"])

    def test_listing_check(self):
        t = "Hello,\n\nThank you, that is good news. We will check the listing on our side."
        self.assertEqual([k for k, _o, _s in pr.find_promises(t)], ["check_listing"])

    def test_do_step_and_come_back(self):
        t = "Our team will claim the page on our side. We will get back to you once it is done."
        self.assertEqual([k for k, _o, _s in pr.find_promises(t)], ["do_step", "come_back"])

    def test_no_promise(self):
        for t in ("Thank you for getting in touch. We do not accept paid links.", "Let us know if that works for you.",
                  "If you need anything else, we will reply.", "Could you send us the details?"):
            self.assertEqual(pr.find_promises(t), [], t)

    def test_signature_and_quote_cut(self):
        t = "Thanks.\n\nOn Mon, 14 Dec 2026 at 05:32, Ed <ed@pub.example> wrote:\n> We will check the listing."
        self.assertEqual(pr.find_promises(t), [])


class PromiseRows(unittest.TestCase):
    def test_due_after_two_days_with_nothing_sent(self):
        now = 10 * DAY
        sent = {"<a@us>": mail("We will get back to you soon.", now - 3 * DAY)}
        rows = pr.promise_rows(sent, now)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "DUE")
        self.assertEqual(rows[0]["owner"], "Director")

    def test_open_before_due(self):
        now = 10 * DAY
        rows = pr.promise_rows({"<a@us>": mail("We will get back to you.", now - 1 * DAY)}, now)
        self.assertEqual(rows[0]["status"], "OPEN")

    def test_followed_up_by_later_mail_to_same_address(self):
        now = 10 * DAY
        sent = {"<a@us>": mail("We will get back to you.", now - 5 * DAY),
                "<b@us>": mail("Here is the article.", now - 1 * DAY)}
        rows = pr.promise_rows(sent, now)
        self.assertEqual([r["status"] for r in rows], ["FOLLOWED_UP"])

    def test_followed_up_in_same_thread_other_address(self):
        now = 10 * DAY
        sent = {"<a@us>": mail("We will send the tables.", now - 5 * DAY),
                "<b@us>": mail("Tables attached as a link.", now - 1 * DAY, to="other@pub.example", parents={"<a@us>"})}
        self.assertEqual(pr.promise_rows(sent, now)[0]["status"], "FOLLOWED_UP")

    def test_done_by_hand(self):
        now = 10 * DAY
        sent = {"<a@us>": mail("We will get back to you.", now - 5 * DAY)}
        pid = pr.promise_rows(sent, now)[0]["id"]
        done = pr.done_ids_from("%s DONE answered on WhatsApp\n" % pid)
        self.assertEqual(pr.promise_rows(sent, now, done_ids=done)[0]["status"], "DONE")

    def test_proved_listing_gets_the_only_followup(self):
        now = 10 * DAY
        sent = {"<a@us>": mail("Thank you. We will check the listing on our side.", now - 3 * DAY, to="hi@dir.example", dom="dir.example")}
        rows = pr.promise_rows(sent, now, live_domains={"dir.example"})
        self.assertEqual(rows[0]["status"], "PROVED")
        self.assertEqual(pr.followup_text(rows[0]), pr.FOLLOWUP_LISTING)
        self.assertIsNone(fd.check_text(pr.FOLLOWUP_LISTING, CFG, ""))      # the fixed text passes the founder guardrails

    def test_proved_only_after_due_and_never_free_mail(self):
        now = 10 * DAY
        early = {"<a@us>": mail("We will check the listing on our side.", now - 1 * DAY, to="hi@dir.example", dom="dir.example")}
        self.assertEqual(pr.promise_rows(early, now, live_domains={"dir.example"})[0]["status"], "OPEN")
        free = {"<a@us>": mail("We will check the listing on our side.", now - 3 * DAY, to="x@gmail.com", dom="gmail.com")}
        self.assertEqual(pr.promise_rows(free, now, live_domains={"gmail.com"})[0]["status"], "DUE")
        old_check = {"<a@us>": mail("We will check the listing on our side.", now - 3 * DAY, to="hi@dir.example", dom="dir.example")}
        self.assertEqual(pr.promise_rows(old_check, now, live_domains={"dir.example": "1970-01-01"})[0]["status"], "DUE")

    def test_no_followup_for_article_promise(self):
        now = 10 * DAY
        sent = {"<a@us>": mail("Our team will read the guidelines and come back to you.", now - 3 * DAY)}
        r = pr.promise_rows(sent, now, live_domains={"pub.example"})[0]
        self.assertEqual(r["status"], "DUE")
        self.assertIsNone(pr.followup_text(r))

    def test_old_mail_left_out(self):
        now = 40 * DAY
        self.assertEqual(pr.promise_rows({"<a@us>": mail("We will get back to you.", now - 30 * DAY)}, now), [])

    def test_markdown_has_due_first_and_no_address(self):
        now = 10 * DAY
        sent = {"<a@us>": mail("We will get back to you.", now - 5 * DAY), "<b@us>": mail("We will get back to you.", now - DAY, to="x@y.example")}
        md = pr.promises_md(pr.promise_rows(sent, now), "2026-12-18 01:00")
        self.assertLess(md.index("| DUE |"), md.index("| OPEN |"))
        self.assertNotIn("ed@pub.example", md)

    def test_ledger_rows(self):
        now = 10 * DAY
        rows = pr.ledger_rows({"<a@us>": mail("Hello,\nWe will get back to you.\n> quoted", now - DAY)}, now)
        self.assertEqual(rows[0]["promises"], 1)
        self.assertNotIn("quoted", rows[0]["text"])
        self.assertNotIn("ed@pub.example", pr.ledger_md(rows, "x"))


class DecideRules(unittest.TestCase):
    def test_agency_reply_never_ignored(self):
        text = "Re: TikTok agency ad account for US app installs\nPlease message us on WhatsApp to discuss the setup."
        self.assertEqual(fd.decide("SALES_PITCH", "adagency.example", text, "", CFG)[0], "imran")

    def test_reply_in_our_thread_never_ignored(self):
        self.assertEqual(fd.decide("SALES_PITCH", "agency.example", "Happy to hop on a call Monday.", "", CFG, ours=True)[0], "imran")

    def test_cold_pitch_still_ignored(self):
        self.assertEqual(fd.decide("SALES_PITCH", "seo.example", "We sell guest posts on news sites.", "", CFG)[0], "ignore")

    def test_login_code_ignored(self):
        text = "Your example.tools sign in link\nClick here to sign in."
        self.assertEqual(fd.decide("PLATFORM_LEGAL", "todays.example", text, "", CFG)[0], "ignore")

    def test_testflight_notice_ignored_even_from_apple(self):
        text = "Our App 1.1 (11) for iOS is now available to test."
        self.assertEqual(fd.decide("NOTICE", "email.apple.com", text, "", CFG)[0], "ignore")

    def test_testflight_rejection_goes_to_imran(self):
        text = "Our App 1.1 (11) for iOS is now available to test. Beta App Review: your build was rejected (Guideline 2.1)."
        self.assertEqual(fd.decide("NOTICE", "email.apple.com", text, "", CFG)[0], "imran")
        self.assertEqual(fd.decide("NOTICE", "email.apple.com", "TestFlight: ready to test? We found an issue.", "", CFG)[0], "imran")

    def test_testflight_words_from_other_sender_not_ignored_by_that_rule(self):
        self.assertEqual(fd.decide("PLATFORM_LEGAL", "tool.example", "Your build for iOS is now available to test", "", CFG)[0], "imran")

    def test_agency_mail_never_auto_sent_in_any_category(self):
        text = "Thanks for listing request. We run a TikTok ad account service for US app installs."
        for cat in ("DIRECTORY_ADMIN", "BACKLINK_PARTNER_FREE", "GUEST_ARTICLE", "PRODUCT_SUPPORT"):
            self.assertEqual(fd.decide(cat, "agency.example", text, "Thank you.", CFG, we_pay=False)[0], "imran", cat)

    def test_own_thread_never_auto_sent(self):
        self.assertEqual(fd.decide("DIRECTORY_ADMIN", "dir.example", "Your listing is live.", "Thank you.", CFG, we_pay=False, ours=True)[0], "imran")

    def test_app_review_mail_still_goes_to_imran(self):
        text = "There's an issue with your ViralRocket submission. Guideline 2.3.7."
        self.assertEqual(fd.decide("PLATFORM_LEGAL", "email.apple.com", text, "", CFG)[0], "imran")


class PassInReplier(unittest.TestCase):
    """replier.promises_pass: files written in every mode; the proven follow-up is sent once in live mode, never in dry mode."""

    def setUp(self):
        import tempfile
        import replier
        self.r = replier
        self.tmp = tempfile.mkdtemp()
        live = os.path.join(self.tmp, "live_links.md")
        with open(live, "w", encoding="utf-8") as f:
            f.write("| site | status | link rel | listing URL | first seen live | last checked | our page |\n|---|---|---|---|---|---|---|\n"
                    "| dir.example | LIVE | followed | https://dir.example/x | 2026-12-10 | %s | / |\n"
                    % __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%d"))
        self._live = replier.LIVE_LINKS_PATH
        self._fol = replier.PROMISES_FOLLOWED_PATH
        replier.LIVE_LINKS_PATH = live
        replier.PROMISES_FOLLOWED_PATH = os.path.join(self.tmp, "promises_followed.json")
        self._mem = os.environ.get("AI_COUNTER_OK")
        os.environ["AI_COUNTER_OK"] = "true"                       # the private logs branch was restored (the normal case)

    def tearDown(self):
        import shutil
        if self._mem is None:
            os.environ.pop("AI_COUNTER_OK", None)
        else:
            os.environ["AI_COUNTER_OK"] = self._mem
        self.r.LIVE_LINKS_PATH = self._live
        self.r.PROMISES_FOLLOWED_PATH = self._fol
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sent(self, now):
        return {"<a@inayaflow.ai>": mail("Thank you. We will check the listing on our side.", now - 3 * DAY, to="hi@dir.example",
                                         dom="dir.example", subject="Re: Your listing"),
                "<b@inayaflow.ai>": mail("Our team will read the guidelines and come back to you.", now - 3 * DAY)}

    def test_dry_mode_sends_nothing_and_writes_files(self):
        import time
        now = time.time()
        sent = self.sent(now)
        out = []
        log, n = self.r.promises_pass(sent, now, lambda m: out.append(m) or True, "dry", CFG, 5, out_dir=self.tmp)
        self.assertEqual((n, out), (0, []))
        self.assertTrue(any("WOULD SEND" in x for x in log))
        for f in ("sent_ledger.json", "sent_ledger.md", "promises.json", "promises_open.md"):
            self.assertTrue(os.path.exists(os.path.join(self.tmp, f)), f)
        with open(os.path.join(self.tmp, "promises_open.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("| DUE |", md)
        self.assertIn("| PROVED |", md)

    def test_live_mode_sends_one_followup_to_the_listing_only(self):
        import time
        now = time.time()
        sent = self.sent(now)
        out = []
        log, n = self.r.promises_pass(sent, now, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)
        self.assertEqual(n, 1)
        self.assertEqual(str(out[0]["To"]), "hi@dir.example")
        self.assertEqual(str(out[0]["In-Reply-To"]), "<a@inayaflow.ai>")
        self.assertIn("it is live", out[0].get_content())
        # next run: the follow-up is in `sent` -> FOLLOWED_UP, nothing more is sent
        log2, n2 = self.r.promises_pass(sent, now + 60, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)
        self.assertEqual(n2, 0)

    def test_no_second_followup_when_the_sent_copy_is_lost(self):
        """Fable FAIL 18 Dec #1: the IMAP append of the follow-up failed -> next run must still not send again."""
        import time
        now = time.time()
        out = []
        sent = self.sent(now)
        log, n = self.r.promises_pass(sent, now, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)
        self.assertEqual(n, 1)
        self.assertTrue(os.path.exists(self.r.PROMISES_FOLLOWED_PATH))
        fresh = self.sent(now)                                    # next run: Sent folder has NO copy of the follow-up
        log2, n2 = self.r.promises_pass(fresh, now + 300, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)
        self.assertEqual((n2, len(out)), (0, 1))

    def test_blocked_or_many_recipients_get_no_followup(self):
        import time
        now = time.time()
        out = []
        sent = {"<a@inayaflow.ai>": dict(mail("We will check the listing on our side.", now - 3 * DAY, to="hi@dir.example", dom="dir.example"),
                                         to_addrs={"hi@dir.example", "b@dir.example"})}
        log, n = self.r.promises_pass(sent, now, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)
        self.assertEqual(n, 0)

    def test_two_promises_to_one_listing_site_get_one_followup(self):
        """18 Dec first dry run: two threads to the same listing site both said WOULD SEND. One follow-up per listing domain."""
        import time
        now = time.time()
        promise = "We will check the details with our founder and come back to you."

        def two():
            return {"<p1@inayaflow.ai>": mail(promise, now - 4 * DAY, to="hello@dir.example", dom="dir.example", subject="Re: Notice A"),
                    "<p2@inayaflow.ai>": mail(promise, now - 3 * DAY, to="team@dir.example", dom="dir.example", subject="Re: Notice B")}
        out = []
        log, n = self.r.promises_pass(two(), now, lambda m: out.append(m) or True, "dry", CFG, 5, out_dir=self.tmp)
        self.assertEqual(sum("WOULD SEND" in x for x in log), 1)
        log, n = self.r.promises_pass(two(), now, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)
        self.assertEqual((n, len(out)), (1, 1))
        followed = self.r.load_followed()
        self.assertEqual(len([k for k, v in followed.items() if v.get("to_dom") == "dir.example"]), 2)   # both promises closed
        log, n = self.r.promises_pass(two(), now + 3600, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)
        self.assertEqual((n, len(out)), (0, 1))                                                    # never a second one

    def test_no_followup_when_the_memory_was_not_restored(self):
        """Fable 18 Dec: the logs clone failed -> follow-up memory empty -> live mode must send nothing this run."""
        import time
        now = time.time()
        os.environ.pop("AI_COUNTER_OK", None)
        out = []
        log, n = self.r.promises_pass(self.sent(now), now, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)
        self.assertEqual((n, out), (0, []))
        self.assertTrue(any("follow-ups held" in x for x in log))

    def test_sent_folder_is_a_second_memory(self):
        """Fable 18 Dec: the save of promises_followed.json failed, but the Sent folder holds our earlier follow-up to that site."""
        import time
        now = time.time()
        promise = "We will check the details with our founder and come back to you."
        sent = {"<p1@inayaflow.ai>": mail(promise, now - 4 * DAY, to="hello@dir.example", dom="dir.example", subject="Re: Notice A"),
                "<p2@inayaflow.ai>": mail(promise, now - 3 * DAY, to="team@dir.example", dom="dir.example", subject="Re: Notice B"),
                "<f1@inayaflow.ai>": mail(self.r.pr.FOLLOWUP_LISTING + "\n\nSam Founder", now - 1 * DAY, to="hello@dir.example",
                                          dom="dir.example", subject="Re: Notice A", parents={"<p1@inayaflow.ai>"})}
        out = []
        log, n = self.r.promises_pass(sent, now, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)   # followed file empty
        self.assertEqual((n, out), (0, []))

    def test_smtp_quit_error_after_accept_counts_as_sent(self):
        class Fake:
            def __init__(self, *a, **k): self.sent = []
            def login(self, *a): pass
            def send_message(self, m): self.sent.append(m)
            def quit(self): raise OSError("connection reset on QUIT")
            def close(self): pass

        class Refuse(Fake):
            def send_message(self, m): raise OSError("550 rejected")
        self.assertTrue(self.r.smtp_send(object(), "pw", factory=Fake))
        self.assertFalse(self.r.smtp_send(object(), "pw", factory=Refuse))

    def test_machine_address_variants(self):
        for a in ("no_reply", "no.reply", "noreply", "no-reply", "do_not_reply", "do.not.reply", "donotreply", "system", "mailer-daemon"):
            self.assertTrue(self.r.MACHINE_LOCAL_RE.match(a), a)
        for a in ("hello", "team", "nora", "editor"):
            self.assertFalse(self.r.MACHINE_LOCAL_RE.match(a), a)

    def test_system_address_gets_no_followup(self):
        import time
        now = time.time()
        sent = {"<s@inayaflow.ai>": mail("We will check the listing on our side.", now - 3 * DAY, to="system@dir.example", dom="dir.example")}
        out = []
        log, n = self.r.promises_pass(sent, now, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)
        self.assertEqual((n, out), (0, []))

    def test_blocked_domain_gets_no_followup(self):
        """A platform / supplier domain (fd.BLOCK_DOMAINS) never gets the automatic follow-up, even when the listing is PROVED."""
        import time
        now = time.time()
        live = os.path.join(self.tmp, "live_links.md")
        with open(live, "a", encoding="utf-8") as f:
            f.write("| github.com | LIVE | followed | https://github.com/x | 2026-12-10 | %s | / |\n"
                    % __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%d"))
        sent = {"<g@inayaflow.ai>": mail("Thank you. We will check the listing on our side.", now - 3 * DAY, to="support@github.com", dom="github.com")}
        out = []
        rows = __import__("promises").promise_rows(sent, now, live_domains=self.r.live_listing_domains())
        self.assertEqual(rows[0]["status"], "PROVED")                    # proved, but...
        log, n = self.r.promises_pass(sent, now, lambda m: out.append(m) or True, "live", CFG, 5, out_dir=self.tmp)
        self.assertEqual((n, out), (0, []))                              # ...never mailed


if __name__ == "__main__":
    unittest.main()
