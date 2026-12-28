"""Customer mails -> the Pro sales pitch. Made-up mails only."""
import datetime, os, re, sys, unittest
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_founder as tf    # noqa: E402  (clears the switches, made-up config, fake mailbox)
import founder as fd         # noqa: E402
import pitch as pc           # noqa: E402
import replier as r          # noqa: E402

FR = "Mes vidéos restent à zéro. Il me faudrait plus de vues, merci."
CUSTOMERS = [                                # (subject, body, language)
    ("How do I go viral?", "", "en"),
    ("Viral", "", "en"),
    ("viral", "Sent from my iPhone", "en"),
    ("Viral", "Envoyé depuis mon Samsung", "fr"),
    ("Comment avoir plus de vues ?", "", "fr"),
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
    ("Viral", "Read this week's list of viral tools: https://news.example.com/issue/9"),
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
        for d in ("Mia Rossi", "Ben Kaya", "Mine Demir", "Ma Li", "Ja Morant", "Yo Sato", "Io Bianchi", "Eu Silva", "Me Tran", "Mi Tran"):
            for lang in pc.LANGS:                                                                    # a name is a name, not "my" / "I"
                body, plain = pc.render(lang, d)[1], pc.render(lang)[1]
                self.assertEqual(d.split()[0] in body, "{name}" in pc.TEMPLATES[lang]["body"], (lang, d))
                self.assertIsNone(pc.check(plain, lang), lang)
                self.assertEqual(body.split("\n", 1)[1], plain.split("\n", 1)[1], (lang, d))         # only the greeting line differs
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
        for s in ("Comment avoir plus de vues ?", "Viral", "How can I go viral?"):
            self.assertTrue(pc.customer_rule(s, None), s)
        for s in ("Seven tricks that went viral on TikTok this week", "Weekly digest", "Get more views for your videos"):
            self.assertFalse(pc.customer_rule(s, None), s)

    def test_model_language(self):
        self.assertEqual(pc.language("Pro?", "Was kann die App?", "de"), "de")
        self.assertEqual(pc.language("Pro?", "x", "pt-BR"), "pt")
        self.assertEqual(pc.language("Pro?", "x", "ru"), "en")
        self.assertEqual(pc.language("Viral", "Envoyé depuis mon Samsung", "en"), "fr")        # an empty mail: the phone signature knows better
        self.assertEqual(fd.parse_lang('{"category":"CUSTOMER","lang":"FR"}'), "fr")
        self.assertEqual(fd.parse_lang("garbage"), "")

    def test_category(self):
        for cat in ("NOTICE", "UNCLEAR", "PERSONAL", "SALES_PITCH", "CREATOR_DEAL", "PRODUCT_SUPPORT"):
            self.assertEqual(fd.customer_category(cat, "icloud.com", "Viral", ""), "CUSTOMER", cat)
        self.assertEqual(fd.customer_category("NOTICE", "tiktok.com", "Viral", ""), "NOTICE")                      # a platform
        self.assertEqual(fd.customer_category("CUSTOMER", "gmail.com", "Help", "I can't log in"), "PRODUCT_SUPPORT")
        self.assertEqual(fd.customer_category("PRODUCT_SUPPORT", "gmail.com", "ViralRocket", "Where do I see how to get more views?"), "PRODUCT_SUPPORT")
        self.assertEqual(fd.customer_category("CUSTOMER", "directory.invalid", "Viral", "", listing=True), "UNCLEAR")
        self.assertEqual(fd.customer_category("DIRECTORY_ADMIN", "site.org", "Viral", ""), "DIRECTORY_ADMIN")


    def test_who_already_pays_is_support(self):
        for t in ("I am already a Pro user, how do I get more views?", "I'm a paying customer and want to go viral", "I have ViralRocket Pro, how do I go viral?",
                  "I'm on the Pro plan and want more views", "My Pro account: how do I grow?", "I upgraded yesterday, how do I go viral?", "I pay for this every month and get no views",
                  "Je suis déjà abonné Pro, comment avoir plus de vues ?", "J'ai le plan Pro et je veux plus de vues", "Mon compte Pro : comment devenir viral ?",
                  "Ya soy usuario Pro, quiero más vistas", "Ya tengo Pro y quiero más vistas", "Ich bin schon Pro-Kunde und will mehr Aufrufe", "Ich habe Pro, wie gehe ich viral?",
                  "Já sou assinante Pro e quero mais visualizações", "Sono già abbonato, voglio diventare virale", "Ik heb al Pro, hoe ga ik viraal?",
                  "Mam już Pro, jak zdobyć więcej wyświetleń?", "Zaten Pro kullanıyorum, nasıl viral olurum?", "Saya sudah langganan Pro, gimana biar viral?",
                  "Mình đã mua Pro, muốn viral", "Pro会員です。バズりたいです", "انا مشترك وابغى مشاهدات"):
            self.assertTrue(pc.pays_already(t), t)
            for cat in ("CUSTOMER", "PRODUCT_SUPPORT", "NOTICE", "UNCLEAR"):
                self.assertNotEqual(fd.customer_category(cat, "example.org", "Hello", t), "CUSTOMER", (cat, t))
            self.assertEqual(fd.customer_category("CUSTOMER", "example.org", "Hello", t), "PRODUCT_SUPPORT", t)
            self.assertEqual(fd.customer_category("PRODUCT_SUPPORT", "example.org", "Hello", t), "PRODUCT_SUPPORT", t)
        for s, b, _lang in CUSTOMERS:
            self.assertFalse(pc.pays_already(s + "\n" + b), (s, b))
        for t in ("What do Pro users get?", "If I pay for Pro, will I get more views?", "Do I have to pay?", "How do I get Pro and go viral?", "Should I pay for Pro?", "I want to get Pro",
                  "I am a professional dancer and want to go viral", "Je veux passer Pro", "Quiero el plan Pro", "Is Pro good for my videos?", "I have promising videos but no views"):
            self.assertFalse(pc.pays_already(t), t)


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

    def customer(self, cat="CUSTOMER", live=False, body=FR, subj="Bonjour", frm="Lea Martin <lea@example.org>", lang="fr", draft="", **kw):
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
        self.assertEqual((m["To"], m["Subject"]), ("lea@example.org", "Re: Bonjour"))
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
        done = {"text": pc.render("fr")[1], "is_reply": True, "parents": set(), "to_addrs": {"lea@example.org"}}
        res = self.customer(live=True, sent_folder={"<o@inayaflow.ai>": dict(done, ts=tf.T13 - 86400 * 9)})
        self.assertEqual(res["sent"], [])
        self.assertIn("wrote again after our Pro pitch", res["files"]["for_imran.md"])
        self.assertNotIn(pc.SECTION, res["files"]["for_imran.md"])
        res = self.customer(sent_folder={"<o@inayaflow.ai>": dict(done, ts=tf.T13 + 60)})
        self.assertEqual((res["sent"], res["files"]["for_imran.md"]), ([], ""))              # answered by hand since: nothing to do

    def test_names_that_look_like_words_pass_the_check(self):
        for frm, lang in (("Mia Rossi", "it"), ("Ben Kaya", "tr"), ("Mine Demir", "en")):
            res = self.customer(live=True, frm=frm + " <x@example.org>", lang=lang, body="Viral" if lang == "en" else {"it": "Voglio diventare virale", "tr": "Nasıl viral olurum?"}[lang])
            self.assertEqual(len(res["sent"]), 1, frm)
            self.assertIn(frm.split()[0], res["sent"][0].get_content().split("\n")[0], frm)

    def test_an_address_we_wrote_to_before_is_never_automatic(self):
        for days in (3, 30, 59):
            before = {"<o@inayaflow.ai>": {"text": "Thank you.", "is_reply": False, "parents": set(), "to_addrs": {"lea@example.org"}, "ts": tf.T13 - 86400 * days}}
            res = self.customer(live=True, sent_folder=before)
            self.assertEqual(res["sent"], [], days)
            t = res["files"]["for_imran.md"]
            self.assertIn("we wrote to this address before", t)
            self.assertIn("Bonjour Lea,", t)                                    # the draft is there, Imran decides
        other = {"<o@inayaflow.ai>": {"text": "Thank you.", "is_reply": False, "parents": set(), "to_addrs": {"ana@example.org"}, "ts": tf.T13 - 86400}}
        self.assertEqual(len(self.customer(live=True, sent_folder=other)["sent"]), 1)

    def test_somebody_who_pays_gets_no_pitch(self):
        for cat in ("CUSTOMER", "NOTICE", "CREATOR_DEAL"):
            res = self.customer(cat, live=True, subj="Hello", body="I am already a Pro user, how do I get more views?", lang="en", draft="Any model text.")
            self.assertEqual(res["sent"], [], cat)
            self.assertIn("| PRODUCT_SUPPORT |", res["files"]["for_imran.md"], cat)
            self.assertNotIn("apps.apple.com", " ".join(res["files"].values()), cat)

    def test_answered_draft_leaves_the_list(self):
        ts = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc).timestamp()
        text = r.FOR_IMRAN_HEADER + "| 2026-11-30 | a.org | MONEY | old row |\n"
        for a in ("lea@example.org", "ana@example.org"):
            text = pc.put_on_top(text, r.FOR_IMRAN_HEADER, [pc.draft_block("2026-12-01", "example.org", a, "fr", "Pro pitch ready", pc.render("fr")[1], pc.english_of("fr"), "2026-12-01 10:00 UTC")],
                                 [pc.list_row("2026-12-01", "example.org", a, "fr", "Pro pitch ready", "asks")])
        self.assertEqual(pc.drop_answered(text, {"lea@example.org": ts - 5, "x@example.org": ts + 900}), text)            # written before their mail / somebody else
        one = pc.drop_answered(text, {"lea@example.org": ts + 900})
        self.assertEqual((pc.on_list(one, "lea@example.org"), pc.on_list(one, "ana@example.org")), (False, True))
        self.assertIn("answered (person %s)" % pc.person_id("lea@example.org"), one)
        self.assertIn("draft waiting (person %s)" % pc.person_id("ana@example.org"), one)
        none = pc.drop_answered(one, {"lea@example.org": ts + 900, "ana@example.org": ts + 900})
        self.assertNotIn(pc.SECTION, none)
        self.assertNotIn(pc.SECTION_END, none)
        self.assertIn("| old row |", none)
        self.assertTrue(none.startswith("# For Imran"))
        for t in ("", r.FOR_IMRAN_HEADER, "no list at all"):
            self.assertEqual(pc.drop_answered(t, {"lea@example.org": ts}), t)

    def test_answered_draft_leaves_the_list_in_the_real_run(self):
        """A later run with no customer mail in it: the sent folder shows our answer, the draft goes, the rest of the list stays."""
        first = self.customer()["files"]["for_imran.md"]
        self.assertTrue(pc.on_list(first, "lea@example.org"))
        real = r.read_text
        kept = {}

        def seeded(path):                                        # what the workflow restored before the run
            if path == r.FOR_IMRAN_PATH and not kept:
                kept["x"] = 1
                os.makedirs("ops", exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(first)
            return real(path)
        ours = {"text": "x", "is_reply": True, "parents": set(), "to_addrs": {"lea@example.org"}, "ts": tf.T13 + 3600}
        with mock.patch.object(r, "read_text", seeded):
            t = self.run_main(tf.mail(frm="Jo <jo@example.org>"), self.j("NOTICE", ""), sent_folder={"<o@inayaflow.ai>": ours})["files"]["for_imran.md"]
        self.assertFalse(pc.on_list(t, "lea@example.org"))
        self.assertNotIn("Bonjour Lea,", t)
        self.assertIn("answered (person %s)" % pc.person_id("lea@example.org"), t)

    def test_two_mails_one_minute_apart_get_one_draft(self):
        class Two(tf.FakeImap):
            def uid(self, cmd, *a):
                if cmd == "SEARCH" and "UNANSWERED" in a:
                    return "OK", [b"1 2"]
                return super().uid(cmd, *a)
        raw = tf.mail(frm="Lea Martin <lea@example.org>", subj="Viral", body=FR)
        t = self.run_main(raw, self.j("UNCLEAR", ""), imap=Two(raw))["files"]["for_imran.md"]
        self.assertEqual(t.count("Bonjour Lea,"), 1)
        self.assertIn("already made a Pro pitch draft for", t)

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
