#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT

install -d "$stage/DEBIAN" "$stage/usr/bin" "$stage/usr/share/afterhours/afterhours/assets/demo" \
    "$stage/usr/share/applications" "$stage/usr/share/icons/hicolor/128x128/apps" \
    "$stage/usr/share/doc/after-hours" "$root/dist"
install -m 755 "$root/after-hours" "$stage/usr/bin/after-hours"
install -m 644 "$root"/afterhours/*.py "$stage/usr/share/afterhours/afterhours/"
install -m 644 "$root"/afterhours/assets/*.jpg "$root"/afterhours/assets/*.png \
    "$root"/afterhours/assets/*.css "$stage/usr/share/afterhours/afterhours/assets/"
install -m 644 "$root"/afterhours/assets/demo/*.ogg "$stage/usr/share/afterhours/afterhours/assets/demo/"
install -m 644 "$root/packaging/after-hours.desktop" "$stage/usr/share/applications/"
install -m 644 "$root/afterhours/assets/icon.png" \
    "$stage/usr/share/icons/hicolor/128x128/apps/io.github.festw099.AfterHours.png"
install -m 644 "$root/LICENSE" "$stage/usr/share/doc/after-hours/copyright"

cat >"$stage/DEBIAN/control" <<'EOF'
Package: after-hours
Version: 0.1.0
Section: sound
Priority: optional
Architecture: all
Maintainer: festW099
Depends: python3, python3-gi, gir1.2-gtk-3.0, gir1.2-gstreamer-1.0, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good, gstreamer1.0-libav, gstreamer1.0-pulseaudio | gstreamer1.0-alsa, ffmpeg
Description: After Hours local music player
 Play local audio in a GTK window or an interactive terminal.
EOF

dpkg-deb --build --root-owner-group "$stage" "$root/dist/after-hours_0.1.0_all.deb"
