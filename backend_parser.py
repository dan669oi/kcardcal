import hashlib, re, locale
from pathlib import Path
from locales import STRINGS

LOCALE_MAP = {"cs": "cs_CZ.UTF-8", "es": "es_ES.UTF-8", "en": "en_US.UTF-8"}
PALETTE = ["#2980b9", "#27ae60", "#d35400", "#16a085", "#c0392b", "#2c3e50", "#f39c12"]
PHONE_RE = re.compile(r"^[\+\*\d\s\-\(\)#]+$")

NAMED_COLORS = {
    "red": "#e74c3c", "crimson": "#dc143c", "coral": "#ff7f50", "orange": "#e67e22",
    "gold": "#f1c40f", "yellow": "#f1c40f", "green": "#2ecc71", "lime": "#2ecc71",
    "emerald": "#2ecc71", "teal": "#1abc9c", "cyan": "#00bcd4", "turquoise": "#1abc9c",
    "blue": "#3498db", "royalblue": "#4169e1", "navy": "#2c3e50", "indigo": "#5c6bc0",
    "purple": "#8e44ad", "violet": "#9b59b6", "magenta": "#e91e63", "pink": "#fd79a8",
    "brown": "#8d6e63", "gray": "#7f8c8d", "grey": "#7f8c8d"
}

def normalize_color(raw_color, fallback=""):
    if not raw_color:
        return fallback
    c = raw_color.strip().strip('"').strip("'").lower()
    if c in NAMED_COLORS:
        return NAMED_COLORS[c]
    if c.startswith("#"):
        hex_part = c[1:]
        if len(hex_part) == 3 and all(ch in "0123456789abcdef" for ch in hex_part):
            return "#" + "".join(ch * 2 for ch in hex_part)
        if len(hex_part) >= 6 and all(ch in "0123456789abcdef" for ch in hex_part[:6]):
            return "#" + hex_part[:6]
    return fallback

def set_sort_locale(lang):
    try:
        locale.setlocale(locale.LC_COLLATE, LOCALE_MAP.get(lang, "en_US.UTF-8"))
    except Exception:
        pass

def color_for_str(s):
    idx = int(hashlib.md5(s.encode("utf-8")).hexdigest(), 16) % len(PALETTE)
    return PALETTE[idx]

