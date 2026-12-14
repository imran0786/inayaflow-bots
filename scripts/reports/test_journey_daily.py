import io, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DRY_RUN", "true")
import journey_daily as jd

GOOD = "# User journey report (to 2026-12-15 06:30 UTC)\n\n## 1. Headline\n| U-7f3a | NG | mobile | ChatGPT |\n"


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class JourneyDaily(unittest.TestCase):
    def test_good_report_passes(self):
        self.assertIsNone(jd.check(GOOD))

    def test_personal_data_is_refused(self):
        for bad in ["someone@example.com", "00000000-0000-4000-8000-000000000001", "fs_" + "A" * 22,
                    "cus_ABCDEFGH123", "pi_3AbCdEfGh12345", "cs_live_a1b2c3d4e5",
                    "@somehandle", "seen @some.handle today", "203.0.113.7", "ip 10.0.0.1."]:
            self.assertIsNotNone(jd.check(GOOD + bad), bad)

    def test_normal_report_numbers_pass(self):
        self.assertIsNone(jd.check(GOOD + "| 11.3 | 2.5 | 63% | +1d02h | 12-14 23h | pro_monthly | U-7f3a |\n"))

    def test_not_a_report_is_refused(self):
        self.assertEqual(jd.check("<html>login</html>"), "not_a_report")

    def test_fetch_sends_the_bearer_token(self):
        seen = {}

        def opener(req, timeout=0):
            seen["auth"] = req.get_header("Authorization")
            return Resp(GOOD.encode())

        self.assertEqual(jd.fetch("tok123", opener=opener), GOOD)
        self.assertEqual(seen["auth"], "Bearer tok123")


if __name__ == "__main__":
    unittest.main()
