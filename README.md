# KCardCal

A lightweight desktop client for contacts and calendars on KDE Plasma 6, built with Kirigami and PySide6. It works directly with local `.vcf` and `.ics` files synced via `vdirsyncer`, supporting iCloud, Google (OAuth2), and standard CardDAV/CalDAV servers without Akonadi or MariaDB.

![Screenshot](screenshot.png)

## Features

- **Low memory usage:** Around 180 MB RAM per open window, with no background database services running when closed.
- **Independent windows:** Launch contacts (`kcardcal --mode contacts`) and calendar (`kcardcal --mode calendar`) side by side.
- **KDE Plasma 6 integration:** Wayland scaling, Global Menu support, Kirigami theming, and one-click calling via KDE Connect.
- **Contacts:** Supports iCloud groups, fast search across large address books, and lossless vCard editing that preserves photos, birthdays, and custom labels.
- **Calendar:** Weekly grid view, color-coded calendars, recurring events (`RRULE`/`EXDATE`), an all-day event bar, and a side inspector.
- **Safe local storage:** Automatically saves backups before modifying or deleting files and syncs through `vdirsyncer`.
- **Languages:** English, Spanish, and Czech with runtime switching from the menu.

## Installation

Prebuilt `.deb` (Debian/Ubuntu/Soplos) and `.rpm` (Fedora/openSUSE) packages are available on the [Releases](https://github.com/dan669oi/kcardcal/releases) page.

### From source

```bash
git clone https://github.com/dan669oi/kcardcal.git
cd kcardcal
./install.sh
```

### Arch Linux

A split `PKGBUILD` (including the optional Plasma calendar plugin) is available in `packaging/arch/`:

```bash
git clone https://github.com/dan669oi/kcardcal.git
cd kcardcal/packaging/arch
makepkg -si
```

## Account Setup

- **Apple iCloud:** Create an app-specific password on your Apple ID page, launch the app, and enter your credentials in the setup wizard.
- **Google (OAuth2):** Enable the Calendar and People APIs in Google Cloud Console, create a Desktop OAuth client, enter the ID and secret in the wizard, and run `vdirsyncer discover` once in a terminal to complete sign-in.

## Plasma Calendar Widget Plugin

An optional C++ plugin displays local `.ics` events directly inside the Plasma 6 Digital Clock popup. Install the `kcardcal-plasma-plugin` package from Releases, restart Plasma Shell, and enable **KCardCal Events** under **Configure Digital Clock → Calendar**.

## Español / Čeština

Cliente nativo para KDE Plasma 6 compatible con iCloud, Google y CardDAV/CalDAV sin Akonadi ni MariaDB.
Nativní klient pro KDE Plasma 6 pro iCloud, Google a CardDAV/CalDAV bez Akonadi a MariaDB.
