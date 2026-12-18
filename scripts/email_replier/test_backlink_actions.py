"""Email replier <-> backlink watchdog (13 Dec 2026): listing / badge mails become rows in ops/backlink_actions.md and are never
answered with a text that says an action is done. 17 Dec 2026 (board row 704): they get the model's real answer (fixed ack when the
model claims a done step). Fake domains only."""
import contextlib, io, json, os, sys, tempfile, unittest
import unittest.mock as mock
from email.message import EmailMessage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for _k in ("REPLIER_FOUNDER_LIVE", "FOUNDER_SINCE", "FOUNDER_CONFIG", "DRY_RUN", "BACKLINK_ACTIONS"):
    os.environ.pop(_k, None)
import founder as fd   # noqa: E402
import replier as r    # noqa: E402
import actions as ba   # noqa: E402

CFG = {"signature": {"name": "Test Founder", "title": "Founder, ExampleCo", "website": "https://inayaflow.ai"},
       "profile": "ViralRocket reads public TikTok numbers. 16 free tools at https://inayaflow.ai/tools."}
MODEL_DRAFT = "Thanks! We have added your badge to our homepage and it is live now."      # a promise the model might write
GOOD_DRAFT = "Thank you for the note. The listing is ours and accurate. Our team will look at the badge on our side shortly."   # 17 Dec: a real answer
BADGE = ("Thanks for listing InayaFlow. To switch your link to dofollow, add our badge or a link on the submitted page, then press "
         "Check now in the dashboard: https://badges-example.com/dashboard/42")
DONE_TXT = "Finished, the link on your listing is switched to dofollow now."
WATCH = {"entries": [{"domain": "badges-example.com", "listing_url": "https://badges-example.com/p/inayaflow"}]}


def mail(frm="Ana <ana@badges-example.com>", subj="Your listing", body=BADGE, mid="<m1@badges-example.com>", **h):
    m = EmailMessage()
    m["From"], m["Subject"], m["Message-ID"], m["Date"] = frm, subj, mid, "Sun, 13 Dec 2026 16:40:00 +0000"
    for k, v in h.items():
        m[k.replace("_", "-")] = v
    m.set_content(body)
    return m.as_bytes()


class Imap:
    """INBOX with one mail (uid 7). tags = router keywords on it."""
    def __init__(self, raw, tags=(), answered_search=True):
        self.raw, self.tags, self.answered_search, self.stores = raw, set(tags), answered_search, []
    def login(self, u, p): pass
    def list(self): return "OK", [b'(\\Sent) "/" "Sent"']
    def select(self, *a, **k): return "OK", [b"1"]
    def append(self, *a, **k): return "OK", []
    def logout(self): pass
    def uid(self, cmd, *a):
        if cmd == "SEARCH":
            if "UNANSWERED" in a:
                return "OK", [b"7" if self.answered_search else b""]
            if "KEYWORD" in a:
                tag = a[a.index("KEYWORD") + 1]
                return "OK", [b"7" if tag in self.tags else b""]
            if a[1:2] == ("SINCE",) and len(a) == 3:
                return "OK", [b"7"]
            return "OK", [b""]
        if cmd == "FETCH":
            if "HEADER.FIELDS" in a[1]:
                frm = [l for l in self.raw.split(b"\n") if l.startswith(b"From:")][0].strip()
                return "OK", [(b"1 (UID 7 BODY[HEADER.FIELDS (FROM)] {40}", frm + b"\r\n\r\n"), b")"]
            return "OK", [(b"1 (UID 7 BODY[] {1})", self.raw)]
        if cmd == "STORE":
            self.stores.append(a)
        return "OK", []


def put(p, text):
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


