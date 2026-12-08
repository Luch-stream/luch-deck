#!/bin/bash
# Checks what the built Flatpak carries: the real KDE widget where luch-setup takes it from, the licence texts, and an
# FFmpeg with NVENC. The argument is the app's files folder: build/files after flatpak-builder, or
# "$(flatpak info --show-location toxblh.luch.Luch)/files" once luch.flatpak is installed (CI does that).
#
#     flatpak/tests/bundle-test.sh flatpak/build/files
# SPDX-License-Identifier: GPL-3.0-or-later
set -u
files=${1:?usage: bundle-test.sh FILES_DIR}
fail=0
no() { echo "bundle-test: $*" >&2; fail=1; }
has() { [ -f "$files/$1" ] || { no "missing /app/$1"; return 1; }; }
says() { has "$1" && { grep -qaF -- "$2" "$files/$1" || no "/app/$1 does not say '$2'"; }; }

# luch-setup links /app/share/luch/plasmoid into Plasma as the widget: it must be luch-linux's, not a folder holding it.
says share/luch/plasmoid/metadata.json '"Id": "toxblh.luch.panel"'
has share/luch/plasmoid/contents/ui/main.qml

says share/licenses/toxblh.luch.Luch/LICENSE 'GNU GENERAL PUBLIC LICENSE'
says share/licenses/ffmpeg/LICENSE.md 'LGPL'
says share/licenses/ffmpeg/COPYING.LGPLv2.1 'GNU LESSER GENERAL PUBLIC LICENSE'
says share/licenses/nv-codec-headers/LICENSE 'Permission is hereby granted'

for e in h264_nvenc hevc_nvenc av1_nvenc h264_vaapi; do says lib/libavcodec.so.61 "$e"; done

[ $fail = 0 ] && echo "bundle-test: ok"
exit $fail
