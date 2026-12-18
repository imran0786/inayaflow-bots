import unittest, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from email.message import EmailMessage
import replier as r


def mk(frm="Jo <jo@site.com>", subj="Re: hello", irt="<a@inayaflow.ai>", refs="<x@y> <a@inayaflow.ai>",
       mid="<m1@site.com>", **h):
    m = EmailMessage()
    m["From"] = frm
    m["Subject"] = subj
    m["Message-ID"] = mid
    if irt:
        m["In-Reply-To"] = irt
    if refs:
        m["References"] = refs
    for k, v in h.items():
        m[k.replace("_", "-")] = v
    m.set_content("hi")
    return m


class T(unittest.TestCase):
    def test_parse_ok(self):
        c, s, d = r.parse_llm_json('x {"category":"yes_swap","summary":"ok","draft":"Hi"} y')
        self.assertEqual((c, d), ("YES_SWAP", "Hi"))

    def test_parse_bad(self):
        self.assertEqual(r.parse_llm_json("nope")[0], "UNCLEAR")
        self.assertEqual(r.parse_llm_json('{"category":"WAT"}')[0], "UNCLEAR")

    def test_no_draft_for_noreply_cats(self):
        self.assertEqual(r.parse_llm_json('{"category":"AUTO_ACK","draft":"hi"}')[2], "")

    def test_guardrails(self):
        for bad in ["It costs $5", "We can pay you", "our price is", "send an invoice",
                    "10% discount", "see https://evil.com/x", "", "word " * 200]:
            self.assertIsNotNone(r.check_guardrails(bad), bad)
        self.assertIsNone(r.check_guardrails("Happy to swap links. The InayaFlow team"))
        self.assertIsNone(r.check_guardrails("see https://inayaflow.ai/tools"))

    def test_thread_match(self):
        self.assertTrue(r.matches_our_outreach(mk(), ["<a@inayaflow.ai>"]))
        self.assertFalse(r.matches_our_outreach(mk(), ["<zzz@inayaflow.ai>"]))
        self.assertFalse(r.matches_our_outreach(mk(irt=None, refs=None), ["<a@inayaflow.ai>"]))

    def test_gmail_origin_match(self):
        m = mk(irt="<CAabc@mail.gmail.com>", refs="<CAabc@mail.gmail.com>")
        self.assertTrue(r.matches_our_outreach(m, [], "Hi, InayaFlow here"))
        self.assertFalse(r.matches_our_outreach(m, [], "unrelated quote"))
        self.assertFalse(r.matches_our_outreach(mk(irt="<z@other.com>", refs="<z@other.com>"), [], "InayaFlow"))

    def test_earlier_swap_from_quote(self):
        m = mk(refs="<a@x> <b@mail.gmail.com>")
        self.assertTrue(r.earlier_swap_offer_in_thread(m, {}, "we could swap links"))
        self.assertFalse(r.earlier_swap_offer_in_thread(mk(refs="<a@x>"), {}, "we could swap links"))

    def test_domain_match(self):
        m = mk(frm="Lee <lee@blogsite-example.com>", irt="<q@weird>", refs="<q@weird>")
        self.assertTrue(r.matches_our_outreach(m, [], "", {"blogsite-example.com"}))
        self.assertFalse(r.matches_our_outreach(m, [], "", {"other.com"}))
        sub = mk(frm="x@mail.klap.app", irt=None, refs=None, subj="Re: hi")
        self.assertTrue(r.matches_our_outreach(sub, [], "", {"klap.app"}))
        fresh = mk(frm="x@klap.app", irt=None, refs=None, subj="Hello there")
        self.assertFalse(r.matches_our_outreach(fresh, [], "", {"klap.app"}))

    def test_answered_by_hand(self):
        # 12 Dec 2026: only a reply of ours to THIS message (or newer than it, same thread) counts as handled
        m = mk(refs="<a@x> <b@y> <c@mail.gmail.com>")
        self.assertFalse(r.answered_by_hand(m, {}, "InayaFlow swap"))        # old Gmail heuristic dropped: a quote of us is OLDER than their mail
        self.assertFalse(r.answered_by_hand(mk(refs="<c@mail.gmail.com>"), {}, "InayaFlow"))
        sent = {"<a@inayaflow.ai>": {"text": "x", "is_reply": True}}
        self.assertFalse(r.answered_by_hand(mk(), sent, ""))                 # our earlier reply is a PARENT of this mail: not an answer to it

    def test_new_message_in_thread_we_answered_before_is_not_dropped(self):
        # pitch P -> their R1 -> our reply S1 -> their NEW R2 (two agencies 9 + 12 Dec, two publishers 8 Dec)
        r2 = mk(irt="<s1@inayaflow.ai>", refs="<p@inayaflow.ai> <r1@site.com> <s1@inayaflow.ai>", mid="<r2@site.com>",
                Date="Sat, 12 Dec 2026 10:00:00 +0000")
        t = lambda d: r.received_ts(mk(Date=d))
        sent = {"<p@inayaflow.ai>": {"text": "pitch", "is_reply": False, "parents": set(), "ts": t("Mon, 07 Dec 2026 09:00:00 +0000")},
                "<s1@inayaflow.ai>": {"text": "reply", "is_reply": True, "parents": {"<p@inayaflow.ai>", "<r1@site.com>"},
                                      "ts": t("Tue, 08 Dec 2026 09:00:00 +0000")}}
        self.assertFalse(r.answered_by_hand(r2, sent))
        # our answer TO R2 (In-Reply-To / References hold R2's id) = handled
        sent["<s2@inayaflow.ai>"] = {"text": "x", "is_reply": True, "parents": {"<r2@site.com>"}, "ts": 0.0}
        self.assertTrue(r.answered_by_hand(r2, sent))
        del sent["<s2@inayaflow.ai>"]
        # a mail of ours in the same thread sent AFTER R2 arrived = handled
        sent["<s3@inayaflow.ai>"] = {"text": "x", "is_reply": True, "parents": {"<r1@site.com>"}, "ts": t("Sat, 12 Dec 2026 11:00:00 +0000")}
        self.assertTrue(r.answered_by_hand(r2, sent))
        # ... but a later mail of ours in ANOTHER thread is not
        sent["<s3@inayaflow.ai>"]["parents"] = {"<other@x.com>"}
        self.assertFalse(r.answered_by_hand(r2, sent))

    def test_is_bounce(self):
        self.assertTrue(r.is_bounce("Mail Delivery System <MAILER-DAEMON@bounces.jellyfish.systems>", "Undelivered Mail Returned to Sender"))
        self.assertTrue(r.is_bounce("postmaster@outlook.com", "Undeliverable: hello"))
        self.assertFalse(r.is_bounce("Jo <jo@site.com>", "Re: hello"))

    def test_go_live(self):
        self.assertEqual(r.parse_go_live(""), 0.0)
        self.assertGreater(r.parse_go_live("2026-11-18T12:00:00"), 0)

    def test_reply_headers(self):
        o = r.build_reply(mk(subj="Hello"), "Thanks!")
        self.assertEqual(o["To"], "jo@site.com")
        self.assertEqual(o["Subject"], "Re: Hello")
        self.assertEqual(o["In-Reply-To"], "<m1@site.com>")
        self.assertTrue(o["References"].endswith("<m1@site.com>"))
        self.assertIn("The InayaFlow team", o.get_content())

    def test_no_double_re(self):
        self.assertEqual(r.build_reply(mk(subj="Re: x"), "a")["Subject"], "Re: x")

    def test_automated(self):
        self.assertTrue(r.is_automated(mk(frm="noreply@x.com")))
        self.assertTrue(r.is_automated(mk(Auto_Submitted="auto-replied")))
        self.assertFalse(r.is_automated(mk()))

    def test_strip_quotes(self):
        t = "Sure!\n> old\nOn Mon, 3 Nov 2026 at 10:00 Bob <b@x.com> wrote:\nmore"
        self.assertEqual(r.strip_quotes(t), "Sure!")

    def test_earlier_swap(self):
        sent = {"<a@inayaflow.ai>": {"text": "we can swap links", "is_reply": True}}
        self.assertTrue(r.earlier_swap_offer_in_thread(mk(), sent))
        sent["<a@inayaflow.ai>"]["is_reply"] = False
        self.assertFalse(r.earlier_swap_offer_in_thread(mk(), sent))


