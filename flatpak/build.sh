#!/bin/bash
# Builds luch.flatpak (and luch.flatpak.sha256) in this folder: luchd from luch-linux at the commit the manifest pins,
# the Deck's scripts and the Decky plugin from this repository. Needs git, cargo, flatpak and flatpak-builder with
# org.freedesktop.Sdk//25.08 and its rust-stable extension (or --install-deps-from=flathub does it).
#
#     flatpak/build.sh            # from anywhere in the repository
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
cd "$(dirname "$0")"
APP=toxblh.luch.Luch
commit=$(awk '/url: https:\/\/github.com\/Luch-stream\/luch-linux.git/ { ll = 1; next } ll && $1 == "commit:" { print $2; exit }' $APP.yml)
[ -n "$commit" ] || { echo "build.sh: no luch-linux commit in $APP.yml" >&2; exit 1; }

# The Decky plugin the Flatpak carries must be this checkout's (CI checks the same).
for f in main.py plugin.json package.json LICENSE; do
    cmp -s ../$f deck/decky-plugin/$f || { echo "build.sh: deck/decky-plugin/$f differs from ../$f" >&2; exit 1; }
done

# Crates of the pinned luch-linux, for the offline build.
if [ "$(git -C .luch-linux rev-parse HEAD 2>/dev/null)" != "$commit" ]; then
    rm -rf .luch-linux
    git init -q .luch-linux
    git -C .luch-linux fetch -q --depth 1 https://github.com/Luch-stream/luch-linux.git "$commit"
    git -C .luch-linux checkout -q FETCH_HEAD
fi
rm -rf vendor
cargo vendor --locked --manifest-path .luch-linux/Cargo.toml vendor >/dev/null

flatpak-builder --user --install-deps-from=flathub --force-clean --repo=repo build $APP.yml
tests/bundle-test.sh build/files
flatpak build-bundle repo luch.flatpak $APP
sha256sum luch.flatpak >luch.flatpak.sha256
cat luch.flatpak.sha256
