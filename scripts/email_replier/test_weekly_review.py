"""Tests for weekly_review.py (18 Dec 2026, board row 720). No network. Run: python3 scripts/email_replier/test_weekly_review.py"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import weekly_review as wr  # noqa: E402

DAY = 86400.0
NOW = 100 * DAY


def row(dom, ago_days, reply=True, text="Hello, thank you."):
    return {"date": "2026-12-1x", "to_dom": dom, "subject": "Re: x", "is_reply": reply, "text": text, "ts": NOW - ago_days * DAY}


class Pick(unittest.TestCase):
    def test_replies_first_one_per_domain_last_7_days_no_self(self):
        rows = [row("a.example", 1), row("a.example", 2), row("b.example", 3, reply=False), row("c.example", 8),
                row("inayaflow.ai", 1), row("d.example", 2, text="  ")]
        got = wr.pick(rows, NOW, k=10, seed="w")
        doms = [r["to_dom"] for r in got]
        self.assertNotIn("c.example", doms)            # older than 7 days
        self.assertNotIn("inayaflow.ai", doms)         # our own reports
        self.assertNotIn("d.example", doms)            # empty text
        self.assertEqual(doms[0], "a.example")         # reply first
        self.assertEqual(len(got), 3)                  # a (newest), b, then the second a fills a slot

    def test_cap(self):
        rows = [row("s%d.example" % i, 1) for i in range(30)]
        self.assertEqual(len(wr.pick(rows, NOW, k=10, seed="w")), 10)


class ParseAndReport(unittest.TestCase):
    def test_parse_and_report(self):
        sample = [row("a.example", 1), row("b.example", 1)]
        raw = json.dumps({"items": [{"n": 1, "verdict": "wrong", "rule": "2", "why": "vague promise",
                                     "sentence": "We will come back to you shortly."},
                                    {"n": 2, "verdict": "RIGHT", "rule": "none", "why": "", "sentence": ""},
                                    {"n": 9, "verdict": "RIGHT"}]})
        g = wr.parse(raw, 2)
        self.assertEqual(g[1]["verdict"], "WRONG")
        self.assertNotIn(9, g)
        subj, body = wr.report(sample, g, "2026-12-21")
        self.assertIn("1 WRONG, 0 RISKY", subj)
        self.assertIn("We will come back to you shortly.", body)
        self.assertLess(body.index("WRONG |"), body.index("RIGHT |"))

    def test_garbled_model_answer(self):
        self.assertEqual(wr.parse("not json", 3), {})

    def test_recipients_from_private_config_only(self):
        self.assertEqual(wr.valid_recipients({"daily_robots_report": ["a@b.example", "bad"]}), ["a@b.example"])
        self.assertEqual(wr.valid_recipients({}), [])


if __name__ == "__main__":
    unittest.main()
