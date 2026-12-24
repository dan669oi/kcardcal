#!/usr/bin/env python3
import sys, os, uuid, json, subprocess, argparse, threading
from datetime import datetime, timedelta
from pathlib import Path
from PySide6.QtCore import QObject, Slot, Signal, Property, QUrl, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence, QGuiApplication
from PySide6.QtWidgets import QApplication, QMainWindow
from PySide6.QtQuickWidgets import QQuickWidget
from icalendar import Calendar, Event
from backend_parser import parse_all_contacts, color_for_str
from locales import STRINGS, detect_lang

CONFIG_DIR = Path.home() / ".config/kcardcal"
CONFIG_FILE = CONFIG_DIR / "config.json"
VDIR_CONFIG = Path.home() / ".config/vdirsyncer/config"

DEFAULT_CFG = {
    "data_dir": str(Path.home() / ".local/share/icloud-sync"),
    "last_name_first": True,
    "lang": "auto",
    "calendar_colors": {
        "work": "#3d9970",
        "pracovní": "#3d9970",
        "platby": "#8d6e63",
        "home": "#5dade2",
        "domácí": "#5dade2",
        "kalendář": "#2e86c1"
    }
}
def load_config():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        CONFIG_FILE.write_text(json.dumps(DEFAULT_CFG, indent=2, ensure_ascii=False), encoding="utf-8")
        return DEFAULT_CFG.copy()
    try:
        cfg = DEFAULT_CFG.copy()
        cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        return cfg
    except Exception:
        return DEFAULT_CFG.copy()

