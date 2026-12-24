"""The plugin's icons: src/iconPaths.ts is tools/gen-icons.py's output from the copies icons.copies checks, and
src/icons.ts decides as every platform (luch-parity spec/icons.json, copied as icons_cases.json; run by node).

    python3 -m unittest discover -s tests
"""
import importlib.util
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("gen", ROOT / "tools" / "gen-icons.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


class Icons(unittest.TestCase):
    def test_the_paths_are_the_copies(self):
        self.assertEqual((ROOT / "src" / "iconPaths.ts").read_text(), gen.generate())

    def test_the_copies_are_luch_linuxs(self):
        subprocess.run(["python3", str(ROOT / "check-icons.py")], check=True, capture_output=True)

    def test_the_quick_access_icon_is_luchs_tray_mark(self):
        tsx = (ROOT / "src" / "index.tsx").read_text()
        self.assertIn('icon: <LuchIcon />', tsx)
        self.assertIn('<Icon id="tray-idle"', tsx)

    @unittest.skipUnless(shutil.which("node"), "node")
    def test_the_rules_are_the_parity_tables(self):
        r = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", "--test", str(ROOT / "tests" / "icons.test.mjs"), str(ROOT / "tests" / "capture.test.mjs")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
