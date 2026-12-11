# Notes for contributors and coding agents

Luch for the Steam Deck: the Decky Loader plugin (the repository's root: `src/` in TypeScript, `main.py`), the Luch
Flatpak with the **Install Luch** shortcut and the root-side setup (`flatpak/`). `luchd`, `luchctl` and `luch-kms` are
luch-linux's: the Flatpak builds them from luch-linux at the commit its manifest pins, and the plugin talks to `luchd`
over D-Bus ([luch-linux docs/dbus.md](https://github.com/Luch-stream/luch-linux/blob/main/docs/dbus.md)). User
documentation: https://luch-stream.github.io/ (and `/llms.txt` there).

## Build and test

- [docs/development.md](docs/development.md): `pnpm install && pnpm build` for the plugin; `flatpak/build.sh` for the
  Flatpak; the Flatpak carries a copy of the built plugin in `flatpak/deck/decky-plugin`, which must be updated with
  any change to `main.py` or `src/` (CI fails otherwise).
- Tests: `python3 -m unittest discover -s tests`, and the root-side test in a container
  (`docker run --rm -v "$PWD:/src:ro" debian:trixie bash /src/flatpak/deck/tests/deck-root-test.sh`).
- Tests first: a failing test that shows the bug or the feature, then the code.

## Things that are easy to get wrong

- What runs as root on a Deck never takes a file from the user's Flatpak: read
  [flatpak/README.md](flatpak/README.md), *What runs as root, and where it comes from*, before changing it.
- A test in a container is not a test on a Deck: say which one you ran.
- Never put real host names, IP addresses or user names in docs, tests or logs you post.

## Parked work that needs hardware

Some Luch work is parked until someone with the device does it and verifies it live: game consoles as a source on a
receiver (Xbox, PlayStation, Switch), and features built but never checked on real TVs, GPUs and phones. See
https://luch-stream.github.io/integrate/needs-hardware/. Don't start it unless the person you work for has the
device; never claim it works without the live checks listed there.
