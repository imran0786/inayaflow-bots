"""Listing / badge site threads get a short FIXED answer (15 Dec 2026). Fake domains only, no network."""
import contextlib, datetime, io, json, os, sys, tempfile, time, unittest
import unittest.mock as mock
from email.message import EmailMessage
from email.utils import formatdate

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for _k in ("REPLIER_FOUNDER_LIVE", "FOUNDER_SINCE", "FOUNDER_CONFIG", "DRY_RUN", "BACKLINK_ACTIONS", "LISTING_THREADS"):
    os.environ.pop(_k, None)
import founder as fd   # noqa: E402
import replier as r    # noqa: E402
import actions as ba   # noqa: E402

CFG = {"signature": {"name": "Test Founder", "title": "Founder, ExampleCo", "website": "https://inayaflow.ai"},
       "profile": "ViralRocket reads public TikTok numbers."}
WATCH = {"badges-example.com", "dir-example.com"}
ASK = "To switch your link to dofollow, add our badge on the submitted page, then press Check now in the dashboard."
UPSELL = ASK + " Or skip the queue with our Premium plan for $49."
DONE = "Finished, the link on your listing is switched to dofollow now."
NOW = time.time()


def mail(frm="Ana <ana@badges-example.com>", subj="Re: InayaFlow listing: link status", body=ASK, mid="<m1@badges-example.com>", age_h=2, **h):
    m = EmailMessage()
    m["From"], m["Subject"], m["Message-ID"], m["Date"] = frm, subj, mid, formatdate(NOW - age_h * 3600)
    for k, v in h.items():
        m[k.replace("_", "-")] = v
    m.set_content(body)
    return m.as_bytes()


class Imap:
    """INBOX: {uid: raw}. Flags are remembered, SEARCH honours UNANSWERED / KEYWORD / UNKEYWORD."""
    def __init__(self, mails):
        self.mails, self.flags, self.stores = {str(k).encode(): v for k, v in mails.items()}, {}, []
    def login(self, *a): pass
    def list(self): return "OK", [b'(\\Sent) "/" "Sent"']
    def select(self, *a, **k): return "OK", [b"1"]
    def append(self, *a, **k): return "OK", []
    def logout(self): pass
    def uid(self, cmd, *a):
        if cmd == "SEARCH":
            out = []
            for u in self.mails:
                f = self.flags.get(u, set())
                ok = True
                if "UNANSWERED" in a and "\\Answered" in f: ok = False
                if "ANSWERED" in a and "\\Answered" not in f: ok = False
                for i, x in enumerate(a):
                    if x == "KEYWORD" and a[i + 1] not in f: ok = False
                    if x == "UNKEYWORD" and a[i + 1] in f: ok = False
                if ok: out.append(u)
            return "OK", [b" ".join(out)]
        if cmd == "FETCH":
            if "HEADER.FIELDS" in a[1]:
                res = []
                for u in a[0].split(b","):
                    hdr = self.mails[u].split(b"\n\n")[0]
                    res += [(b"1 (UID " + u + b" BODY[HEADER.FIELDS (X)] {1}", hdr + b"\r\n\r\n"), b")"]
                return "OK", res
            return "OK", [(b"1 (UID " + a[0] + b" BODY[] {1})", self.mails[a[0]])]
        if cmd == "STORE":
            self.stores.append(a)
            self.flags.setdefault(a[0], set()).update(a[2].strip("()").split())
        return "OK", []


def run_pass(mails, mode="live", sent=None, sends_left=10):
    imap, out = Imap(mails), []
    log, dry, n = r.listing_threads_pass(imap, sent if sent is not None else {}, WATCH, datetime.date.today(),
                                         lambda m: out.append(m) or True, sends_left, CFG, mode)
    return {"imap": imap, "out": out, "log": log, "dry": dry, "n": n}


