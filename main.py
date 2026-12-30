#!/usr/bin/env python3
import sys, os, uuid, json, shutil, subprocess, argparse, threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
for _qp in ("/usr/lib64/qt6/qml", "/usr/lib/qt6/qml", "/usr/lib/x86_64-linux-gnu/qt6/qml", "/usr/lib/aarch64-linux-gnu/qt6/qml"):
    if os.path.isdir(_qp) and _qp not in os.environ.get("QML_IMPORT_PATH", ""):
        os.environ["QML_IMPORT_PATH"] = (os.environ.get("QML_IMPORT_PATH", "") + ":" + _qp).strip(":")

from PySide6.QtCore import QObject, Slot, Signal, Property, QUrl, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence, QGuiApplication
from PySide6.QtWidgets import QApplication, QMainWindow
from PySide6.QtQuickWidgets import QQuickWidget
from icalendar import Calendar, Event
from backend_parser import parse_all_contacts, color_for_str, normalize_color, _unfold_vcard
from locales import STRINGS, detect_lang

CONFIG_DIR = Path.home() / ".config/kcardcal"
CONFIG_FILE = CONFIG_DIR / "config.json"
VDIR_CONFIG = Path.home() / ".config/vdirsyncer/config"

DEFAULT_CFG = {
    "data_dir": str(Path.home() / ".local/share/icloud-sync"),
    "last_name_first": True,
    "lang": "auto",
    "calendar_colors": {
        "work": "#27ae60",
        "pracovní": "#27ae60",
        "platby": "#e74c3c",
        "home": "#2980b9",
        "domácí": "#2980b9",
        "osobní": "#2980b9",
        "personal": "#2980b9",
        "kalendář": "#2980b9",
        "calendar": "#2980b9"
    },
    "event_keyword_colors": {
        "škola": "#2ecc71",
        "school": "#2ecc71",
        "lékař": "#e74c3c",
        "doktor": "#e74c3c",
        "zubař": "#e74c3c",
        "doctor": "#e74c3c",
        "narozeniny": "#f39c12",
        "birthday": "#f39c12",
        "dovolená": "#1abc9c",
        "vacation": "#1abc9c"
    }
}

def load_config():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        CONFIG_FILE.write_text(json.dumps(DEFAULT_CFG, indent=2, ensure_ascii=False), encoding="utf-8")
        return DEFAULT_CFG.copy()
    try:
        loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        cfg = DEFAULT_CFG.copy()
        cfg.update(loaded)
        cc = DEFAULT_CFG["calendar_colors"].copy()
        cc.update(loaded.get("calendar_colors", {}))
        cfg["calendar_colors"] = cc
        kc = DEFAULT_CFG["event_keyword_colors"].copy()
        kc.update(loaded.get("event_keyword_colors", {}))
        cfg["event_keyword_colors"] = kc
        return cfg
    except Exception:
        return DEFAULT_CFG.copy()

def save_config(cfg):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")

def _backup_file(target_path: Path):
    if not target_path or not target_path.exists():
        return
    try:
        day_dir = Path.home() / ".local/share/kcardcal/backups" / datetime.now().strftime("%Y-%m-%d")
        day_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%H%M%S_%f")
        shutil.copy2(target_path, day_dir / f"{target_path.stem}_{ts}{target_path.suffix}")
    except Exception:
        pass

def _fold_vcard_line(line: str, limit: int = 75) -> str:
    raw = line.encode("utf-8")
    if len(raw) <= limit:
        return line
    chunks, cur = [], bytearray()
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > limit:
            chunks.append(cur.decode("utf-8"))
            cur = bytearray(b" " + b)
        else:
            cur.extend(b)
    if cur:
        chunks.append(cur.decode("utf-8"))
    return "\r\n".join(chunks)

