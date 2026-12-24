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

# The games' Vulkan layer and the manifest the Decky plugin registers.
says share/luch/vkcap/luch_vkcap.x86_64.json '"LUCH_VKCAPTURE": "1"'
says share/luch/vkcap/libluch_vkcap.so 'vkNegotiateLoaderLayerInterfaceVersion'

says share/licenses/toxblh.luch.Luch/LICENSE 'GNU GENERAL PUBLIC LICENSE'
says share/licenses/ffmpeg/LICENSE.md 'LGPL'
says share/licenses/ffmpeg/COPYING.LGPLv2.1 'GNU LESSER GENERAL PUBLIC LICENSE'
says share/licenses/nv-codec-headers/LICENSE 'Permission is hereby granted'

# Encoders by their whole names (NUL-terminated in the library): FFmpeg's configure line, also in the library, names
# them too, and configure drops an encoder whose test fails without a word. av1_vaapi, not h264_vaapi: that is also a
# decoder's hwaccel.
if has lib/libavcodec.so.61; then
    names=$(tr '\0' '\n' <"$files/lib/libavcodec.so.61")
    for e in h264_nvenc hevc_nvenc av1_nvenc av1_vaapi; do
        grep -qx -- "$e" <<<"$names" || no "missing encoder $e in /app/lib/libavcodec.so.61"
    done
    # LGPL 2.1 as the licences say: neither GPL nor nonfree parts built in.
    conf=$(grep -m1 -- '--disable-everything' <<<"$names")
    [ -n "$conf" ] || no "no configure line in /app/lib/libavcodec.so.61"
    for o in --enable-gpl --enable-nonfree; do
        grep -q -- "$o" <<<"$conf" && no "FFmpeg built with $o: not LGPL 2.1"
    done
fi

[ $fail = 0 ] && echo "bundle-test: ok"
exit $fail
