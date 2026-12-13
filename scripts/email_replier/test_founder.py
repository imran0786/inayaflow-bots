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
        for cat in fd.AUTO_CATS:
            self.assertEqual(fd.decide(cat, "site.org", "a question", GOOD, CFG)[0], "send", cat)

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
    def run_main(self, raw, llm, live=True, cfg=CFG, since=1700000000.0, seen=False):
        imap = FakeImap(raw, seen)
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
                     mock.patch.object(r, "load_sent", lambda *a, **k: {}), \
                     mock.patch.object(r.smtplib, "SMTP_SSL", Smtp), \
                     mock.patch.object(r, "founder_llm", lambda *a: calls.append(a) or llm), \
                     mock.patch.object(r, "llm_call", lambda *a: self.fail("outreach path must not run")), \
                     mock.patch.object(r, "GO_LIVE_TS", 1700000000.0), \
                     mock.patch.object(r, "FOUNDER_SINCE_TS", since), \
                     mock.patch.object(r, "FOUNDER_LIVE", live), \
                     mock.patch.dict(r.CFG, {"dry": False}), \
                     contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    rc = r.safe_main()
                for f in ("email_replier_log.md", "for_imran.md", "email_replier_drafts.md"):
                    p = os.path.join("ops", f)
                    files[f] = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
            finally:
                os.chdir(old)
        return {"rc": rc, "stores": imap.stores, "sent": sent_mail, "calls": calls, "out": out.getvalue(), "files": files}

    def j(self, cat, draft=GOOD):
        return json.dumps({"category": cat, "summary": "asks about the listing", "draft": draft})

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
        for raw in (mail(frm="Peter <peter@sourceofsources.com>"), mail(frm="No <noreply@site.org>"), mail(Auto_Submitted="auto-replied")):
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
    def test_reply_in_a_thread_never_auto_sent(self):
        for kw in ({"subj": "Re: Question about your listing"}, {"In_Reply_To": "<x@elsewhere.org>"}, {"References": "<x@elsewhere.org>"}):
            raw = mail(**kw)
            res = self.run_main(raw, self.j("DIRECTORY_ADMIN"))
            self.assertEqual(res["sent"], [], kw)
            self.assertIn("a reply in an existing thread", res["files"]["for_imran.md"], kw)

    def test_long_mail_goes_to_imran(self):
        res = self.run_main(mail(body="Can you confirm your category? " + "Details here. " * 250), self.j("DIRECTORY_ADMIN"))
        self.assertEqual(res["sent"], [])
        self.assertIn("longer than the 2500-character cut", res["files"]["for_imran.md"])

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

    def test_workflow_wiring(self):
        wf = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows", "email-replier.yml"), encoding="utf-8").read()
        self.assertIn("REPLIER_FOUNDER_LIVE: ${{ vars.REPLIER_FOUNDER_LIVE", wf)
        self.assertIn("founder_config.json", wf)
        self.assertIn("test_founder.py", wf)
        self.assertEqual(wf.count("ai_calls_founder.json"), 3)          # restored and saved like the replier's own counter


if __name__ == "__main__":
    unittest.main()