class FakeImap:
    """Minimal IMAP stand-in holding one inbound reply from a fake third party."""
    def __init__(self, raw):
        self.raw = raw
    def login(self, u, p): pass
    def list(self): return "OK", [b'(\\Sent) "/" "Sent"']
    def select(self, *a, **k): return "OK", [b"1"]
    def append(self, *a, **k): return "OK", []
    def logout(self): pass
    def uid(self, cmd, *a):
        if cmd == "SEARCH":
            if "UNANSWERED" in a:
                return "OK", [b"1"]
            return "OK", [b""]
        if cmd == "FETCH":
            return "OK", [(b"1 (BODY[] {1})", self.raw)]
        return "OK", []


class StdoutAudit(unittest.TestCase):
    def test_no_third_party_data_in_stdout(self):
        import io, tempfile, contextlib, unittest.mock as mock
        secret_addr, secret_subj, secret_body = "zed.qux@thirdparty-example.org", "Quibble-Subject-77", "Wibble-Body-Text-99"
        m = mk(frm="Zed Qux <%s>" % secret_addr, subj="Re: " + secret_subj,
               irt="<CAabc@mail.gmail.com>", refs="<CAabc@mail.gmail.com>", Date="Wed, 18 Nov 2026 12:00:00 +0000")
        m.set_content(secret_body + "\n> InayaFlow swap")
        m.replace_header("Subject", "Re: " + secret_subj)
        raw = m.as_bytes()
        out = io.StringIO()
        sent = []
        class FakeSmtp:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def login(self, *a): pass
            def send_message(self, msg): sent.append(msg)
        draft = '{"category":"YES_SWAP","summary":"Zed Qux ' + secret_subj + '","draft":"Thanks, we would love to swap. Which page?"}'
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                with mock.patch.dict(os.environ, {"CONTACT_EMAIL_PASSWORD": "x"}),                      mock.patch.object(r.imaplib, "IMAP4_SSL", lambda *a, **k: FakeImap(raw)),                      mock.patch.object(r.smtplib, "SMTP_SSL", FakeSmtp),                      mock.patch.object(r, "llm_call", lambda *a: draft),                      mock.patch.object(r, "GO_LIVE_TS", 1.0),                      mock.patch.dict(r.CFG, {"dry": False}),                      contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    rc = r.safe_main()
            finally:
                os.chdir(old)
        text = out.getvalue()
        self.assertEqual(rc, 0)
        self.assertEqual(len(sent), 0)  # the logic did run; since 18 Dec a reply in our own outreach thread is a draft for Imran
        self.assertIn("replied=0", text)
        self.assertIn("for_imran=1", text)
        for needle in (secret_addr, "thirdparty-example", "Zed", "Qux", secret_subj, secret_body):
            self.assertNotIn(needle, text)

    def test_crash_prints_type_only(self):
        import io, contextlib, unittest.mock as mock
        out = io.StringIO()
        with mock.patch.object(r, "main", side_effect=ValueError("secret@x.com Subject text")), contextlib.redirect_stdout(out):
            self.assertEqual(r.safe_main(), 1)
        self.assertNotIn("secret@x.com", out.getvalue())
        self.assertIn("ValueError", out.getvalue())


