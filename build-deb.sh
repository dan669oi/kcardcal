#!/usr/bin/env bash
set -e

PKG_NAME="kcardcal"
VERSION="1.0.6"
ARCH="all"

rm -rf pkg_root
mkdir -p pkg_root/opt/kcardcal/qml \
         pkg_root/usr/bin \
         pkg_root/usr/share/applications \
         pkg_root/usr/lib/systemd/user \
         pkg_root/DEBIAN

cp main.py backend_parser.py locales.py pkg_root/opt/kcardcal/
cp qml/*.qml pkg_root/opt/kcardcal/qml/
chmod +x pkg_root/opt/kcardcal/main.py
cat << 'WRAP' > pkg_root/usr/bin/kcardcal
#!/usr/bin/env bash
exec /usr/bin/python3 -s /opt/kcardcal/main.py "$@"
WRAP
chmod +x pkg_root/usr/bin/kcardcal

cat << 'DESK' > pkg_root/usr/share/applications/kcardcal-contacts.desktop
[Desktop Entry]
Name=KCardCal Contacts
Name[cs]=KCardCal Kontakty
Name[es]=KCardCal Contactos
Comment=Lightweight CardDAV / iCloud contacts for KDE Plasma 6 without Akonadi
Exec=/usr/bin/kcardcal --mode contacts
Icon=kaddressbook
Terminal=false
Type=Application
Categories=Office;ContactManagement;Qt;KDE;
StartupWMClass=kcardcal-contacts
DESK

cat << 'DESK' > pkg_root/usr/share/applications/kcardcal-calendar.desktop
[Desktop Entry]
Name=KCardCal Calendar
Name[cs]=KCardCal Kalendář
Name[es]=KCardCal Calendario
Comment=Lightweight CalDAV / iCloud calendar for KDE Plasma 6 without Akonadi
Exec=/usr/bin/kcardcal --mode calendar %u
Icon=office-calendar
Terminal=false
Type=Application
Categories=Office;Calendar;Qt;KDE;
MimeType=x-scheme-handler/kcardcal;text/calendar;application/ics;
StartupWMClass=kcardcal-calendar
DESK

cat << 'UNIT' > pkg_root/usr/lib/systemd/user/vdirsyncer.service
[Unit]
Description=Synchronize calendars and contacts with vdirsyncer

[Service]
Type=oneshot
ExecStart=/usr/bin/vdirsyncer sync
UNIT

cat << 'UNIT' > pkg_root/usr/lib/systemd/user/vdirsyncer.timer
[Unit]
Description=Run vdirsyncer every 5 minutes

[Timer]
OnBootSec=1m
OnUnitActiveSec=5m
AccuracySec=1m

[Install]
WantedBy=timers.target
UNIT

cat << CTRL > pkg_root/DEBIAN/control
Package: $PKG_NAME
Version: $VERSION
Section: kde
Priority: optional
Architecture: $ARCH
Depends: vdirsyncer, python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtwidgets, python3-pyside6.qtqml, python3-pyside6.qtquick, python3-pyside6.qtquickwidgets, qml6-module-org-kde-kirigami, qml6-module-org-kde-desktop, qml6-module-qtquick-controls, qml6-module-qtquick-layouts, python3-icalendar, python3-dateutil
Recommends: kdeconnect
Suggests: kcardcal-plasma-plugin
Maintainer: dan669oi
Description: Lightweight CardDAV/CalDAV Contacts & Calendar for KDE Plasma 6
 Fast PySide6/Kirigami contacts and calendar suite synced via vdirsyncer
 (Apple iCloud, Google OAuth2, Nextcloud, Radicale) without Akonadi.
CTRL

cat << 'POST' > pkg_root/DEBIAN/postinst
#!/usr/bin/env bash
set -e
update-desktop-database /usr/share/applications 2>/dev/null || true
kbuildsycoca6 2>/dev/null || true
POST
chmod 0755 pkg_root/DEBIAN/postinst

dpkg-deb --build --root-owner-group pkg_root "${PKG_NAME}_${VERSION}_${ARCH}.deb"
rm -rf pkg_root
echo "HOTOVO: ${PKG_NAME}_${VERSION}_${ARCH}.deb"
