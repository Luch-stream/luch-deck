# Luch for Steam Deck: where releases live

The `deck-latest` release (`luch.flatpak`, `luch.flatpak.sha256`, `install.sh`, `Install-Luch.desktop`) is still
published in **luch-linux**, on GitHub (`Luch-stream/luch-linux`) and ALS (`altlinux.space/Luch/luch-linux`), not
here. Every Deck already set up asks those URLs: `install.sh` and the shortcut, `luch-setup`, root's
`luch-deck-root.sh` and `luch-deckyheal.sh`, and the Decky plugin's `main.py` all have them written in. A Deck moves
to another place only by installing a release whose scripts and plugin name it, and it can only get that release from
the old place. So:

1. keep publishing `deck-latest` in luch-linux (both GitHub and ALS) as [`flatpak/README.md`](../flatpak/README.md) says;
2. to move, first ship a release whose scripts and plugin ask this repository's releases first and luch-linux's after,
   and publish it (and the ones after it) in both places;
3. stop publishing in luch-linux only when the Decks that still ask only luch-linux no longer matter. A Deck does not
   move by itself: its Flatpak is a bundle with no remote, and the self-heal timer only follows the user's Flatpak (it
   takes a new release when that changed). A Deck moves when its user installs again (the **Install Luch** shortcut,
   `install.sh`, or the panel's install button), and the shortcuts already downloaded point at luch-linux for good.

Until step 2 ships, this repository has no releases of its own.