class Backend(QObject):
    contactsChanged = Signal()
    categoriesChanged = Signal()
    eventsChanged = Signal()
    calendarsMetaChanged = Signal()
    langChanged = Signal()
    statusMessage = Signal(str)
    setupFinished = Signal(bool, str)

    def __init__(self, mode, cfg):
        super().__init__()
        self._mode = mode
        self._cfg = cfg
        self._lang = detect_lang(cfg.get("lang", "auto"))
        self._data_dir = Path(cfg["data_dir"])
        self._contacts_dir = self._data_dir / "contacts"
        self._calendars_dir = self._data_dir / "calendars"
        self._contacts_dir.mkdir(parents=True, exist_ok=True)
        self._calendars_dir.mkdir(parents=True, exist_ok=True)
        self._last_first = cfg.get("last_name_first", True)
        self._all_contacts, self._filtered_contacts, self._categories = list(), list(), list()
        self._events, self._calendars_meta = list(), list()
        self._kdeconnect_device_id = ""
        if self._mode == "contacts":
            self.reload_contacts()
            QTimer.singleShot(50, lambda: setattr(self, "_kdeconnect_device_id", self._detect_kdeconnect_device()))
        elif self._mode == "calendar":
            QTimer.singleShot(10, self.reload_events)

    @Property("QVariantMap", notify=langChanged)
    def tr(self): return STRINGS.get(self._lang, STRINGS["en"])

    @Property(str, notify=langChanged)
    def lang(self): return self._lang

    @Slot(str)
    def setLang(self, lang_code):
        if lang_code not in STRINGS: return
        self._lang = lang_code
        self._cfg["lang"] = lang_code
        CONFIG_FILE.write_text(json.dumps(self._cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        self.langChanged.emit()
        if self._mode == "contacts": self.reload_contacts()
        elif self._mode == "calendar": self.reload_events()
    def _detect_kdeconnect_device(self):
        try:
            res = subprocess.run(["kdeconnect-cli", "-a", "--id-only"], capture_output=True, text=True, timeout=2)
            lines = [l.strip() for l in res.stdout.splitlines() if l.strip()]
            return lines[0] if lines else ""
        except Exception:
            return ""

    @Slot()
    def triggerSync(self):
        self.statusMessage.emit(self.tr["status_syncing"])
        subprocess.Popen(["sh", "-c", "vdirsyncer sync"])
        QTimer.singleShot(4500, self.reload_contacts if self._mode == "contacts" else self.reload_events)

    @Slot(str)
    def copyText(self, text):
        QGuiApplication.clipboard().setText(text)
        self.statusMessage.emit(self.tr["status_copied"].format(text=text))

    @Slot(bool)
    def setNameOrder(self, last_first):
        self._last_first = last_first
        self._cfg["last_name_first"] = last_first
        CONFIG_FILE.write_text(json.dumps(self._cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        self.reload_contacts()

    @Slot(str, str, str, str)
    def setupAccount(self, provider, email, password, custom_url):
        try:
            vdir_dir = VDIR_CONFIG.parent
            vdir_dir.mkdir(parents=True, exist_ok=True)
            (Path.home() / ".local/share/vdirsyncer/status").mkdir(parents=True, exist_ok=True)
            pw_file = vdir_dir / "account_password"
            pw_file.write_text(password.strip() + "\n", encoding="utf-8")
            pw_file.chmod(0o600)
            card_url = ("https://" + "contacts" + "." + "icloud" + "." + "com/") if provider == "icloud" else custom_url.strip()
            cal_url = ("https://" + "caldav" + "." + "icloud" + "." + "com/") if provider == "icloud" else custom_url.strip()
            cfg_txt = f'[general]\nstatus_path = "~/.local/share/vdirsyncer/status/"\n\n[pair sync_contacts]\na = "contacts_local"\nb = "contacts_remote"\ncollections = ["from a", "from b"]\nconflict_resolution = "b wins"\n\n[storage contacts_local]\ntype = "filesystem"\npath = "{self._contacts_dir}/"\nfileext = ".vcf"\n\n[storage contacts_remote]\ntype = "carddav"\nurl = "{card_url}"\nusername = "{email.strip()}"\npassword.fetch = ["command", "cat", "{pw_file}"]\n\n[pair sync_calendars]\na = "calendars_local"\nb = "calendars_remote"\ncollections = ["from a", "from b"]\nconflict_resolution = "b wins"\n\n[storage calendars_local]\ntype = "filesystem"\npath = "{self._calendars_dir}/"\nfileext = ".ics"\n\n[storage calendars_remote]\ntype = "caldav"\nurl = "{cal_url}"\nusername = "{email.strip()}"\npassword.fetch = ["command", "cat", "{pw_file}"]\n'
            VDIR_CONFIG.write_text(cfg_txt, encoding="utf-8")
            sd = Path.home() / ".config/systemd/user"
            sd.mkdir(parents=True, exist_ok=True)
            (sd / "vdirsyncer.service").write_text("[Unit]\nDescription=Sync CardDAV/CalDAV\n\n[Service]\nType=oneshot\nExecStart=/usr/bin/vdirsyncer sync\n")
            (sd / "vdirsyncer.timer").write_text("[Unit]\nDescription=Run vdirsyncer every 5m\n\n[Timer]\nOnBootSec=1m\nOnUnitActiveSec=5m\nAccuracySec=1m\n\n[Install]\nWantedBy=timers.target\n")
            def _worker():
                try:
                    subprocess.run(["sh", "-c", "systemctl --user daemon-reload && systemctl --user enable --now vdirsyncer.timer"], timeout=10)
                    r1 = subprocess.run(["sh", "-c", "yes | vdirsyncer discover"], capture_output=True, text=True, timeout=60)
                    r2 = subprocess.run(["vdirsyncer", "sync"], capture_output=True, text=True, timeout=180)
                    if r2.returncode == 0: self.setupFinished.emit(True, self.tr["status_sync_done"])
                    else: self.setupFinished.emit(False, (r2.stderr or r1.stderr or self.tr["status_sync_err"]).strip().splitlines()[-1])
                except Exception as ex: self.setupFinished.emit(False, str(ex))
            threading.Thread(target=_worker, daemon=True).start()
        except Exception as e:
            self.statusMessage.emit(self.tr["status_setup_err"].format(err=e))
    @Property("QVariantList", notify=contactsChanged)
    def contacts(self): return self._filtered_contacts

    @Property("QVariantList", notify=categoriesChanged)
    def categories(self): return self._categories

    @Slot()
    def reload_contacts(self):
        items, cats = parse_all_contacts(self._contacts_dir, self._last_first, self._lang)
        self._all_contacts, self._filtered_contacts, self._categories = items, items, cats
        self.categoriesChanged.emit()
        self.contactsChanged.emit()

    @Slot(str, str)
    def filterContacts(self, category, query):
        q = query.strip().lower()
        res = [c for c in self._all_contacts if (category == "__all__" or category in c["categories"]) and (not q or q in c["fn"].lower() or q in c["subtitle"].lower() or q in c["note"].lower() or any(q in p["number"].replace(" ", "") for p in c["phones"]))]
        self._filtered_contacts = res
        self.contactsChanged.emit()

    @Slot(str, str, str, str, str, str, str, str, str, str, str)
    def saveContact(self, file_path, first_name, last_name, org, title, phone1, phone2, email, street, city, note):
        try:
            card_dir = self._contacts_dir / "card" if (self._contacts_dir / "card").is_dir() else self._contacts_dir
            uid = Path(file_path).stem if file_path else str(uuid.uuid4()).upper()
            fn_val = f"{first_name.strip()} {last_name.strip()}".strip() or org.strip() or phone1.strip()
            lines = ["BEGIN:VCARD", "VERSION:3.0", "PRODID:-//KCardCal//KDE Plasma 6//EN", f"UID:{uid}", f"N:{last_name.strip()};{first_name.strip()};;;", f"FN:{fn_val}"]
            if org.strip(): lines.append(f"ORG:{org.strip()};")
            if title.strip(): lines.append(f"TITLE:{title.strip()}")
            if phone1.strip(): lines.append(f"TEL;TYPE=CELL,VOICE,pref:{phone1.strip()}")
            if phone2.strip(): lines.append(f"TEL;TYPE=WORK,VOICE:{phone2.strip()}")
            if email.strip(): lines.append(f"EMAIL;TYPE=INTERNET,pref:{email.strip()}")
            if street.strip() or city.strip(): lines.append(f"ADR;TYPE=HOME,pref:;;{street.strip()};{city.strip()};;;")
            if note.strip(): lines.append("NOTE:" + note.strip().replace("\n", "\\n"))
            lines.append("END:VCARD")
            out = Path(file_path) if file_path else (card_dir / f"{uid}.vcf")
            out.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
            self.reload_contacts()
            self.triggerSync()
            self.statusMessage.emit(self.tr["status_contact_saved"])
        except Exception as e:
            self.statusMessage.emit(self.tr["status_save_err"].format(err=e))

    @Slot(str)
    def deleteContact(self, file_path):
        try:
            p = Path(file_path)
            if p.exists():
                p.unlink()
                self.reload_contacts()
                self.triggerSync()
                self.statusMessage.emit(self.tr["status_contact_deleted"])
        except Exception as e:
            self.statusMessage.emit(self.tr["status_del_err"].format(err=e))

    @Slot(str)
    def dialNumber(self, number):
        clean_num = "".join(c for c in number if c.isdigit() or c == "+")
        if not clean_num: return
        if not self._kdeconnect_device_id: self._kdeconnect_device_id = self._detect_kdeconnect_device()
        if self._kdeconnect_device_id:
            subprocess.Popen(["kdeconnect-cli", "-d", self._kdeconnect_device_id, "--share", f"tel:{clean_num}"])
            self.statusMessage.emit(self.tr["status_dialing"].format(num=clean_num))
        else:
            self.statusMessage.emit(self.tr["status_no_kdeconnect"])
    @Property("QVariantList", notify=eventsChanged)
    def events(self): return self._events

    @Property("QVariantList", notify=calendarsMetaChanged)
    def calendarsMeta(self): return self._calendars_meta

    @Slot()
    def reload_events(self):
        meta_map, meta_list = dict(), list()
        custom_cols = self._cfg.get("calendar_colors", {})
        for d in sorted(self._calendars_dir.iterdir()):
            if not d.is_dir(): continue
            dn, col = d / "displayname", d / "color"
            name = dn.read_text(encoding="utf-8").strip() if dn.exists() else d.name
            nl = name.lower()
            matched = next((v for k, v in custom_cols.items() if k.lower() in nl), "")
            color = matched if matched else (col.read_text(encoding="utf-8").strip()[:7] if col.exists() else color_for_str(name))
            if not color.startswith("#"): color = color_for_str(name)
            info = {"id": d.name, "name": name, "color": color}
            meta_map[d.name] = info
            meta_list.append(info)
        self._calendars_meta = meta_list
        self.calendarsMetaChanged.emit()
        from datetime import timezone, date
        from dateutil.rrule import rrulestr
        now_y = datetime.now().year
        win_start, win_end = datetime(now_y - 1, 1, 1), datetime(now_y + 1, 12, 31, 23, 59, 59)
        def _pdt(raw):
            val = raw.split(":", 1)[-1].strip()
            if len(val) == 8 and val.isdigit():
                return datetime.strptime(val, "%Y%m%d").date(), True
            utc = val.endswith("Z")
            dt = datetime.strptime(val.rstrip("Z")[:15], "%Y%m%dT%H%M%S")
            return (dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None) if utc else dt), False
        def _unesc(v):
            return v.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";")
        ev_list = list()
        for ics_path in self._calendars_dir.rglob("*.ics"):
            try:
                raw = ics_path.read_text(encoding="utf-8", errors="ignore").replace("\r\n ", "").replace("\n ", "")
                cal_id = ics_path.parent.name
                c_info = meta_map.get(cal_id, {"name": cal_id, "color": "#2ecc71"})
                in_ev, flds, ex_dates = False, {}, set()
                for line in raw.splitlines():
                    if line == "BEGIN:VEVENT": in_ev, flds, ex_dates = True, {}, set()
                    elif line == "END:VEVENT" and in_ev:
                        in_ev = False
                        if "DTSTART" not in flds: continue
                        dtstart, all_day = _pdt(flds["DTSTART"])
                        dtend, _ = _pdt(flds["DTEND"]) if "DTEND" in flds else (dtstart, all_day)
                        base_dt = datetime.combine(dtstart, datetime.min.time()) if all_day else dtstart
                        delta = (datetime.combine(dtend, datetime.min.time()) - base_dt) if all_day else (dtend - base_dt)
                        occs = [base_dt]
                        if "RRULE" in flds:
                            try:
                                rule = rrulestr(flds["RRULE"], dtstart=base_dt, ignoretz=True)
                                occs = [o for o in rule.between(win_start, win_end, inc=True) if o.date() not in ex_dates]
                            except Exception:
                                occs = [base_dt]
                        for occ in occs:
                            occ_end = occ + delta
                            if all_day:
                                d_iso, s_hm, e_hm, s_h, dur_h = occ.strftime("%Y-%m-%d"), "00:00", "23:59", 0.0, 1.0
                            else:
                                d_iso, s_hm, e_hm = occ.strftime("%Y-%m-%d"), occ.strftime("%H:%M"), occ_end.strftime("%H:%M")
                                s_h = occ.hour + occ.minute / 60.0
                                dur_h = max(0.5, delta.total_seconds() / 3600.0)
                            ev_list.append({"file": str(ics_path), "calId": cal_id, "calName": c_info["name"], "color": c_info["color"], "summary": _unesc(flds.get("SUMMARY", self.tr["untitled_event"])), "dateIso": d_iso, "startHm": s_hm, "endHm": e_hm, "startHour": s_h, "durationH": dur_h, "allDay": all_day, "description": _unesc(flds.get("DESCRIPTION", "")), "location": _unesc(flds.get("LOCATION", ""))})
                    elif in_ev and ":" in line:
                        k, v = line.split(":", 1)
                        k0 = k.split(";", 1)[0]
                        if k0 == "EXDATE":
                            for part in v.split(","):
                                ed, _ = _pdt(part)
                                ex_dates.add(ed.date() if isinstance(ed, datetime) else ed)
                        else:
                            flds[k0] = v
            except Exception:
                continue
        ev_list.sort(key=lambda x: (x["dateIso"], x["startHm"]))
        self._events = ev_list
        self.eventsChanged.emit()

    @Slot(str, str, str, str, str, str, str, str)
    def saveEvent(self, file_path, cal_id, summary, date_str, time_str, duration_mins, location, desc):
        try:
            target_dir = self._calendars_dir / cal_id if (self._calendars_dir / cal_id).is_dir() else self._calendars_dir
            ds = date_str.strip()
            d_only = None
            for fmt in ("%d. %m. %Y", "%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d"):
                try:
                    d_only = datetime.strptime(ds, fmt)
                    break
                except ValueError:
                    pass
            if d_only is None: raise ValueError(self.tr["status_invalid_date"].format(date=ds))
            t_only = datetime.strptime(time_str.strip(), "%H:%M")
            dt_start = d_only.replace(hour=t_only.hour, minute=t_only.minute)
            dt_end = dt_start + timedelta(minutes=int(duration_mins or 60))
            cal = Calendar()
            cal.add("prodid", "-//KCardCal//KDE Plasma 6//EN")
            cal.add("version", "2.0")
            event = Event()
            uid = Path(file_path).stem if file_path else str(uuid.uuid4())
            event.add("uid", uid)
            event.add("summary", summary)
            event.add("dtstart", dt_start)
            event.add("dtend", dt_end)
            event.add("dtstamp", datetime.now())
            if location.strip(): event.add("location", location.strip())
            if desc.strip(): event.add("description", desc.strip())
            cal.add_component(event)
            if file_path and Path(file_path).exists() and Path(file_path).parent != target_dir: Path(file_path).unlink()
            out_file = Path(file_path) if (file_path and Path(file_path).parent == target_dir) else (target_dir / f"{uid}.ics")
            out_file.write_bytes(cal.to_ical())
            self.reload_events()
            self.triggerSync()
            self.statusMessage.emit(self.tr["status_event_saved"])
        except Exception as e:
            self.statusMessage.emit(self.tr["status_save_err"].format(err=e))

    @Slot(str)
    def deleteEvent(self, file_path):
        try:
            p = Path(file_path)
            if p.exists():
                p.unlink()
                self.reload_events()
                self.triggerSync()
                self.statusMessage.emit(self.tr["status_event_deleted"])
        except Exception as e:
            self.statusMessage.emit(self.tr["status_del_err"].format(err=e))
class MainWindow(QMainWindow):
    def __init__(self, mode, cfg):
        super().__init__()
        self.mode = mode
        self.backend = Backend(mode, cfg)
        self._apply_title()
        self.setWindowIcon(QIcon.fromTheme("kaddressbook" if mode == "contacts" else "korganizer"))
        q_name = "SetupView.qml" if mode == "setup" else ("ContactsView.qml" if mode == "contacts" else "CalendarView.qml")
        q_file = Path(__file__).resolve().parent / "qml" / q_name
        self._setup_global_menu()
        self.backend.langChanged.connect(self._on_lang_changed)
        self.quick_widget = QQuickWidget(self)
        self.quick_widget.setClearColor(self.palette().window().color())
        self.quick_widget.setResizeMode(QQuickWidget.SizeRootObjectToView)
        self.quick_widget.rootContext().setContextProperty("backend", self.backend)
        self.quick_widget.setSource(QUrl.fromLocalFile(str(q_file)))
        self.setCentralWidget(self.quick_widget)
        self.statusBar().hide()
        self.backend.statusMessage.connect(self._flash_status)
        if mode == "setup": self.backend.setupFinished.connect(self._on_setup_done)
        self.resize(540 if mode == "setup" else 960, 520 if mode == "setup" else 960)

    def closeEvent(self, ev):
        self.quick_widget.setSource(QUrl())
        super().closeEvent(ev)

    def _apply_title(self):
        t = self.backend.tr
        self.setWindowTitle(t["win_setup"] if self.mode == "setup" else (t["win_contacts"] if self.mode == "contacts" else t["win_calendar"]))

    def _on_lang_changed(self):
        self._apply_title()
        self.menuBar().clear()
        self._setup_global_menu()

    def _on_setup_done(self, ok, msg):
        if ok:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--mode", "contacts"])
            self.close()
        else:
            self._flash_status(msg)

    def _flash_status(self, msg):
        sb = self.statusBar()
        sb.showMessage(msg)
        sb.show()
        QTimer.singleShot(3500, sb.hide)

    def _setup_global_menu(self):
        t = self.backend.tr
        menubar = self.menuBar()
        fm = menubar.addMenu(t["menu_file"])
        a1 = QAction(QIcon.fromTheme("view-refresh"), t["menu_sync"], self)
        a1.setShortcut(QKeySequence("Ctrl+R"))
        a1.triggered.connect(self.backend.triggerSync)
        fm.addAction(a1)
        a2 = QAction(QIcon.fromTheme("configure"), t["menu_setup"], self)
        a2.triggered.connect(lambda: subprocess.Popen([sys.executable, __file__, "--mode", "setup"]))
        fm.addAction(a2)
        fm.addSeparator()
        a3 = QAction(QIcon.fromTheme("application-exit"), t["menu_quit"], self)
        a3.setShortcut(QKeySequence.Quit)
        a3.triggered.connect(self.close)
        fm.addAction(a3)
        vm = menubar.addMenu(t["menu_view"])
        if self.mode == "contacts":
            o1 = QAction(t["menu_sort_last"], self, checkable=True, checked=self.backend._last_first)
            o2 = QAction(t["menu_sort_first"], self, checkable=True, checked=not self.backend._last_first)
            o1.triggered.connect(lambda: (o1.setChecked(True), o2.setChecked(False), self.backend.setNameOrder(True)))
            o2.triggered.connect(lambda: (o2.setChecked(True), o1.setChecked(False), self.backend.setNameOrder(False)))
            vm.addAction(o1)
            vm.addAction(o2)
            vm.addSeparator()
        lm = vm.addMenu(t["menu_lang"])
        for code, label in [("cs", "Čeština"), ("en", "English"), ("es", "Español")]:
            act = QAction(label, self, checkable=True, checked=(self.backend.lang == code))
            act.triggered.connect(lambda checked=False, c=code: self.backend.setLang(c))
            lm.addAction(act)
        sm = menubar.addMenu(t["menu_switch"])
        ac1 = QAction(QIcon.fromTheme("kaddressbook"), t["menu_open_contacts"], self)
        ac1.triggered.connect(lambda: subprocess.Popen([sys.executable, __file__, "--mode", "contacts"]))
        sm.addAction(ac1)
        ac2 = QAction(QIcon.fromTheme("korganizer"), t["menu_open_calendar"], self)
        ac2.triggered.connect(lambda: subprocess.Popen([sys.executable, __file__, "--mode", "calendar"]))
        sm.addAction(ac2)

def main():
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "org.kde.desktop")
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["contacts", "calendar", "setup"], default="contacts")
    args = p.parse_args()
    cfg = load_config()
    mode = "setup" if (not VDIR_CONFIG.exists() and args.mode != "setup") else args.mode
    app = QApplication(sys.argv)
    app.setDesktopFileName(f"kcardcal-{mode}")
    app.setApplicationName(f"KCardCal ({mode.capitalize()})")
    win = MainWindow(mode, cfg)
    win.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