class ModelFallback(unittest.TestCase):
    def setUp(self):
        import tempfile
        r.MODEL_USED.update({"haiku": 0, "deepseek": 0})
        self._count, self._ok = r.AI_COUNT_PATH, os.environ.get("AI_COUNTER_OK")
        r.AI_COUNT_PATH = os.path.join(tempfile.mkdtemp(), "ops", "ai_calls_replier.json")      # tests never touch ops/
        os.environ["AI_COUNTER_OK"] = "true"

    def tearDown(self):
        r.AI_COUNT_PATH = self._count
        if self._ok is None:
            os.environ.pop("AI_COUNTER_OK", None)
        else:
            os.environ["AI_COUNTER_OK"] = self._ok

    def test_fails_closed_when_the_counter_was_not_restored(self):
        import unittest.mock as mock
        os.environ.pop("AI_COUNTER_OK", None)
        self.assertFalse(r.ai_take_call(today="2026-11-23"))
        self.assertFalse(os.path.exists(r.AI_COUNT_PATH))
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k", "DEEPSEEK_API_KEY": "d"}), mock.patch.object(r, "_post_json") as post:
            with self.assertRaises(RuntimeError):
                r.llm_call("a", "b")
        post.assert_not_called()                                   # no private repo = no model call, neither Haiku nor DeepSeek

    def test_workflow_restores_the_counter_serialises_runs_and_sets_the_flag(self):
        w = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".github", "workflows", "email-replier.yml"), encoding="utf8").read()
        self.assertIn("group: email-replier", w)
        self.assertIn("cancel-in-progress: false", w)
        self.assertIn("ai_calls_replier.json", w)
        self.assertIn("AI_COUNTER_OK=true", w)
        self.assertIn("for i in 1 2 3 4; do", w)                         # push retried; if it still fails the job goes red
        self.assertIn("git pull -q --rebase origin ops-email-logs", w)

    def test_daily_model_call_cap(self):
        import unittest.mock as mock
        self.assertEqual(r.AI_CALLS_PER_DAY, 150)
        for _ in range(r.AI_CALLS_PER_DAY):
            self.assertTrue(r.ai_take_call(today="2026-11-23"))
        self.assertFalse(r.ai_take_call(today="2026-11-23"))                 # the 151st call is refused
        self.assertTrue(r.ai_take_call(today="2026-11-24"))                  # a new UTC day starts again
        self.assertEqual(r.ai_calls_today(today="2026-11-24"), 1)
        # at the cap, llm_call makes NO model call (neither Haiku nor DeepSeek) and raises: the mail is skipped and retried tomorrow
        import datetime
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        json = __import__("json")
        json.dump({"date": today, "calls": r.AI_CALLS_PER_DAY}, open(r.AI_COUNT_PATH, "w"))
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k", "DEEPSEEK_API_KEY": "d"}), mock.patch.object(r, "_post_json") as post:
            with self.assertRaises(RuntimeError):
                r.llm_call("a", "b")
        post.assert_not_called()

    def test_each_attempt_counts_including_the_retry(self):
        import unittest.mock as mock
        seq = [RuntimeError("x"), {"content": [{"type": "text", "text": "H2"}]}]
        def fake(url, body, headers):
            v = seq.pop(0)
            if isinstance(v, Exception):
                raise v
            return v
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}), mock.patch.object(r, "_post_json", fake), mock.patch.object(r.time, "sleep"):
            r.llm_call("a", "b")
        self.assertEqual(r.ai_calls_today(), 2)

    def test_a_long_reply_is_cut_before_the_model(self):
        self.assertLessEqual(len(r._user_prompt("s", "x" * 50000)), 1500 + 6000 + 100)

    def test_haiku_primary(self):
        import unittest.mock as mock
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k", "DEEPSEEK_API_KEY": "d"}),              mock.patch.object(r, "_post_json", return_value={"content": [{"type": "text", "text": "H"}]}) as post:
            self.assertEqual(r.llm_call("a", "b"), "H")
        self.assertEqual(post.call_args[0][0], "https://api.anthropic.com/v1/messages")
        self.assertEqual(post.call_args[0][1]["model"], "claude-haiku-5-5")
        self.assertEqual(r.MODEL_USED, {"haiku": 1, "deepseek": 0})

    def test_retry_once_then_deepseek(self):
        import unittest.mock as mock, urllib.error
        calls = []
        def fake(url, body, headers):
            calls.append(url)
            if "anthropic" in url:
                raise urllib.error.HTTPError(url, 529, "overloaded", {}, None)
            return {"choices": [{"message": {"content": "D"}}]}
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k", "DEEPSEEK_API_KEY": "d"}),              mock.patch.object(r, "_post_json", fake), mock.patch.object(r.time, "sleep"):
            self.assertEqual(r.llm_call("a", "b"), "D")
        self.assertEqual(sum("anthropic" in c for c in calls), 2)
        self.assertEqual(r.MODEL_USED, {"haiku": 0, "deepseek": 1})

    def test_retry_succeeds_second_time(self):
        import unittest.mock as mock
        seq = [RuntimeError("x"), {"content": [{"type": "text", "text": "H2"}]}]
        def fake(url, body, headers):
            v = seq.pop(0)
            if isinstance(v, Exception):
                raise v
            return v
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}),              mock.patch.object(r, "_post_json", fake), mock.patch.object(r.time, "sleep"):
            self.assertEqual(r.llm_call("a", "b"), "H2")
        self.assertEqual(r.MODEL_USED["haiku"], 1)


