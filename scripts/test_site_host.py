"""The one address setting (data/site.json, scripts/site_host.py): old by default, and every robot follows it. Offline, no secrets.
Each robot is loaded twice in a fresh Python: once as it is, once with SITE_HOST=viralrocket.ai."""
import json, os, re, subprocess, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import site_host as SH

ROBOTS = ["backlink_watchdog/watchdog.py", "dev_poster/poster.py", "directory_agent/agent.py", "directory_submitter/submitter.py",
          "directory_verify/verify.py", "email_replier/founder.py", "email_replier/replier.py", "email_replier/weekly_review.py", "hunter/hunter.py",
          "journalist_responder/responder.py", "link_checker/check.py", "list_builder/builder.py", "platform_poster/poster.py",
          "reports/action_tracker.py", "reports/backlink_batch.py", "reports/hunter_ingest.py", "reports/inbox_report.py"]
# code that must know the old name whatever the setting is (own mail, own hosts, words about it)
KNOWN = {"OURS", "OWN_HOSTS", "OWN", "OWN_DOMAIN", "NOT_BADGE"}
PROBE = r"""
import importlib.util, json, os, sys
p = sys.argv[1]
sys.path.insert(0, os.path.dirname(p))
sys.argv = [p]
s = importlib.util.spec_from_file_location("robot", p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
def texts(x):
    if isinstance(x, str): yield x
    elif isinstance(x, dict):
        for v in x.values(): yield from texts(v)
    elif isinstance(x, (list, tuple, set)):
        for v in x: yield from texts(v)
out = {k: [t for t in texts(v) if "inayaflow.ai" in t or "viralrocket.ai" in t] for k, v in vars(m).items() if k.isupper()}
sys.__stdout__.write("\n@@" + json.dumps({k: v for k, v in out.items() if v}))
"""


def load(robot, host):
    env = dict(os.environ, SITE_HOST=host, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-c", PROBE, os.path.join(HERE, robot)], env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    if "@@" not in r.stdout:
        raise AssertionError("%s does not load: %s" % (robot, r.stderr[-600:]))
    return json.loads(r.stdout.rsplit("@@", 1)[1])


class Setting(unittest.TestCase):
    def test_file(self):
        self.assertIn(SH.read_host(env=""), (SH.OLD, SH.NEW))

    def test_only_two_names(self):
        self.assertEqual(SH.read_host(env="viralrocket.ai"), "viralrocket.ai")
        for bad in ("evil.example", "https://viralrocket.ai", "www.viralrocket.ai", "", "  "):
            self.assertEqual(SH.read_host(path="/nowhere.json", env=bad), "inayaflow.ai")

    def test_moved(self):
        code = ("import site_host as S, json; print(json.dumps(S.moved({'a': ['See https://inayaflow.ai/tools, www.inayaflow.ai or inayaflow.ai.', "
                "'https://www.inayaflow.ai/blog?x=1', 'contact@inayaflow.ai', 'https://inayaflow.ai/api/mcp', '?utm_source=inayaflow.ai', "
                "'https://x.com/inayaflow.ai.html', '/tool/inayaflow-ai', 'inayaflow.wordpress.com']})['a']))")
        env = dict(os.environ, SITE_HOST="viralrocket.ai", PYTHONPATH=HERE, PYTHONDONTWRITEBYTECODE="1")
        out = json.loads(subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True).stdout)
        self.assertEqual(out, ["See https://viralrocket.ai/tools, viralrocket.ai or viralrocket.ai.", "https://viralrocket.ai/blog?x=1", "contact@inayaflow.ai",
                               "https://inayaflow.ai/api/mcp", "?utm_source=inayaflow.ai", "https://x.com/inayaflow.ai.html", "/tool/inayaflow-ai", "inayaflow.wordpress.com"])


class Robots(unittest.TestCase):
    def test_old_setting_never_names_the_new_address(self):
        for r in ROBOTS:
            with self.subTest(r):
                bad = {k: v[:2] for k, v in load(r, SH.OLD).items() if k not in KNOWN and any("viralrocket.ai" in t for t in v)}
                self.assertEqual(bad, {})

    def test_new_setting_leaves_no_old_page_address(self):
        old = re.compile(r"(?<![@\w.=-])inayaflow\.ai(?!/api/)")
        for r in ROBOTS:
            with self.subTest(r):
                bad = {k: [t[max(0, old.search(t).start() - 40):][:90] for t in v if old.search(t)][:2]
                       for k, v in load(r, SH.NEW).items() if k not in KNOWN and any(old.search(t) for t in v)}
                self.assertEqual(bad, {})


if __name__ == "__main__":
    unittest.main()
