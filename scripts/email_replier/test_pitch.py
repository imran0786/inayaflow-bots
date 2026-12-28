"""Customer mails -> the Pro sales pitch (28 Dec 2026). Made-up mails only."""
import os, re, sys, unittest
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_founder as tf    # noqa: E402  (clears the switches, made-up config, fake mailbox)
import founder as fd         # noqa: E402
import pitch as pc           # noqa: E402
import replier as r          # noqa: E402

FR = "Je veux devenir viral sur TikTok, comment faire ?"
CUSTOMERS = [                                # (subject, body, language)
    ("How do I go viral?", "", "en"),
    ("Viral", "", "en"),
    ("viral", "Sent from my iPhone", "en"),
    ("Viral", "Envoyé de mon iPhone", "fr"),
    ("Moi vouloir être viral sur TikTok", "", "fr"),
    ("", FR, "fr"),
    ("Aide", "Bonjour, je voudrais plus de vues et plus d'abonnés sur mon compte.", "fr"),
    ("Hola", "Quiero hacerme viral en TikTok, ¿cómo lo hago?", "es"),
    ("más seguidores", "Mis videos no tienen vistas, quiero más vistas", "es"),
    ("TikTok", "Quero viralizar no TikTok, como faço?", "pt"),
    ("Hallo", "Ich will auf TikTok viral gehen", "de"),
    ("Ciao", "Voglio diventare virale su TikTok", "it"),
    ("Hoi", "Hoe ga ik viraal op TikTok?", "nl"),
    ("Pytanie", "Jak zdobyć więcej wyświetleń na TikToku?", "pl"),
    ("Merhaba", "TikTok'ta nasıl viral olurum?", "tr"),
    ("Halo", "Gimana cara biar video saya viral?", "id"),
    ("Xin chào", "Mình muốn viral trên TikTok", "vi"),
    ("質問", "TikTokでバズりたいです", "ja"),
    ("سؤال", "ابغى فيديوهاتي تجيب مشاهدات", "ar"),
    ("Help", "My videos get no views, I want to grow my TikTok account https://www.tiktok.com/@made.up.name", "en"),
    ("Привет", "Хочу больше просмотров", "en"),              # no Russian page: English pitch
    ("hello sir", "mujhe tiktok par viral hona hai", "en"),
    ("ViralRocket", "I'm a small creator, stuck at 200 views. Can your app help me go viral?", "en"),
]
NOT_CUSTOMERS = [
    ("Go viral on TikTok", "We help brands go viral. Book a call with our agency."),
    ("Your TikTok", "I can help you go viral and get more followers for your account."),
    ("Partnership", "I am a creator and I want to collab, my videos go viral."),
    ("Viral", "Read this week's list of viral tools: https://newsletter-example.com/issue/9"),
    ("This week in AI", "Twelve new tools. Unsubscribe any time. Some went viral."),
    ("Login", "I can't log in, and I want to go viral"),
    ("Refund", "I want a refund, my videos did not go viral"),
    ("Annuler", "Je veux annuler mon abonnement, pas de vues"),
    ("Cancelar", "Quiero cancelar, no tengo más vistas"),
    ("Viral Rocket", "Thanks for the listing of Viral Rocket"),
    ("Question about your listing", "Can you confirm your category?"),
    ("Votre agence", "Nous proposons nos services pour devenir viral."),
    ("", ""),
]


