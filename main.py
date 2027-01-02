#!/usr/bin/env python3
import sys, os, re, uuid, json, shutil, hashlib, subprocess, argparse, threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
for _qp in ("/usr/lib64/qt6/qml", "/usr/lib/qt6/qml", "/usr/lib/x86_64-linux-gnu/qt6/qml", "/usr/lib/aarch64-linux-gnu/qt6/qml"):
    if os.path.isdir(_qp) and _qp not in os.environ.get("QML_IMPORT_PATH", ""):
        os.environ["QML_IMPORT_PATH"] = (os.environ.get("QML_IMPORT_PATH", "") + ":" + _qp).strip(":")

from PySide6.QtCore import QObject, Slot, Signal, Property, QUrl, QTimer, QProcess
from PySide6.QtGui import QAction, QIcon, QKeySequence, QGuiApplication
from PySide6.QtWidgets import QApplication, QMainWindow
from PySide6.QtQuickWidgets import QQuickWidget
from icalendar import Calendar, Event
from backend_parser import (
    parse_all_contacts, color_for_str, normalize_color,
    _unfold_vcard, _unescape_vcard_value, _split_unescaped,
)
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

def _sync_lock_file() -> Path:
    return Path.home() / ".local/share/vdirsyncer/sync.lock"

def _validate_json_bytes(data: bytes):
    json.loads(data.decode("utf-8"))

def _validate_color_bytes(data: bytes):
    text = data.decode("utf-8").strip()
    if not normalize_color(text):
        raise ValueError(f"Invalid color: {text!r}")

def load_config():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        _atomic_write_bytes(
            CONFIG_FILE,
            json.dumps(DEFAULT_CFG, indent=2, ensure_ascii=False).encode("utf-8"),
            validator=_validate_json_bytes,
        )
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
    payload = json.dumps(cfg, indent=2, ensure_ascii=False).encode("utf-8")
    _atomic_write_bytes(CONFIG_FILE, payload, validator=_validate_json_bytes)

def _backup_file(target_path: Path, required: bool = False) -> bool:
    if not target_path or not target_path.exists():
        return True
    try:
        day_dir = Path.home() / ".local/share/kcardcal/backups" / datetime.now().strftime("%Y-%m-%d")
        day_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%H%M%S_%f")
        shutil.copy2(target_path, day_dir / f"{target_path.stem}_{ts}{target_path.suffix}")
        return True
    except Exception:
        if required:
            raise
        return False

def _file_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def _safe_filename_stem(raw_uid: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (raw_uid or "").strip()).strip("._")
    if not cleaned or cleaned in (".", ".."):
        return str(uuid.uuid4())
    return cleaned[:120]

def _fsync_dir(dir_path: Path):
    dir_fd = os.open(str(dir_path), os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)

class FileConflictError(RuntimeError):
    pass

def _validate_ics_bytes(data: bytes):
    if not data or not data.strip():
        raise ValueError("Empty iCalendar data")
    parsed = Calendar.from_ical(data)
    vevents = list(parsed.walk("VEVENT"))
    if not vevents:
        raise ValueError("No VEVENT component found")
    for ev in vevents:
        if "dtstart" not in ev:
            raise ValueError("VEVENT is missing DTSTART")
        if "dtend" in ev and "duration" in ev:
            raise ValueError("VEVENT has both DTEND and DURATION")
        if "dtend" in ev:
            ds, de = ev["dtstart"].dt, ev["dtend"].dt
            if isinstance(ds, datetime) != isinstance(de, datetime):
                raise ValueError("DTSTART and DTEND type mismatch")
            if de < ds:
                raise ValueError("DTEND precedes DTSTART")

def _to_target_tz(dt_naive: datetime, target_tz):
    if target_tz is None:
        return dt_naive
    # astimezone() on naive datetime uses local offset for that exact date (handles DST)
    return dt_naive.astimezone().astimezone(target_tz)

def _escape_vcard_value(val: str) -> str:
    s = (val or "").replace("\r\n", "\n").replace("\r", "\n")
    return s.replace("\\", "\\\\").replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,")

def _sanitize_vcard_single(val: str) -> str:
    return re.sub(r"[\r\n]+", " ", (val or "").strip())

