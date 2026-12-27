import datetime, json, os, re, sys, tempfile, unittest, urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
for _k in ("REPAIR_DRY", "FIXTURE_DIR", "DRY_RUN"):
    os.environ.pop(_k, None)
import repair as rp  # noqa: E402

UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 12, 15, 10, 29, tzinfo=UTC)


def run(rid, concl="success", hours_ago=1.0, status="completed", attempt=1, event="schedule", started_ago=None):
    t = NOW - datetime.timedelta(hours=hours_ago)
    st = NOW - datetime.timedelta(hours=hours_ago if started_ago is None else started_ago)
    return {"id": rid, "status": status, "conclusion": concl if status == "completed" else None, "run_attempt": attempt,
            "created_at": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "run_started_at": st.strftime("%Y-%m-%dT%H:%M:%SZ"), "event": event}


def state(**kw):
    st = rp.new_state({}, NOW)
    st.update(kw)
    return st


def kinds(acts):
    return sorted((a["kind"], a["wf"]) for a in acts)


class Plan(unittest.TestCase):
    def test_failed_newest_run_is_rerun(self):
        acts, red, _ = rp.plan(NOW, {}, {"outbox.yml": [run(1, "success", 2), run(2, "failure", 1)]}, state())
        self.assertEqual(kinds(acts), [("rerun", "outbox.yml")])
        self.assertEqual(acts[0]["run"], "2")
        self.assertEqual(red, [])

    def test_startup_failure_reruns_the_whole_run(self):
        acts, _, _ = rp.plan(NOW, {}, {"outbox.yml": [run(2, "startup_failure", 1)]}, state())
        self.assertEqual(kinds(acts), [("rerun_all", "outbox.yml")])

    def test_newest_success_means_nothing_to_do(self):
        acts, red, _ = rp.plan(NOW, {}, {"outbox.yml": [run(1, "failure", 2), run(2, "success", 1)]}, state())
        self.assertEqual((acts, red), ([], []))

    def test_max_two_reruns_a_day_then_still_red(self):
        acts, red, _ = rp.plan(NOW, {}, {"outbox.yml": [run(2, "failure", 1)]}, state(reruns={"outbox.yml": 2}))
        self.assertEqual(acts, [])
        self.assertEqual(red[0]["wf"], "outbox.yml")
        self.assertIn("still failing after 2 re-runs", red[0]["why"])

    def test_a_run_already_retried_twice_is_not_retried_again(self):
        acts, red, _ = rp.plan(NOW, {}, {"outbox.yml": [run(2, "failure", 1, attempt=3)]}, state(reruns={"outbox.yml": 1}))
        self.assertEqual(acts, [])
        self.assertEqual(len(red), 1)

    def test_day_counters_reset_next_day(self):
        old = {"day": "2026-12-14", "reruns": {"outbox.yml": 2}, "dispatches": {"x.yml": "2026-12-14T01:00:00"}, "still_red": [{"wf": "a"}]}
        st = rp.new_state(old, NOW)
        self.assertEqual((st["reruns"], st["dispatches"]), ({}, {}))
        self.assertEqual(st["still_red"], [{"wf": "a"}])          # carried over until the next run rewrites it

    def test_old_failure_is_left_to_the_keepalive_check(self):
        acts, red, _ = rp.plan(NOW, {}, {"funnel-daily.yml": [run(2, "failure", 30)]}, state())
        self.assertEqual((acts, red), ([], []))

    def test_busy_run_blocks_and_stuck_run_is_cancelled_then_forced(self):
        acts, _, _ = rp.plan(NOW, {}, {"outbox.yml": [run(1, "failure", 2), run(2, status="in_progress", hours_ago=0.2)]}, state())
        self.assertEqual(acts, [])                                    # fresh run in progress: wait
        acts, _, _ = rp.plan(NOW, {}, {"outbox.yml": [run(9, status="queued", hours_ago=7)]}, state())
        self.assertEqual(kinds(acts), [("cancel", "outbox.yml")])
        acts, _, _ = rp.plan(NOW, {}, {"outbox.yml": [run(9, status="queued", hours_ago=8)]}, state(cancel_tried={"9": "x"}))
        self.assertEqual(kinds(acts), [("force_cancel", "outbox.yml")])
        acts, red, _ = rp.plan(NOW, {}, {"outbox.yml": [run(9, status="queued", hours_ago=9)]}, state(cancel_tried={"9": "force"}))
        self.assertEqual(acts, [])
        self.assertIn("could not be cancelled", red[0]["why"])

    def test_rerun_attempt_is_judged_by_its_own_start(self):
        # Fable 15 Dec: created_at does not reset on a re-run. Heartbeat attempt 2: created 8 h ago, started 1 h ago -> NOT stuck.
        acts, red, _ = rp.plan(NOW, {}, {"heartbeat.yml": [run(5, status="in_progress", hours_ago=8, attempt=2, started_ago=1)]}, state())
        self.assertEqual((acts, red), ([], []))
        # a hand re-run of an old failed run, now in progress
        acts, red, _ = rp.plan(NOW, {}, {"outbox.yml": [run(6, status="in_progress", hours_ago=20, attempt=2, started_ago=0.3)]}, state())
        self.assertEqual((acts, red), ([], []))
        # the same run really stuck for 7 h since its start -> cancelled
        acts, _, _ = rp.plan(NOW, {}, {"outbox.yml": [run(6, status="in_progress", hours_ago=20, attempt=2, started_ago=7)]}, state())
        self.assertEqual(kinds(acts), [("cancel", "outbox.yml")])

    def test_rerun_cap_also_from_githubs_run_list(self):
        # state lost (failed push): counters 0, but GitHub shows 2 re-run attempts today -> no third re-run
        runs = {"outbox.yml": [run(1, "failure", 3, attempt=2, started_ago=2), run(2, "failure", 1, attempt=2, started_ago=0.5)]}
        acts, red, _ = rp.plan(NOW, {}, runs, state())
        self.assertEqual(acts, [])
        self.assertIn("still failing after 2 re-runs", red[0]["why"])

    def test_dispatch_cap_also_from_githubs_run_list(self):
        out = {"badge-watchdog.yml": "badge report is old"}
        runs = {"badge-watchdog.yml": [run(1, "success", 10, event="workflow_dispatch"), run(2, "success", 4, event="workflow_dispatch")]}
        acts, red, _ = rp.plan(NOW, {}, runs, state(), out)
        self.assertEqual(acts, [])
        self.assertIn("already started by hand 2 times", red[0]["why"])

    def test_heartbeat_long_run_is_not_stuck(self):
        acts, _, _ = rp.plan(NOW, {}, {"heartbeat.yml": [run(5, status="in_progress", hours_ago=6.5)]}, state())
        self.assertEqual(acts, [])                                    # its own limit (400 min + 30) is respected

    def test_inactivity_disabled_is_enabled_manual_is_left_alone(self):
        acts, _, left = rp.plan(NOW, {"outbox.yml": "disabled_inactivity", "reader.yml": "disabled_manually", "mail-router.yml": "active"}, {}, state())
        self.assertEqual(kinds(acts), [("enable", "outbox.yml")])
        self.assertEqual(left, ["reader.yml"])

    def test_paused_robots_are_never_touched(self):
        wfs = {w: "disabled_inactivity" for w in rp.ka.PAUSED}
        runs = {w: [run(1, "failure", 1)] for w in rp.ka.PAUSED}
        acts, red, left = rp.plan(NOW, wfs, runs, state(), {w: "0" for w in rp.ka.PAUSED})
        self.assertEqual((acts, red, left), ([], [], []))
        self.assertEqual(rp.ka.PAUSED, {"hunter.yml", "dev-poster.yml", "list-builder.yml", "directory-agent.yml"})   # 27 Dec: the last two paused again (Imran: "Yes, pause both")
        acts, _, left = rp.plan(NOW, {w: "disabled_manually" for w in rp.ka.PAUSED}, {}, state())
        self.assertEqual(left, [])                                    # paused = PAUSED, not "left alone"

    def test_never_touch_and_self(self):
        runs = {w: [run(1, "failure", 1)] for w in list(rp.ka.NEVER_TOUCH) + [rp.SELF]}
        self.assertEqual(rp.plan(NOW, {}, runs, state())[:2], ([], []))

    def test_output_red_restarts_once_then_still_red(self):
        out = {"badge-watchdog.yml": "badge report is old (last 2026-12-12)"}
        acts, red, _ = rp.plan(NOW, {}, {"badge-watchdog.yml": [run(1, "success", 4)]}, state(), out)
        self.assertEqual(kinds(acts), [("dispatch", "badge-watchdog.yml")])
        sent = (NOW - datetime.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S")
        acts, red, _ = rp.plan(NOW, {}, {"badge-watchdog.yml": [run(1, "success", 4)]}, state(dispatches={"badge-watchdog.yml": sent}), out)
        self.assertEqual((acts, red), ([], []))                        # the extra run has not happened yet: wait
        acts, red, _ = rp.plan(NOW, {}, {"badge-watchdog.yml": [run(1, "success", 4), run(2, "success", 2)]},
                               state(dispatches={"badge-watchdog.yml": sent}), out)
        self.assertEqual(acts, [])
        self.assertIn("output still RED after a re-start", red[0]["why"])

    def test_outbox_failures_are_not_restarted(self):
        acts, _, _ = rp.plan(NOW, {}, {"outbox.yml": [run(1, "success", 1)]}, state(), {"outbox.yml": "1 failed"})
        self.assertEqual(acts, [])


class Execute(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.p = mock.patch.object(rp, "api", lambda m, path, tok, body=None: self.calls.append((m, path, body)) or {})
        self.p.start()
        self.d = mock.patch.object(rp.ka, "dispatch", lambda tok, wf, inputs, repo: self.calls.append(("DISPATCH", wf, inputs)))
        self.d.start()

    def tearDown(self):
        self.p.stop()
        self.d.stop()

    def test_endpoints_and_counters(self):
        st = state()
        rp.execute({"kind": "rerun", "wf": "outbox.yml", "run": "7", "why": ""}, "t", st, NOW)
        rp.execute({"kind": "rerun_all", "wf": "outbox.yml", "run": "8", "why": ""}, "t", st, NOW)
        rp.execute({"kind": "enable", "wf": "reader.yml", "why": ""}, "t", st, NOW)
        rp.execute({"kind": "cancel", "wf": "reader.yml", "run": "9", "why": ""}, "t", st, NOW)
        rp.execute({"kind": "force_cancel", "wf": "reader.yml", "run": "9", "why": ""}, "t", st, NOW)
        rp.execute({"kind": "dispatch", "wf": "backlink-watchdog.yml", "why": ""}, "t", st, NOW)
        paths = [c[1] for c in self.calls]
        self.assertTrue(paths[0].endswith("/actions/runs/7/rerun-failed-jobs"))
        self.assertTrue(paths[1].endswith("/actions/runs/8/rerun"))
        self.assertEqual(self.calls[2][0], "PUT")
        self.assertTrue(paths[2].endswith("/actions/workflows/reader.yml/enable"))
        self.assertTrue(paths[3].endswith("/runs/9/cancel") and paths[4].endswith("/runs/9/force-cancel"))
        self.assertEqual(self.calls[5], ("DISPATCH", "backlink-watchdog.yml", {"dry_run": "false"}))   # the keep-alive inputs
        self.assertEqual(st["reruns"]["outbox.yml"], 2)
        self.assertEqual(st["cancel_tried"]["9"], "force")
        self.assertIn("backlink-watchdog.yml", st["dispatches"])

    def test_only_safe_endpoints_exist_in_the_code(self):
        src = open(os.path.join(HERE, "repair.py"), encoding="utf-8").read()
        for bad in ("/variables", "/secrets", "/merges", "/pulls", "/disable", "/git/refs", "/contents/", "/dispatches\""):
            self.assertNotIn(bad, src, bad)
        for word in ("JOURNALIST_SEND", "REPLIER_FOUNDER_LIVE", "DEV_POSTER_LIVE", "/issues"):
            self.assertNotIn(word, src.split('"""', 2)[2], word)       # named in the docstring only, never used; no GitHub issues
        self.assertNotIn("issues: write", open(os.path.join(ROOT, ".github", "workflows", "repair-robot.yml"), encoding="utf-8").read())


class Alerts(unittest.TestCase):
    def test_alert_mail_one_per_hour_id_and_plain(self):
        job = rp.alert_job("2026-12-15", 10, [{"wf": "outbox.yml", "why": "still failing", "run": "5"}], ["r@example.org"])
        self.assertEqual(job["id"], "repair-alert-20261215-10")
        self.assertEqual(job["to"], ["r@example.org"])
        self.assertNotIn("\n", job["subject"])
        self.assertIn("outbox.yml", job["body"])

    def test_still_red_keeps_its_first_since(self):
        old = [{"wf": "a.yml", "since": "2026-12-14 03:00"}]
        new = rp.merge_still_red(old, [{"wf": "a.yml", "why": "x"}, {"wf": "b.yml", "why": "y"}], NOW)
        self.assertEqual(new[0]["since"], "2026-12-14 03:00")
        self.assertEqual(new[1]["since"], "2026-12-15 10:29")


class Main(unittest.TestCase):
    def test_dry_run_and_no_private_token_change_nothing(self):
        calls = []

        def api(m, path, tok, body=None):
            calls.append(m)
            if "/actions/workflows?" in path:
                return {"workflows": [{"path": ".github/workflows/outbox.yml", "state": "disabled_inactivity"}]}
            return {}
        env = {"GITHUB_TOKEN": "t"}
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(rp, "api", api), \
                mock.patch.object(rp.ka, "fetch_runs", lambda tok, wf, repo=None: [run(1, "failure", 1)]):
            os.environ.pop("GENIE_LOGS_TOKEN", None)
            self.assertEqual(rp.main(NOW), 0)
        self.assertEqual([m for m in calls if m != "GET"], [])           # no PUT / POST without the private state

    def test_dry_run_with_the_private_token_changes_nothing(self):
        calls, pushed = [], []
        d = tempfile.mkdtemp()

        def api(m, path, tok, body=None):
            calls.append(m)
            if "/actions/workflows?" in path:
                return {"workflows": [{"path": ".github/workflows/outbox.yml", "state": "disabled_inactivity"}]}
            return {}
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "t", "GENIE_LOGS_TOKEN": "p"}), mock.patch.object(rp, "DRY", True), \
                mock.patch.object(rp, "api", api), mock.patch.object(rp.ka, "dispatch", lambda *a: calls.append("DISPATCH")), \
                mock.patch.object(rp, "output_red", lambda now: {"badge-watchdog.yml": "old"}), \
                mock.patch.object(rp.c, "clone", lambda *a, **k: d), \
                mock.patch.object(rp.c, "commit_push", lambda *a, **k: pushed.append(a)), \
                mock.patch.object(rp.ka, "fetch_runs", lambda tok, wf, repo=None: [run(1, "failure", 1)]):
            self.assertEqual(rp.main(NOW), 0)
        self.assertEqual([m for m in calls if m != "GET"], [])           # no PUT / POST / dispatch
        self.assertEqual(pushed, [])                                     # nothing saved
        self.assertEqual(os.listdir(d), [])                              # nothing written

    def test_platform_poster_red_only_when_its_switch_is_on(self):
        with mock.patch.dict(os.environ, {"PLATFORM_POSTER_LIVE": ""}):
            self.assertFalse(rp.platform_live())
        with mock.patch.dict(os.environ, {"PLATFORM_POSTER_LIVE": "true"}):
            self.assertTrue(rp.platform_live())
        import robots_report as rr
        inp = {"platform_log": "| date | platform | url |\n|---|---|---|\n", "platform_off": not rp.platform_live()}
        with mock.patch.dict(os.environ, {"PLATFORM_POSTER_LIVE": "false"}):
            inp["platform_off"] = not rp.platform_live()
            st, _ = rr.robot_outputs(inp, NOW.date(), NOW)["platform-poster.yml"]
        self.assertIsNone(st)                                            # OFF on purpose: not RED, not re-started
        inp["platform_off"] = False
        self.assertEqual(rr.robot_outputs(inp, NOW.date(), NOW)["platform-poster.yml"][0], "RED")

    def test_scheduled_list(self):
        s = rp.scheduled_workflows()
        self.assertIn("outbox.yml", s)
        self.assertIn("keepalive-check.yml", s)                         # the repair robot also looks after the keep-alive check
        for w in list(rp.ka.PAUSED) + list(rp.ka.NEVER_TOUCH):
            self.assertNotIn(w, s)

    def test_workflow_permissions_minimal(self):
        t = open(os.path.join(ROOT, ".github", "workflows", "repair-robot.yml"), encoding="utf-8").read()
        block = t.split("permissions:", 1)[1].split("concurrency:", 1)[0]
        self.assertEqual(sorted(x.strip() for x in block.strip().splitlines()), ["actions: write", "contents: read"])
        self.assertIn("PLATFORM_POSTER_LIVE: ${{ vars.PLATFORM_POSTER_LIVE }}", t)
        self.assertIn('cron: "29 * * * *"', t)
        self.assertIn("group: repair-robot", t)
        self.assertIn("python3 -W ignore scripts/repair/test_repair.py", t)
        self.assertNotIn("test_keepalive", t)                           # another robot's red test must never stop the repair robot
        self.assertNotIn("ANTHROPIC", t)                                # no AI

    def test_paused_config_is_the_one_list(self):
        cfg = json.load(open(os.path.join(ROOT, "scripts", "keepalive", "paused.json"), encoding="utf-8"))
        self.assertEqual(set(cfg["paused"]), rp.ka.PAUSED)
        for f in cfg["paused"]:
            self.assertTrue(os.path.exists(os.path.join(ROOT, ".github", "workflows", f)), f)

    def test_outreach_switch_is_read_from_the_workflow(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "backlink-batch.yml"), "w") as f:
            f.write('          MAX_SENDS_PER_RUN: "0"   # OFF\n')
        self.assertIn("OFF on purpose", rp.ka.outreach_off(d))
        with open(os.path.join(d, "backlink-batch.yml"), "w") as f:
            f.write('          MAX_SENDS_PER_RUN: "2"\n')
        self.assertIsNone(rp.ka.outreach_off(d))


if __name__ == "__main__":
    unittest.main()
