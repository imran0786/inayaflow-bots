"""Founder path of the email replier (13 Dec 2026, board row 605). Every category, and that blocked categories never send."""
import contextlib, io, json, os, sys, tempfile, unittest
import unittest.mock as mock
from email.message import EmailMessage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for _k in ("REPLIER_FOUNDER_LIVE", "FOUNDER_SINCE", "FOUNDER_CONFIG", "DRY_RUN"):
    os.environ.pop(_k, None)
import founder as fd   # noqa: E402
import replier as r    # noqa: E402

CFG = {"signature": {"name": "Test Founder", "title": "Founder, ExampleCo", "website": "https://inayaflow.ai",
                     "linkedin": "https://www.linkedin.com/in/test-founder"},
       "profile": "ViralRocket reads public TikTok numbers. 16 free tools at https://inayaflow.ai/tools. Pro $19.99/month."}
T13 = __import__("email.utils").utils.parsedate_to_datetime("Sun, 13 Dec 2026 10:00:00 +0000").timestamp()   # the test mails' date
GOOD = "Thanks for the note. Our listing details are right: the tool is free to start at https://inayaflow.ai/tools with 16 free tools. We are happy to add a badge if that helps."


def mail(frm="Sam <sam@directory-example.org>", subj="Question about your listing", body="Can you confirm your category?", date="Sun, 13 Dec 2026 10:00:00 +0000", **h):
    m = EmailMessage()
    m["From"] = frm
    m["Subject"] = subj
    m["Message-ID"] = "<q1@directory-example.org>"
    m["Date"] = date
    for k, v in h.items():
        m[k.replace("_", "-")] = v
    m.set_content(body)
    return m.as_bytes()


class Guardrails(unittest.TestCase):
    def test_good_text(self):
        self.assertIsNone(fd.check_text(GOOD, CFG, "their mail"))

    def test_blocks(self):
        cases = {
            "We charge a fee for that.": "money word",
            "Our price is fine.": "money word",
            "I can help with that.": "first person",
            "Our lawyer will reply.": "legal word",
            "We have 50,000 users.": "number not in the facts",
            "See https://evil.example/x for more.": "foreign link",
            "Write to someone@else.com please.": "e-mail address",
            "We guarantee you will get views.": "promise",
            "word " * 200: "too long",
            "": "empty",
        }
        for text, why in cases.items():
            bad = fd.check_text(text, CFG, "their mail")
            self.assertIsNotNone(bad, text)
            self.assertIn(why.split()[0], bad, text)

    def test_numbers_from_their_mail_are_allowed(self):
        self.assertIsNone(fd.check_text("Yes, listing 4521 is ours.", CFG, "is listing 4521 yours?"))

    def test_signature_and_hosts_from_config_only(self):
        self.assertEqual(fd.signature(CFG).splitlines()[0], "Test Founder")
        self.assertIn("linkedin.com", fd.allowed_hosts(CFG))
        self.assertIsNone(fd.check_text("Our profile: https://www.linkedin.com/in/test-founder", CFG, ""))

    def test_config_missing_or_incomplete_is_off(self):
        self.assertIsNone(fd.load_config("/nonexistent.json"))
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"signature": {"name": "x"}}, f)
        self.assertIsNone(fd.load_config(f.name))
        os.unlink(f.name)

    def test_no_founder_identity_in_public_code(self):
        here = os.path.dirname(os.path.abspath(__file__))
        for name in ("founder.py", "replier.py"):
            t = open(os.path.join(here, name), encoding="utf-8").read().lower()
            self.assertNotIn("linkedin.com/in/", t)
            self.assertNotIn("javaid", t)