class Texts(unittest.TestCase):
    def test_every_language_passes_the_check(self):
        for lang in pc.LANGS:
            subj, body = pc.render(lang, "Ana Lopez")
            self.assertIsNone(pc.check(body, lang), lang)
            self.assertTrue(subj and "ViralRocket Pro" in subj, lang)
            self.assertLess(body.index("viralrocket.ai/"), body.index("apps.apple.com"), lang)       # website first, then the app
            self.assertTrue(body.endswith(pc.CONTACT), lang)
            self.assertEqual(body.count("\n- "), 5, lang)
            self.assertNotIn("|", body, lang)                                                        # never a table line in Imran's list
        self.assertEqual(set(pc.LANGS), {"en", "es", "fr", "ar", "id", "de", "pt", "nl", "vi", "it", "tr", "pl", "ja"})

    def test_links(self):
        self.assertIn("\nhttps://viralrocket.ai/pricing\n", pc.render("en")[1])
        self.assertIn("\nhttps://viralrocket.ai/fr/pricing\n", pc.render("fr")[1])
        self.assertIn("\nhttps://viralrocket.ai/pricing\n", pc.render("ru")[1])
        for lang in pc.LANGS:
            self.assertIn("\nhttps://apps.apple.com/app/id6843339016\n", pc.render(lang)[1])

    def test_english_under_it(self):
        self.assertEqual(pc.english_of("en"), "")
        for lang in pc.LANGS[1:]:
            en = pc.english_of(lang)
            self.assertIn("go viral on TikTok", en, lang)
            self.assertIn(pc.pricing_url(lang), en, lang)

    def test_check_blocks(self):
        good = pc.render("en")[1]
        for bad, why in ((good.replace("Talk soon", "I will help. Talk soon"), "first person"), (good + "\nOnly $5", "price"),
                         (good.replace("Go Pro here", "Get your free analysis here"), "free analysis"),
                         (good.replace("So every", "We guarantee every"), "promise"),
                         (good.replace("viralrocket.ai/pricing", "inayaflow.ai/pricing"), "two links")):
            self.assertIn(why, pc.check(bad, "en") or "", why)

    def test_first_name(self):
        for d, n in (("Ana Lopez", "Ana"), ("ANA LOPEZ", "Ana"), ("Jean-Marc Petit", "Jean-Marc"), ("ana", ""), ("", ""), ("TikTok Support", ""),
                     ("a@b.co", ""), ("King99 Tok", ""), ("Click https://x.example now", ""), ("The Viral Guy", "")):
            self.assertEqual(pc.first_name(d), n, d)
        self.assertTrue(pc.render("fr", "Ana Lopez")[1].startswith("Bonjour Ana,\n"))
        self.assertTrue(pc.render("fr")[1].startswith("Bonjour,\n"))


class Rule(unittest.TestCase):
    def test_customers(self):
        for s, b, lang in CUSTOMERS:
            self.assertTrue(pc.customer_rule(s, b), (s, b))
            self.assertEqual(pc.language(s, b), lang, (s, b))

    def test_not_customers(self):
        for s, b in NOT_CUSTOMERS:
            self.assertFalse(pc.customer_rule(s, b), (s, b))

    def test_subject_only(self):
        for s in ("Moi vouloir être viral sur TikTok", "Viral", "How can I go viral?"):
            self.assertTrue(pc.customer_rule(s, None), s)
        for s in ("Seven tricks that went viral on TikTok this week", "Weekly digest", "Get more views for your videos"):
            self.assertFalse(pc.customer_rule(s, None), s)

    def test_model_language(self):
        self.assertEqual(pc.language("Pro?", "Was kann die App?", "de"), "de")
        self.assertEqual(pc.language("Pro?", "x", "pt-BR"), "pt")
        self.assertEqual(pc.language("Pro?", "x", "ru"), "en")
        self.assertEqual(pc.language("Viral", "Envoyé de mon iPhone", "en"), "fr")        # an empty mail: the phone signature knows better
        self.assertEqual(fd.parse_lang('{"category":"CUSTOMER","lang":"FR"}'), "fr")
        self.assertEqual(fd.parse_lang("garbage"), "")

    def test_category(self):
        for cat in ("NOTICE", "UNCLEAR", "PERSONAL", "SALES_PITCH", "CREATOR_DEAL", "PRODUCT_SUPPORT"):
            self.assertEqual(fd.customer_category(cat, "icloud.com", "Viral", ""), "CUSTOMER", cat)
        self.assertEqual(fd.customer_category("NOTICE", "tiktok.com", "Viral", ""), "NOTICE")                      # a platform
        self.assertEqual(fd.customer_category("CUSTOMER", "gmail.com", "Help", "I can't log in"), "PRODUCT_SUPPORT")
        self.assertEqual(fd.customer_category("PRODUCT_SUPPORT", "gmail.com", "ViralRocket", "Where do I see how to get more views?"), "PRODUCT_SUPPORT")
        self.assertEqual(fd.customer_category("CUSTOMER", "directory-example.org", "Viral", "", listing=True), "UNCLEAR")
        self.assertEqual(fd.customer_category("DIRECTORY_ADMIN", "site.org", "Viral", ""), "DIRECTORY_ADMIN")


