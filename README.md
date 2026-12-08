# Luch for the Steam Deck

The Steam Deck part of [Luch](https://github.com/Luch-stream/luch-linux): mirror the Deck's screen to a TV or
projector from Game Mode or the desktop.

- the repository root is the [Decky Loader](https://decky.xyz) plugin (Quick Access menu → Luch): pick a receiver, a
  mode and a size; start and stop; choose whether the Deck keeps playing sound;
- [`flatpak/`](flatpak/README.md): the Luch Flatpak (`toxblh.luch.Luch`), the **Install Luch** shortcut and its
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

`luchd` with `MirrorSized`, `Sources` and `LocalAudio` (D-Bus, luch-linux `docs/dbus.md`) gives the full panel; an
older `luchd` works with a fixed 1080p and the modes it has. The fast mode on a sandboxed `luchd` (Flatpak) needs the
helper this plugin starts (`luch-kms --serve`): root's copy in `/var/lib/luch/helper`, which this plugin (or
`luch-setup`) fetches from the release, checked against its SHA-256. It never starts or copies a file from the user's
Flatpak ([flatpak/README.md](flatpak/README.md), *What runs as root*).

## Tests

    python3 -m unittest discover -s tests
    docker run --rm -v "$PWD:/src:ro" debian:trixie bash /src/flatpak/deck/tests/deck-root-test.sh

CI (`.github/workflows/ci.yml`) runs both, builds the plugin and checks the Flatpak's copy of it, and builds the
Flatpak.

## Where releases live (compatibility)

The `deck-latest` release (`luch.flatpak`, `luch.flatpak.sha256`, `install.sh`, `Install-Luch.desktop`) is still
published in **luch-linux**, on GitHub (`Luch-stream/luch-linux`) and ALS (`altlinux.space/Luch/luch-linux`), not
here. Every Deck already set up asks those URLs: `install.sh` and the shortcut, `luch-setup`, root's
`luch-deck-root.sh` and `luch-deckyheal.sh`, and the Decky plugin's `main.py` all have them written in. A Deck moves
to another place only by installing a release whose scripts and plugin name it, and it can only get that release from
the old place. So:

1. keep publishing `deck-latest` in luch-linux (both GitHub and ALS) as `flatpak/README.md` says;
2. to move, first ship a release whose scripts and plugin ask this repository's releases first and luch-linux's after,
   and publish it (and the ones after it) in both places;
3. stop publishing in luch-linux only when the Decks that still ask only luch-linux no longer matter. A Deck does not
   move by itself: its Flatpak is a bundle with no remote, and the self-heal timer only follows the user's Flatpak (it
   takes a new release when that changed). A Deck moves when its user installs again (the **Install Luch** shortcut,
   `install.sh`, or the panel's install button), and the shortcuts already downloaded point at luch-linux for good.

Until step 2 ships, this repository has no releases of its own.

## License

GPL-3.0-or-later ([LICENSE](LICENSE)).
