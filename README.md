# KCardCal

A lightweight, native **KDE Plasma 6 (Kirigami / PySide6)** client for **Apple iCloud**, **Google (Contacts & Calendar via OAuth2)**, and standard **CardDAV / CalDAV** servers (Nextcloud, Radicale, Baïkal, etc.). Built from scratch to work directly on top of local `.vcf` and `.ics` files synchronized via `vdirsyncer` — **100% free of Akonadi and MariaDB**.

![KCardCal on KDE Plasma 6](screenshot.png)

## Key Features
* **Minimal Memory Footprint:** ~180 MB RAM per window when active, and **0 MB** when closed (no background database daemons).
* **Multi-Language UI (English / Español / Čeština):** Automatic system locale detection plus an instant runtime language switcher in the Global Menu (`View -> Language`).
* **Two Independent Windows:** `kcardcal --mode contacts` and `kcardcal --mode calendar` designed to sit side-by-side.
* **Native KDE Plasma 6 Integration:** Wayland HiDPI scaling, full **Global Menu** support, and adaptive Kirigami theming.
* **Contacts:** Full support for Apple iCloud lists/groups (`X-ADDRESSBOOKSERVER-KIND:group`), fast search across 2,000+ contacts, inline vCard editing, and **one-click calling via `kdeconnect-cli`**.
* **Calendar:** Weekly time grid with a live current-time indicator, color-coded calendars, recurring events (RRULE/EXDATE), a dedicated top bar for all-day events, and an integrated side inspector for quick event creation and editing.
* **100% Offline Capable:** Reads and writes directly to local `.vcf` / `.ics` files; `vdirsyncer` syncs changes every 5 minutes and immediately on save.

## Installation (Soplos Linux / Debian Testing / KDE Plasma 6)

### Option 1: `.deb` Package (Recommended)
Download `kcardcal_1.0.6_all.deb` from the [Releases](https://github.com/dan669oi/kcardcal/releases/tag/v1.0.6) page and install it:
```bash
sudo apt install ./kcardcal_1.0.6_all.deb
```

### Option 2: .rpm Package (Fedora / openSUSE)

Download `kcardcal-1.0.6-1.noarch.rpm` from the [Releases](https://github.com) page and install it:

    sudo dnf install ./kcardcal-1.0.6-1.noarch.rpm

### Option 3: From Source
```bash
git clone https://github.com/dan669oi/kcardcal.git
cd kcardcal
./install.sh
```

### Option 4: Arch Linux (PKGBUILD)

A ready-to-use `PKGBUILD` (split package including `kcardcal` and `kcardcal-plasma-plugin`) is located in `packaging/arch/`:

```bash
git clone https://github.com/dan669oi/kcardcal.git
cd kcardcal/packaging/arch
makepkg -si
```

## First-Time Setup (Apple iCloud)
1. Generate an **App-Specific Password** at [https://account.apple.com/](https://account.apple.com/).
2. Launch **KCardCal Contacts** or **KCardCal Calendar** from your Application Launcher.
3. Enter your Apple ID email and the App-Specific Password in the built-in setup wizard.

---

## First-Time Setup (Google Contacts & Calendar)

1. Open [Google Cloud Console](https://google.com), create a project, and enable **Google Calendar API** and **Contacts API** (or **People API**).
2. Create an **OAuth 2.0 Client ID** (Application type: **Desktop app**) to get your `Client ID` and `Client Secret`.
3. Launch **KCardCal Contacts** or **KCardCal Calendar**, open the built-in setup wizard, select **Google**, and enter your `Client ID` and `Client Secret`.
4. Run `vdirsyncer discover` once in your terminal to complete the browser OAuth2 login and save the token (`~/.local/share/vdirsyncer/google_token`).

## Optional: KDE Plasma 6 Calendar Widget Plugin

Want to see your upcoming events directly inside the native KDE Plasma 6 Digital Clock calendar popup without running any background daemons?

1. Download `kcardcal-plasma-plugin_1.0.6_amd64.deb` from the [Releases](https://github.com/dan669oi/kcardcal/releases) page and install it:
   ```bash
   sudo apt install ./kcardcal-plasma-plugin_1.0.6_amd64.deb
    # Or on Fedora / openSUSE:
    sudo dnf install ./kcardcal-plasma-plugin-1.0.6-1.x86_64.rpm
   ```
2. Restart Plasma Shell (`systemctl --user restart plasma-plasmashell.service`), right-click the **Digital Clock** in your panel → **Configure Digital Clock…** → **Calendar**, and enable **KCardCal Events**.

---

## Español (Resumen)
Cliente nativo y ultraligero para **KDE Plasma 6** compatible con **Apple iCloud**, **Google (Contactos y Calendario OAuth2)** y servidores **CardDAV / CalDAV**, sin Akonadi ni MariaDB (~180 MB RAM por ventana, 0 MB en segundo plano). Incluye interfaz en **Español, Inglés y Checo**, asistente de configuración integrado y llamadas en un clic con **KDE Connect**.

## Čeština (Přehled)
Nativní a úsporný klient pro **KDE Plasma 6** pro **Apple iCloud**, **Google Kontakty a Kalendář (OAuth2)** a **CardDAV / CalDAV** bez Akonadi a MariaDB (~180 MB RAM na okno, 0 MB na pozadí). Podporuje okamžité přepínání jazyků (**Čeština / English / Español**), Apple skupiny kontaktů a vytáčení jedním kliknutím přes **KDE Connect**.
