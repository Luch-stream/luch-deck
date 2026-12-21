# Luch for Steam Deck: the code

The Steam Deck part of [Luch](https://github.com/Luch-stream/luch-linux): mirror the Deck's screen to a TV or
projector from Game Mode or the desktop.

- the repository root is the [Decky Loader](https://decky.xyz) plugin (Quick Access menu → Luch): pick a receiver, a
  mode and a size; start and stop; choose whether the Deck keeps playing sound;
- [`flatpak/`](../flatpak/README.md): the Luch Flatpak (`toxblh.luch.Luch`), the **Install Luch** shortcut and its
  `install.sh`, `luch-setup`, and what runs as root on a Deck (`deck/deckyheal`): how it is built, what root trusts and
  how a release is published.

`luchd`, `luchctl` and `luch-kms` are luch-linux's: the Flatpak builds them from luch-linux at the commit its manifest
pins. The KDE tray widget the setup installs is luch-linux's too.

## The plugin

It talks to the `luchd` daemon over the session bus (`dev.luch.Luch1`) with `busctl`, so `luchd` has to run: the Luch
Flatpak (`toxblh.luch.Luch`) or a native install.

Build: `pnpm install && pnpm build`, then copy the folder to `~/homebrew/plugins/Luch`. The Flatpak carries a copy
of the built plugin in `flatpak/deck/decky-plugin` (`main.py`, `dist/index.js`): change `main.py` or `src/` and copy
both there (CI fails otherwise).

The panel's texts are in `src/lang/<code>.json`, one file per language (English, Russian, Italian, Ukrainian);
English is the source and the fallback. A new language is its JSON file plus one import, its entry in `TABLES` and
Steam's name for it in `STEAM_LANG` (`src/i18n.ts`); `tests/test_i18n.py` checks that every file has English's keys
with the same `%s` and `%d`, and that every key the code asks for is there.

`luchd` with `MirrorSized`, `Sources` and `LocalAudio` (D-Bus, luch-linux `docs/dbus.md`) gives the full panel; an
older `luchd` works with a fixed 1080p and the modes it has. The fast mode on a sandboxed `luchd` (Flatpak) needs the
helper this plugin starts (`luch-kms --serve`): root's copy in `/var/lib/luch/helper`, which this plugin (or
`luch-setup`) fetches from the release, checked against its SHA-256. It never starts or copies a file from the user's
Flatpak ([flatpak/README.md](../flatpak/README.md), *What runs as root*).

## Tests

    python3 -m unittest discover -s tests
    docker run --rm -v "$PWD:/src:ro" debian:trixie bash /src/flatpak/deck/tests/deck-root-test.sh

CI (`.github/workflows/ci.yml`) runs both, builds the plugin and checks the Flatpak's copy of it, and builds the
Flatpak.