class FixedText(unittest.TestCase):
    def test_which_text(self):
        f = r.listing_fixed_reply
        self.assertEqual(f(ba.DONE_KIND, "Re: x", DONE), ("THANKS", "Hello,\n\n" + r.THANKS_TEXT))
        self.assertEqual(f(ba.ACTION, "Re: x", ASK), ("ON IT", "Hello,\n\n" + r.ACK_TEXT))
        self.assertEqual(f(ba.ACTION, "Re: x", UPSELL)[1], "Hello,\n\n" + r.ACK_TEXT + " " + r.FREE_LINE)   # upsell ignored, free part answered
        self.assertEqual(f(ba.ACTION, "Re: x", ASK, age_days=6)[1], "Hello,\n\n" + r.LATE_LINE + " " + r.ACK_TEXT)
        self.assertIsNone(f(ba.INFO, "Re: x", "Hello there.")[0])
        self.assertIsNone(f(ba.ACTION, "Re: x", ASK + " Which category do you want?")[0])                    # a real question -> Imran
        self.assertIsNone(f(ba.ACTION, "Re: x", ASK + " Our lawyer will write to you.")[0])
        self.assertEqual(f(ba.ACTION, "Re: x", "Could you please add our badge to the page?")[0], "ON IT")   # the ask itself may be a question

    def test_a_paid_only_ask_is_never_an_action(self):
        kind, _ask = ba.classify("Your listing", "Please upgrade to the Premium plan for $49 to publish your listing.")
        self.assertEqual(kind, ba.INFO)
        self.assertIsNone(r.listing_fixed_reply(kind, "Your listing", "x")[0])

    def test_texts_pass_every_guardrail(self):
        for body in (r.THANKS_TEXT, r.ACK_TEXT, r.ACK_TEXT + " " + r.FREE_LINE, r.LATE_LINE + " " + r.THANKS_TEXT):
            self.assertIsNone(fd.check_text("Hello,\n\n" + body, CFG, ""), body)
            self.assertNotRegex(body, r"https?://|\bpay|\bpaid|\bprice|\$|\bI\b|\bmy\b")