def _split_vcard_blocks(raw_text: str):
    lines = _unfold_vcard(raw_text)
    blocks = []
    cur_card, other_buf = None, []
    for l in lines:
        lu = l.strip().upper()
        if lu == "BEGIN:VCARD":
            if other_buf:
                non_empty = [x for x in other_buf if x.strip()]
                if non_empty:
                    blocks.append(("other", non_empty))
                other_buf = []
            cur_card = [l]
        elif lu == "END:VCARD" and cur_card is not None:
            cur_card.append(l)
            blocks.append(("card", cur_card))
            cur_card = None
        elif cur_card is not None:
            cur_card.append(l)
        else:
            other_buf.append(l)
    if cur_card is not None:
        raise ValueError("Unclosed BEGIN:VCARD block")
    if other_buf:
        non_empty = [x for x in other_buf if x.strip()]
        if non_empty:
            blocks.append(("other", non_empty))
    return blocks

def _validate_vcf_bytes(data: bytes):
    if not data or not data.strip():
        raise ValueError("Empty vCard data")
    text = data.decode("utf-8")
    raw_lines = text.replace("\r\n", "\n").split("\n")
    if any("\r" in l for l in raw_lines):
        raise ValueError("vCard contains raw carriage return")
    unfolded = _unfold_vcard(text)
    depth, card_count, line_in_card = 0, 0, 0
    for l in unfolded:
        if not l.strip():
            continue
        lu = l.strip().upper()
        if lu == "BEGIN:VCARD":
            if depth != 0:
                raise ValueError("Nested BEGIN:VCARD")
            depth = 1
            card_count += 1
            line_in_card = 0
            continue
        if lu == "END:VCARD":
            if depth != 1:
                raise ValueError("Unexpected END:VCARD")
            depth = 0
            continue
        if depth == 1:
            if line_in_card == 0 and not lu.startswith("VERSION:"):
                raise ValueError("VERSION must immediately follow BEGIN:VCARD")
            if ":" not in l:
                raise ValueError("Invalid vCard line without colon")
            line_in_card += 1
    if depth != 0:
        raise ValueError("Unclosed BEGIN:VCARD")
    if card_count == 0:
        raise ValueError("No VCARD block found")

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

