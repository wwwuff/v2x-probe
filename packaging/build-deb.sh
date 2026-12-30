#!/bin/sh
# Baut das Ubuntu-Paket. Braucht nur dpkg-dev.
set -eu
cd "$(dirname "$0")/.."
V=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' app/v2xprobe/__init__.py)
F=$(sed -n 's/^__firmware__ = "\([^"]*\)".*/\1/p' app/v2xprobe/__init__.py)
grep -aq "$F" firmware/fertig/v2x-probe.bin || { echo "Die fertige Firmware hat nicht die Fassung $F" >&2; exit 1; }
R=$(mktemp -d); trap 'rm -rf "$R"' EXIT
chmod 755 "$R"
i() { install -D -m "$1" "$2" "$R/$3"; }
mkdir -p "$R/usr/share/v2x-probe" "$R/DEBIAN" dist
cp -r app/v2xprobe "$R/usr/share/v2x-probe/"
find "$R" -name __pycache__ -prune -exec rm -rf {} +
i 644 firmware/fertig/v2x-probe.bin usr/share/v2x-probe/firmware/v2x-probe.bin
i 755 packaging/v2x-probe usr/bin/v2x-probe
i 644 packaging/io.github.v2xprobe.V2XProbe.desktop usr/share/applications/io.github.v2xprobe.V2XProbe.desktop
i 644 app/v2xprobe/web/icon.svg usr/share/icons/hicolor/scalable/apps/io.github.v2xprobe.V2XProbe.svg
i 644 packaging/70-v2x-probe.rules usr/lib/udev/rules.d/70-v2x-probe.rules
i 644 packaging/v2x-probe.service usr/lib/systemd/user/v2x-probe.service
i 644 packaging/copyright usr/share/doc/v2x-probe/copyright
i 644 README.md usr/share/doc/v2x-probe/README.md
printf 'v2x-probe (%s) stable; urgency=low\n\n  * Lagebild der Kreuzung mit Countdown, gespeicherte Plaene, eigene Fahrtrichtung, kleineres Terminal in der Karte.\n\n -- Christian Wolf <v2x-probe@localhost>  Wed, 30 Dec 2026 22:45:00 +0100\n' "$V" | gzip -9n > "$R/usr/share/doc/v2x-probe/changelog.gz"
chmod 644 "$R/usr/share/doc/v2x-probe/changelog.gz"
chmod -R u=rwX,go=rX "$R/usr"
sed "s/@V@/$V/; s/@S@/$(du -sk "$R/usr" | cut -f1)/" packaging/control > "$R/DEBIAN/control"
install -m 755 packaging/postinst packaging/prerm "$R/DEBIAN/"
dpkg-deb --root-owner-group -Zxz --build "$R" "dist/v2x-probe_${V}_all.deb"