class Pass(unittest.TestCase):
    def test_own_domain_parent_without_sent_copy_is_our_thread(self):
        """Fable 18 Dec: an In-Reply-To / References id on our own domain = a thread we started, even with no Sent-folder copy."""
        for h in ({"In_Reply_To": "<our1@inayaflow.ai>"}, {"References": "<x@badges-example.com> <our1@inayaflow.ai>"}):
            res = run_pass({7: mail(**h)})
            self.assertEqual((res["n"], res["out"]), (0, []), h)
            self.assertIn("a reply in a thread we started", res["log"][0])

    def test_thread_started_from_old_gmail_copy_is_our_thread(self):
        """Fable note 18 Dec: Gmail-era threads have no id on our domain; the quoted header of our mail shows it is ours."""
        body = ASK + "\n\nOn Mon, 23 Nov 2026 at 10:00, InayaFlow <contact@inayaflow.ai> wrote:\n> Hello, a quick question about our listing."
        res = run_pass({7: mail(body=body, In_Reply_To="<CAold@mail.gmail.com>", References="<CAold@mail.gmail.com>")})
        self.assertEqual((res["n"], res["out"]), (0, []))
        self.assertIn("a reply in a thread we started", res["log"][0])
        self.assertTrue(r.quoted_from_us("x\nFrom: InayaFlow <contact@inayaflow.ai>\nSent: Monday"))
        self.assertFalse(r.quoted_from_us("Write to contact@inayaflow.ai any time."))

    def test_reply_in_a_thread_gets_the_fixed_text(self):
        res = run_pass({7: mail(In_Reply_To="<n1@badges-example.com>", References="<n1@badges-example.com>")})   # their thread, not ours
        self.assertEqual(res["n"], 1)
        m = res["out"][0]
        self.assertEqual(m["To"], "ana@badges-example.com")
        self.assertEqual(m["In-Reply-To"], "<m1@badges-example.com>")
        body = m.get_content()
        self.assertIn(r.ACK_TEXT, body)
        self.assertIn("Test Founder", body)
        self.assertIn("SENT fixed reply ON IT", res["log"][0])
        self.assertIn("\\Answered", res["imap"].flags[b"7"])
        self.assertIn(r.KEYWORD, res["imap"].flags[b"7"])
        again = r.listing_threads_pass(res["imap"], {}, WATCH, datetime.date.today(), lambda m: self.fail("second send"), 10, CFG, "live")
        self.assertEqual(again[2], 0)                                        # answered = never picked up again

    def test_a_fresh_notice_is_not_answered(self):
        res = run_pass({7: mail(subj="Your website is live on Example Tools!", body=DONE)})
        self.assertEqual((res["n"], res["out"]), (0, []))
        self.assertIn("a fresh notice, not a reply to a mail of ours", res["log"][0])
        self.assertEqual(res["imap"].flags[b"7"], {r.LISTING_KW})

    def test_upsell_line_no_longer_blocks(self):
        res = run_pass({7: mail(body=UPSELL)})
        self.assertIn(r.FREE_LINE, res["out"][0].get_content())
        self.assertNotRegex(res["out"][0].get_content(), r"\$|Premium|plan\b")

    def test_who_is_never_answered(self):
        mails = {1: mail(mid="<a@x>", List_Unsubscribe="<mailto:u@badges-example.com>"),          # newsletter
                 2: mail(frm="noreply@badges-example.com", mid="<b@x>"),                           # no-reply notice
                 3: mail(frm="Bob <bob@stranger-example.com>", mid="<c@x>"),                       # not a watched site
                 4: mail(frm="Someone <x@gmail.com>", mid="<d@x>"),                                # free mail, not our thread
                 5: mail(body="Hello, thanks for signing up.", mid="<e@x>"),                       # no ask, no status
                 6: mail(body=ASK + " Which category do you want?", mid="<f@x>")}                  # question -> Imran (old paths)
        res = run_pass(mails)
        self.assertEqual((res["n"], res["out"]), (0, []))
        self.assertEqual(len(res["log"]), 1)
        self.assertIn("Imran decides", res["log"][0])
        for u in (b"1", b"2", b"5", b"6"):
            self.assertEqual(res["imap"].flags[u], {r.LISTING_KW})                   # read once, left to the old paths (not "handled")
        self.assertNotIn(b"3", res["imap"].flags)
        self.assertNotIn(b"4", res["imap"].flags)

    def test_owner_answers_from_gmail_in_a_thread_we_started(self):
        """Imran 18 Dec 2026 (row 720): a reply in a thread WE started is never auto-answered; it is left for Imran's list."""
        sent = {"<chase1@inayaflow.ai>": {"text": "we checked https://badges-example.com/p/inayaflow", "is_reply": False, "parents": set(), "ts": NOW - 90000,
                                          "to_dom": "gmail.com"}}
        body = DONE + "\n\n> We cannot find a followed link on our listing yet (we checked https://badges-example.com/p/inayaflow)."
        res = run_pass({7: mail(frm="Owner <owner@gmail.com>", body=body, mid="<g@mail.gmail.com>", In_Reply_To="<chase1@inayaflow.ai>")}, sent=sent)
        self.assertEqual((res["n"], res["out"]), (0, []))
        self.assertIn("| badges-example.com | LISTING:STATUS_DONE | no fixed reply (a reply in a thread we started: Imran decides", res["log"][0])
        res = run_pass({7: mail(frm="Owner <owner@gmail.com>", body=body, mid="<g@mail.gmail.com>", In_Reply_To="<chase1@inayaflow.ai>")},
                       sent=sent, mode="dry")
        self.assertEqual(res["out"], [])
        self.assertIn("thread we started", res["dry"][0])

    def test_loop_guards(self):
        recent = {"<r1@inayaflow.ai>": {"text": "Hello,\n\n" + r.ACK_TEXT, "is_reply": True, "parents": {"<old@x>"}, "ts": NOW - 3600,
                                        "to_dom": "badges-example.com"}}
        res = run_pass({7: mail()}, sent=recent)
        self.assertEqual(res["n"], 0)
        self.assertIn("already got a fixed answer in the last 20 hours", res["log"][0])
        two = {"<r%d@inayaflow.ai>" % i: {"text": r.THANKS_TEXT, "is_reply": True, "parents": {"<root@x>"}, "ts": NOW - 5 * 86400, "to_dom": "badges-example.com"}
               for i in (1, 2)}
        res = run_pass({7: mail(References="<root@x> <r1@inayaflow.ai> <r2@inayaflow.ai>")}, sent=two)
        self.assertEqual(res["n"], 0)
        self.assertIn("a reply in a thread we started", res["log"][0])            # 18 Dec: our own thread -> Imran, before the 2-answer cap
        res = run_pass({1: mail(mid="<a@x>"), 2: mail(frm="Zed <zed@dir-example.com>", mid="<b@x>")}, sends_left=1)
        self.assertEqual(res["n"], 1)
        self.assertIn("deferred (send cap reached)", res["log"][1])
        self.assertNotIn(b"2", res["imap"].flags)                                    # deferred = tried again on the next run
        res = run_pass({1: mail(mid="<a@x>"), 2: mail(mid="<b@x>")})                 # two mails from one site in one run: one answer
        self.assertEqual(res["n"], 1)

    def test_dry_mode_sends_and_marks_nothing(self):
        res = run_pass({7: mail(body=UPSELL, age_h=120), 8: mail(body="Hello.", mid="<h@x>")}, mode="dry")
        self.assertEqual((res["n"], res["out"], res["imap"].stores, res["log"]), (0, [], [], []))
        self.assertIn("WOULD SEND fixed reply ON IT + free-listing line + late line", res["dry"][0])
        self.assertIn("no fixed reply", res["dry"][1])

    def test_mail_before_the_floor_is_never_answered(self):
        with mock.patch.object(r, "LISTING_FLOOR", (datetime.date.today() + datetime.timedelta(days=2)).isoformat()):
            res = run_pass({7: mail()})
        self.assertEqual(res["n"], 0)


