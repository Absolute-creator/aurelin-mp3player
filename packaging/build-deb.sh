#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT

install -d "$stage/DEBIAN" "$stage/usr/bin" "$stage/usr/share/aurelin/afterhours/assets" \
    "$stage/usr/share/applications" "$stage/usr/share/icons/hicolor/128x128/apps" \
    "$stage/usr/share/doc/aurelin" "$root/dist"
install -m 755 "$root/aurelin" "$stage/usr/bin/aurelin"
ln -s aurelin "$stage/usr/bin/after-hours"
install -m 644 "$root"/afterhours/*.py "$stage/usr/share/aurelin/afterhours/"
install -m 644 "$root"/afterhours/assets/*.png "$root"/afterhours/assets/*.css \
    "$stage/usr/share/aurelin/afterhours/assets/"
install -m 644 "$root/packaging/io.github.festw099.Aurelin.desktop" "$stage/usr/share/applications/"
install -m 644 "$root/afterhours/assets/icon.png" \
    "$stage/usr/share/icons/hicolor/128x128/apps/io.github.festw099.Aurelin.png"
install -m 644 "$root/LICENSE" "$stage/usr/share/doc/aurelin/copyright"

cat >"$stage/DEBIAN/control" <<'EOF'
Package: aurelin
Version: 0.3.0
Section: sound
Priority: optional
Architecture: all
Maintainer: festW099
Provides: after-hours
Conflicts: after-hours
Replaces: after-hours
Depends: python3, python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-gstreamer-1.0, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good, gstreamer1.0-libav, gstreamer1.0-pulseaudio | gstreamer1.0-alsa, ffmpeg
Description: Aurelin local music player
 Play local audio in a GTK window or an interactive terminal.
EOF

dpkg-deb --build --root-owner-group "$stage" "$root/dist/aurelin_0.3.0_all.deb"