class MarksEveryDecision(unittest.TestCase):
    """Audit needs IFBotHandled on every post-go-live mail the replier decided on, even when it does not reply."""
    def _run(self, llm_json, date):
        import io, tempfile, contextlib, unittest.mock as mock
        m = mk(frm="Jo <jo@thirdparty-example.org>", subj="Re: hello", irt="<CAabc@mail.gmail.com>",
               refs="<CAabc@mail.gmail.com>", Date=date)
        m.set_content("Our rate is $50 per link.\n> InayaFlow swap")
        stores = []
        class Rec(FakeImap):
            def uid(self, cmd, *a):
                if cmd == "STORE":
                    stores.append(a)
                    return "OK", []
                return FakeImap.uid(self, cmd, *a)
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                with mock.patch.dict(os.environ, {"CONTACT_EMAIL_PASSWORD": "x"}),                      mock.patch.object(r.imaplib, "IMAP4_SSL", lambda *a, **k: Rec(m.as_bytes())),                      mock.patch.object(r, "llm_call", lambda *a: llm_json),                      mock.patch.object(r, "GO_LIVE_TS", 1700000000.0),                      mock.patch.dict(r.CFG, {"dry": False}),                      contextlib.redirect_stdout(io.StringIO()):
                    r.safe_main()
            finally:
                os.chdir(old)
        return stores

    def test_money_deal_skip_is_marked(self):
        stores = self._run('{"category":"MONEY_DEAL_OTHER","summary":"wants money","draft":""}', "Wed, 18 Nov 2026 12:00:00 +0000")
        self.assertTrue(any("IFBotHandled" in str(s) for s in stores))
        self.assertFalse(any("Answered" in str(s) for s in stores))

    def test_pre_golive_not_touched(self):
        stores = self._run('{"category":"MONEY_DEAL_OTHER","summary":"x","draft":""}', "Sun, 01 Jan 2023 12:00:00 +0000")
        self.assertEqual(stores, [])