class Bounce(unittest.TestCase):
    def test_bounce_row(self):
        m = EmailMessage()
        m["From"], m["Subject"], m["Message-ID"], m["Date"] = "Mail Delivery Subsystem <mailer-daemon@mx.example.net>", "Undelivered Mail Returned to Sender", "<b1@mx>", formatdate(NOW)
        m.set_content("Final-Recipient: rfc822; hi@dir-example.com\nDiagnostic-Code: smtp; 550 5.1.1 user unknown\n")
        row = r.bounce_action_row(m, WATCH)
        self.assertEqual((row["site"], row["kind"], row["status"]), ("dir-example.com", "BOUNCE", "OPEN"))
        self.assertNotIn("@", row["ask"] + row["note"])
        self.assertIsNone(r.bounce_action_row(m, {"other-example.com"}))
        text = ba.merge("", [row])
        self.assertIn("| dir-example.com | BOUNCE |", text)
        self.assertEqual(ba.open_rows(ba.parse_rows(text)), [])                      # the watchdog's ask review ignores BOUNCE rows


class Workflow(unittest.TestCase):
    def test_yml(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows", "email-replier.yml"), encoding="utf-8") as f:
            y = f.read()
        self.assertIn("test_listing_threads.py", y)
        self.assertRegex(y, r'LISTING_THREADS: "live"')
        self.assertIn("badge_listings.json", y)
        self.assertIn("listing_threads_dryrun.md", y)

    def test_default_is_off(self):
        self.assertEqual(r.LISTING_THREADS, "off")


if __name__ == "__main__":
    unittest.main()