class Decide(unittest.TestCase):
    def test_auto_categories_send(self):
        for cat in fd.AUTO_CATS - {fd.DECLINE_CAT}:
            self.assertEqual(fd.decide(cat, "site.org", "a question", GOOD, CFG)[0], "send", cat)
        self.assertEqual(fd.decide(fd.DECLINE_CAT, "site.org", "Do you accept paid link insertions?", "", CFG)[0], "send")

    def test_blocked_categories_never_send(self):
        for cat in fd.IMRAN_CATS:
            self.assertEqual(fd.decide(cat, "site.org", "a question", GOOD, CFG)[0], "imran", cat)

    def test_ignore_categories(self):
        for cat in fd.IGNORE_CATS:
            self.assertEqual(fd.decide(cat, "site.org", "x", "", CFG)[0], "ignore", cat)

    def test_platform_domains_never_send(self):
        for dom in ("apple.com", "email.apple.com", "openai.com", "stripe.com", "viral.app", "hmrc.gov.uk"):
            self.assertEqual(fd.decide("PRODUCT_SUPPORT", dom, "a question", GOOD, CFG)[0], "imran", dom)

    def test_money_or_legal_in_their_mail_never_sends(self):
        for t in ("We can do it for $50", "What is your price?", "Our legal team asks", "send the invoice", "refund please"):
            self.assertEqual(fd.decide("PRODUCT_SUPPORT", "site.org", t, GOOD, CFG)[0], "imran", t)

    def test_bad_draft_goes_to_imran(self):
        self.assertEqual(fd.decide("DIRECTORY_ADMIN", "site.org", "x", "I will check.", CFG)[0], "imran")

    def test_parse(self):
        self.assertEqual(fd.parse('x {"category":"directory_admin","summary":"s","draft":"d"}'), ("DIRECTORY_ADMIN", "s", "d"))
        self.assertEqual(fd.parse("garbage")[0], "UNCLEAR")
        self.assertEqual(fd.parse('{"category":"SEND_MONEY"}')[0], "UNCLEAR")


class FakeImap:
    def __init__(self, raw, seen=False):
        self.raw, self.seen, self.stores, self.appended = raw, seen, [], []
    def login(self, u, p): pass
    def list(self): return "OK", [b'(\\Sent) "/" "Sent"']
    def select(self, *a, **k): return "OK", [b"1"]
    def append(self, *a, **k): self.appended.append(a); return "OK", []
    def logout(self): pass
    def uid(self, cmd, *a):
        if cmd == "SEARCH":
            if "UNANSWERED" in a:
                return "OK", [b"1"]
            if r.FOUNDER_KW in a:
                return "OK", [b"1" if self.seen else b""]
            return "OK", [b""]
        if cmd == "FETCH":
            return "OK", [(b"1 (BODY[] {1})", self.raw)]
        if cmd == "STORE":
            self.stores.append(a)
        return "OK", []


