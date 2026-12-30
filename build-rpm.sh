#!/usr/bin/env bash
set -e

APP_NAME="kcardcal"
VERSION="1.0.6"
ARCH="noarch"
TOPDIR="$(pwd)/rpmbuild_app"

rm -rf "$TOPDIR"
mkdir -p "$TOPDIR"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}

cat << 'EOF' > "$TOPDIR/SPECS/${APP_NAME}.spec"
Name:           kcardcal
Version:        1.0.6
Release:        1%{?dist}
Summary:        Lightweight CardDAV/CalDAV Contacts & Calendar for KDE Plasma 6
License:        GPL-3.0-or-later
BuildArch:      noarch
Requires:       python3, python3-pyside6, vdirsyncer, python3-icalendar, python3-dateutil, kf6-kirigami

%description
Fast PySide6/Kirigami contacts and calendar suite synced via vdirsyncer
(Apple iCloud, Google OAuth2, Nextcloud, Radicale) without Akonadi.

%install
mkdir -p %{buildroot}/opt/kcardcal/qml
mkdir -p %{buildroot}/usr/bin
mkdir -p %{buildroot}/usr/share/applications
mkdir -p %{buildroot}/usr/lib/systemd/user

cp %{_sourcedir}/main.py %{_sourcedir}/backend_parser.py %{_sourcedir}/locales.py %{buildroot}/opt/kcardcal/
cp %{_sourcedir}/qml/*.qml %{buildroot}/opt/kcardcal/qml/
chmod +x %{buildroot}/opt/kcardcal/main.py
cat << 'WRAP' > %{buildroot}/usr/bin/kcardcal
#!/usr/bin/env bash
exec /usr/bin/python3 -s /opt/kcardcal/main.py "$@"
WRAP
chmod +x %{buildroot}/usr/bin/kcardcal

cat << 'DESK1' > %{buildroot}/usr/share/applications/kcardcal-contacts.desktop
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
DESK1

cat << 'DESK2' > %{buildroot}/usr/share/applications/kcardcal-calendar.desktop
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
DESK2

cat << 'UNIT1' > %{buildroot}/usr/lib/systemd/user/vdirsyncer.service
[Unit]
Description=Synchronize calendars and contacts with vdirsyncer

[Service]
Type=oneshot
ExecStart=/usr/bin/vdirsyncer sync
UNIT1

cat << 'UNIT2' > %{buildroot}/usr/lib/systemd/user/vdirsyncer.timer
[Unit]
Description=Run vdirsyncer every 5 minutes

[Timer]
OnBootSec=1m
OnUnitActiveSec=5m
AccuracySec=1m

[Install]
WantedBy=timers.target
UNIT2

%post
update-desktop-database /usr/share/applications 2>/dev/null || true
kbuildsycoca6 2>/dev/null || true

%files
/usr/bin/kcardcal
/opt/kcardcal
/usr/share/applications/kcardcal-contacts.desktop
/usr/share/applications/kcardcal-calendar.desktop
/usr/lib/systemd/user/vdirsyncer.service
/usr/lib/systemd/user/vdirsyncer.timer
EOF

mkdir -p "$TOPDIR/SOURCES/qml"
cp main.py backend_parser.py locales.py "$TOPDIR/SOURCES/"
cp qml/*.qml "$TOPDIR/SOURCES/qml/"

rpmbuild --define "_topdir $TOPDIR" --define "_sourcedir $TOPDIR/SOURCES" -bb "$TOPDIR/SPECS/${APP_NAME}.spec"
cp "$TOPDIR/RPMS/${ARCH}/${APP_NAME}-${VERSION}-1.${ARCH}.rpm" .
rm -rf "$TOPDIR"
echo "HOTOVO: ${APP_NAME}-${VERSION}-1.${ARCH}.rpm"
