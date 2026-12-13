"""Backlink actions (13 Dec 2026): listing / badge mail asks -> ops/backlink_actions.md -> worked by the backlink watchdog.
Fake domains only (*.example / example-*.com). Run: python3 -W ignore scripts/backlink_watchdog/test_actions.py"""
import contextlib, datetime, importlib, io, json, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ENV_SWITCHES = ("DRY_RUN", "WATCHDOG_FOLLOWUPS", "LOGS_DIR", "OUTBOX_DIR", "REQ_GAP", "ACTION_UPDATES_OUT")
for _k in ENV_SWITCHES:
    os.environ.pop(_k, None)

import watchdog as w   # noqa: E402
import actions as ba   # noqa: E402

T = datetime.date(2026, 12, 13)
BADGE_MAIL = ("Hi there,\nThanks for submitting your tool. To get a dofollow link, add our badge or a link on the submitted page, "
              "then press Check now in your dashboard: https://badges-example.com/dashboard/42 .\nCheers")


class Classify(unittest.TestCase):
    def test_action_asks(self):
        for subj, text in (("Your submission", BADGE_MAIL),
                           ("Re: InayaFlow", "Please resubmit both from the dashboard, the old form broke."),
                           ("Listing", "Your profile is missing information. Complete your profile so we can publish it."),
                           ("Action required", "Upload a logo for the listing."),
                           ("Backlink check failed", "We could not find our badge. Place the badge on your homepage and click Verify.")):
            kind, ask = ba.classify(subj, text)
            self.assertEqual(kind, ba.ACTION, text)
            self.assertLessEqual(len(ask.replace(" ...", "").split()), 20, ask)
            self.assertNotIn("http", ask)

    def test_status_done(self):
        for text in ("Finished, the link is switched to dofollow.", "Good news: your listing is now live!",
                     "Your product has been approved and published.", "We changed the link to dofollow as promised."):
            self.assertEqual(ba.classify("Update", text)[0], ba.DONE_KIND, text)

    def test_info_not_yet_money_verify_and_newsletters(self):
        for text in ("Your submission is in the queue and will be approved within 7 days.",
                     "Skip the line: get published in 24 hours with Fast Track for $29.",
                     "Upgrade to Premium to get a dofollow link.",
                     "Please confirm your email address to finish signing up: https://x.example/c",
                     "Your verification code is 123456.",
                     "This week: 12 new AI tools you will love. Read the newsletter.",
                     "Thanks for reaching out, we received your message."):
            self.assertEqual(ba.classify("Hello", text)[0], ba.INFO, text)

    def test_action_wins_over_done_and_money_sentence_is_dropped(self):
        kind, ask = ba.classify("Approved", "Your listing is live. Add our badge to your homepage to keep the link followed. "
                                            "Or pay $9 to skip it.")
        self.assertEqual(kind, ba.ACTION)
        self.assertIn("badge", ask)
        self.assertNotIn("$", ask)

    def test_ask_has_no_address_or_pipe(self):
        kind, ask = ba.classify("x", "Please add the badge | and mail admin@badges-example.com when done.")
        self.assertEqual(kind, ba.ACTION)
        self.assertNotIn("@", ask)
        self.assertNotIn("|", ask)


class Domains(unittest.TestCase):
    def test_watch_domains_from_list_and_link_checker_without_own_platforms(self):
        wl = {"entries": [{"domain": "badges-example.com"}, {"domain": "medium.com"},
                          {"domain": "x", "listing_url": "https://www.list-example.co.uk/p/1"}]}
        live = "| site | status | link rel | listing URL | first seen | last checked | our page |\n|---|---|---|---|---|---|---|\n" \
               "| dir-example.com | LIVE | followed | https://dir-example.com/t/a | 2026-12-01 | 2026-12-13 | / |\n"
        got = ba.watch_domains(wl, live)
        self.assertTrue({"badges-example.com", "list-example.co.uk", "dir-example.com"} <= got)
        self.assertNotIn("medium.com", got)

    def test_pick_site(self):
        watch = {"badges-example.com"}
        self.assertEqual(ba.pick_site("mail.badges-example.com", "", watch), "badges-example.com")
        self.assertEqual(ba.pick_site("gmail.com", "see https://badges-example.com/p/9", watch), "badges-example.com")
        self.assertEqual(ba.pick_site("other-example.com", "", watch), "other-example.com")