def _atomic_write_bytes(target_path: Path, data: bytes):
    _backup_file(target_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(target_path.suffix + f".{uuid.uuid4().hex}.tmp")
    tmp_path.write_bytes(data)
    os.replace(tmp_path, target_path)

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
        save_config(self._cfg)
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
        save_config(self._cfg)
        self.reload_contacts()

    @Slot(str, str, str, str)
    def setupAccount(self, provider, email, secret_or_pass, custom_url):
        try:
            vdir_dir = VDIR_CONFIG.parent
            vdir_dir.mkdir(parents=True, exist_ok=True)
            vdir_data = Path.home() / ".local/share/vdirsyncer"
            (vdir_data / "status").mkdir(parents=True, exist_ok=True)

            if provider == "google":
                cid = email.strip()
                csec = secret_or_pass.strip()
                tok_file = vdir_data / "google_token"
                cfg_txt = (
                    f'[general]\nstatus_path = "{vdir_data}/status/"\n\n'
                    f'[pair sync_contacts]\na = "contacts_local"\nb = "contacts_remote"\n'
                    f'collections = ["from a", "from b"]\nconflict_resolution = "b wins"\n'
                    f'metadata = ["displayname"]\n\n'
                    f'[storage contacts_local]\ntype = "filesystem"\npath = "{self._contacts_dir}/"\nfileext = ".vcf"\n\n'
                    f'[storage contacts_remote]\ntype = "google_contacts"\ntoken_file = "{tok_file}"\n'
                    f'client_id = "{cid}"\nclient_secret = "{csec}"\n\n'
                    f'[pair sync_calendars]\na = "calendars_local"\nb = "calendars_remote"\n'
                    f'collections = ["from a", "from b"]\nconflict_resolution = "b wins"\n'
                    f'metadata = ["color", "displayname"]\n\n'
                    f'[storage calendars_local]\ntype = "filesystem"\npath = "{self._calendars_dir}/"\nfileext = ".ics"\n\n'
                    f'[storage calendars_remote]\ntype = "google_calendar"\ntoken_file = "{tok_file}"\n'
                    f'client_id = "{cid}"\nclient_secret = "{csec}"\n'
                )
            else:
                pw_file = vdir_dir / "account_password"
                pw_file.write_text(secret_or_pass.strip() + "\n", encoding="utf-8")
                pw_file.chmod(0o600)
                card_url = ("https://" + "contacts" + "." + "icloud" + "." + "com/") if provider == "icloud" else custom_url.strip()
                cal_url = ("https://" + "caldav" + "." + "icloud" + "." + "com/") if provider == "icloud" else custom_url.strip()
                cfg_txt = (
                    f'[general]\nstatus_path = "{vdir_data}/status/"\n\n'
                    f'[pair sync_contacts]\na = "contacts_local"\nb = "contacts_remote"\n'
                    f'collections = ["from a", "from b"]\nconflict_resolution = "b wins"\n'
                    f'metadata = ["displayname"]\n\n'
                    f'[storage contacts_local]\ntype = "filesystem"\npath = "{self._contacts_dir}/"\nfileext = ".vcf"\n\n'
                    f'[storage contacts_remote]\ntype = "carddav"\nurl = "{card_url}"\n'
                    f'username = "{email.strip()}"\npassword.fetch = ["command", "cat", "{pw_file}"]\n\n'
                    f'[pair sync_calendars]\na = "calendars_local"\nb = "calendars_remote"\n'
                    f'collections = ["from a", "from b"]\nconflict_resolution = "b wins"\n'
                    f'metadata = ["color", "displayname"]\n\n'
                    f'[storage calendars_local]\ntype = "filesystem"\npath = "{self._calendars_dir}/"\nfileext = ".ics"\n\n'
                    f'[storage calendars_remote]\ntype = "caldav"\nurl = "{cal_url}"\n'
                    f'username = "{email.strip()}"\npassword.fetch = ["command", "cat", "{pw_file}"]\n'
                )

            VDIR_CONFIG.write_text(cfg_txt, encoding="utf-8")
            sd = Path.home() / ".config/systemd/user"
            sd.mkdir(parents=True, exist_ok=True)
            (sd / "vdirsyncer.service").write_text("[Unit]\nDescription=Sync CardDAV/CalDAV\n\n[Service]\nType=oneshot\nExecStart=/usr/bin/vdirsyncer sync\n")
            (sd / "vdirsyncer.timer").write_text("[Unit]\nDescription=Run vdirsyncer every 5m\n\n[Timer]\nOnBootSec=1m\nOnUnitActiveSec=5m\nAccuracySec=1m\n\n[Install]\nWantedBy=timers.target\n")

            def _worker():
                try:
                    subprocess.run(["sh", "-c", "systemctl --user daemon-reload && systemctl --user enable --now vdirsyncer.timer"], timeout=10)
                    disc_timeout = 180 if provider == "google" else 60
                    r1 = subprocess.run(["sh", "-c", "yes | vdirsyncer discover"], capture_output=True, text=True, timeout=disc_timeout)
                    r2 = subprocess.run(["vdirsyncer", "sync"], capture_output=True, text=True, timeout=180)
                    if r2.returncode == 0:
                        self.setupFinished.emit(True, self.tr["status_sync_done"])
                    else:
                        err_lines = (r2.stderr or r1.stderr or self.tr["status_sync_err"]).strip().splitlines()
                        self.setupFinished.emit(False, err_lines[-1] if err_lines else self.tr["status_sync_err"])
                except Exception as ex:
                    self.setupFinished.emit(False, str(ex))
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
            existing_path = Path(file_path) if (file_path and Path(file_path).exists()) else None
            fn_val = f"{first_name.strip()} {last_name.strip()}".strip() or org.strip() or phone1.strip()
            if existing_path:
                raw_lines = _unfold_vcard(existing_path.read_text(encoding="utf-8", errors="ignore"))
                kept_lines, old_tels, old_emails, old_adrs, has_uid = [], [], [], [], False
                old_n = ["", "", "", "", ""]
                for l in raw_lines:
                    if not l.strip() or l.upper() in ("BEGIN:VCARD", "END:VCARD"): continue
                    kb = l.split(":", 1)[0].split(";")[0].split(".", 1)[-1].upper()
                    if kb == "UID": has_uid = True; kept_lines.append(l)
                    elif kb == "N":
                        parts = l.split(":", 1)[1].split(";")
                        old_n = (parts + [""] * 5)[:5]
                    elif kb in ("FN", "ORG", "TITLE", "NOTE", "PRODID", "REV"): continue
                    elif kb == "TEL": old_tels.append(l)
                    elif kb == "EMAIL": old_emails.append(l)
                    elif kb == "ADR": old_adrs.append(l)
                    else: kept_lines.append(l)
                new_lines = ["BEGIN:VCARD"]
                if not any(x.upper().startswith("VERSION:") for x in kept_lines): new_lines.append("VERSION:3.0")
                if not has_uid: new_lines.append(f"UID:{existing_path.stem.upper()}")
                new_lines.extend(kept_lines)
                new_lines += [f"N:{last_name.strip()};{first_name.strip()};{old_n[2]};{old_n[3]};{old_n[4]}", f"FN:{fn_val}"]
                if org.strip(): new_lines.append(f"ORG:{org.strip()};")
                if title.strip(): new_lines.append(f"TITLE:{title.strip()}")
                if phone1.strip():
                    p1 = old_tels[0].split(":", 1)[0] if old_tels else "TEL;TYPE=CELL,VOICE,pref"
                    new_lines.append(f"{p1}:{phone1.strip()}")
                if phone2.strip():
                    p2 = old_tels[1].split(":", 1)[0] if len(old_tels) > 1 else "TEL;TYPE=WORK,VOICE"
                    new_lines.append(f"{p2}:{phone2.strip()}")
                new_lines.extend(old_tels[2:])
                if email.strip():
                    ep = old_emails[0].split(":", 1)[0] if old_emails else "EMAIL;TYPE=INTERNET,pref"
                    new_lines.append(f"{ep}:{email.strip()}")
                new_lines.extend(old_emails[1:])
                if street.strip() or city.strip() or old_adrs:
                    if old_adrs:
                        apref, aval = old_adrs[0].split(":", 1)
                        ap = (aval.split(";") + [""] * 7)[:7]
                        ap[2], ap[3] = street.strip(), city.strip()
                        if any(x.strip() for x in ap): new_lines.append(f"{apref}:{';'.join(ap)}")
                        new_lines.extend(old_adrs[1:])
                    else:
                        new_lines.append(f"ADR;TYPE=HOME,pref:;;{street.strip()};{city.strip()};;;")
                if note.strip(): new_lines.append("NOTE:" + note.strip().replace("\n", "\\n"))
                new_lines.append(f"REV:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}")
                new_lines.append("END:VCARD")
                out = existing_path
            else:
                uid = str(uuid.uuid4()).upper()
                new_lines = ["BEGIN:VCARD", "VERSION:3.0", "PRODID:-//KCardCal//KDE Plasma 6//EN", f"UID:{uid}", f"N:{last_name.strip()};{first_name.strip()};;;", f"FN:{fn_val}"]
                if org.strip(): new_lines.append(f"ORG:{org.strip()};")
                if title.strip(): new_lines.append(f"TITLE:{title.strip()}")
                if phone1.strip(): new_lines.append(f"TEL;TYPE=CELL,VOICE,pref:{phone1.strip()}")
                if phone2.strip(): new_lines.append(f"TEL;TYPE=WORK,VOICE:{phone2.strip()}")
                if email.strip(): new_lines.append(f"EMAIL;TYPE=INTERNET,pref:{email.strip()}")
                if street.strip() or city.strip(): new_lines.append(f"ADR;TYPE=HOME,pref:;;{street.strip()};{city.strip()};;;")
                if note.strip(): new_lines.append("NOTE:" + note.strip().replace("\n", "\\n"))
                new_lines.append(f"REV:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}")
                new_lines.append("END:VCARD")
                out = card_dir / f"{uid}.vcf"
            _atomic_write_bytes(out, ("\r\n".join([_fold_vcard_line(l) for l in new_lines]) + "\r\n").encode("utf-8"))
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
                _backup_file(p)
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

    @Slot(str, str)
    def setCalendarColor(self, cal_id, hex_color):
        norm = normalize_color(hex_color)
        if not cal_id or not norm:
            return
        cal_dir = self._calendars_dir / cal_id
        if cal_dir.is_dir():
            try:
                (cal_dir / "color").write_text(norm + "\n", encoding="utf-8")
            except Exception:
                pass
        self._cfg.setdefault("calendar_colors", {})[cal_id.lower()] = norm
        save_config(self._cfg)
        self.reload_events()
        self.statusMessage.emit(self.tr["status_cal_color_saved"])

    def _resolve_event_color(self, raw_ics_color, summary, cal_default_color):
        explicit = normalize_color(raw_ics_color)
        if explicit:
            return explicit, explicit
        sum_low = summary.lower()
        kw_rules = self._cfg.get("event_keyword_colors", {})
        for kw, col in kw_rules.items():
            if kw.strip() and kw.lower() in sum_low:
                norm_kw = normalize_color(col)
                if norm_kw:
                    return norm_kw, ""
        return cal_default_color, ""

    @Slot()
    def reload_events(self):
        meta_map, meta_list = dict(), list()
        custom_cols = self._cfg.get("calendar_colors", {})
        for d in sorted(self._calendars_dir.iterdir()):
            if not d.is_dir(): continue
            dn, col = d / "displayname", d / "color"
            name = dn.read_text(encoding="utf-8").strip() if dn.exists() else d.name
            if not any(d.glob("*.ics")) and any(x in name.lower() for x in ("reminder", "seznam", "úkol", "task")):
                continue
            nl = name.lower()
            id_low = d.name.lower()

            file_color = normalize_color(col.read_text(encoding="utf-8").strip()) if col.exists() else ""
            if id_low in custom_cols and normalize_color(custom_cols[id_low]):
                color = normalize_color(custom_cols[id_low])
            elif file_color:
                color = file_color
            else:
                matched = next((normalize_color(v) for k, v in custom_cols.items() if k.lower() in nl and normalize_color(v)), "")
                color = matched if matched else color_for_str(name)

            info = {"id": d.name, "name": name, "color": color}
            meta_map[d.name] = info
            meta_list.append(info)
        self._calendars_meta = meta_list
        self.calendarsMetaChanged.emit()

        from datetime import timezone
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
                c_info = meta_map.get(cal_id, {"name": cal_id, "color": "#2980b9"})
                in_ev, flds, ex_dates = False, {}, set()
                for line in raw.splitlines():
                    if line == "BEGIN:VEVENT":
                        in_ev, flds, ex_dates = True, {}, set()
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

                        summary_txt = _unesc(flds.get("SUMMARY", self.tr["untitled_event"]))
                        ev_color, explicit_tag = self._resolve_event_color(flds.get("COLOR", ""), summary_txt, c_info["color"])

                        for occ in occs:
                            occ_end = occ + delta
                            if all_day:
                                d_iso, s_hm, e_hm, s_h, dur_h = occ.strftime("%Y-%m-%d"), "00:00", "23:59", 0.0, 1.0
                            else:
                                d_iso, s_hm, e_hm = occ.strftime("%Y-%m-%d"), occ.strftime("%H:%M"), occ_end.strftime("%H:%M")
                                s_h = occ.hour + occ.minute / 60.0
                                dur_h = max(0.5, delta.total_seconds() / 3600.0)
                            ev_list.append({
                                "file": str(ics_path), "uid": flds.get("UID", Path(ics_path).stem),
                                "calId": cal_id,
                                "calName": c_info["name"],
                                "color": ev_color,
                                "explicitColor": explicit_tag,
                                "summary": summary_txt,
                                "dateIso": d_iso,
                                "startHm": s_hm,
                                "endHm": e_hm,
                                "startHour": s_h,
                                "durationH": dur_h,
                                "allDay": all_day,
                                "description": _unesc(flds.get("DESCRIPTION", "")),
                                "location": _unesc(flds.get("LOCATION", ""))
                            })
                    elif in_ev and ":" in line:
                        k, v = line.split(":", 1)
                        k0 = k.split(";", 1)[0].upper()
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

    @Slot(str, str, str, str, str, str, str, str, str)
    def saveEvent(self, file_path, cal_id, summary, date_str, time_str, duration_mins, location, desc, event_color):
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

            existing_path = Path(file_path) if (file_path and Path(file_path).exists()) else None
            cal, event = None, None
            if existing_path:
                try:
                    cal = Calendar.from_ical(existing_path.read_bytes())
                    event = next((c for c in cal.walk("VEVENT")), None)
                except Exception:
                    cal = None
            if cal is None or event is None:
                cal = Calendar()
                cal.add("prodid", "-//KCardCal//KDE Plasma 6//EN")
                cal.add("version", "2.0")
                event = Event()
                uid = Path(file_path).stem if file_path else str(uuid.uuid4())
                event.add("uid", uid)
                cal.add_component(event)
            else:
                uid = str(event.get("uid", existing_path.stem))

            old_dtstart = event.get("dtstart")
            was_all_day = old_dtstart is not None and not isinstance(old_dtstart.dt, datetime)
            if "rrule" in event and old_dtstart is not None:
                orig_dt = old_dtstart.dt
                if isinstance(orig_dt, datetime):
                    dt_start = orig_dt.replace(hour=t_only.hour, minute=t_only.minute)
                    dt_end = dt_start + timedelta(minutes=int(duration_mins or 60))
                else:
                    d_only = datetime.combine(orig_dt, datetime.min.time())
            for prop in ("summary", "dtstart", "dtend", "dtstamp", "location", "description", "color"):
                if prop in event: del event[prop]

            event.add("summary", summary)
            if was_all_day and t_only.hour == 0 and t_only.minute == 0:
                days = max(1, round(int(duration_mins or 1440) / 1440))
                event.add("dtstart", d_only.date())
                event.add("dtend", d_only.date() + timedelta(days=days))
            else:
                event.add("dtstart", dt_start)
                event.add("dtend", dt_end)
            event.add("dtstamp", datetime.now(timezone.utc))
            if location.strip(): event.add("location", location.strip())
            if desc.strip(): event.add("description", desc.strip())
            norm_ev_col = normalize_color(event_color)
            if norm_ev_col: event.add("color", norm_ev_col)

            out_file = existing_path if (existing_path and existing_path.parent == target_dir) else (target_dir / f"{uid}.ics")
            _atomic_write_bytes(out_file, cal.to_ical())
            if existing_path and existing_path != out_file and existing_path.exists():
                _backup_file(existing_path)
                existing_path.unlink()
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
                _backup_file(p)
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
        self.resize(560 if mode == "setup" else 980, 560 if mode == "setup" else 960)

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
        for code, label in [("cs", "Čeština"), ("en", "English")]:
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
    from urllib.parse import urlparse, parse_qs
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["contacts", "calendar", "setup"], default="contacts")
    p.add_argument("--date", default="")
    p.add_argument("--uid", default="")
    p.add_argument("uri", nargs="?", default="")
    args = p.parse_args()
    init_date, init_uid, forced_mode = args.date, args.uid, args.mode
    if args.uri.startswith("kcardcal://"):
        u = urlparse(args.uri)
        qs = parse_qs(u.query)
        forced_mode = "calendar"
        init_date = qs.get("date", [init_date])[0]
        init_uid = qs.get("uid", [init_uid])[0]
    cfg = load_config()
    mode = "setup" if (not VDIR_CONFIG.exists() and forced_mode != "setup") else forced_mode
    app = QApplication(sys.argv)
    app.setDesktopFileName(f"kcardcal-{mode}")
    app.setApplicationName(f"KCardCal ({mode.capitalize()})")
    win = MainWindow(mode, cfg)
    if mode == "calendar" and (init_date or init_uid):
        QTimer.singleShot(120, lambda: win.quick_widget.rootObject().openTarget(init_date, init_uid))
    win.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