def get(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def run(raw, llm_cat="DIRECTORY_ADMIN", tags=(), live=True, watch=WATCH, existing="", founder=True, outreach=False, outreach_cat="YES_SWAP",
        draft=MODEL_DRAFT):
    imap, sent, calls = Imap(raw, tags), [], []

    class Smtp:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, *a): pass
        def send_message(self, m): sent.append(m)
    out, files, old = io.StringIO(), {}, os.getcwd()
    with tempfile.TemporaryDirectory() as d:
        os.chdir(d)
        try:
            os.makedirs("ops")
            put("ops/founder_config.json", json.dumps(CFG))
            if watch is not None:
                put("ops/backlink_watchlist.json", json.dumps(watch))
            if existing:
                put("ops/backlink_actions.md", existing)
            llm = json.dumps({"category": llm_cat, "summary": "about the listing", "draft": draft, "we_pay": False, "todo": ""})
            with mock.patch.dict(os.environ, {"CONTACT_EMAIL_PASSWORD": "x"}), \
                 mock.patch.object(r.imaplib, "IMAP4_SSL", lambda *a, **k: imap), \
                 mock.patch.object(r, "load_sent", lambda *a, **k: {}), \
                 mock.patch.object(r.smtplib, "SMTP_SSL", Smtp), \
                 mock.patch.object(r, "founder_llm", lambda *a: calls.append(a) or llm), \
                 mock.patch.object(r, "llm_call", lambda *a: json.dumps({"category": outreach_cat, "summary": "s", "draft": "Thanks, we keep to link swaps. Which page of yours?"})), \
                 mock.patch.object(r, "matches_our_outreach", lambda *a, **k: outreach), \
                 mock.patch.object(r, "GO_LIVE_TS", 1700000000.0), \
                 mock.patch.object(r, "FOUNDER_SINCE_TS", 1700000000.0 if founder else 0.0), \
                 mock.patch.object(r, "FOUNDER_LIVE", live), \
                 mock.patch.dict(r.CFG, {"dry": False}), \
                 contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                rc = r.safe_main()
            for f in ("email_replier_log.md", "for_imran.md", "email_replier_drafts.md", "backlink_actions.md", "backlink_actions_new.json"):
                p = os.path.join("ops", f)
                files[f] = get(p) if os.path.exists(p) else ""
        finally:
            os.chdir(old)
    return {"rc": rc, "sent": sent, "calls": calls, "out": out.getvalue(), "files": files, "stores": imap.stores}