ROW = {"date": "2026-12-13 16:40", "site": "badges-example.com", "kind": ba.ACTION, "ask": "add our badge then press Check now",
       "mid": "<a1@badges-example.com>", "status": "OPEN", "note": "link: https://badges-example.com/dashboard/42"}


class FileMerge(unittest.TestCase):
    def test_append_once_and_roundtrip(self):
        t = ba.merge("", [ROW])
        t2 = ba.merge(t, [ROW, dict(ROW, ask="other")])          # same message-id: not added again
        rows = ba.parse_rows(t2)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "OPEN")
        self.assertEqual(rows[0]["note"], ROW["note"])
        self.assertTrue(t2.startswith("# Backlink actions"))

    def test_long_message_id_survives_the_round_trip(self):
        """QA 13 Dec must-fix 2: a 250-char Message-ID is cut in the file; the key must still match on the next run."""
        long_row = dict(ROW, mid="<" + "a" * 240 + "@badges-example.com>")
        t = ba.merge("", [long_row])
        self.assertEqual(ba.merge(t, [long_row]), t)
        self.assertEqual(len(ba.parse_rows(t)), 1)
        self.assertEqual(ba.row_key(ba.parse_rows(t)[0]), ba.row_key(long_row))

    def test_pipe_in_message_id_or_ask_survives_the_round_trip(self):
        for row in (dict(ROW, mid="<a|b  c@badges-example.com>"), dict(ROW, mid="", ask="add the badge | then   press check")):
            t = ba.merge("", [row])
            self.assertEqual(ba.merge(t, [row]), t, row["mid"])
            self.assertEqual(ba.row_key(ba.parse_rows(t)[0]), ba.row_key(row))

    def test_site_link_rejects_backslash_and_user_at_host(self):
        self.assertEqual(ba.site_link("https://badges-example.com@evil.example/x https://badges-example.com\\@evil.example/", "badges-example.com"), "")
        self.assertEqual(ba.site_link("go https://badges-example.com/dash/1.", "badges-example.com"), "https://badges-example.com/dash/1")

    def test_info_rows_never_written(self):
        self.assertEqual(ba.parse_rows(ba.merge("", [dict(ROW, kind=ba.INFO)])), [])

    def test_updates_change_open_rows_only(self):
        t = ba.merge("", [ROW, dict(ROW, mid="<b2@x.example>", site="hand-example.com")])
        t = t.replace("| hand-example.com | ACTION_NEEDED | add our badge then press Check now | <b2@x.example> | OPEN |",
                      "| hand-example.com | ACTION_NEEDED | add our badge then press Check now | <b2@x.example> | CLOSED |")
        upd = {"<a1@badges-example.com>": {"status": "DONE", "note": "DONE proof"}, "<b2@x.example>": {"status": "DONE", "note": "x"}}
        rows = ba.parse_rows(ba.merge(t, (), upd))
        self.assertEqual([(r["site"], r["status"]) for r in rows], [("badges-example.com", "DONE"), ("hand-example.com", "CLOSED")])

    def test_cli_merge_on_a_fresh_copy(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        path, new = os.path.join(d, "ops", "backlink_actions.md"), os.path.join(d, "new.json")
        json.dump([ROW], open(new, "w", encoding="utf-8"))
        out = subprocess.run([sys.executable, os.path.join(HERE, "actions.py"), "merge", path, "--new", new], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("badges-example", out.stdout)                # public log: counts only
        upd = os.path.join(d, "u.json")
        json.dump({"<a1@badges-example.com>": {"status": "DONE", "note": "p"}}, open(upd, "w"))
        subprocess.run([sys.executable, os.path.join(HERE, "actions.py"), "merge", path, "--updates", upd], capture_output=True)
        self.assertEqual(ba.parse_rows(open(path, encoding="utf-8").read())[0]["status"], "DONE")


def o(state, target="/", cnc=False):
    x = {"state": state, "rel": "followed" if state == "FOLLOWED" else "", "target": target}
    if cnc:
        x["could_not_check"] = "BLOCKED"
    return x


E = [{"domain": "badges-example.com", "listing_url": "https://badges-example.com/p/inayaflow"}]
K = "https://badges-example.com/p/inayaflow"


def rv(rows, now, prev, mem=None, today=T):
    return ba.review(ba.parse_rows(ba.merge("", rows)), E, {K: now}, {K: prev} if prev else {}, mem or {}, today, w.entry_key)


class Review(unittest.TestCase):
    def test_status_done_and_followed_is_closed_with_proof(self):
        r = rv([dict(ROW, kind=ba.DONE_KIND)], o("FOLLOWED", "/tools"), o("NOFOLLOW"))
        u = r["updates"]["<a1@badges-example.com>"]
        self.assertEqual(u["status"], "DONE")
        self.assertIn("followed link on https://badges-example.com/p/inayaflow (to /tools)", u["note"])
        self.assertEqual(r["chrome"], [])

    def test_action_closes_only_when_the_listing_turns_followed(self):
        r = rv([ROW], o("UNSURE"), o("UNSURE"))
        self.assertEqual(r["updates"], {})
        self.assertTrue(r["chrome"][0][1].startswith("MAIL ASK"))
        self.assertEqual(r["chrome"][0][3], "https://badges-example.com/dashboard/42")     # the link from their mail
        mem = r["mem"]                                                                     # baseline remembered: not followed
        r2 = rv([ROW], o("FOLLOWED"), o("UNSURE"), mem, T + datetime.timedelta(days=1))
        self.assertEqual(r2["updates"]["<a1@badges-example.com>"]["status"], "DONE")

    def test_action_on_an_already_followed_listing_is_not_auto_closed(self):
        r = rv([ROW], o("FOLLOWED"), o("FOLLOWED"))
        self.assertEqual(r["updates"], {})
        self.assertIn("already followed before the ask", r["chrome"][0][2])

    def test_followed_before_a_bot_wall_is_still_the_baseline(self):
        """QA 13 Dec must-fix 1: yesterday's saved observation = FOLLOWED + could_not_check (bot wall): baseline stays FOLLOWED."""
        r = rv([ROW], o("FOLLOWED"), o("FOLLOWED", cnc=True))
        self.assertEqual(r["updates"], {})
        self.assertEqual(r["mem"]["<a1@badges-example.com>"]["baseline"], "FOLLOWED")
        self.assertIn("already followed before the ask", r["chrome"][0][2])

    def test_unknown_baseline_never_auto_closes_an_action(self):
        """Baseline NONE (site was not watched) or NO_URL (no listing page known): the robot cannot prove a change."""
        r = rv([ROW], o("FOLLOWED"), None, {"<a1@badges-example.com>": {"first_seen": "2026-12-12", "baseline": "NONE"}})
        self.assertEqual(r["updates"], {})
        self.assertIn("unknown (NONE)", r["chrome"][0][2])
        r = rv([ROW], o("FOLLOWED"), None)                       # no previous observation at all -> NO_URL
        self.assertEqual(r["mem"]["<a1@badges-example.com>"]["baseline"], "NO_URL")
        self.assertEqual(r["updates"], {})
        for base in ("NOFOLLOW", "UNSURE", "NOT_FOUND"):         # known not-followed baselines do close
            r = rv([ROW], o("FOLLOWED"), None, {"<a1@badges-example.com>": {"first_seen": "2026-12-12", "baseline": base}})
            self.assertEqual(r["updates"]["<a1@badges-example.com>"]["status"], "DONE", base)

    def test_bot_wall_never_proves_a_fix(self):
        r = rv([dict(ROW, kind=ba.DONE_KIND)], o("FOLLOWED", cnc=True), o("NOFOLLOW"))
        self.assertEqual(r["updates"], {})

    def test_open_more_than_3_days_needs_director(self):
        r = rv([dict(ROW, date="2026-12-08 10:00")], o("UNSURE"), o("UNSURE"))
        self.assertEqual(r["stats"]["director"], 1)
        self.assertIn("badges-example.com", r["director"][0])
        self.assertEqual(rv([dict(ROW, date="2026-12-11 10:00")], o("UNSURE"), o("UNSURE"))["stats"]["director"], 0)

    def test_site_not_on_watch_list(self):
        r = ba.review(ba.parse_rows(ba.merge("", [dict(ROW, site="new-example.com")])), E, {}, {}, {}, T, w.entry_key)
        self.assertIn("site not on the watch list", r["chrome"][0][2])

    def test_actions_go_before_said_done(self):
        r = rv([dict(ROW, kind=ba.DONE_KIND, mid="<d@x>"), ROW], o("NOFOLLOW"), o("NOFOLLOW"))
        self.assertEqual([c[1].split()[0] for c in r["chrome"]], ["MAIL", "THEY"])


class WatchdogMain(unittest.TestCase):
    """main() with fake pages and an actions file: asks at the TOP of the Chrome jobs, DONE written only on a real run,
    no chase mail to a site with an OPEN ask."""
    PAGES = {
        "https://badges-example.com/p/inayaflow": (200, '<a href="https://inayaflow.ai/tools">x</a>'),     # followed now
        "https://slow-example.com/p": (200, "<p>InayaFlow</p>"),                                           # no direct link
        "https://late-example.com/p": (404, ""),
        "https://late-example.com/": (200, "<p>support@late-example.com</p>"),
        "https://inayaflow.ai/": (200, ""), "https://inayaflow.ai/featured": (200, ""),
    }

    def run_main(self, env, rows):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        ops = os.path.join(tmp, "logs", "ops")
        os.makedirs(ops)
        wl = {"entries": [
            {"domain": "badges-example.com", "listing_url": "https://badges-example.com/p/inayaflow", "expected": "PENDING", "expected_rel": "followed"},
            {"domain": "slow-example.com", "listing_url": "https://slow-example.com/p", "expected": "LIVE", "expected_rel": "followed"},
            {"domain": "late-example.com", "listing_url": "https://late-example.com/p", "expected": "SCHEDULED", "expected_rel": "followed",
             "live_date": "2026-11-20"}]}
        json.dump(wl, open(os.path.join(ops, "backlink_watchlist.json"), "w"))
        json.dump({"obs": {"https://badges-example.com/p/inayaflow": o("UNSURE")}}, open(os.path.join(ops, "backlink_watchdog_state.json"), "w"))
        open(os.path.join(ops, "backlink_actions.md"), "w", encoding="utf-8").write(ba.merge("", rows))
        ob = os.path.join(tmp, "outbox")
        os.makedirs(os.path.join(ob, "outbox", "pending"))
        for k in ENV_SWITCHES:
            os.environ.pop(k, None)
        os.environ.update({"LOGS_DIR": os.path.join(tmp, "logs"), "OUTBOX_DIR": ob, "REQ_GAP": "0",
                           "ACTION_UPDATES_OUT": os.path.join(tmp, "out", "action_updates.json")})
        os.environ.update(env)
        mod = importlib.reload(w)
        mod.fetch = lambda url: (self.PAGES.get(url, (404, ""))[0], self.PAGES.get(url, (404, ""))[1], {}, False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mod.main()
        rd = lambda n: open(os.path.join(ops, n), encoding="utf-8").read()
        return {"report": rd("backlink_watchdog.md"), "section": rd("backlink_watchdog_section.md"), "actions": rd("backlink_actions.md"),
                "pending": os.listdir(os.path.join(ob, "outbox", "pending")), "out": out.getvalue(),
                "updates": os.path.join(tmp, "out", "action_updates.json")}

    def tearDown(self):
        for k in ENV_SWITCHES:
            os.environ.pop(k, None)
        importlib.reload(w)

    ROWS = [dict(ROW, kind=ba.DONE_KIND, mid="<done@badges-example.com>"),
            dict(ROW, site="slow-example.com", mid="<ask@slow-example.com>", date="2026-12-01 09:00", ask="resubmit both from the dashboard",
                 note="")]

    def test_real_run_closes_done_puts_asks_on_top_and_flags_director(self):
        today = datetime.datetime.now(datetime.timezone.utc).date()
        rows = [dict(self.ROWS[0], date=today.isoformat() + " 08:00"), self.ROWS[1]]
        res = self.run_main({"DRY_RUN": "false"}, rows)
        st = {r["site"]: r for r in ba.parse_rows(res["actions"])}
        self.assertEqual(st["badges-example.com"]["status"], "DONE")
        self.assertIn("followed link on https://badges-example.com/p/inayaflow (to /tools)", st["badges-example.com"]["note"])
        self.assertEqual(st["slow-example.com"]["status"], "OPEN")
        chrome = res["report"].split("## Chrome jobs for the Director")[1]
        first_row = [l for l in chrome.splitlines() if l.startswith("| ") and not l.startswith("| site")][0]
        self.assertIn("slow-example.com | MAIL ASK", first_row)                      # the ask is the FIRST Chrome job
        self.assertIn("resubmit both from the dashboard", first_row)
        self.assertIn("NEEDS DIRECTOR", res["section"])                              # open since 1 Dec: > 3 days
        self.assertIn("slow-example.com", res["section"])
        self.assertEqual(json.load(open(res["updates"]))["<done@badges-example.com>"]["status"], "DONE")
        self.assertIn("actions_open=1 actions_done=1 actions_director=1", res["out"])
        self.assertNotIn("example.com", res["out"])                                   # public log: counts only

    def test_dry_run_changes_nothing(self):
        res = self.run_main({}, self.ROWS)
        self.assertEqual([r["status"] for r in ba.parse_rows(res["actions"])], ["OPEN", "OPEN"])
        self.assertFalse(os.path.exists(res["updates"]))
        self.assertIn("would close today 1", res["section"])

    def test_no_chase_mail_to_a_site_with_an_open_ask(self):
        rows = [dict(ROW, site="late-example.com", mid="<l@late-example.com>")]
        res = self.run_main({"DRY_RUN": "false", "WATCHDOG_FOLLOWUPS": "1"}, rows)
        self.assertEqual(res["pending"], [])
        self.assertIn("still OPEN (backlink actions)", res["report"])
        res2 = self.run_main({"DRY_RUN": "false", "WATCHDOG_FOLLOWUPS": "1"}, [])     # same site without an ask: chased as before
        self.assertEqual(len(res2["pending"]), 1)


class Workflows(unittest.TestCase):
    def y(self, name):
        return open(os.path.join(HERE, "..", "..", ".github", "workflows", name), encoding="utf-8").read()

    def test_watchdog_saves_action_changes_without_rebase(self):
        y = self.y("backlink-watchdog.yml")
        self.assertIn("ACTION_UPDATES_OUT: /tmp/watchdog_out/action_updates.json", y)
        save = y[y.index("- name: Save results + memory"):y.index("- name: On failure")]
        self.assertIn("backlink_actions.md", save)
        self.assertIn("git reset -q --hard FETCH_HEAD", save)
        self.assertIn("actions.py\" merge ops/backlink_actions.md --updates", save)
        self.assertNotIn("--rebase", save)
        self.assertIn("test_actions.py", y)

    def test_replier_restores_watch_list_and_saves_rows_to_the_private_branch(self):
        y = self.y("email-replier.yml")
        self.assertIn("for f in backlink_watchlist.json live_links.md backlink_actions.md", y)
        save = y[y.index("- name: Save backlink actions"):]
        self.assertIn("--branch ops-directory-logs", save)
        self.assertIn("actions.py merge /tmp/actpush/ops/backlink_actions.md --new ops/backlink_actions_new.json", save)
        self.assertIn("if: always()", save)
        self.assertIn("test_backlink_actions.py", y)


if __name__ == "__main__":
    unittest.main(verbosity=1)
