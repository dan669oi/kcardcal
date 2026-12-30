#!/usr/bin/env bash
set -e

echo "=== Installing KCardCal v1.0.6 for KDE Plasma 6 ==="
sudo apt update
sudo apt install -y vdirsyncer python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtwidgets python3-pyside6.qtqml python3-pyside6.qtquick python3-pyside6.qtquickwidgets qml6-module-org-kde-kirigami qml6-module-org-kde-desktop qml6-module-qtquick-controls qml6-module-qtquick-layouts python3-icalendar python3-dateutil kdeconnect

sudo mkdir -p /opt/kcardcal/qml
sudo cp main.py backend_parser.py locales.py /opt/kcardcal/
sudo cp qml/*.qml /opt/kcardcal/qml/
sudo chmod +x /opt/kcardcal/main.py
printf '#!/usr/bin/env bash\nexec /usr/bin/python3 -s /opt/kcardcal/main.py "$@"\n' | sudo tee /usr/local/bin/kcardcal >/dev/null
sudo chmod +x /usr/local/bin/kcardcal

mkdir -p ~/.local/share/applications
cat << 'DESK' > ~/.local/share/applications/kcardcal-contacts.desktop
[Desktop Entry]
Name=KCardCal Contacts
Name[cs]=KCardCal Kontakty
Name[es]=KCardCal Contactos
Comment=Lightweight CardDAV / iCloud contacts for KDE Plasma 6 without Akonadi
Exec=/usr/local/bin/kcardcal --mode contacts
Icon=kaddressbook
Terminal=false
Type=Application
Categories=Office;ContactManagement;Qt;KDE;
StartupWMClass=kcardcal-contacts
DESK

cat << 'DESK' > ~/.local/share/applications/kcardcal-calendar.desktop
[Desktop Entry]
Name=KCardCal Calendar
Name[cs]=KCardCal Kalendář
Name[es]=KCardCal Calendario
Comment=Lightweight CalDAV / iCloud calendar for KDE Plasma 6 without Akonadi
Exec=/usr/local/bin/kcardcal --mode calendar %u
Icon=office-calendar
MimeType=x-scheme-handler/kcardcal;text/calendar;application/ics;
Terminal=false
Type=Application
Categories=Office;Calendar;Qt;KDE;
StartupWMClass=kcardcal-calendar
DESK

mkdir -p ~/.config/systemd/user
cat << 'UNIT' > ~/.config/systemd/user/vdirsyncer.service
[Unit]
Description=Synchronize calendars and contacts with vdirsyncer

[Service]
Type=oneshot
ExecStart=/usr/bin/vdirsyncer sync
UNIT

cat << 'UNIT' > ~/.config/systemd/user/vdirsyncer.timer
[Unit]
Description=Run vdirsyncer every 5 minutes

[Timer]
OnBootSec=1m
OnUnitActiveSec=5m
AccuracySec=1m

[Install]
WantedBy=timers.target
UNIT

systemctl --user daemon-reload
systemctl --user enable --now vdirsyncer.timer
update-desktop-database ~/.local/share/applications 2>/dev/null || true
xdg-mime default kcardcal-calendar.desktop x-scheme-handler/kcardcal
kbuildsycoca6

echo "=== Done! Launch 'KCardCal Contacts' or 'KCardCal Calendar' from your Application Launcher. ==="
