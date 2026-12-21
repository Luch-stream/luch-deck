"""The panel's texts: src/lang/<code>.json, one file per language, English the source (src/i18n.ts).

    python3 -m unittest discover -s tests
"""
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
LANG = ROOT / "src" / "lang"

# Keys the code builds rather than names: "stage" + the install stage (1-4), and luchd's source modes (srcTitle).
BUILT = {"stage1", "stage2", "stage3", "stage4", "fast", "fast169", "monitor", "window", "virtual"}


def tables():
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(LANG.glob("*.json"))}


def placeholders(text):
    return sorted(re.findall(r"%[sd]", text))


def keys_in_code():
    """The keys in t(…) calls: t("key"), and each of t(a ? "one" : "other"); not a prefix ("stage" + n)."""
    keys = set()
    for path in (ROOT / "src").glob("*.ts*"):
        for call in re.findall(r"(?<![\w.])t\(([^()]*)\)", path.read_text(encoding="utf-8")):
            keys.update(re.findall(r'"([^"]+)"(?!\s*\+)', call))  # "stage" + n is one of BUILT
    return keys


class Texts(unittest.TestCase):
    def test_every_language_has_englishs_texts_and_no_other(self):
        all_ = tables()
        en = all_["en"]
        for code, table in all_.items():
            self.assertEqual(list(table), list(en), f"{code} and en differ")
            for key, text in table.items():
                self.assertIsInstance(text, str, f"{code}: {key}")
                self.assertEqual(placeholders(text), placeholders(en[key]), f"{code}: {key}")

    def test_every_language_file_is_imported_and_has_steams_name(self):
        code = (ROOT / "src" / "i18n.ts").read_text(encoding="utf-8")
        tables_line = re.search(r"const TABLES[^=]*= \{([^}]*)\}", code).group(1)
        steam = re.search(r"const STEAM_LANG[^=]*= \{([^}]*)\}", code).group(1)
        for lang in tables():
            self.assertIn(f'import {lang} from "./lang/{lang}.json";', code)
            self.assertRegex(tables_line, rf"\b{lang}\b")
            self.assertIn(f'"{lang}"', steam)

    def test_every_key_the_code_asks_for_is_in_english(self):
        en = tables()["en"]
        used = keys_in_code()
        self.assertTrue(used, "no t(\"…\") found in src")
        self.assertEqual(sorted(used - set(en)), [])
        self.assertEqual(sorted(BUILT - set(en)), [])
        self.assertEqual(sorted(set(en) - used - BUILT), [], "texts no code asks for")


if __name__ == "__main__":
    unittest.main()
