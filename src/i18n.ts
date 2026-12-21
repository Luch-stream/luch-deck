// Texts of the panel, one file per language in src/lang: English, Russian, Italian and Ukrainian; every other
// language uses English, and so does a text a language lacks. A new language: its src/lang/<code>.json, imported and
// listed in TABLES here, with Steam's name for it in STEAM_LANG (tests/test_i18n.py checks the files agree).
import en from "./lang/en.json";
import it from "./lang/it.json";
import ru from "./lang/ru.json";
import uk from "./lang/uk.json";

type Table = Record<string, string>;

const TABLES: Record<string, Table> = { en, ru, it, uk };

// Steam's own name for the interface language (LocalizationManager) -> the table above.
const STEAM_LANG: Record<string, string> = { russian: "ru", italian: "it", english: "en", ukrainian: "uk" };

export const lang = (() => {
  const raw = String((window as any).LocalizationManager?.m_rgLocalesToUse?.[0] ?? navigator.language ?? "en").toLowerCase();
  return STEAM_LANG[raw] ?? (TABLES[raw.slice(0, 2)] ? raw.slice(0, 2) : "en");
})();

export const t = (key: string): string => TABLES[lang]?.[key] ?? (en as Table)[key] ?? key;
