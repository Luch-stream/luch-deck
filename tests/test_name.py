"""The row in Decky's list is found by the plugin's name there: src/index.tsx's KEY is plugin.json's name."""

import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class Name(unittest.TestCase):
    def test_key_is_the_name(self):
        key = re.search(r'^const KEY = "(.+)";$', (ROOT / "src/index.tsx").read_text(), re.M)[1]
        self.assertEqual(key, json.loads((ROOT / "plugin.json").read_text())["name"])


if __name__ == "__main__":
    unittest.main()