def _unfold_vcard(raw):
    lines = []
    for line in raw.replace("\r\n", "\n").split("\n"):
        if (line.startswith(" ") or line.startswith("\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines

def parse_all_contacts(contacts_dir: Path, last_first=True, lang="en"):
    set_sort_locale(lang)
    groups, uid_to_groups, raw_cards = {}, {}, []
    for vcf_path in contacts_dir.rglob("*.vcf"):
        try:
            raw = vcf_path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        lines = _unfold_vcard(raw)
        if any("X-ADDRESSBOOKSERVER-KIND:group" in l for l in lines):
            g_name, members = "", []
            for l in lines:
                if l.startswith("FN:"): g_name = l[3:].strip()
                elif l.startswith("N:") and not g_name: g_name = l[2:].replace(";", " ").strip()
                elif l.startswith("X-ADDRESSBOOKSERVER-MEMBER:"): members.append(l.split(":")[-1].strip().upper())
            if g_name:
                groups[g_name] = len(members)
                for m_uid in members: uid_to_groups.setdefault(m_uid, []).append(g_name)
        else:
            raw_cards.append((vcf_path, lines))
    return _build_contact_items(raw_cards, groups, uid_to_groups, last_first, lang)

def _build_contact_items(raw_cards, groups, uid_to_groups, last_first, lang):
    tr = STRINGS.get(lang, STRINGS["en"])
    items = []
    for vcf_path, lines in raw_cards:
        fn, org, title, uid, note, fam, giv, street, city, code, country = "", "", "", "", "", "", "", "", "", "", ""
        phones, emails, addresses, cats = [], [], [], []
        for l in lines:
            if ":" not in l: continue
            key_full, val = l.split(":", 1)
            val = val.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";").strip()
            key_base = key_full.split(";")[0].split(".", 1)[-1]
            k = key_base.upper()
            if k == "UID": uid = val.upper()
            elif k == "FN" and val: fn = val
            elif k == "N":
                p = [x.strip() for x in val.split(";")]
                fam, giv = (p[0] if len(p) > 0 else ""), (p[1] if len(p) > 1 else "")
            elif k == "ORG" and val: org = " ".join(x.strip() for x in val.split(";") if x.strip())
            elif k == "TITLE" and val: title = val
            elif k == "NOTE" and val: note = val
            elif k == "CATEGORIES" and val: cats.extend([c.strip() for c in val.split(",") if c.strip()])
            elif k == "TEL" and val:
                tr_t = [x.split("=")[-1] for x in key_full.split(";")[1:] if "TYPE=" in x.upper()]
                tc = [t for t in ",".join(tr_t).split(",") if t and t.lower() not in ("voice", "pref", "internet")]
                phones.append({"number": val, "type": ", ".join(tc).lower() if tc else tr["type_mobile"]})
            elif k == "EMAIL" and val:
                er = [x.split("=")[-1] for x in key_full.split(";")[1:] if "TYPE=" in x.upper()]
                ec = [t for t in ",".join(er).split(",") if t and t.lower() not in ("internet", "pref")]
                emails.append({"address": val, "type": ", ".join(ec).lower() if ec else "e-mail"})
            elif k == "ADR" and val:
                ap = [x.strip() for x in val.split(";")]
                s_i, c_i, z_i, co_i = (ap[2] if len(ap)>2 else ""), (ap[3] if len(ap)>3 else ""), (ap[5] if len(ap)>5 else ""), (ap[6] if len(ap)>6 else "")
                if not street: street, city, code, country = s_i, c_i, z_i, co_i
                adr_l = [x for x in [s_i, f"{z_i} {c_i}".strip(), co_i] if x]
                if adr_l: addresses.append("\n".join(adr_l))
        if fam and giv: display_name = f"{fam}, {giv}" if last_first else f"{giv} {fam}"
        elif fam or giv: display_name = fam or giv
        elif fn and not PHONE_RE.match(fn): display_name = fn
        elif org or title: display_name = org if org else title
        elif phones: display_name = phones[0]["number"]
        else: continue
        sort_base = f"{fam} {giv}".strip() if (fam or giv) else display_name
        sort_key = (PHONE_RE.match(display_name) is not None, locale.strxfrm(sort_base.lower()))
        first_ch = sort_base[0].upper() if sort_base and sort_base[0].isalpha() else "#"
        if lang == "cs" and first_ch == "C" and len(sort_base) > 1 and sort_base[:2].lower() == "ch": first_ch = "CH"
        all_cats = sorted(list(set(cats + uid_to_groups.get(uid, []))))
        sub = " • ".join([x for x in [org if org != display_name else "", title if title != display_name else ""] if x]) or (note.splitlines()[0] if note else "")
        wp = [p for p in display_name.replace(",", " ").replace("+", "").split() if p]
        init = "".join(p[0].upper() for p in wp[:2]) if wp else "?"
        items.append({"file": str(vcf_path), "uid": uid, "fn": display_name, "firstName": giv, "lastName": fam, "section": first_ch, "sortKey": sort_key, "subtitle": sub, "initials": init, "avatarColor": color_for_str(display_name), "org": org, "title": title, "phones": phones, "emails": emails, "addresses": addresses, "street": street, "city": city, "code": code, "country": country, "categories": all_cats, "note": note})
    items.sort(key=lambda x: x["sortKey"])
    cat_list = [{"id": "__all__", "name": tr["all_contacts"], "count": len(items)}] + [{"id": g, "name": g, "count": groups[g]} for g in sorted(groups.keys(), key=lambda s: locale.strxfrm(s.lower()))]
    return items, cat_list
