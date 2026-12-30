import datetime as dt
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import probe as p  # noqa: E402

WFS = os.path.join(HERE, "..", "..", ".github", "workflows")
LIST = json.dumps({"result": {"tools": [{"name": n} for n in p.TOOLS]}})
Q = "/analyze?" + p.QUERY
LINK, NEW = p.ORIGIN + Q, "https://viralrocket.ai" + Q


def site(**over):
    """A made-up site: url -> (status, location, type, text)."""
    pages = {"/api/mcp": (200, "", "application/json", LIST), LINK: (301, NEW, "", ""), NEW: (200, "", "text/html", "")}
    pages.update(over)
    return lambda url, body=None: pages.get(url) or pages.get(url.replace(p.ORIGIN, ""), (404, "", "", ""))


class Looks(unittest.TestCase):
    def test_tools(self):
        self.assertIsNone(p.look_tools(site()))
        for bad in ((301, "https://viralrocket.ai/api/mcp", "", ""), (403, "", "", ""), (0, "", "", ""), (200, "", "text/html", "<html>"),
                    (200, "", "", json.dumps({"result": {"tools": []}}))):
            self.assertIsNotNone(p.look_tools(site(**{"/api/mcp": bad})))

    def test_token_wrong_text(self):
        path = "/.well-known/openai-apps-challenge"
        for bad in ((200, "", "text/plain", "x"), (200, "", "text/html", "x"), (301, "https://viralrocket.ai", "", ""), (404, "", "", "")):
            self.assertIsNotNone(p.look_token(site(**{path: bad})))

    def test_link_before_during_after(self):
        self.assertIsNone(p.look_link(site(**{LINK: (200, "", "", "")})))                    # before the move
        for code in (301, 307):
            self.assertIsNone(p.look_link(site(**{LINK: (code, NEW, "", "")})))
        for bad in ({LINK: (301, "https://viralrocket.ai/analyze", "", ""), "https://viralrocket.ai/analyze": (200, "", "", "")},   # values lost
                    {NEW: (301, NEW, "", "")}, {NEW: (500, "", "", "")}, {LINK: (301, "https://evil.example" + Q, "", ""), "https://evil.example" + Q: (200, "", "", "")}):
            self.assertIsNotNone(p.look_link(site(**bad)))


class Mail(unittest.TestCase):
    def test_second_red_in_a_row(self):
        r = lambda i, c, s="completed": {"id": i, "status": s, "conclusion": c}
        self.assertEqual(p.red_before([r(9, None, "in_progress"), r(8, "success"), r(7, "failure")], 9), 0)
        self.assertEqual(p.red_before([r(9, None, "in_progress"), r(8, "failure"), r(7, "cancelled"), r(6, "timed_out"), r(5, "success")], 9), 2)
        self.assertEqual([n for n in range(1, 40) if p.mail_now(n)], [2, 20, 38])

    def test_mail_has_no_address_of_a_person(self):
        j = p.alert_job(["x"], 2, dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc), ["a@b.co"])
        self.assertEqual(j["to"], ["a@b.co"])
        self.assertNotIn("@", open(os.path.join(HERE, "probe.py"), encoding="utf8").read().replace("contact@", ""))


class SwitchedOff(unittest.TestCase):
    def test_nothing_starts_it_without_the_variable(self):
        wf = open(os.path.join(WFS, p.WF), encoding="utf8").read()
        self.assertNotIn("schedule:", re.sub(r"#.*", "", wf))
        beat = open(os.path.join(WFS, "heartbeat.yml"), encoding="utf8").read()
        self.assertIn('if [ "$CHATGPT_PROBE_ON" = "true" ]; then nudge chatgpt-probe.yml -f dry_run=false; fi', beat)
        self.assertEqual(beat.count("chatgpt-probe.yml"), 1)


if __name__ == "__main__":
    unittest.main()
