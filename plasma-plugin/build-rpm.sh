#!/bin/bash
set -e

PKG_NAME="kcardcal-plasma-plugin"
VERSION="1.0.5"
ARCH="x86_64"
TOPDIR="$(pwd)/rpmbuild_plugin"

SO_FILE=$(find . -name "kcardcal_events.so" | head -n 1)
if [ -z "$SO_FILE" ]; then
    echo "Chyba: kcardcal_events.so nenalezen, nejprve spust cmake/make."
    exit 1
fi

rm -rf "$TOPDIR"
mkdir -p "$TOPDIR"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}
cp "$SO_FILE" "$TOPDIR/SOURCES/kcardcal_events.so"

cat << 'EOF' > "$TOPDIR/SPECS/${PKG_NAME}.spec"
Name:           kcardcal-plasma-plugin
Version:        1.0.5
Release:        1%{?dist}
Summary:        KDE Plasma 6 Digital Clock CalendarEvents plugin for KCardCal
License:        GPL-3.0-or-later
Requires:       kcardcal

%description
Native C++ CalendarEventsPlugin for KDE Plasma 6 Digital Clock widget
displaying local KCardCal .ics events.

%install
mkdir -p %{buildroot}/usr/lib64/qt6/plugins/plasmacalendarplugins
cp %{_sourcedir}/kcardcal_events.so %{buildroot}/usr/lib64/qt6/plugins/plasmacalendarplugins/

%files
/usr/lib64/qt6/plugins/plasmacalendarplugins/kcardcal_events.so
EOF

rpmbuild --define "_topdir $TOPDIR" --define "_sourcedir $TOPDIR/SOURCES" -bb "$TOPDIR/SPECS/${PKG_NAME}.spec"
cp "$TOPDIR/RPMS/${ARCH}/${PKG_NAME}-${VERSION}-1.${ARCH}.rpm" .
rm -rf "$TOPDIR"
echo "Hotovo: ${PKG_NAME}-${VERSION}-1.${ARCH}.rpm"