class HaikuRoom26Nov(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._count, self._ok = r.AI_COUNT_PATH, os.environ.get("AI_COUNTER_OK")
        r.AI_COUNT_PATH = os.path.join(tempfile.mkdtemp(), "ops", "ai_calls_replier.json")
        os.environ["AI_COUNTER_OK"] = "true"

    def tearDown(self):
        r.AI_COUNT_PATH = self._count
        if self._ok is None:
            os.environ.pop("AI_COUNTER_OK", None)
        else:
            os.environ["AI_COUNTER_OK"] = self._ok

    def test_empty_first_reply_retries_with_twice_the_room_and_is_logged(self):
        import unittest.mock as mock, io, contextlib
        sent = []
        replies = [{"content": [{"type": "thinking", "thinking": ""}], "stop_reason": "max_tokens", "usage": {"input_tokens": 800, "output_tokens": 4000}},
                   {"content": [{"type": "text", "text": "OK"}], "stop_reason": "end_turn"}]
        fake = lambda url, body, headers: sent.append(body) or replies[len(sent) - 1]
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}), mock.patch.object(r, "_post_json", fake), \
                mock.patch.object(r.time, "sleep"), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(r.llm_call("a", "b"), "OK")
        self.assertEqual([b["max_tokens"] for b in sent], [4000, 8000])
        self.assertEqual(sent[0]["output_config"], {"effort": "low"})
        self.assertEqual(r.ai_calls_today(), 2)          # both asks counted against the daily cap
        self.assertIn("stop=max_tokens", out.getvalue())


