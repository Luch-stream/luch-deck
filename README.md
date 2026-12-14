<p align="center">
  <img src="https://raw.githubusercontent.com/Luch-stream/luch-linux/main/assets/luch.png" width="128" height="128" alt="Luch">
</p>

<h1 align="center">Luch for Steam Deck</h1>

<p align="center">
  <b>Project anything, anywhere.</b><br>
  Your Steam Deck on a TV, a projector or a phone, from Game Mode or the desktop, with game-streaming latency.
</p>

<p align="center">
  <a href="https://github.com/Luch-stream/luch-linux/releases/tag/deck-latest"><img src="https://img.shields.io/github/package-json/v/Luch-stream/luch-deck?style=flat-square&label=release" alt="Latest release"></a>
  <a href="https://github.com/Luch-stream/luch-linux/releases/tag/deck-latest"><img src="https://img.shields.io/github/downloads/Luch-stream/luch-linux/deck-latest/total?style=flat-square&label=downloads" alt="Downloads"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-blue?style=flat-square" alt="License: GPL-3.0"></a>
  <a href="https://github.com/Luch-stream/luch-deck/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/Luch-stream/luch-deck/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a>
</p>

<p align="center">
  <a href="https://github.com/Luch-stream/luch-android"><img src="https://img.shields.io/badge/Android-555?style=flat-square&logo=android&logoColor=white" alt="Android"></a>
  <a href="https://github.com/Luch-stream/luch-win"><img src="https://img.shields.io/badge/Windows-555?style=flat-square&logo=data:image/svg%2Bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI%2BPHBhdGggZmlsbD0iI2ZmZiIgZD0iTTEgMWgxMC41djEwLjVIMXpNMTIuNSAxSDIzdjEwLjVIMTIuNXpNMSAxMi41aDEwLjVWMjNIMXpNMTIuNSAxMi41SDIzVjIzSDEyLjV6Ii8%2BPC9zdmc%2B&logoColor=white" alt="Windows"></a>
  <a href="https://github.com/Luch-stream/luch-mac"><img src="https://img.shields.io/badge/macOS-555?style=flat-square&logo=apple&logoColor=white" alt="macOS"></a>
  <a href="https://github.com/Luch-stream/luch-linux"><img src="https://img.shields.io/badge/Linux-555?style=flat-square&logo=linux&logoColor=white" alt="Linux"></a>
  <img src="https://img.shields.io/badge/Steam%20Deck-FF9F43?style=flat-square&logo=steamdeck&logoColor=white" alt="Steam Deck (this repository)">
  <a href="https://github.com/Luch-stream/luch-obs"><img src="https://img.shields.io/badge/OBS-555?style=flat-square&logo=obsstudio&logoColor=white" alt="OBS"></a>
  <a href="https://github.com/Luch-stream/luch-linux/tree/main/browser-extension"><img src="https://img.shields.io/badge/Browser%20extension-555?style=flat-square&logo=googlechrome&logoColor=white" alt="Browser extension"></a>
  <a href="https://luch-stream.github.io/"><img src="https://img.shields.io/badge/Docs-555?style=flat-square&logo=readthedocs&logoColor=white" alt="Docs"></a>
</p>

## Download

<p align="center">
  <a href="https://github.com/Luch-stream/luch-linux/releases/download/deck-latest/Install-Luch.desktop"><img src="https://img.shields.io/badge/Install%20Luch-shortcut-FF9F43?style=for-the-badge&logo=steamdeck&logoColor=white" alt="Download the Install Luch shortcut"></a>
  <a href="https://github.com/Luch-stream/luch-linux/releases/download/deck-latest/luch.flatpak"><img src="https://img.shields.io/badge/Flatpak-luch.flatpak-4A90D9?style=for-the-badge&logo=flatpak&logoColor=white" alt="Download luch.flatpak"></a>
</p>

On the Deck, in Desktop Mode, open Konsole and paste:

```sh
curl -fsSL https://github.com/Luch-stream/luch-linux/releases/download/deck-latest/install.sh | bash
```

Or download **Install Luch** above and double-click it: it runs the same script.

It installs the Luch Flatpak, then asks for your password once and adds the Decky Loader plugin (and Decky Loader
itself if you have none) and a Luch widget in the tray. No password yet? Type `passwd` in Konsole first.
After that, Luch keeps itself in place: a SteamOS update that takes the plugin away gets it put back.

## What it can do

<p align="center">
  <img src="docs/img/deck-decky.webp" width="440" alt="Luch in the Decky menu in Game Mode">
  <img src="docs/img/deck-widget.webp" width="360" alt="The Luch widget in the Desktop Mode tray">
</p>

**🎮 Made for the Deck**
- In Game Mode: `···` → Decky → Luch. Pick a device and a mode, press to start, press to stop.
- In Desktop Mode: the Luch widget in the system tray.
- 🩹 Survives SteamOS updates: the plugin and Decky Loader are put back by themselves.

**📤 Send from**
- The whole Deck screen: fast mirror, or a 16:9 mirror.
- In Desktop Mode, also a single screen, one window or a second screen.

**📺 Show on**
- Any Luch receiver: Android TV and Google TV, projectors, phones, a Mac, Windows, Linux, OBS.
- Two at once: show to a second device without stopping the first.
- No receiver yet? The panel shows a QR code that opens the Android app's page.

**⚡ Fast**
- Game-streaming latency, not screen-casting latency.
- Hardware encoding on the Deck's GPU.

**🎛 Control**
- Size and codec per device: Auto, HEVC or H.264.
- 🔊 The sound goes to the TV. Keep it on the Deck too, or let the Deck stay silent.
- 🌙 Dim the Deck's screen while showing. Steam or `···` brings it back.

**🔐 Private**
- The first show to a TV asks for the six-digit code it shows. After that, nothing to type.
- Picture and sound go straight over your home network.
- Root on the Deck never trusts a file your user can change: it downloads the release itself and checks its SHA-256.

## Documentation

- [How the Flatpak and the Deck setup work](flatpak/README.md): what is installed, what runs as root, how a release is published
- [The plugin's code, building and tests](docs/development.md)
- [Where releases live](docs/releases.md)
- [The Luch docs portal](https://luch-stream.github.io/): installing, using Luch, building on it

## Contributing & thanks

Bugs and ideas: [issues](https://github.com/Luch-stream/luch-deck/issues). Thanks to everyone who helped:

<a href="https://github.com/Luch-stream/luch-deck/graphs/contributors"><img src="https://contrib.rocks/image?repo=Luch-stream/luch-deck" alt="Contributors"></a>

## Community

- Chat: [Discord](https://discord.gg/RSQ4tMJY9W) · [Telegram chat](https://t.me/luch_linux) · news in the [Telegram channel](https://t.me/luch_stream)
- Questions and ideas: [GitHub Discussions](https://github.com/orgs/Luch-stream/discussions)
- Like Luch? [Support it](https://toxblh.com/support/)

## License

GPL-3.0-or-later ([LICENSE](LICENSE)).