class Routing(unittest.TestCase):
    def test_badge_ask_from_a_watched_site_is_tracked_and_a_done_claim_falls_back_to_the_fixed_ack(self):
        res = run(mail())
        rows = ba.parse_rows(res["files"]["backlink_actions.md"])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["site"], row["kind"], row["status"], row["mid"]), ("badges-example.com", "ACTION_NEEDED", "OPEN", "<m1@badges-example.com>"))
        self.assertEqual(row["date"], "2026-12-13 16:40")
        self.assertIn("badge", row["ask"])
        self.assertEqual(row["note"], "link: https://badges-example.com/dashboard/42")
        self.assertEqual(len(json.loads(res["files"]["backlink_actions_new.json"])), 1)
        self.assertEqual(len(res["sent"]), 1)
        body = res["sent"][0].get_content()
        self.assertIn(r.ACK_TEXT, body)
        self.assertNotIn("added", body)                               # the model's "done" claim never goes out
        self.assertNotIn("live now", body)

    def test_badge_ask_gets_the_models_real_answer_when_it_promises_nothing_done(self):
        """17 Dec (board row 704): a listing ask is answered with the model's real text (it answers their question)."""
        res = run(mail(), draft=GOOD_DRAFT)
        self.assertEqual(len(res["sent"]), 1)
        self.assertIn(GOOD_DRAFT, res["sent"][0].get_content())
        self.assertEqual(len(ba.parse_rows(res["files"]["backlink_actions.md"])), 1)    # still a tracked action

    def test_no_reply_says_an_action_is_done(self):
        """Whatever the model writes, a listing ask or status mail never carries a "we have added / it is live" text."""
        for raw in (mail(), mail(body=DONE_TXT, mid="<m2@badges-example.com>")):
            for cat in ("DIRECTORY_ADMIN", "PRODUCT_SUPPORT", "BACKLINK_PARTNER_FREE"):
                res = run(raw, cat)
                for m in res["sent"]:
                    self.assertNotIn(MODEL_DRAFT, m.get_content())
                    self.assertIn(r.ACK_TEXT, m.get_content())

    def test_action_needed_other_category_goes_to_imran_not_sent(self):
        res = run(mail(), "PRODUCT_SUPPORT", draft=GOOD_DRAFT)
        self.assertEqual(res["sent"], [])
        self.assertIn("listing site asks us to do something", res["files"]["for_imran.md"])
        self.assertEqual(len(ba.parse_rows(res["files"]["backlink_actions.md"])), 1)

    def test_status_done_gets_no_reply_and_is_tracked(self):
        for draft in (MODEL_DRAFT, GOOD_DRAFT):
            res = run(mail(body=DONE_TXT), draft=draft)
            self.assertEqual(res["sent"], [], draft)
            self.assertEqual(ba.parse_rows(res["files"]["backlink_actions.md"])[0]["kind"], "STATUS_DONE")
            self.assertIn("listing site says it is done", res["files"]["email_replier_log.md"])
            self.assertEqual(res["files"]["for_imran.md"], "")

    def test_status_done_with_a_question_gets_a_real_answer(self):
        """17 Dec: before, Imran decided; now the model answers (a "done" claim still never goes out)."""
        res = run(mail(body=DONE_TXT + " Can you share it on your socials?"), draft=GOOD_DRAFT)
        self.assertEqual(len(res["sent"]), 1)
        self.assertIn(GOOD_DRAFT, res["sent"][0].get_content())
        res = run(mail(body=DONE_TXT + " Can you share it on your socials?"))          # model claims a done step
        self.assertEqual(res["sent"], [])
        self.assertIn("says a step is already done", res["files"]["for_imran.md"])

    def test_status_done_in_a_thread_gets_a_thank_you(self):
        res = run(mail(subj="Re: Your listing", body="Finished.", In_Reply_To="<n1@badges-example.com>"), draft=GOOD_DRAFT)   # their thread
        self.assertEqual(len(res["sent"]), 1)
        res = run(mail(subj="Re: Your listing", body="Finished.", In_Reply_To="<ours@inayaflow.ai>"), draft=GOOD_DRAFT)       # OUR thread (18 Dec)
        self.assertEqual(res["sent"], [])
        self.assertIn("a reply in a thread we started", res["files"]["for_imran.md"])

    def test_info_mail_from_a_watched_site_is_unchanged(self):
        res = run(mail(body="Can you confirm your category?"), draft=GOOD_DRAFT)
        self.assertEqual(res["files"]["backlink_actions.md"], "")
        self.assertEqual(len(res["sent"]), 1)
        self.assertIn(GOOD_DRAFT, res["sent"][0].get_content())          # today's founder behaviour, untouched

    def test_unknown_site_without_router_tag_is_not_tracked(self):
        res = run(mail(frm="Bo <bo@unknown-example.com>"))
        self.assertEqual(res["files"]["backlink_actions.md"], "")

    def test_router_listing_tag_makes_an_unknown_site_tracked(self):
        res = run(mail(frm="Bo <bo@unknown-example.com>"), tags=("IFRoute_DIRECTORY_STATUS",))
        self.assertEqual(ba.parse_rows(res["files"]["backlink_actions.md"])[0]["site"], "unknown-example.com")

    def test_money_offer_stays_a_draft_and_is_not_an_action(self):
        res = run(mail(body="Your listing is waiting. Get published today with Fast Track for $19."), "MONEY")
        self.assertEqual(res["sent"], [])
        self.assertEqual(res["files"]["backlink_actions.md"], "")
        self.assertIn("founder draft waiting", res["files"]["for_imran.md"])

    def test_newsletters_and_blocked_senders_never_open_a_row(self):
        """QA 13 Dec: List-Unsubscribe / Precedence bulk|list mails ("X is now live") and platform senders make no row."""
        for raw, tags in ((mail(body=DONE_TXT, List_Unsubscribe="<https://badges-example.com/u>"), ()),
                          (mail(body=DONE_TXT, Precedence="bulk"), ()), (mail(body=BADGE, Precedence="list"), ()),
                          (mail(frm="Gh <notify@github.com>", body=DONE_TXT), ("IFRoute_DIRECTORY_STATUS",))):
            res = run(raw, tags=tags)
            self.assertEqual(res["files"]["backlink_actions.md"], "", raw[:80])

    def test_file_error_only_skips_the_listing_part(self):
        with mock.patch.object(r.ba, "merge", side_effect=OSError("disk full")):    # the write of ops/backlink_actions.md fails
            res = run(mail())
        self.assertEqual(res["rc"], 0)
        self.assertIn("listing scan failed: OSError", res["out"])
        self.assertEqual(len(res["sent"]), 1)                    # the rest of the replier still ran (fixed ack, kind was known)
        self.assertIn(r.ACK_TEXT, res["sent"][0].get_content())

    def test_noreply_sender_is_tracked_but_never_answered(self):
        res = run(mail(frm="Badges <noreply@badges-example.com>"))
        self.assertEqual(res["sent"], [])
        self.assertEqual(res["calls"], [])
        self.assertEqual(len(ba.parse_rows(res["files"]["backlink_actions.md"])), 1)

    def test_tracked_even_with_the_founder_path_off(self):
        res = run(mail(), founder=False)
        self.assertEqual(res["sent"], [])
        self.assertEqual(len(ba.parse_rows(res["files"]["backlink_actions.md"])), 1)

    def test_known_message_id_is_not_added_again(self):
        first = run(mail())["files"]["backlink_actions.md"]
        again = run(mail(), existing=first)
        self.assertEqual(again["files"]["backlink_actions_new.json"], "")
        self.assertEqual(len(ba.parse_rows(again["files"]["backlink_actions.md"])), 1)

    def test_outreach_thread_listing_ask_goes_the_founder_way(self):
        """17 Dec: with the founder config on, a reply to our outreach is read by the founder path (the old swap prompt is not used)."""
        res = run(mail(subj="Re: link swap"), outreach=True, draft=GOOD_DRAFT)
        self.assertEqual(len(res["calls"]), 1)                                   # the founder model, not the outreach model
        self.assertEqual(len(res["sent"]), 1)
        self.assertIn(GOOD_DRAFT, res["sent"][0].get_content())
        self.assertNotIn("swap", res["sent"][0].get_content())

    def test_outreach_thread_listing_ask_without_founder_config_is_not_auto_answered(self):
        res = run(mail(subj="Re: link swap"), outreach=True, founder=False)
        self.assertEqual(res["sent"], [])
        self.assertIn("in an outreach thread (tracked in backlink actions)", res["files"]["for_imran.md"])

    def test_public_stdout_counts_only(self):
        res = run(mail())
        self.assertIn("listing mails: on=True read=1 action=1 said_done=0 info=0 new_rows=1", res["out"])
        self.assertNotIn("example", res["out"])
        self.assertNotIn("@", res["out"])

    def test_switch_off(self):
        with mock.patch.object(r, "ACTIONS_ON", False):
            res = run(mail())
        self.assertEqual(res["files"]["backlink_actions.md"], "")

    def test_override_rules(self):
        k, sd = ba.ACTION, "guardrail: says a step is already done"
        self.assertEqual(r.listing_override(k, "send", "", "DIRECTORY_ADMIN", GOOD_DRAFT, "x", CFG)[::2], ("send", GOOD_DRAFT))
        self.assertEqual(r.listing_override(k, "imran", sd, "DIRECTORY_ADMIN", MODEL_DRAFT, "x", CFG)[::2], ("send", r.ACK_TEXT))
        self.assertEqual(r.listing_override(k, "imran", sd, "PRODUCT_SUPPORT", MODEL_DRAFT, "x", CFG)[0], "imran")
        self.assertEqual(r.listing_override(k, "imran", "money", "DIRECTORY_ADMIN", MODEL_DRAFT, "x", CFG)[0], "imran")
        self.assertEqual(r.listing_override(k, "send", "", "PRODUCT_SUPPORT", GOOD_DRAFT, "x", CFG)[0], "imran")
        self.assertEqual(r.listing_override(ba.DONE_KIND, "send", "", "DIRECTORY_ADMIN", MODEL_DRAFT, "see https://a.example/?x=1", CFG)[0], "ignore")
        self.assertEqual(r.listing_override(ba.DONE_KIND, "send", "", "DIRECTORY_ADMIN", GOOD_DRAFT, "Finished.", CFG, True)[::2], ("send", GOOD_DRAFT))
        self.assertEqual(r.listing_override(ba.DONE_KIND, "imran", "their mail mentions money", "DIRECTORY_ADMIN", GOOD_DRAFT, "x", CFG)[0], "imran")
        self.assertEqual(r.listing_override(None, "send", "", "DIRECTORY_ADMIN", MODEL_DRAFT, "x", CFG), ("send", "", MODEL_DRAFT))
        self.assertIsNone(fd.check_text(r.ACK_TEXT, CFG, ""))

if __name__ == "__main__":
    unittest.main()