class ThreadAndBounce12Dec(unittest.TestCase):
    """End to end through main(): a new message in a thread we answered before reaches the model / for_imran.md;
    a bounce is listed for Imran (recipient, date, reason), never AUTO_ACK, never a reply, never in stdout."""
    def _run(self, raw, sent_map, llm_json='{"category":"MONEY_DEAL_OTHER","summary":"wants a paid deal","draft":""}'):
        import io, tempfile, contextlib, unittest.mock as mock
        stores, calls, smtp = [], [], []
        class Rec(FakeImap):
            def uid(self, cmd, *a):
                if cmd == "STORE":
                    stores.append(a)
                    return "OK", []
                return FakeImap.uid(self, cmd, *a)
        class NoSmtp:
            def __init__(self, *a, **k): smtp.append(1)
        out, files = io.StringIO(), {}
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                with mock.patch.dict(os.environ, {"CONTACT_EMAIL_PASSWORD": "x"}), \
                     mock.patch.object(r.imaplib, "IMAP4_SSL", lambda *a, **k: Rec(raw)), \
                     mock.patch.object(r, "load_sent", lambda *a, **k: sent_map), \
                     mock.patch.object(r.smtplib, "SMTP_SSL", NoSmtp), \
                     mock.patch.object(r, "llm_call", lambda *a: calls.append(a) or llm_json), \
                     mock.patch.object(r, "GO_LIVE_TS", 1700000000.0), \
                     mock.patch.dict(r.CFG, {"dry": False}), \
                     contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    rc = r.safe_main()
                for f in ("email_replier_log.md", "for_imran.md"):
                    p = os.path.join("ops", f)
                    files[f] = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
            finally:
                os.chdir(old)
        return rc, stores, calls, smtp, out.getvalue(), files

    def test_new_message_in_answered_thread_goes_to_model_and_for_imran(self):
        m = mk(frm="Ann <ann@agency-example.org>", irt="<s1@inayaflow.ai>", refs="<p@inayaflow.ai> <r1@agency-example.org> <s1@inayaflow.ai>",
               mid="<r2@agency-example.org>", Date="Sat, 12 Dec 2026 10:00:00 +0000")
        sent = {"<p@inayaflow.ai>": {"text": "pitch", "is_reply": False, "parents": set(), "ts": 1.0},
                "<s1@inayaflow.ai>": {"text": "our reply", "is_reply": True, "parents": {"<p@inayaflow.ai>", "<r1@agency-example.org>"}, "ts": 2.0}}
        rc, stores, calls, smtp, out, files = self._run(m.as_bytes(), sent)
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 1)                                   # before the fix: HANDLED_BY_HAND, no model call
        self.assertNotIn("HANDLED_BY_HAND", files["email_replier_log.md"])
        self.assertIn("MONEY_DEAL_OTHER", files["for_imran.md"])
        self.assertEqual(smtp, [])

    def test_later_message_in_answered_thread_is_never_auto_sent(self):
        # Fable QA 12 Dec: even when the model says YES_SWAP with a clean draft, a later message in a thread we already
        # answered goes to Imran, never out by the robot (CORE_RULES section 3)
        m = mk(frm="Ann <ann@agency-example.org>", irt="<s1@inayaflow.ai>", refs="<p@inayaflow.ai> <r1@agency-example.org> <s1@inayaflow.ai>",
               mid="<r2@agency-example.org>", Date="Sat, 12 Dec 2026 10:00:00 +0000")
        sent = {"<p@inayaflow.ai>": {"text": "pitch", "is_reply": False, "parents": set(), "ts": 1.0},
                "<s1@inayaflow.ai>": {"text": "our reply", "is_reply": True, "parents": {"<p@inayaflow.ai>", "<r1@agency-example.org>"}, "ts": 2.0}}
        yes = '{"category":"YES_SWAP","summary":"agrees to a swap","draft":"Thanks, happy to swap. Which page? The InayaFlow team"}'
        for cat_json in (yes, yes.replace("YES_SWAP", "NO_SWAP_OR_PAID"), yes.replace("YES_SWAP", "WRONG_ROUTE")):
            rc, stores, calls, smtp, out, files = self._run(m.as_bytes(), sent, cat_json)
            self.assertEqual(rc, 0)
            self.assertEqual(len(calls), 1)                                # the model still sorts it
            self.assertEqual(smtp, [])                                     # nothing sent
            self.assertIn("later message in a thread we already answered: ", files["for_imran.md"])
            self.assertIn("agency-example.org", files["for_imran.md"])
            self.assertIn("no reply (later message in a thread we already answered)", files["email_replier_log.md"])
            self.assertTrue(any("IFBotHandled" in str(x) for x in stores))
            self.assertFalse(any("Answered" in str(x) for x in stores))
            self.assertNotIn("agency-example", out)

    def test_old_gmail_thread_with_our_quote_is_never_auto_sent(self):
        m = mk(frm="Bo <bo@site-example.org>", irt="<c@mail.gmail.com>", refs="<a@mail.gmail.com> <b@site-example.org> <c@mail.gmail.com>",
               mid="<r3@site-example.org>", Date="Sat, 12 Dec 2026 10:00:00 +0000")
        m.set_content("Sure, let's do it.\n> InayaFlow team: happy to swap")
        rc, stores, calls, smtp, out, files = self._run(m.as_bytes(), {}, '{"category":"YES_SWAP","summary":"ok","draft":"Great. The InayaFlow team"}')
        self.assertEqual((rc, smtp), (0, []))
        self.assertIn("later message in a thread we already answered", files["for_imran.md"])

    def test_odd_bounce_never_crashes_the_run(self):
        import unittest.mock as mock
        raw = ("From: MAILER-DAEMON@bounces.jellyfish.systems\nSubject: Undelivered Mail Returned to Sender\n"
               "Date: Sat, 12 Dec 2026 09:30:00 +0000\n\nbroken").encode()
        with mock.patch.object(r, "bounce_details", side_effect=ValueError("odd")):
            rc, stores, calls, smtp, out, files = self._run(raw, {})
        self.assertEqual(rc, 0)
        self.assertIn("| unknown recipient | BOUNCE | not delivered: delivery failed (details unreadable) |", files["for_imran.md"])

    def test_bounce_line_is_written_before_the_mark(self):
        import unittest.mock as mock
        raw = ("From: MAILER-DAEMON@bounces.jellyfish.systems\nSubject: Undelivered Mail Returned to Sender\n"
               "Date: Sat, 12 Dec 2026 09:30:00 +0000\n\n<x@gone-example.org>: host said: 550 5.1.1 User unknown\n").encode()
        order = []
        real = r.append_lines
        def rec(path, header, lines):
            if lines:
                order.append(("write", path))
            return real(path, header, lines)
        class Crash(Exception):
            pass
        import io, tempfile, contextlib
        class Rec(FakeImap):
            def uid(self, cmd, *a):
                if cmd == "STORE":
                    order.append(("mark",))
                    raise Crash()                                   # the run dies at the mark
                return FakeImap.uid(self, cmd, *a)
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                with mock.patch.dict(os.environ, {"CONTACT_EMAIL_PASSWORD": "x"}), \
                     mock.patch.object(r.imaplib, "IMAP4_SSL", lambda *a, **k: Rec(raw)), \
                     mock.patch.object(r, "load_sent", lambda *a, **k: {}), \
                     mock.patch.object(r, "append_lines", rec), \
                     mock.patch.object(r, "GO_LIVE_TS", 1700000000.0), \
                     mock.patch.dict(r.CFG, {"dry": False}), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(r.safe_main(), 1)
                saved = open(os.path.join("ops", "for_imran.md"), encoding="utf-8").read()
            finally:
                os.chdir(old)
        self.assertEqual(order[:2], [("write", "ops/for_imran.md"), ("mark",)])
        self.assertIn("x@gone-example.org", saved)

    def test_bounce_listed_for_imran_not_auto_ack(self):
        raw = ("From: Mail Delivery System <MAILER-DAEMON@bounces.jellyfish.systems>\nTo: contact@inayaflow.ai\n"
               "Subject: Undelivered Mail Returned to Sender\nDate: Sat, 12 Dec 2026 09:30:00 +0000\nMessage-ID: <b1@jellyfish.systems>\n"
               "In-Reply-To: <p@inayaflow.ai>\nAuto-Submitted: auto-replied\nMIME-Version: 1.0\n"
               'Content-Type: multipart/report; report-type=delivery-status; boundary="B"\n\n'
               "--B\nContent-Type: text/plain\n\nI'm sorry to have to inform you that your message could not be delivered.\n\n"
               "<editor@gone-site-example.org>: host mx.gone-site-example.org said: 550 5.1.1 User unknown\n\n"
               "--B\nContent-Type: message/delivery-status\n\nReporting-MTA: dns; mta.jellyfish.systems\n\n"
               "Final-Recipient: rfc822; editor@gone-site-example.org\nAction: failed\nStatus: 5.1.1\n"
               "Diagnostic-Code: smtp; 550 5.1.1 User unknown\n\n--B--\n").encode()
        rc, stores, calls, smtp, out, files = self._run(raw, {"<p@inayaflow.ai>": {"text": "pitch", "is_reply": False, "parents": set(), "ts": 1.0}})
        self.assertEqual(rc, 0)
        self.assertEqual((calls, smtp), ([], []))
        self.assertIn("| 2026-12-12 09:30 | editor@gone-site-example.org | BOUNCE | not delivered: 550 5.1.1 User unknown |", files["for_imran.md"])
        self.assertNotIn("AUTO_ACK", files["email_replier_log.md"])
        self.assertTrue(any("IFBotHandled" in str(s) for s in stores))
        self.assertFalse(any("Answered" in str(s) for s in stores))
        self.assertIn("bounces=1", out)
        self.assertNotIn("gone-site", out)                                # public CI log: counts only

if __name__ == "__main__":
    unittest.main()
