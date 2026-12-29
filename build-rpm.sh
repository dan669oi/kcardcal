#!/bin/bash
set -e

APP_NAME="kcardcal"
VERSION="1.0.5"
ARCH="noarch"
TOPDIR="$(pwd)/rpmbuild_app"

rm -rf "$TOPDIR"
mkdir -p "$TOPDIR"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}

cat << 'EOF' > "$TOPDIR/SPECS/${APP_NAME}.spec"
Name:           kcardcal
Version:        1.0.5
Release:        1%{?dist}
Summary:        Lightweight Akonadi-free Contacts & Calendar client for KDE Plasma 6
License:        GPL-3.0-or-later
BuildArch:      noarch
Requires:       python3, python3-pyside6, vdirsyncer, kf6-kirigami

%description
A lightweight Kirigami/QML contacts and calendar client for KDE Plasma 6
working directly with local .vcf and .ics files without Akonadi.

%install
mkdir -p %{buildroot}/usr/share/kcardcal
mkdir -p %{buildroot}/usr/bin
mkdir -p %{buildroot}/usr/share/applications

cp -r %{_sourcedir}/main.py %{_sourcedir}/backend_parser.py %{_sourcedir}/locales.py %{_sourcedir}/qml %{buildroot}/usr/share/kcardcal/
if [ -d "%{_sourcedir}/icons" ]; then cp -r %{_sourcedir}/icons %{buildroot}/usr/share/kcardcal/; fi

cat << 'BIN' > %{buildroot}/usr/bin/kcardcal
#!/bin/bash
exec python3 /usr/share/kcardcal/main.py "$@"
BIN
chmod +x %{buildroot}/usr/bin/kcardcal

cat << 'DESK1' > %{buildroot}/usr/share/applications/kcardcal.desktop
[Desktop Entry]
Name=KCardCal
GenericName=Contacts & Calendar
Comment=Lightweight Akonadi-free Contacts & Calendar for KDE Plasma
Exec=kcardcal
Icon=view-pim-contacts
Terminal=false
Type=Application
Categories=Qt;KDE;Office;ContactManagement;Calendar;
StartupNotify=true
DESK1

cat << 'DESK2' > %{buildroot}/usr/share/applications/kcardcal-calendar.desktop
[Desktop Entry]
Name=KCardCal Calendar
GenericName=Calendar
Comment=Lightweight Akonadi-free Calendar for KDE Plasma
Exec=kcardcal --mode calendar
Icon=office-calendar
Terminal=false
Type=Application
MimeType=x-scheme-handler/kcardcal;text/calendar;application/ics;
Categories=Qt;KDE;Office;Calendar;
StartupNotify=true
DESK2

%files
/usr/bin/kcardcal
/usr/share/kcardcal
/usr/share/applications/kcardcal.desktop
/usr/share/applications/kcardcal-calendar.desktop
EOF

cp -r main.py backend_parser.py locales.py qml "$TOPDIR/SOURCES/"
if [ -d "icons" ]; then cp -r icons "$TOPDIR/SOURCES/"; fi

rpmbuild --define "_topdir $TOPDIR" --define "_sourcedir $TOPDIR/SOURCES" -bb "$TOPDIR/SPECS/${APP_NAME}.spec"
cp "$TOPDIR/RPMS/${ARCH}/${APP_NAME}-${VERSION}-1.${ARCH}.rpm" .
rm -rf "$TOPDIR"
echo "Hotovo: ${APP_NAME}-${VERSION}-1.${ARCH}.rpm"
