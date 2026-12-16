"""Verify a downloaded installation in a clean temporary home, optionally including GitHub."""
import argparse
from pathlib import Path
import unittest

import test_workflow as workflow


def verify(path, live):
    workflow.CLI = path.resolve(strict=True) / "scripts/pico.py"
    for name in ["SKILL.md", "references/forms.md", "scripts/pico.py", "scripts/assist.py", "data/activities.json",
                 "scripts/onboarding.py", "scripts/feedback.py", "references/feedback.md"]:
        if not (path / name).is_file():
            raise SystemExit("Incomplete installation: " + name)

    class Downloaded(workflow.Installed):
        def setUp(self):
            super().setUp()
            if live and self._testMethodName == "test_complete_flow_restarts_each_step":
                # No personal information is written until public download succeeds.
                import json
                import subprocess
                import sys
                p = subprocess.run([sys.executable, "-B", "-X", "utf8", str(workflow.CLI),
                                    "--json", "--home", str(self.home), "sync"], cwd=self.tmp.name,
                                   capture_output=True, encoding="utf-8", check=True, timeout=40)
                state = json.loads(p.stdout)
                self.assertTrue(state["synced"], state["meta"])
                self.assertFalse(state["meta"]["warning"])
                print("Live feed", state["meta"]["source"], state["meta"]["revision"], state["count"])
                self.assertEqual(self.cli("list")["meta"]["source"], "缓存")

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Downloaded)
    report = unittest.TextTestRunner(verbosity=2).run(suite)
    return report.wasSuccessful()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path, help="Already installed pico-activity folder")
    parser.add_argument("--live", action="store_true", help="First perform a public GitHub sync")
    a = parser.parse_args()
    raise SystemExit(0 if verify(a.path, a.live) else 1)