class EndToEnd(unittest.TestCase):
    def run_main(self, raw, llm, live=True, cfg=CFG, since=1700000000.0, seen=False, sent_folder=None, imap=None, dry=False):
        imap = imap or FakeImap(raw, seen)
        sent_mail, calls = [], []

        class Smtp:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def login(self, *a): pass
            def send_message(self, m): sent_mail.append(m)
        out, files = io.StringIO(), {}
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                os.makedirs("ops")
                if cfg:
                    json.dump(cfg, open("ops/founder_config.json", "w", encoding="utf-8"))
                with mock.patch.dict(os.environ, {"CONTACT_EMAIL_PASSWORD": "x"}), \
                     mock.patch.object(r.imaplib, "IMAP4_SSL", lambda *a, **k: imap), \
                     mock.patch.object(r, "load_sent", lambda *a, **k: dict(sent_folder or {})), \
                     mock.patch.object(r.smtplib, "SMTP_SSL", Smtp), \
                     mock.patch.object(r, "founder_llm", lambda *a: calls.append(a) or llm), \
                     mock.patch.object(r, "llm_call", lambda *a: self.fail("outreach path must not run")), \
                     mock.patch.object(r, "GO_LIVE_TS", 1700000000.0), \
                     mock.patch.object(r, "FOUNDER_SINCE_TS", since), \
                     mock.patch.object(r, "FOUNDER_LIVE", live), \
                     mock.patch.dict(r.CFG, {"dry": dry}), \
                     contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    rc = r.safe_main()
                for f in ("email_replier_log.md", "for_imran.md", "email_replier_drafts.md"):
                    p = os.path.join("ops", f)
                    files[f] = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
            finally:
                os.chdir(old)
        return {"rc": rc, "stores": imap.stores, "sent": sent_mail, "calls": calls, "out": out.getvalue(), "files": files}

    def j(self, cat, draft=GOOD, **extra):
        return json.dumps(dict({"category": cat, "summary": "asks about the listing", "draft": draft}, **extra))

    def test_directory_admin_is_answered_at_once_signed_by_the_founder(self):
        res = self.run_main(mail(), self.j("DIRECTORY_ADMIN"))
        self.assertEqual(len(res["sent"]), 1)
        m = res["sent"][0]
        self.assertIn("Test Founder", m["From"])
        self.assertEqual(m["To"], "sam@directory-example.org")
        body = m.get_content()
        self.assertTrue(body.rstrip().endswith("LinkedIn: https://www.linkedin.com/in/test-founder"))
        self.assertIn("SENT founder reply", res["files"]["email_replier_log.md"])
        flags = " ".join(str(s) for s in res["stores"])
        self.assertIn("IFFounderSeen", flags)
        self.assertIn("IFBotHandled", flags)
        self.assertIn("Answered", flags)
        self.assertNotIn("sam@", res["out"])                          # public log: counts only
        self.assertIn("founder: on=True live=True sent=1", res["out"])

    def test_product_support_and_free_partner_are_sent(self):
        for cat in ("PRODUCT_SUPPORT", "BACKLINK_PARTNER_FREE"):
            self.assertEqual(len(self.run_main(mail(), self.j(cat))["sent"]), 1, cat)

    def test_switch_off_means_draft_only(self):
        res = self.run_main(mail(), self.j("DIRECTORY_ADMIN"), live=False)
        self.assertEqual(res["sent"], [])
        self.assertIn("DRAFT only", res["files"]["email_replier_log.md"])
        self.assertIn(GOOD[:30], res["files"]["email_replier_drafts.md"])
        self.assertEqual(res["files"]["for_imran.md"], "")
        flags = " ".join(str(s) for s in res["stores"])
        self.assertIn("IFFounderSeen", flags)
        self.assertNotIn("IFBotHandled", flags)

    def test_blocked_categories_never_send_and_stay_on_imrans_list(self):
        for cat in ("MONEY", "CREATOR_DEAL", "PLATFORM_LEGAL", "PERSONAL", "UNCLEAR"):
            res = self.run_main(mail(), self.j(cat))
            self.assertEqual(res["sent"], [], cat)
            self.assertIn("founder draft waiting", res["files"]["for_imran.md"], cat)
            flags = " ".join(str(s) for s in res["stores"])
            self.assertNotIn("IFBotHandled", flags, cat)               # the mail router keeps showing it to Imran
            self.assertNotIn("Answered", flags, cat)

    def test_money_in_their_mail_never_sends_even_if_model_says_support(self):
        res = self.run_main(mail(body="How much is Pro? Is there a discount?"), self.j("PRODUCT_SUPPORT"))
        self.assertEqual(res["sent"], [])
        self.assertIn("mentions money", res["files"]["for_imran.md"])

    def test_platform_sender_never_sends(self):
        res = self.run_main(mail(frm="Jo <jo@apple.com>"), self.j("PRODUCT_SUPPORT"))
        self.assertEqual(res["sent"], [])

    def test_invented_number_in_draft_goes_to_imran(self):
        res = self.run_main(mail(), self.j("PRODUCT_SUPPORT", "We have 120,000 creators using it every day."))
        self.assertEqual(res["sent"], [])
        self.assertIn("number not in the facts", res["files"]["for_imran.md"])

    def test_sales_pitch_ignored_no_reply(self):
        res = self.run_main(mail(), self.j("SALES_PITCH", ""))
        self.assertEqual(res["sent"], [])
        self.assertEqual(res["files"]["for_imran.md"], "")
        self.assertIn("no reply", res["files"]["email_replier_log.md"])

    def test_off_without_config_or_since(self):
        for kw in ({"cfg": None}, {"since": 0.0}):
            res = self.run_main(mail(), self.j("DIRECTORY_ADMIN"), **kw)
            self.assertEqual((res["sent"], res["calls"], res["stores"]), ([], [], []), kw)

    def test_old_mail_untouched(self):
        res = self.run_main(mail(date="Sun, 01 Jan 2023 10:00:00 +0000"), self.j("DIRECTORY_ADMIN"))
        self.assertEqual((res["sent"], res["calls"], res["stores"]), ([], [], []))

    def test_journalist_digest_and_automated_mail_untouched(self):
        for raw in (mail(frm="SOS Desk <desk@sourceofsources.com>"), mail(frm="No <noreply@site.org>"), mail(Auto_Submitted="auto-replied")):
            res = self.run_main(raw, self.j("DIRECTORY_ADMIN"))
            self.assertEqual((res["sent"], res["calls"]), ([], []))

    def test_already_seen_untouched(self):
        res = self.run_main(mail(), self.j("DIRECTORY_ADMIN"), seen=True)
        self.assertEqual((res["sent"], res["calls"]), ([], []))

    def test_model_error_leaves_mail_unmarked(self):
        def boom(*a):
            raise RuntimeError("x")
        with mock.patch.object(r, "founder_llm", boom):
            imap = FakeImap(mail())
            old = os.getcwd()
            with tempfile.TemporaryDirectory() as d:
                os.chdir(d)
                try:
                    os.makedirs("ops")
                    json.dump(CFG, open("ops/founder_config.json", "w", encoding="utf-8"))
                    with mock.patch.dict(os.environ, {"CONTACT_EMAIL_PASSWORD": "x"}), \
                         mock.patch.object(r.imaplib, "IMAP4_SSL", lambda *a, **k: imap), \
                         mock.patch.object(r, "load_sent", lambda *a, **k: {}), \
                         mock.patch.object(r, "GO_LIVE_TS", 1700000000.0), \
                         mock.patch.object(r, "FOUNDER_SINCE_TS", 1700000000.0), \
                         mock.patch.dict(r.CFG, {"dry": False}), \
                         contextlib.redirect_stdout(io.StringIO()):
                        r.safe_main()
                finally:
                    os.chdir(old)
            self.assertEqual(imap.stores, [])

    # ---- 13 Dec Fable QA must-fixes 1-3 + optional items ----
    def test_reply_in_a_thread_is_never_auto_sent_for_support(self):
        for kw in ({"subj": "Re: Question about your listing"}, {"In_Reply_To": "<x@elsewhere.org>"}, {"References": "<x@elsewhere.org>"}):
            raw = mail(**kw)
            res = self.run_main(raw, self.j("PRODUCT_SUPPORT"))
            self.assertEqual(res["sent"], [], kw)
            self.assertIn("a reply in an existing thread", res["files"]["for_imran.md"], kw)

    def test_long_mail_goes_to_imran(self):
        res = self.run_main(mail(body="Can you confirm your category? " + "Details here. " * 250), self.j("PRODUCT_SUPPORT"))
        self.assertEqual(res["sent"], [])
        self.assertIn("longer than the 2500-character cut", res["files"]["for_imran.md"])
        res = self.run_main(mail(body="Can you confirm your category? " + "Details here. " * 500), self.j("DIRECTORY_ADMIN"))
        self.assertEqual(res["sent"], [])
        self.assertIn("longer than the 6000-character cut", res["files"]["for_imran.md"])

    def test_money_after_the_cut_or_as_html_entity_is_found(self):
        res = self.run_main(mail(body="Can you confirm your category? It is &#36;50 for the badge."), self.j("DIRECTORY_ADMIN"))
        self.assertEqual(res["sent"], [])
        self.assertIn("mentions money", res["files"]["for_imran.md"])
        whole = "x " * 1400 + "the listing fee is 20"
        self.assertEqual(fd.decide("DIRECTORY_ADMIN", "site.org", whole, GOOD, CFG)[0], "imran")

    def test_widened_money_words(self):
        for w in ("our rates", "we charge", "how much is it", "USD 10", "20 dollars", "GBP", "euros", "subscription", "buy it",
                  "purchase", "send us a quote", "compensation", "money", "fees", "sponsored", "paid"):
            self.assertTrue(fd.MONEY_RE.search(w), w)
        self.assertFalse(fd.MONEY_RE.search("Can you confirm your category and logo?"))

    def test_founder_sub_cap(self):
        import datetime as _dt
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "f.json")
            json.dump({"date": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d"), "calls": 40}, open(p, "w"))
            with mock.patch.object(r, "FOUNDER_COUNT_PATH", p), mock.patch.object(r, "call_anthropic", lambda *a, **k: self.fail("no call")):
                with self.assertRaises(RuntimeError):
                    r.founder_llm("hi", CFG)

    def test_bad_go_live_value_is_off(self):
        self.assertEqual(r.parse_go_live("not a date"), 0.0)
        self.assertGreater(r.parse_go_live("2026-12-13T01:00:00Z"), 0)

    def test_model_signature_caught(self):
        self.assertIn("signed", fd.check_text(GOOD + " Test Founder", CFG, ""))
        self.assertIn("signed", fd.check_text(GOOD + " Founder, ExampleCo", CFG, ""))

    # ---- 17 Dec 2026 (board row 704): SEO mails are answered by themselves ----
    def test_seo_reply_in_a_thread_is_answered(self):
        for cat in ("DIRECTORY_ADMIN", "BACKLINK_PARTNER_FREE", "GUEST_ARTICLE"):     # a thread THEY started: answered
            res = self.run_main(mail(subj="Re: Our listing", In_Reply_To="<n1@directory-example.org>", References="<n1@directory-example.org>"), self.j(cat))
            self.assertEqual(len(res["sent"]), 1, cat)

    def test_own_domain_parent_without_sent_copy_goes_to_imran(self):
        """Fable 18 Dec: an id on our own domain in In-Reply-To / References = our thread, even when the Sent copy is missing."""
        for cat in ("DIRECTORY_ADMIN", "GUEST_ARTICLE"):
            res = self.run_main(mail(subj="Re: Our listing", In_Reply_To="<ours1@inayaflow.ai>", References="<ours1@inayaflow.ai>"), self.j(cat))
            self.assertEqual(res["sent"], [], cat)
            self.assertIn("a reply in a thread we started", res["files"]["for_imran.md"])

    def test_thread_with_many_answers_of_ours_goes_to_imran(self):
        ids = ["<o%d@inayaflow.ai>" % i for i in range(4)]
        sent = {i: {"text": "x", "is_reply": True, "parents": set(), "ts": 1.0} for i in ids}
        res = self.run_main(mail(subj="Re: Our listing", In_Reply_To=ids[-1], References=" ".join(ids)), self.j("DIRECTORY_ADMIN"), sent_folder=sent)
        self.assertEqual(res["sent"], [])
        self.assertIn("a reply in a thread we started", res["files"]["for_imran.md"])
        res = self.run_main(mail(subj="Re: Our listing", In_Reply_To=ids[2], References=" ".join(ids[:3])), self.j("DIRECTORY_ADMIN"),
                            sent_folder={i: sent[i] for i in ids[:3]})
        self.assertEqual(res["sent"], [])                                         # 18 Dec (Imran, row 720): ANY mail of ours in the thread -> Imran
        self.assertIn("a reply in a thread we started", res["files"]["for_imran.md"])

    def test_earlier_text_of_ours_reaches_the_model_in_a_thread(self):
        sent = {"<ours1@inayaflow.ai>": {"text": "We would be glad to look at an outline first.", "is_reply": True, "parents": set(), "ts": 1.0}}
        res = self.run_main(mail(subj="Re: idea", body="Here is the outline: 1. why captions fail", In_Reply_To="<ours1@inayaflow.ai>"),
                            self.j("GUEST_ARTICLE"), sent_folder=sent)
        self.assertEqual(len(res["calls"]), 1)
        self.assertIn("outline first", res["calls"][0][2])
        self.assertEqual(res["sent"], [])                                         # 18 Dec (row 720): our own thread -> Imran's list
        self.assertIn("a reply in a thread we started", res["files"]["for_imran.md"])

    def test_metric_rate_is_not_money(self):
        body = "Your TikTok Engagement Rate Calculator is live. Please confirm the listing is yours and accurate, or point us to a better page."
        res = self.run_main(mail(body=body), self.j("DIRECTORY_ADMIN"))
        self.assertEqual(len(res["sent"]), 1)
        self.assertIsNone(fd.money_hit("engagement rate, follower rate and the view-rate calculator"))
        for w in ("our rates", "rate card", "what is your rate?"):
            self.assertTrue(fd.money_hit(w), w)

    def test_upsell_in_their_mail(self):
        up = "Your listing is live, please confirm it is yours. Want more? Featured placement is $49."
        res = self.run_main(mail(body=up), self.j("DIRECTORY_ADMIN", we_pay=False))
        self.assertEqual(len(res["sent"]), 1)                                     # the free part is answered, the upsell ignored
        for extra, why in (({}, "not clear that our answer is free"), ({"we_pay": True}, "not clear that our answer is free")):
            res = self.run_main(mail(body=up), self.j("DIRECTORY_ADMIN", **extra))
            self.assertEqual(res["sent"], [], extra)
            self.assertIn(why, res["files"]["for_imran.md"])
        res = self.run_main(mail(body=up), self.j("DIRECTORY_ADMIN", draft=GOOD + " We would like the featured placement.", we_pay=False))
        self.assertIn("touches their paid option", res["files"]["for_imran.md"])
        res = self.run_main(mail(body=up + " Send the invoice to billing."), self.j("DIRECTORY_ADMIN", we_pay=False))
        self.assertIn("invoice / contract / payout", res["files"]["for_imran.md"])
        res = self.run_main(mail(body=up), self.j("PRODUCT_SUPPORT", we_pay=False))
        self.assertIn("their mail mentions money", res["files"]["for_imran.md"])     # support keeps the strict money rule

    def test_paid_link_ask_gets_the_fixed_decline_only(self):
        res = self.run_main(mail(body="Does your site allow paid link insertions or guest content?"),
                            self.j("PAID_LINK_DECLINE", draft="Sure, our rate is 50."))
        self.assertEqual(len(res["sent"]), 1)
        body = res["sent"][0].get_content()
        self.assertIn(fd.DECLINE_TEXT, body)
        self.assertNotIn("rate is 50", body)
        res = self.run_main(mail(body="Can we write a free guest article for you?"), self.j("PAID_LINK_DECLINE"))
        self.assertEqual(res["sent"], [])                                         # no money words: the model was wrong, Imran decides
        sent = {"<d1@inayaflow.ai>": {"text": "Hello,\n\n" + fd.DECLINE_TEXT, "is_reply": True, "parents": set(), "ts": 1.0}}
        res = self.run_main(mail(subj="Re: x", body="Are you sure? We pay well.", In_Reply_To="<d1@inayaflow.ai>"),
                            self.j("PAID_LINK_DECLINE"), sent_folder=sent)
        self.assertEqual(res["sent"], [])
        self.assertIn("a reply in a thread we started", res["files"]["for_imran.md"])     # 18 Dec (row 720): Imran decides

    def test_done_claim_never_goes_out(self):
        self.assertIn("already done", fd.check_text("Thanks, we have added the badge to our homepage.", CFG, ""))
        res = self.run_main(mail(), self.j("DIRECTORY_ADMIN", draft="Thanks, we have claimed the page and verified it."))
        self.assertEqual(res["sent"], [])

    def test_late_line_and_todo(self):
        old = mail(date="Thu, 10 Dec 2026 10:00:00 +0000")
        res = self.run_main(old, self.j("DIRECTORY_ADMIN", todo="claim the listing page | today"))
        body = res["sent"][0].get_content()
        self.assertTrue(body.startswith(fd.LATE_LINE), body[:60])
        self.assertEqual(fd.with_late_line("Hi Sam,\n\nThanks."), "Hi Sam,\n\n" + fd.LATE_LINE + " Thanks.")
        self.assertEqual(fd.with_late_line(fd.with_late_line("Thanks.")), fd.LATE_LINE + " Thanks.")
        self.assertEqual(res["files"]["for_imran.md"].count("| TODO |"), 1)
        self.assertIn("Director to do (answered; robot's note, from their mail): claim the listing page today", res["files"]["for_imran.md"])

    def test_dry_run_writes_the_would_send_text_and_sends_nothing(self):
        res = self.run_main(mail(), self.j("DIRECTORY_ADMIN"), dry=True)
        self.assertEqual((res["sent"], res["stores"]), ([], []))
        self.assertIn(GOOD[:40], res["files"]["email_replier_drafts.md"])

    def test_unanswered_mail_marked_by_the_old_path_is_read_again_once(self):
        class Reopen(FakeImap):
            def uid(self, cmd, *a):
                if cmd == "SEARCH" and "UNANSWERED" in a:
                    return "OK", [b"1" if r.FOUNDER_KW in a else b""]          # only the founder search finds it (IFBotHandled already set)
                return super().uid(cmd, *a)
        raw = mail(subj="Re: data study", In_Reply_To="<p1@pub-example.org>", body="Could you write a 600-word guest article for our readers?")
        res = self.run_main(raw, self.j("GUEST_ARTICLE"), imap=Reopen(raw))
        self.assertEqual(len(res["sent"]), 1)
        bounce = mail(frm="Mail Delivery System <mailer-daemon@mx.example.org>", subj="Undelivered Mail Returned to Sender")
        res = self.run_main(bounce, self.j("NOTICE"), imap=Reopen(bounce))
        self.assertEqual(res["files"]["for_imran.md"], "")                       # a re-read bounce is never listed twice

    def test_strip_quotes_headers(self):
        outlook = "Thanks, write it please.\n\n________________________________\nFrom: Us <contact@inayaflow.ai>\nSent: Sunday\nOld text"
        self.assertEqual(r.strip_quotes(outlook), "Thanks, write it please.")
        gmail2 = "Here is the outline.\n\nOn Thu, 17 Dec 2026 02:37:49 -0000, Us <contact@inayaflow.ai>\nwrote:\n>\n> old"
        self.assertEqual(r.strip_quotes(gmail2), "Here is the outline.")
        zh = "finished\n\nInayaFlow <contact@inayaflow.ai> \u4e8e2026\u5e7412\u670813\u65e5 08:03\u5199\u9053\uff1a\n\n> Hi"
        self.assertEqual(r.strip_quotes(zh), "finished")

    def test_parse_extra(self):
        self.assertEqual(fd.parse_extra('{"we_pay": false, "todo": "claim\npage"}'), {"we_pay": False, "todo": "claim page"})
        self.assertEqual(fd.parse_extra('{"we_pay": "no"}')["we_pay"], None)
        self.assertEqual(fd.parse_extra("garbage"), {"we_pay": None, "todo": ""})

    # ---- 17 Dec Fable FAIL #1 must-fixes ----
    def test_in_reply_to_only_loop_hits_the_thread_cap(self):
        """A mailer that sets only In-Reply-To: the chain is found through our own replies' parents."""
        sent, prev = {}, "<t0@site.org>"
        for i in range(4):
            oid = "<o%d@inayaflow.ai>" % i
            sent[oid] = {"text": "x", "is_reply": True, "parents": {prev}, "ts": 1.0, "to_addrs": set()}
            prev = "<t%d@site.org>" % (i + 1)
            sent[oid]["parents"] |= {"<t%d@site.org>" % j for j in range(i + 1)} | {"<o%d@inayaflow.ai>" % j for j in range(i)}
        raw = mail(subj="Re: Our listing", In_Reply_To="<o3@inayaflow.ai>")
        m = r.email.message_from_bytes(raw, policy=r.policy.default)
        self.assertEqual(r.ours_in_thread(m, sent), 4)
        res = self.run_main(raw, self.j("DIRECTORY_ADMIN"), sent_folder=sent)
        self.assertEqual(res["sent"], [])
        self.assertIn("a reply in a thread we started", res["files"]["for_imran.md"])

    def test_per_address_guards(self):
        from email.utils import formatdate
        now = __import__("time").time()
        fresh = formatdate(now - 60)
        waits = (
            {"<a@inayaflow.ai>": {"text": "x", "ts": now - 7200, "to_addrs": {"sam@directory-example.org"}}},
            {"<a@inayaflow.ai>": {"text": "x", "ts": now - 7200, "to_addrs": {"jo@directory-example.org"}, "to_dom": "directory-example.org"}},
        )
        for sent in waits:                                                       # 20 h: no model call, not marked, read again later
            res = self.run_main(mail(date=fresh), self.j("DIRECTORY_ADMIN"), sent_folder=sent)
            self.assertEqual((res["sent"], res["calls"], res["stores"]), ([], [], []))
            self.assertIn("waiting_20h=1", res["out"])
        imran_cases = (
            ({"<a%d@inayaflow.ai>" % i: {"text": "x", "ts": now - 86400 * (10 + i), "to_addrs": {"sam@directory-example.org"}} for i in range(4)},
             fresh, "4 or more mails of ours to this address"),
            ({"<a@inayaflow.ai>": {"text": "x", "ts": T13 + 3600, "to_addrs": {"sam@directory-example.org"}}},
             "Sun, 13 Dec 2026 10:00:00 +0000", "after their mail arrived"),
        )
        for sent, date, why in imran_cases:
            res = self.run_main(mail(date=date), self.j("DIRECTORY_ADMIN"), sent_folder=sent)
            self.assertEqual(res["sent"], [], why)
            self.assertIn(why, res["files"]["for_imran.md"], why)
        free = {"<a@inayaflow.ai>": {"text": "x", "ts": now - 7200, "to_addrs": {"other@gmail.com"}, "to_dom": "gmail.com"}}
        res = self.run_main(mail(frm="Sam <sam@gmail.com>", date=fresh), self.j("DIRECTORY_ADMIN"), sent_folder=free)
        self.assertEqual(len(res["sent"]), 1)                                    # a free-mail domain is not one company

    def test_no_double_reply_on_the_7_day_re_read(self):
        """The robot answered, but the Answered flag was lost: the re-read finds our Sent copy to that address and sends nothing."""
        class Reopen(FakeImap):
            def uid(self, cmd, *a):
                if cmd == "SEARCH" and "UNANSWERED" in a:
                    return "OK", [b"1" if r.FOUNDER_KW in a else b""]
                return super().uid(cmd, *a)
        raw = mail(subj="Question about your listing")
        sent = {"<ours@inayaflow.ai>": {"text": "Thanks!", "is_reply": True, "parents": {"<other@x.org>"}, "ts": T13 + 600,
                                        "to_addrs": {"sam@directory-example.org"}}}
        res = self.run_main(raw, self.j("DIRECTORY_ADMIN"), imap=Reopen(raw), sent_folder=sent)
        self.assertEqual(res["sent"], [])

    def test_two_mails_from_one_address_in_one_run_get_one_answer(self):
        class Two(FakeImap):
            def uid(self, cmd, *a):
                if cmd == "SEARCH" and "UNANSWERED" in a:
                    return "OK", [b"1 2"]
                if cmd == "FETCH":
                    return "OK", [(b"1 (BODY[] {1})", self.raw.replace(b"<q1@", b"<q%s@" % a[0]))]
                return super().uid(cmd, *a)
        from email.utils import formatdate
        raw = mail(date=formatdate(__import__("time").time() - 60))
        res = self.run_main(raw, self.j("DIRECTORY_ADMIN"), imap=Two(raw))
        self.assertEqual(len(res["sent"]), 1)
        self.assertIn("waiting_20h=1", res["out"])                             # the 2nd mail waits: our 1st answer now sits in the Sent list

    def test_bulk_mail_is_never_answered(self):
        for kw in ({"List_Unsubscribe": "<https://site.org/u>"}, {"Precedence": "list"}):
            res = self.run_main(mail(**kw), self.j("DIRECTORY_ADMIN"))
            self.assertEqual((res["sent"], res["calls"]), ([], []), kw)

    def test_money_mail_gets_the_free_line_from_code(self):
        up = "Your listing is live, please confirm it is yours. Fast track review is $19."
        res = self.run_main(mail(body=up), self.j("DIRECTORY_ADMIN", we_pay=False))
        body = res["sent"][0].get_content()
        self.assertIn(fd.FREE_OPTION_LINE, body)
        self.assertEqual(body.count(fd.FREE_OPTION_LINE), 1)
        self.assertEqual(fd.seo_text("DIRECTORY_ADMIN", "$5", "We will stay with the free option and come back."),
                         "We will stay with the free option and come back.")          # never twice
        res = self.run_main(mail(body="Can you confirm your category?"), self.j("DIRECTORY_ADMIN"))
        self.assertNotIn(fd.FREE_OPTION_LINE, res["sent"][0].get_content())       # no money words: no line
        for extra in (" We also do UGC collabs for $50 per video.", " Our sponsor deal gives a discount."):
            res = self.run_main(mail(body=up + extra), self.j("DIRECTORY_ADMIN", we_pay=False))
            self.assertEqual(res["sent"], [], extra)
            self.assertIn("creator / deal / discount / sponsor", res["files"]["for_imran.md"])
        self.assertFalse(fd.CREATOR_DEAL_RE.search("a free TikTok analytics and creator toolset for creator-tools lists"))

    def test_swap_offer_in_the_draft_never_goes_out(self):
        for d in ("Thanks. We can link to your guide from our blog.", "Happy to swap links with you.", "We would link back in return.",
                  "A reciprocal mention works for us."):
            self.assertIn("swap", fd.check_text(d, CFG, ""), d)
            res = self.run_main(mail(), self.j("BACKLINK_PARTNER_FREE", draft=d))
            self.assertEqual(res["sent"], [], d)

    def test_widened_done_claims(self):
        for d in ("Our team has claimed the page.", "The listing is now verified.", "It has been published on our side.",
                  "You will find the badge on our homepage.", "We have added the token."):
            self.assertIn("already done", fd.check_text(d, CFG, ""), d)
        for d in ("We will check the details on our side.", "The listing is ours.", "Glad to hear the listing is live."):
            self.assertIsNone(fd.check_text(d, CFG, ""), d)

    def test_workflow_wiring(self):
        wf = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows", "email-replier.yml"), encoding="utf-8").read()
        self.assertIn("REPLIER_FOUNDER_LIVE: ${{ vars.REPLIER_FOUNDER_LIVE", wf)
        self.assertIn("founder_config.json", wf)
        self.assertIn("test_founder.py", wf)
        self.assertEqual(wf.count("ai_calls_founder.json"), 3)          # restored and saved like the replier's own counter


if __name__ == "__main__":
    unittest.main()