class FreePush(unittest.TestCase):
    def test_taken_out(self):
        t, cut = pc.drop_free_push("Hello,\n\nThe tab shows your best times. Run a free channel analysis first.\n\nStart here:\nhttps://inayaflow.ai/analyze\n\nWe are happy to help.")
        self.assertTrue(cut)
        self.assertEqual(t, "Hello,\n\nThe tab shows your best times. We are happy to help.")
        for s in ("Essayez notre analyse gratuite.", "Prueba el análisis gratis.", "Hol dir die kostenlose Analyse.", "Your account report is free.",
                  "جرب تحليل الحساب مجانا", "Analyze your account for free."):
            self.assertTrue(pc.FREE_PUSH_RE.search(s), s)
        for s in ("The tool is free to start.", "Thanks for the report about the bug.", "Feel free to write to us."):
            self.assertEqual(pc.drop_free_push(s), (s, False))

    def test_prompt(self):
        self.assertIn("CUSTOMER:", fd.SYSTEM)
        self.assertIn("never suggest a free analysis", fd.SYSTEM)


class EndToEnd(tf.EndToEnd):
    """The real run on a made-up mailbox. (Inherits only the helpers: the founder tests run in their own file.)"""

    def customer(self, cat="CUSTOMER", live=False, body=FR, subj="Bonjour", frm="Lea Martin <lea@mail-example.fr>", lang="fr", draft="", **kw):
        h = kw.pop("headers", {})
        with mock.patch.object(r, "CUSTOMER_PITCH_LIVE", live):
            return self.run_main(tf.mail(frm=frm, subj=subj, body=body, **h), self.j(cat, draft, lang=lang), **kw)

    def test_draft_on_top_not_sent(self):
        for cat in ("CUSTOMER", "NOTICE", "UNCLEAR", "SALES_PITCH", "CREATOR_DEAL"):
            res = self.customer(cat)
            self.assertEqual(res["sent"], [], cat)
            t = res["files"]["for_imran.md"]
            self.assertTrue(t.startswith("# For Imran"), cat)
            self.assertLess(t.index(pc.SECTION), t.index("| date |"))
            self.assertIn("Bonjour Lea,", t)
            self.assertIn("In English (for Imran, not sent)", t)
            self.assertIn("| CUSTOMER | Pro pitch ready (fr)", t)
            self.assertNotIn("lea@", t)
            self.assertNotIn("analyze", t)
            self.assertIn("DRAFT for Imran (Pro pitch, fr)", res["files"]["email_replier_log.md"])
            flags = " ".join(str(s) for s in res["stores"])
            self.assertIn("IFFounderSeen", flags)
            self.assertNotIn("Answered", flags)

    def test_model_text_is_never_used(self):
        res = self.customer(draft="Try our free analysis at https://inayaflow.ai/analyze")
        self.assertNotIn("free analysis", " ".join(res["files"].values()))

    def test_switch_on_sends_once_signed_by_the_team(self):
        res = self.customer(live=True)
        self.assertEqual(len(res["sent"]), 1)
        m = res["sent"][0]
        self.assertEqual((m["To"], m["Subject"]), ("lea@mail-example.fr", "Re: Bonjour"))
        self.assertIn("ViralRocket team", m["From"])
        body = m.get_content()
        self.assertNotIn("Test Founder", body)
        self.assertNotIn(fd.LATE_LINE, body)                                    # the test mail is old: no English line in a French text
        self.assertEqual(body.strip(), pc.render("fr", "Lea Martin")[1])
        self.assertEqual(self.customer(live=True, subj="")["sent"][0]["Subject"], pc.TEMPLATES["fr"]["subject"])

    def test_switch_on_keeps_every_limit(self):
        with mock.patch.object(r, "CUSTOMER_PITCH_LIVE", True):
            self.assertEqual(self.run_main(tf.mail(subj="x", body=FR), self.j("CUSTOMER", ""), live=False)["sent"], [])     # the master switch
        for body in (FR + " C'est quel prix ?", "How do I go viral and how much is Pro?", "How do I go viral? Our lawyer asks."):
            res = self.customer(live=True, body=body)
            self.assertEqual(res["sent"], [], body)
            self.assertIn("| CUSTOMER |", res["files"]["for_imran.md"], body)
        res = self.customer(live=True, headers={"In_Reply_To": "<x@elsewhere.org>"})
        self.assertEqual(res["sent"], [])                                       # never by itself in an existing thread
        self.assertEqual(self.customer(live=True, frm="Jo Do <jo@tiktok.com>")["sent"], [])
        self.assertEqual(self.customer(live=True, headers={"List_Unsubscribe": "<https://x.example/u>"})["calls"], [])

    def test_never_twice(self):
        done = {"text": pc.render("fr")[1], "is_reply": True, "parents": set(), "to_addrs": {"lea@mail-example.fr"}}
        res = self.customer(live=True, sent_folder={"<o@inayaflow.ai>": dict(done, ts=tf.T13 - 86400 * 9)})
        self.assertEqual(res["sent"], [])
        self.assertIn("wrote again after our Pro pitch", res["files"]["for_imran.md"])
        self.assertNotIn(pc.SECTION, res["files"]["for_imran.md"])
        res = self.customer(sent_folder={"<o@inayaflow.ai>": dict(done, ts=tf.T13 + 60)})
        self.assertEqual((res["sent"], res["files"]["for_imran.md"]), ([], ""))              # answered by hand since: nothing to do

    def test_two_mails_one_minute_apart_get_one_draft(self):
        class Two(tf.FakeImap):
            def uid(self, cmd, *a):
                if cmd == "SEARCH" and "UNANSWERED" in a:
                    return "OK", [b"1 2"]
                return super().uid(cmd, *a)
        raw = tf.mail(frm="Lea Martin <lea@mail-example.fr>", subj="Viral", body=FR)
        t = self.run_main(raw, self.j("UNCLEAR", ""), imap=Two(raw))["files"]["for_imran.md"]
        self.assertEqual(t.count("Bonjour Lea,"), 1)
        self.assertIn("already has a Pro pitch draft", t)

    def test_support_stays_support_without_the_free_analysis(self):
        res = self.customer("CUSTOMER", body="I can't log in to my account", lang="en")
        self.assertEqual(res["sent"], [])
        self.assertNotIn("apps.apple.com", " ".join(res["files"].values()))
        res = self.run_main(tf.mail(body="Where are my best times?"), self.j("PRODUCT_SUPPORT", "Open the Times tab. You can also run a free analysis at https://inayaflow.ai/analyze today."))
        self.assertEqual(res["sent"], [])
        self.assertIn("pushed the free analysis", res["files"]["for_imran.md"])
        self.assertNotIn("inayaflow.ai/analyze", res["files"]["email_replier_drafts.md"])
        res = self.run_main(tf.mail(body="Where are my best times?"), self.j("PRODUCT_SUPPORT", "They are in the Times tab of the dashboard."))
        self.assertEqual(len(res["sent"]), 1)                                   # a plain support answer: as before

    def test_list_keeps_what_was_there(self):
        old = r.FOR_IMRAN_HEADER + "| 2026-12-01 | a.org | MONEY | old row |\n"
        t = old
        for i in range(12):
            t = pc.put_on_top(t, r.FOR_IMRAN_HEADER, ["### draft %d (x)\n\ntext %d\n" % (i, i)], ["| 2026-12-28 | b.org | CUSTOMER | row %d |" % i])
        self.assertEqual(t.count(pc.SECTION), 1)
        self.assertEqual(t.count("\n### draft"), pc.MAX_ON_LIST)
        self.assertLess(t.index("draft 11 "), t.index("draft 10 "))
        sys.path.insert(0, os.path.join(HERE, "..", "reports"))
        import common as c
        rows = c.md_rows(t)
        self.assertEqual((len(rows), rows[0][3], rows[-1][3]), (13, "row 11", "old row"))      # the report robots still read every row

    def test_workflow_wiring(self):
        wf = open(os.path.join(HERE, "..", "..", ".github", "workflows", "email-replier.yml"), encoding="utf-8").read()
        self.assertIn("CUSTOMER_PITCH_LIVE: ${{ vars.CUSTOMER_PITCH_LIVE || 'false' }}", wf)
        self.assertIn("test_pitch.py", wf)
        self.assertFalse(r.CUSTOMER_PITCH_LIVE)


for _n in [n for n in dir(tf.EndToEnd) if n.startswith("test_") and n not in EndToEnd.__dict__]:
    setattr(EndToEnd, _n, None)              # not a second run of the founder tests


if __name__ == "__main__":
    unittest.main()