def _atomic_write_bytes(
    target_path: Path,
    data: bytes,
    validator=None,
    expected_hash: str = "",
    expected_mtime_ns=None,
    require_existing: bool = False,
):
    exists_now = target_path.exists()
    if require_existing and not exists_now:
        raise FileConflictError("Target file no longer exists")
    if exists_now and (expected_hash or expected_mtime_ns is not None):
        st = target_path.stat()
        cur_hash = _file_sha256(target_path.read_bytes())
        if expected_hash and cur_hash != expected_hash:
            raise FileConflictError("Target file content changed on disk")
        if not expected_hash and expected_mtime_ns is not None and st.st_mtime_ns != expected_mtime_ns:
            raise FileConflictError("Target file mtime changed on disk")

    if validator is not None:
        validator(data)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(target_path.suffix + f".{uuid.uuid4().hex}.tmp")
    try:
        with open(tmp_path, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if validator is not None:
            validator(tmp_path.read_bytes())
        if exists_now:
            _backup_file(target_path, required=True)
        os.replace(tmp_path, target_path)
        _fsync_dir(target_path.parent)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise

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
        self._sync_proc = None
        self._sync_pending = False
        self._sync_retries = 0
        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.setInterval(800)
        self._sync_timer.timeout.connect(self._start_sync_process)
        self._sync_retry_timer = QTimer(self)
        self._sync_retry_timer.setSingleShot(True)
        self._sync_retry_timer.setInterval(2500)
        self._sync_retry_timer.timeout.connect(self._start_sync_process)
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

    def _reload_active_mode(self):
        if self._mode == "contacts":
            self.reload_contacts()
        elif self._mode == "calendar":
            self.reload_events()

    @Slot()
    def triggerSync(self):
        # Coalesce rapid edits into one sync; queue a follow-up if one is already running
        self._sync_pending = True
        if self._sync_proc is not None and self._sync_proc.state() != QProcess.NotRunning:
            return
        self._sync_retry_timer.stop()
        self._sync_timer.start()

    def _start_sync_process(self):
        if self._sync_proc is not None and self._sync_proc.state() != QProcess.NotRunning:
            self._sync_pending = True
            return
        self._sync_pending = False
        lock_file = _sync_lock_file()
        lock_file.parent.mkdir(parents=True, exist_ok=True)
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.finished.connect(self._on_sync_finished)
        proc.errorOccurred.connect(self._on_sync_error)
        self._sync_proc = proc
        self.statusMessage.emit(self.tr["status_syncing"])
        flock_bin = shutil.which("flock") or "/usr/bin/flock"
        vdir_bin = shutil.which("vdirsyncer") or "/usr/bin/vdirsyncer"
        if os.path.exists(flock_bin):
            # Exit 75 means another vdirsyncer instance (e.g. systemd timer) holds the lock
            proc.start(flock_bin, ["-n", "-E", "75", str(lock_file), vdir_bin, "sync"])
        else:
            proc.start(vdir_bin, ["sync"])

    def _on_sync_error(self, _err):
        proc = self._sync_proc
        if proc is not None and proc.state() == QProcess.NotRunning:
            self._sync_proc = None
            proc.deleteLater()
            self.statusMessage.emit(self.tr["status_sync_err"])

    def _on_sync_finished(self, exit_code, exit_status):
        proc = self._sync_proc
        self._sync_proc = None
        if proc is not None:
            proc.deleteLater()
        if exit_code == 75:
            self.statusMessage.emit(self.tr["status_sync_busy"])
            if self._sync_retries < 3:
                self._sync_retries += 1
                self._sync_retry_timer.start()
            return
        self._sync_retries = 0
        self._reload_active_mode()
        if exit_status == QProcess.NormalExit and exit_code == 0:
            self.statusMessage.emit(self.tr["status_sync_done"])
        else:
            self.statusMessage.emit(self.tr["status_sync_err"])
        if self._sync_pending:
            self._sync_timer.start()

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

            lock_file = _sync_lock_file()
            lock_file.parent.mkdir(parents=True, exist_ok=True)
            if provider == "google":
                cid = email.strip()
                csec = secret_or_pass.strip()
                tok_file = vdir_data / "google_token"
                cfg_txt = (
                    f'[general]\nstatus_path = "{vdir_data}/status/"\n\n'
                    f'[pair sync_contacts]\na = "contacts_local"\nb = "contacts_remote"\n'
                    f'collections = ["from a", "from b"]\nconflict_resolution = "a wins"\n'
                    f'metadata = ["displayname"]\n\n'
                    f'[storage contacts_local]\ntype = "filesystem"\npath = "{self._contacts_dir}/"\nfileext = ".vcf"\n\n'
                    f'[storage contacts_remote]\ntype = "google_contacts"\ntoken_file = "{tok_file}"\n'
                    f'client_id = "{cid}"\nclient_secret = "{csec}"\n\n'
                    f'[pair sync_calendars]\na = "calendars_local"\nb = "calendars_remote"\n'
                    f'collections = ["from a", "from b"]\nconflict_resolution = "a wins"\n'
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
                    f'collections = ["from a", "from b"]\nconflict_resolution = "a wins"\n'
                    f'metadata = ["displayname"]\n\n'
                    f'[storage contacts_local]\ntype = "filesystem"\npath = "{self._contacts_dir}/"\nfileext = ".vcf"\n\n'
                    f'[storage contacts_remote]\ntype = "carddav"\nurl = "{card_url}"\n'
                    f'username = "{email.strip()}"\npassword.fetch = ["command", "cat", "{pw_file}"]\n\n'
                    f'[pair sync_calendars]\na = "calendars_local"\nb = "calendars_remote"\n'
                    f'collections = ["from a", "from b"]\nconflict_resolution = "a wins"\n'
                    f'metadata = ["color", "displayname"]\n\n'
                    f'[storage calendars_local]\ntype = "filesystem"\npath = "{self._calendars_dir}/"\nfileext = ".ics"\n\n'
                    f'[storage calendars_remote]\ntype = "caldav"\nurl = "{cal_url}"\n'
                    f'username = "{email.strip()}"\npassword.fetch = ["command", "cat", "{pw_file}"]\n'
                )

            VDIR_CONFIG.write_text(cfg_txt, encoding="utf-8")
            sd = Path.home() / ".config/systemd/user"
            sd.mkdir(parents=True, exist_ok=True)
            (sd / "vdirsyncer.service").write_text(
                f"[Unit]\nDescription=Sync CardDAV/CalDAV\n\n[Service]\nType=oneshot\n"
                f"SuccessExitStatus=75\n"
                f"ExecStart=/usr/bin/flock -n -E 75 {lock_file} /usr/bin/vdirsyncer sync\n",
                encoding="utf-8",
            )
            (sd / "vdirsyncer.timer").write_text("[Unit]\nDescription=Run vdirsyncer every 5m\n\n[Timer]\nOnBootSec=1m\nOnUnitActiveSec=5m\nAccuracySec=1m\n\n[Install]\nWantedBy=timers.target\n")

            def _worker():
                try:
                    subprocess.run(["sh", "-c", "systemctl --user daemon-reload && systemctl --user enable --now vdirsyncer.timer"], timeout=10)
                    disc_timeout = 180 if provider == "google" else 60
                    r1 = subprocess.run(["sh", "-c", "yes | vdirsyncer discover"], capture_output=True, text=True, timeout=disc_timeout)
                    r2 = subprocess.run(["flock", "-w", "60", str(lock_file), "vdirsyncer", "sync"], capture_output=True, text=True, timeout=180)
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

    @Slot(str, str, str, str, str, str, str, str, str, str, str, str, str, int, result=bool)
    def saveContact(
        self, file_path, first_name, last_name, org, title, phone1, phone2,
        email, street, city, note, expected_uid="", expected_hash="", adr_index=-1
    ):
        try:
            card_dir = self._contacts_dir / "card" if (self._contacts_dir / "card").is_dir() else self._contacts_dir
            is_edit = bool(file_path and file_path.strip())
            existing_path = Path(file_path) if is_edit else None
            if is_edit and not existing_path.exists():
                raise FileConflictError(self.tr["status_conflict_err"])

            fn_val = (
                f"{first_name.strip()} {last_name.strip()}".strip()
                or org.strip()
                or phone1.strip()
                or phone2.strip()
                or email.strip()
            )
            now_rev = f"REV:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"

            disk_hash = ""
            if is_edit:
                raw_bytes = existing_path.read_bytes()
                disk_hash = _file_sha256(raw_bytes)
                if expected_hash and disk_hash != expected_hash:
                    raise FileConflictError(self.tr["status_conflict_err"])
                try:
                    raw_text = raw_bytes.decode("utf-8")
                except UnicodeDecodeError:
                    self.statusMessage.emit(self.tr["status_vcf_utf8_err"])
                    return False

                blocks = _split_vcard_blocks(raw_text)
                uid_target = (expected_uid or "").strip().upper()

                def _card_uid(card_lines):
                    for cl in card_lines:
                        if ":" not in cl:
                            continue
                        kf, rv = cl.split(":", 1)
                        kb = kf.split(";")[0].split(".", 1)[-1].upper()
                        if kb == "UID":
                            return _unescape_vcard_value(rv).strip().upper()
                    return ""

                def _is_group_card(card_lines):
                    return any("X-ADDRESSBOOKSERVER-KIND:GROUP" in cl.upper() for cl in card_lines)

                card_indices = [i for i, (kind, _) in enumerate(blocks) if kind == "card" and not _is_group_card(blocks[i][1])]
                target_idx = None
                if uid_target:
                    for idx in card_indices:
                        if _card_uid(blocks[idx][1]) == uid_target:
                            target_idx = idx
                            break
                elif len(card_indices) == 1:
                    target_idx = card_indices[0]

                if target_idx is None:
                    self.statusMessage.emit(self.tr["status_contact_not_found"])
                    return False

                raw_lines = blocks[target_idx][1]
                version_line = "VERSION:3.0"
                has_uid = False
                kept_lines, old_tels, old_emails, old_adrs = [], [], [], []
                old_n_pref, old_n_parts = "N", ["", "", "", "", ""]
                old_fn_pref, old_title_pref, old_note_pref = "FN", "TITLE", "NOTE"
                old_org_line, old_org_pref, old_org_joined = "", "ORG", ""

                for l in raw_lines:
                    lu = l.strip().upper()
                    if not l.strip() or lu in ("BEGIN:VCARD", "END:VCARD"):
                        continue
                    if ":" not in l:
                        raise ValueError("Invalid vCard line without colon")
                    kf, rv = l.split(":", 1)
                    kb = kf.split(";")[0].split(".", 1)[-1].upper()
                    if kb == "VERSION":
                        version_line = f"VERSION:{_sanitize_vcard_single(rv)}"
                    elif kb == "UID":
                        has_uid = True
                        kept_lines.append(l)
                    elif kb == "N":
                        old_n_pref = kf
                        parts = _split_unescaped(rv, ";")
                        old_n_parts = parts + [""] * max(0, 5 - len(parts))
                    elif kb == "FN":
                        old_fn_pref = kf
                    elif kb == "ORG":
                        old_org_line = l
                        old_org_pref = kf
                        org_parts = [_unescape_vcard_value(x).strip() for x in _split_unescaped(rv, ";")]
                        old_org_joined = " ".join(x for x in org_parts if x)
                    elif kb == "TITLE":
                        old_title_pref = kf
                    elif kb == "NOTE":
                        old_note_pref = kf
                    elif kb in ("PRODID", "REV"):
                        continue
                    elif kb == "TEL":
                        old_tels.append((kf, rv))
                    elif kb == "EMAIL":
                        old_emails.append((kf, rv))
                    elif kb == "ADR":
                        old_adrs.append((kf, rv))
                    else:
                        kept_lines.append(l)

                new_card = ["BEGIN:VCARD", version_line]
                if not has_uid:
                    new_card.append(f"UID:{_sanitize_vcard_single(existing_path.stem.upper())}")
                new_card.extend(kept_lines)

                n_tail = old_n_parts[2:]
                n_out = [_escape_vcard_value(last_name.strip()), _escape_vcard_value(first_name.strip())] + n_tail
                new_card.append(f"{old_n_pref}:{';'.join(n_out)}")
                new_card.append(f"{old_fn_pref}:{_escape_vcard_value(fn_val)}")

                # Preserve original ORG subunits/parameters when joined text was not edited
                if org.strip():
                    if old_org_line and org.strip() == old_org_joined:
                        new_card.append(old_org_line)
                    else:
                        new_card.append(f"{old_org_pref}:{_escape_vcard_value(org.strip())};")

                if title.strip():
                    new_card.append(f"{old_title_pref}:{_escape_vcard_value(title.strip())}")

                # Keep TEL/EMAIL slots bound to their original indices so TYPE and itemN. stay intact
                def _emit_indexed(old_items, edits, defaults):
                    out = []
                    for i, new_val in enumerate(edits):
                        nv = new_val.strip()
                        if not nv:
                            continue
                        if i < len(old_items):
                            pref, orig_rv = old_items[i]
                            if _unescape_vcard_value(orig_rv).strip() == nv:
                                out.append(f"{pref}:{orig_rv}")
                            else:
                                out.append(f"{pref}:{_sanitize_vcard_single(nv)}")
                        else:
                            out.append(f"{defaults[i]}:{_sanitize_vcard_single(nv)}")
                    if len(old_items) > len(edits):
                        for pref, orig_rv in old_items[len(edits):]:
                            out.append(f"{pref}:{orig_rv}")
                    return out

                new_card.extend(_emit_indexed(old_tels, [phone1, phone2], ["TEL;TYPE=CELL,VOICE,pref", "TEL;TYPE=WORK,VOICE"]))
                new_card.extend(_emit_indexed(old_emails, [email], ["EMAIL;TYPE=INTERNET,pref"]))

                st_val, ci_val = street.strip(), city.strip()
                if 0 <= adr_index < len(old_adrs):
                    for i, (apref, aval) in enumerate(old_adrs):
                        if i != adr_index:
                            new_card.append(f"{apref}:{aval}")
                            continue
                        ap = _split_unescaped(aval, ";")
                        if len(ap) < 7:
                            ap.extend([""] * (7 - len(ap)))
                        if _unescape_vcard_value(ap[2]).strip() != st_val:
                            ap[2] = _escape_vcard_value(st_val)
                        if _unescape_vcard_value(ap[3]).strip() != ci_val:
                            ap[3] = _escape_vcard_value(ci_val)
                        if any(_unescape_vcard_value(x).strip() for x in ap):
                            new_card.append(f"{apref}:{';'.join(ap)}")
                else:
                    for apref, aval in old_adrs:
                        new_card.append(f"{apref}:{aval}")
                    if st_val or ci_val:
                        new_card.append(f"ADR;TYPE=HOME,pref:;;{_escape_vcard_value(st_val)};{_escape_vcard_value(ci_val)};;;")

                if note.strip():
                    new_card.append(f"{old_note_pref}:{_escape_vcard_value(note.strip())}")
                new_card.append(now_rev)
                new_card.append("END:VCARD")

                blocks[target_idx] = ("card", new_card)
                out_lines = []
                for _, blk_lines in blocks:
                    out_lines.extend(blk_lines)
                out = existing_path
                write_expected_hash = disk_hash
                require_existing = True
            else:
                uid = str(uuid.uuid4()).upper()
                out_lines = [
                    "BEGIN:VCARD",
                    "VERSION:3.0",
                    "PRODID:-//KCardCal//KDE Plasma 6//EN",
                    f"UID:{uid}",
                    f"N:{_escape_vcard_value(last_name.strip())};{_escape_vcard_value(first_name.strip())};;;",
                    f"FN:{_escape_vcard_value(fn_val)}",
                ]
                if org.strip():
                    out_lines.append(f"ORG:{_escape_vcard_value(org.strip())};")
                if title.strip():
                    out_lines.append(f"TITLE:{_escape_vcard_value(title.strip())}")
                if phone1.strip():
                    out_lines.append(f"TEL;TYPE=CELL,VOICE,pref:{_sanitize_vcard_single(phone1)}")
                if phone2.strip():
                    out_lines.append(f"TEL;TYPE=WORK,VOICE:{_sanitize_vcard_single(phone2)}")
                if email.strip():
                    out_lines.append(f"EMAIL;TYPE=INTERNET,pref:{_sanitize_vcard_single(email)}")
                if street.strip() or city.strip():
                    out_lines.append(f"ADR;TYPE=HOME,pref:;;{_escape_vcard_value(street.strip())};{_escape_vcard_value(city.strip())};;;")
                if note.strip():
                    out_lines.append(f"NOTE:{_escape_vcard_value(note.strip())}")
                out_lines.append(now_rev)
                out_lines.append("END:VCARD")
                out = card_dir / f"{uid}.vcf"
                write_expected_hash = ""
                require_existing = False

            payload = ("\r\n".join(_fold_vcard_line(l) for l in out_lines) + "\r\n").encode("utf-8")
            _atomic_write_bytes(
                out,
                payload,
                validator=_validate_vcf_bytes,
                expected_hash=write_expected_hash,
                require_existing=require_existing,
            )
            self.reload_contacts()
            self.triggerSync()
            self.statusMessage.emit(self.tr["status_contact_saved"])
            return True
        except FileConflictError:
            self.statusMessage.emit(self.tr["status_conflict_err"])
            return False
        except OSError as e:
            self.statusMessage.emit(self.tr["status_backup_err"] if "backup" in str(e).lower() else self.tr["status_save_err"].format(err=e))
            return False
        except Exception as e:
            self.statusMessage.emit(self.tr["status_save_err"].format(err=e))
            return False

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
        if not cal_id or not norm or "/" in cal_id or "\\" in cal_id or cal_id in (".", ".."):
            return
        cal_root = self._calendars_dir.resolve()
        cal_dir = (self._calendars_dir / cal_id).resolve()
        if cal_dir.parent == cal_root and cal_dir.is_dir():
            try:
                _atomic_write_bytes(cal_dir / "color", (norm + "\n").encode("utf-8"), validator=_validate_color_bytes)
            except Exception as e:
                self.statusMessage.emit(self.tr["status_save_err"].format(err=e))
                return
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

        from dateutil.rrule import rrulestr
        now_y = datetime.now().year
        win_start, win_end = datetime(now_y - 1, 1, 1), datetime(now_y + 1, 12, 31, 23, 59, 59)

        def _rec_id_key(prop):
            if prop is None:
                return ""
            return prop.to_ical().decode("utf-8", errors="replace").strip()

        def _to_local_naive(val):
            if isinstance(val, datetime):
                if val.tzinfo is not None:
                    return val.astimezone().replace(tzinfo=None), False
                return val, False
            return datetime.combine(val, datetime.min.time()), True

        ev_list = list()
        for ics_path in self._calendars_dir.rglob("*.ics"):
            try:
                raw_bytes = ics_path.read_bytes()
                file_hash = _file_sha256(raw_bytes)
                file_mtime_ns = str(ics_path.stat().st_mtime_ns)
                cal = Calendar.from_ical(raw_bytes)
            except Exception:
                continue

            cal_id = ics_path.parent.name
            c_info = meta_map.get(cal_id, {"name": cal_id, "color": "#2980b9"})
            vevents = list(cal.walk("VEVENT"))

            # Track RECURRENCE-ID overrides per UID so master RRULE doesn't duplicate them
            overrides_by_uid = {}
            for ev in vevents:
                rid = ev.get("recurrence-id")
                if rid is not None:
                    ev_uid = str(ev.get("uid", ics_path.stem))
                    rid_dt, rid_all_day = _to_local_naive(rid.dt)
                    overrides_by_uid.setdefault(ev_uid, set()).add(rid_dt.date() if rid_all_day else rid_dt)

            for ev in vevents:
                try:
                    dtstart_prop = ev.get("dtstart")
                    if dtstart_prop is None:
                        continue
                    base_dt, all_day = _to_local_naive(dtstart_prop.dt)
                    if "dtend" in ev:
                        end_dt, _ = _to_local_naive(ev["dtend"].dt)
                        delta = end_dt - base_dt
                    elif "duration" in ev:
                        dur_val = ev["duration"].dt
                        delta = dur_val if isinstance(dur_val, timedelta) else timedelta(days=1 if all_day else 0)
                    else:
                        delta = timedelta(days=1) if all_day else timedelta(0)

                    if all_day:
                        delta_mins = max(1440, int(round(delta.total_seconds() / 60.0)))
                    else:
                        delta_mins = max(1, int(round(delta.total_seconds() / 60.0)))

                    ev_uid = str(ev.get("uid", ics_path.stem))
                    rec_id_str = _rec_id_key(ev.get("recurrence-id"))
                    has_rrule = "rrule" in ev

                    ex_dates = set()
                    exdate_raw = ev.get("exdate")
                    if exdate_raw is not None:
                        ex_list = exdate_raw if isinstance(exdate_raw, list) else [exdate_raw]
                        for ex_item in ex_list:
                            for ex_val in getattr(ex_item, "dts", []):
                                ex_dt, _ = _to_local_naive(ex_val.dt)
                                ex_dates.add(ex_dt.date())

                    occs = [base_dt]
                    if has_rrule and not rec_id_str:
                        try:
                            rrule_str = ev["rrule"].to_ical().decode("utf-8")
                            rule = rrulestr(rrule_str, dtstart=base_dt, ignoretz=True)
                            uid_overrides = overrides_by_uid.get(ev_uid, set())
                            occs = [
                                o for o in rule.between(win_start, win_end, inc=True)
                                if o.date() not in ex_dates and (o.date() if all_day else o) not in uid_overrides
                            ]
                        except Exception:
                            occs = [base_dt]

                    summary_txt = str(ev.get("summary", self.tr["untitled_event"]))
                    desc_txt = str(ev.get("description", ""))
                    loc_txt = str(ev.get("location", ""))
                    raw_color = str(ev.get("color", ""))
                    ev_color, explicit_tag = self._resolve_event_color(raw_color, summary_txt, c_info["color"])

                    for occ in occs:
                        occ_end = occ + delta
                        if all_day:
                            d_iso, s_hm, e_hm, s_h, dur_h = occ.strftime("%Y-%m-%d"), "00:00", "23:59", 0.0, 1.0
                        else:
                            d_iso, s_hm, e_hm = occ.strftime("%Y-%m-%d"), occ.strftime("%H:%M"), occ_end.strftime("%H:%M")
                            s_h = occ.hour + occ.minute / 60.0
                            dur_h = max(0.5, delta.total_seconds() / 3600.0)
                        ev_list.append({
                            "file": str(ics_path),
                            "uid": ev_uid,
                            "recurrenceId": rec_id_str,
                            "hasRrule": has_rrule,
                            "fileHash": file_hash,
                            "fileMtimeNs": file_mtime_ns,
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
                            "durationMins": delta_mins,
                            "allDay": all_day,
                            "description": desc_txt,
                            "location": loc_txt
                        })
                except Exception:
                    continue
        ev_list.sort(key=lambda x: (x["dateIso"], x["startHm"]))
        self._events = ev_list
        self.eventsChanged.emit()

    @Slot(str, str, str, str, str, str, str, str, str, str, str, str, result=bool)
    def saveEvent(
        self, file_path, cal_id, summary, date_str, time_str, duration_mins,
        location, desc, event_color, recurrence_id="", expected_uid="", expected_hash=""
    ):
        try:
            cal_root = self._calendars_dir.resolve()
            if not cal_id or "/" in cal_id or "\\" in cal_id or cal_id in (".", ".."):
                raise ValueError(self.tr["status_invalid_cal"])
            target_dir = (self._calendars_dir / cal_id).resolve()
            if target_dir.parent != cal_root or not target_dir.is_dir():
                raise ValueError(self.tr["status_invalid_cal"])

            ds = date_str.strip()
            d_only = None
            for fmt in ("%d. %m. %Y", "%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d"):
                try:
                    d_only = datetime.strptime(ds, fmt)
                    break
                except ValueError:
                    pass
            if d_only is None:
                raise ValueError(self.tr["status_invalid_date"].format(date=ds))
            t_only = datetime.strptime(time_str.strip(), "%H:%M")

            try:
                dur_m = int(str(duration_mins).strip())
            except Exception:
                raise ValueError(self.tr["status_invalid_duration"])
            if dur_m <= 0:
                raise ValueError(self.tr["status_invalid_duration"])

            dt_start_naive = d_only.replace(hour=t_only.hour, minute=t_only.minute)
            dt_end_naive = dt_start_naive + timedelta(minutes=dur_m)

            is_edit = bool(file_path and file_path.strip())
            existing_path = Path(file_path) if is_edit else None
            if is_edit and not existing_path.exists():
                raise FileConflictError(self.tr["status_conflict_err"])

            disk_hash = ""
            if is_edit:
                raw_bytes = existing_path.read_bytes()
                disk_hash = _file_sha256(raw_bytes)
                if expected_hash and disk_hash != expected_hash:
                    raise FileConflictError(self.tr["status_conflict_err"])
                try:
                    cal = Calendar.from_ical(raw_bytes)
                except Exception as parse_err:
                    self.statusMessage.emit(self.tr["status_parse_err"].format(err=parse_err))
                    return False

                vevents = list(cal.walk("VEVENT"))
                rec_id_target = (recurrence_id or "").strip()
                uid_target = (expected_uid or "").strip()

                def _rid_str(ev):
                    p = ev.get("recurrence-id")
                    return p.to_ical().decode("utf-8", errors="replace").strip() if p is not None else ""

                event = None
                if rec_id_target:
                    for ev in vevents:
                        if _rid_str(ev) == rec_id_target and (not uid_target or str(ev.get("uid", "")) == uid_target):
                            event = ev
                            break
                else:
                    candidates = [
                        ev for ev in vevents
                        if not _rid_str(ev) and (not uid_target or str(ev.get("uid", "")) == uid_target)
                    ]
                    if len(candidates) == 1:
                        event = candidates[0]
                    elif not candidates and len(vevents) == 1 and not uid_target:
                        event = vevents[0]

                if event is None:
                    self.statusMessage.emit(self.tr["status_event_not_found"])
                    return False
                uid = str(event.get("uid", existing_path.stem))
            else:
                cal = Calendar()
                cal.add("prodid", "-//KCardCal//KDE Plasma 6//EN")
                cal.add("version", "2.0")
                event = Event()
                uid = str(uuid.uuid4())
                event.add("uid", uid)
                cal.add_component(event)

            old_dtstart = event.get("dtstart")
            was_all_day = old_dtstart is not None and not isinstance(old_dtstart.dt, datetime)
            orig_tz = old_dtstart.dt.tzinfo if (old_dtstart is not None and isinstance(old_dtstart.dt, datetime)) else None
            orig_tzid = old_dtstart.params.get("TZID") if (old_dtstart is not None and hasattr(old_dtstart, "params")) else None

            if "rrule" in event and old_dtstart is not None:
                orig_dt = old_dtstart.dt
                if isinstance(orig_dt, datetime):
                    local_orig = orig_dt.astimezone().replace(tzinfo=None) if orig_dt.tzinfo is not None else orig_dt
                    dt_start_naive = local_orig.replace(hour=t_only.hour, minute=t_only.minute)
                    dt_end_naive = dt_start_naive + timedelta(minutes=dur_m)
                else:
                    d_only = datetime.combine(orig_dt, datetime.min.time())

            for prop in ("summary", "dtstart", "dtend", "duration", "dtstamp", "location", "description", "color"):
                if prop in event:
                    del event[prop]

            event.add("summary", summary)
            if was_all_day and t_only.hour == 0 and t_only.minute == 0:
                days = max(1, round(dur_m / 1440))
                event.add("dtstart", d_only.date())
                event.add("dtend", d_only.date() + timedelta(days=days))
            else:
                dt_start_out = _to_target_tz(dt_start_naive, orig_tz)
                dt_end_out = _to_target_tz(dt_end_naive, orig_tz)
                event.add("dtstart", dt_start_out)
                event.add("dtend", dt_end_out)
                if orig_tzid and orig_tz != timezone.utc:
                    if "TZID" not in event["dtstart"].params:
                        event["dtstart"].params["TZID"] = orig_tzid
                    if "TZID" not in event["dtend"].params:
                        event["dtend"].params["TZID"] = orig_tzid

            event.add("dtstamp", datetime.now(timezone.utc))
            if location.strip():
                event.add("location", location.strip())
            if desc.strip():
                event.add("description", desc.strip())
            norm_ev_col = normalize_color(event_color)
            if norm_ev_col:
                event.add("color", norm_ev_col)

            if is_edit and existing_path.parent.resolve() == target_dir:
                out_file = existing_path
                write_expected_hash = disk_hash
                require_existing = True
            else:
                safe_name = _safe_filename_stem(uid)
                out_file = target_dir / f"{safe_name}.ics"
                if out_file.resolve().parent != target_dir:
                    raise ValueError(self.tr["status_invalid_cal"])
                write_expected_hash = ""
                require_existing = False

            payload = cal.to_ical()
            _atomic_write_bytes(
                out_file,
                payload,
                validator=_validate_ics_bytes,
                expected_hash=write_expected_hash,
                require_existing=require_existing,
            )
            if is_edit and existing_path.resolve() != out_file.resolve() and existing_path.exists():
                cur_src_hash = _file_sha256(existing_path.read_bytes())
                if cur_src_hash != disk_hash:
                    raise FileConflictError(self.tr["status_conflict_err"])
                _backup_file(existing_path, required=True)
                existing_path.unlink()
                _fsync_dir(existing_path.parent)
            self.reload_events()
            self.triggerSync()
            self.statusMessage.emit(self.tr["status_event_saved"])
            return True
        except FileConflictError:
            self.statusMessage.emit(self.tr["status_conflict_err"])
            return False
        except OSError as e:
            self.statusMessage.emit(self.tr["status_backup_err"] if "backup" in str(e).lower() else self.tr["status_save_err"].format(err=e))
            return False
        except Exception as e:
            self.statusMessage.emit(self.tr["status_save_err"].format(err=e))
            return False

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
