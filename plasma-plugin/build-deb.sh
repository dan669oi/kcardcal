#!/usr/bin/env bash
set -e

PKG_NAME="kcardcal-plasma-plugin"
VERSION="1.0.0"
ARCH=$(dpkg --print-architecture)
SO_FILE=$(find build -name "kcardcal_events.so" | head -n 1)

rm -rf pkg_root
mkdir -p pkg_root/usr/lib/x86_64-linux-gnu/qt6/plugins/plasmacalendarplugins pkg_root/DEBIAN

cp "$SO_FILE" pkg_root/usr/lib/x86_64-linux-gnu/qt6/plugins/plasmacalendarplugins/kcardcal_events.so
strip --strip-unneeded pkg_root/usr/lib/x86_64-linux-gnu/qt6/plugins/plasmacalendarplugins/kcardcal_events.so

cat << CTRL > pkg_root/DEBIAN/control
Package: $PKG_NAME
Version: $VERSION
Section: kde
Priority: optional
Architecture: $ARCH
Depends: libkf6calendarevents6, libkf6calendarcore6, libqt6core6, libqt6gui6
Enhances: kcardcal
Maintainer: dan669oi
Description: KDE Plasma 6 Calendar widget plugin for KCardCal
 Lightweight native C++ CalendarEvents plugin that displays local .ics
 events managed by KCardCal / vdirsyncer directly inside the KDE Plasma 6
 Digital Clock calendar popup without Akonadi or background daemons.
CTRL

dpkg-deb --build --root-owner-group pkg_root "${PKG_NAME}_${VERSION}_${ARCH}.deb"
rm -rf pkg_root
echo "HOTOVO: ${PKG_NAME}_${VERSION}_${ARCH}.deb"
