"""19 Dec 2026 (board row 777): no workflow save step may use ONE `git add` with several file paths.

`git add a b c` stages NOTHING when one of the files is missing ("pathspec did not match"), so with `|| true` the save
step silently saves nothing (the email SOP files were lost this way until bad0991, row 753). Every save step adds one
file per `git add` (a loop with `[ -f ... ] && git add ...`) or a whole folder.

Run: python3 scripts/watchdogs/test_save_steps.py
"""
import glob
import os
import re
import shlex
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")


def multi_file_adds(text):
    """[(line number, line)] of every `git add` with two or more plain paths (no flags like -A, no variables)."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        for m in re.finditer(r"git add ([^;&|]+)", s):
            try:
                words = shlex.split(m.group(1))
            except ValueError:
                words = m.group(1).split()
            paths = [w for w in words if not w.startswith("-") and not w.startswith("2>") and "$" not in w]
            if len(paths) >= 2:
                out.append((n, s))
    return out


class SaveSteps(unittest.TestCase):
    def test_detector(self):
        self.assertEqual(len(multi_file_adds("git add ops/a.md ops/b.md 2>/dev/null || true")), 1)
        self.assertEqual(multi_file_adds('for f in a b; do [ -f "ops/$f" ] && git add "ops/$f" || true; done'), [])
        self.assertEqual(multi_file_adds("git add -A"), [])
        self.assertEqual(multi_file_adds("git add ops"), [])
        self.assertEqual(multi_file_adds("# git add a b (comment)"), [])

    def test_no_multi_file_add_in_any_workflow(self):
        files = sorted(glob.glob(os.path.join(WORKFLOWS, "*.yml")))
        self.assertTrue(files, "no workflows found")
        bad = []
        for p in files:
            with open(p, encoding="utf-8") as f_:
                for n, line in multi_file_adds(f_.read()):
                    bad.append("%s:%d: %s" % (os.path.basename(p), n, line))
        self.assertEqual(bad, [], "multi-file git add (stages nothing when one file is missing):\n" + "\n".join(bad))


if __name__ == "__main__":
    unittest.main()
