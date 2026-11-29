#!/usr/bin/env python3
"""
Convertisseur universel Les Apprentis Voyageurs (.xlsm/.xlsx + .gpx -> guide.json)
Supporte automatiquement les modèles Excel v1 (12 col.) et v2 (14 col.),
les sous-dossiers GPX, et l'auto-classification des couches icon-X.png.
Zéro dépendance externe (bibliothèque standard Python 3 uniquement).

Usage :
  python build_guide.py \
    --id rga \
    --title "La RGA Aller-Retour (v2027-1)" \
    --excel "Guide-moto-RGA-v2027-1-ca3w1p/RGA aller et retour v2027-1.xlsm" \
    --gpx-dir "GPX-RGA-Classique-v2027-1-t6rteo" \
    --out "guides/rga/guide.json"
"""

import argparse
import json
import math
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from datetime import datetime, timezone

GPX_NS = {"g": "http://www.topografix.com/GPX/1/1"}
XL_NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


# ---------------------------------------------------------------------------
# Utilitaires texte, téléphones, géo & polyline
# ---------------------------------------------------------------------------

def norm_text(s: str) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return s.strip()


def clean_spaces(s: str) -> str:
    if not s:
        return ""
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln).strip()


def clean_inline(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


PHONE_RE = re.compile(
    r"(?:\+\d{1,3}(?:[\s.\-]?\d){7,11}|(?<!\d)0[1-9](?:[\s.\-]?\d{2}){4}(?!\d))"
)


def format_phone(raw: str) -> str:
    digits = re.sub(r"[^\d+]", "", raw)
    if digits.startswith("+33") and len(digits) == 12:
        d = digits[3:]
        return f"+33 {d[0]} {d[1:3]} {d[3:5]} {d[5:7]} {d[7:9]}"
    if digits.startswith("0") and len(digits) == 10:
        return f"{digits[0:2]} {digits[2:4]} {digits[4:6]} {digits[6:8]} {digits[8:10]}"
    return clean_inline(raw)


def extract_phones(text: str):
    if not text:
        return []
    return [format_phone(m.group(0)) for m in PHONE_RE.finditer(text)]


def excel_time_to_str(val: str):
    if val is None:
        return None
    s = str(val).strip()
    if not s or s == "-":
        return None
    m = re.match(r"^(\d{1,2})\s*h\s*(\d{2})?$", s, flags=re.I)
    if m:
        hh = int(m.group(1))
        mm = int(m.group(2) or 0)
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return f"{hh:02d}:{mm:02d}"
    m = re.match(r"^(\d{1,2})\s*:\s*(\d{2})(?::\d{2})?$", s)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return f"{hh:02d}:{mm:02d}"
    try:
        f = float(s)
        if 0 <= f < 1.5:
            total_min = int(round((f % 1.0) * 24 * 60))
            hh = (total_min // 60) % 24
            mm = total_min % 60
            return f"{hh:02d}:{mm:02d}"
    except ValueError:
        pass
    return None


def to_int_or_none(val):
    if val is None:
        return None
    s = str(val).strip()
    if not s or s == "-":
        return None
    try:
        return int(round(float(s)))
    except ValueError:
        return None


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def encode_signed(n: int) -> str:
    n = ~(n << 1) if n < 0 else (n << 1)
    out = []
    while n >= 0x20:
        out.append(chr((0x20 | (n & 0x1F)) + 63))
        n >>= 5
    out.append(chr(n + 63))
    return "".join(out)


def encode_polyline(pts) -> str:
    last_lat = 0
    last_lon = 0
    out = []
    for lat, lon in pts:
        ilat = round(lat * 1e5)
        ilon = round(lon * 1e5)
        out.append(encode_signed(ilat - last_lat))
        out.append(encode_signed(ilon - last_lon))
        last_lat, last_lon = ilat, ilon
    return "".join(out)


def _perp_dist(pt, a, b):
    x, y = pt[0], pt[1]
    x1, y1 = a[0], a[1]
    x2, y2 = b[0], b[1]
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(x - x1, y - y1)
    t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))


def simplify_rdp(pts, eps=0.0004):
    if len(pts) <= 2:
        return pts
    keep = [False] * len(pts)
    keep[0] = True
    keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        s, e = stack.pop()
        if e - s <= 1:
            continue
        max_d = -1.0
        idx = -1
        a, b = pts[s], pts[e]
        for i in range(s + 1, e):
            d = _perp_dist(pts[i], a, b)
            if d > max_d:
                max_d = d
                idx = i
        if max_d > eps and idx != -1:
            keep[idx] = True
            stack.append((s, idx))
            stack.append((idx, e))
    return [[round(pts[i][0], 5), round(pts[i][1], 5)] for i in range(len(pts)) if keep[i]]


# ---------------------------------------------------------------------------
# 1. Lecture native .xlsm / .xlsx avec détection automatique Modèle v1 / v2
# ---------------------------------------------------------------------------

def is_red_rgb(rgb: str) -> bool:
    if not rgb:
        return False
    rgb = rgb.upper()
    if len(rgb) == 8:
        rgb = rgb[2:]
    if len(rgb) != 6:
        return False
    try:
        r, g, b = int(rgb[0:2], 16), int(rgb[2:4], 16), int(rgb[4:6], 16)
        return r >= 180 and g <= 70 and b <= 70
    except ValueError:
        return False


def parse_cell_ref(ref: str):
    m = re.match(r"^([A-Z]+)(\d+)$", ref)
    return m.group(1), int(m.group(2))


def col_to_idx(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def parse_day_code(val: str):
    """Normalise 'J1', 'J01', 'J 1', 'Jour 1', 'Étape 1' -> 'J1' (None si non reconnu)."""
    s = clean_inline(val)
    if not s:
        return None
    m = re.match(r"^(?:j|jour|etape)\s*(\d+)$", norm_text(s))
    return f"J{int(m.group(1))}" if m else None


HEADER_KEYWORDS = {
    "jour", "jours", "periode", "moment", "etape", "etapes", "item", "lieux", "lieu",
    "heure debut", "heure fin", "trajet infos", "infos complementaires", "notes de voyage",
    "categorie de depense", "categorie", "kilometrage",
}


def detect_column_map(grid, max_row: int = 15):
    """Détecte dynamiquement la ligne d'en-tête et les colonnes pour Modèle v1 / v2 / variantes."""
    cols = [chr(ord("A") + i) for i in range(26)]
    scan_limit = min(max(max_row, 2), 15)

    header_row = 1
    best_hits = -1
    for r in range(1, scan_limit + 1):
        vals = [norm_text(grid.get((col, r), "")) for col in cols]
        hits = sum(1 for v in vals if v in HEADER_KEYWORDS)
        if hits > best_hits:
            best_hits = hits
            header_row = r

    r1 = {col: norm_text(grid.get((col, header_row), "")) for col in cols}
    r2 = {col: norm_text(grid.get((col, header_row + 1), "")) for col in cols}

    # Modèle v2 : 2 lignes d'en-tête (R+1 contient "debut", "fin", "jour", "total", "plein")
    is_v2 = ("debut" in r2.values() or "kilometrage" in r1.values())
    start_row = header_row + (2 if is_v2 else 1)

    cmap = {
        "template": "v2" if is_v2 else "v1",
        "headerRow": header_row,
        "headerHits": best_hits,
        "startRow": start_row,
        "day": "A",
        "period": "B",
        "step": "C",
        "place": "D",
        "timeStart": "E" if is_v2 else "F",
        "timeEnd": "F" if is_v2 else "G",
        "infos": "G" if is_v2 else "H",
        "notes": "H" if is_v2 else "I",
        "kmDay": "I" if is_v2 else None,
        "kmTotal": "J" if is_v2 else None,
        "kmFill": "K" if is_v2 else None,
        "category": "N" if is_v2 else "L",
        "headersFound": [grid.get((col, header_row), "").strip() for col in cols if grid.get((col, header_row), "").strip()],
    }

    # Affiner dynamiquement par intitulé d'en-tête si décalé
    for col in cols:
        h1, h2 = r1[col], r2[col]
        if h1 in ("jour", "jours"):
            cmap["day"] = col
        elif h1 in ("periode", "moment"):
            cmap["period"] = col
        elif h1 in ("etape", "etapes", "item"):
            cmap["step"] = col
        elif h1 in ("lieux", "lieu"):
            cmap["place"] = col
        elif h1 in ("heure debut", "debut") or (is_v2 and h2 == "debut"):
            cmap["timeStart"] = col
        elif h1 in ("heure fin", "fin") or (is_v2 and h2 == "fin"):
            cmap["timeEnd"] = col
        elif h1 in ("trajet infos", "infos complementaires", "infos"):
            cmap["infos"] = col
        elif h1 in ("notes de voyage", "notes", "remarques", "observations"):
            cmap["notes"] = col
        elif h1 in ("categorie de depense", "categorie"):
            cmap["category"] = col
        elif is_v2 and h2 == "jour":
            cmap["kmDay"] = col
        elif is_v2 and h2 == "total":
            cmap["kmTotal"] = col
        elif is_v2 and h2 == "plein":
            cmap["kmFill"] = col

    return cmap


def read_planning_sheet(excel_path: str):
    with zipfile.ZipFile(excel_path, "r") as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rel_map = {r.attrib["Id"]: r.attrib["Target"] for r in rels}

        target_sheet = None
        sheet_name = None
        planning_found = False
        sheets = wb.findall(".//s:sheet", XL_NS)
        all_sheet_names = [sh.attrib.get("name", "") for sh in sheets]
        for sh in sheets:
            name = sh.attrib.get("name", "")
            rid = sh.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            if name.strip().lower() == "planning":
                target_sheet = rel_map.get(rid)
                sheet_name = name
                planning_found = True
                break
        if not target_sheet and sheets:
            sh = sheets[0]
            sheet_name = sh.attrib.get("name", "Sheet1")
            rid = sh.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            target_sheet = rel_map.get(rid)
        if not target_sheet:
            raise RuntimeError("Impossible de trouver la feuille Planning dans le fichier Excel.")
        if not target_sheet.startswith("xl/"):
            target_sheet = "xl/" + target_sheet.lstrip("/")

        shared = []
        shared_reds = []
        if "xl/sharedStrings.xml" in z.namelist():
            ss = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in ss.findall("s:si", XL_NS):
                full_text = "".join(t.text or "" for t in si.findall(".//s:t", XL_NS))
                shared.append(full_text)
                reds = []
                for run in si.findall("s:r", XL_NS):
                    col_el = run.find(".//s:color", XL_NS)
                    if col_el is not None and is_red_rgb(col_el.attrib.get("rgb", "")):
                        rt = "".join(t.text or "" for t in run.findall("s:t", XL_NS)).strip()
                        if rt:
                            reds.append(rt)
                shared_reds.append(reds)

        red_styles = set()
        if "xl/styles.xml" in z.namelist():
            styles = ET.fromstring(z.read("xl/styles.xml"))
            fonts = styles.findall("s:fonts/s:font", XL_NS)
            xfs = styles.findall("s:cellXfs/s:xf", XL_NS)
            red_fonts = set()
            for i, f in enumerate(fonts):
                col_el = f.find("s:color", XL_NS)
                if col_el is not None and is_red_rgb(col_el.attrib.get("rgb", "")):
                    red_fonts.add(i)
            for i, xf in enumerate(xfs):
                if int(xf.attrib.get("fontId", -1)) in red_fonts:
                    red_styles.add(i)

        sh_root = ET.fromstring(z.read(target_sheet))

        merges = []
        for mc in sh_root.findall(".//s:mergeCell", XL_NS):
            a, b = mc.attrib["ref"].split(":")
            c1, r1 = parse_cell_ref(a)
            c2, r2 = parse_cell_ref(b)
            merges.append((c1, r1, c2, r2))

        grid = {}
        reds = {}
        empty_formula_cells = []
        max_row = 0
        for row in sh_root.findall(".//s:row", XL_NS):
            rnum = int(row.attrib["r"])
            row_has_data = False
            for c in row.findall("s:c", XL_NS):
                col, _ = parse_cell_ref(c.attrib["r"])
                t = c.attrib.get("t", "")
                st = int(c.attrib.get("s", -1))
                f_el = c.find("s:f", XL_NS)
                v_el = c.find("s:v", XL_NS)
                v = v_el.text if v_el is not None and v_el.text is not None else ""
                if t == "s" and v != "":
                    idx = int(v)
                    val = shared[idx]
                    if shared_reds[idx]:
                        reds[(col, rnum)] = list(shared_reds[idx])
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.findall(".//s:t", XL_NS))
                else:
                    val = v
                if f_el is not None and not str(val).strip():
                    empty_formula_cells.append(f"{col}{rnum}")
                if st in red_styles and str(val).strip():
                    reds[(col, rnum)] = [clean_spaces(str(val))]
                if str(val).strip():
                    grid[(col, rnum)] = str(val)
                    row_has_data = True
            if row_has_data:
                max_row = max(max_row, rnum)

    cmap = detect_column_map(grid, max_row)
    cmap["planningFound"] = planning_found
    cmap["allSheets"] = all_sheet_names
    cmap["emptyFormulaCells"] = empty_formula_cells
    raw_col_a = {r: grid.get((cmap["day"], r), "") for r in range(1, max_row + 1)}

    banner_rows = set()
    for c1, r1, c2, r2 in merges:
        if c1 == cmap["step"] and (col_to_idx(c2) - col_to_idx(c1)) >= 4 and r1 == r2:
            banner_rows.add(r1)
        if c1 == c2 and c1 in (cmap["day"], cmap["period"], cmap["place"]) and r2 > r1:
            top_val = grid.get((c1, r1), "")
            if top_val:
                for rr in range(r1 + 1, r2 + 1):
                    if not grid.get((c1, rr)):
                        grid[(c1, rr)] = top_val

    return sheet_name, cmap, grid, reds, banner_rows, raw_col_a, max_row


# ---------------------------------------------------------------------------
# 2. Lecture récursive des GPX + classification intelligente multi-guides
# ---------------------------------------------------------------------------

def classify_waypoint_by_text(name: str, desc: str, sym: str, from_track_file: bool = False):
    """
    Classification initiale par signaux textuels forts (indépendante des numéros icon-X.png).
    Retourne (category, clean_name, subcat, confidence) où confidence in ('strong', 'weak').
    """
    n = clean_inline(name)
    nl = n.lower()
    n_norm = norm_text(n)
    dl = (desc or "").lower()

    # Préfixes explicites (RGA etc.)
    if nl.startswith("[nuit]") or "airbnb" in dl or "relais motard" in dl or "relais motard" in nl:
        clean_name = re.sub(r"^\[nuit\]\s*", "", n, flags=re.I).strip()
        is_camping = "camping" in clean_name.lower()
        return "lodging", clean_name, ("camping" if is_camping else "hotel"), "strong"

    if nl.startswith("[carb.]") or nl.startswith("[carb]"):
        clean_name = re.sub(r"^\[carb\.?\]\s*", "", n, flags=re.I).strip()
        return "fuel", clean_name, "station", "strong"

    # Waypoints de guidage PTxx
    if re.match(r"^pt?\d+\b", nl):
        clean_name = re.sub(r"^pt?\d+\s*", "", n, flags=re.I).strip()
        if any(k in norm_text(clean_name) for k in ("col ", "cormet", "gorges", "pont ", "barrage", "belvedere", "semnoz", "rosace", "necropole", "cime ")):
            return "sight", clean_name, "col_poi", "strong"
        return "nav", clean_name, "nav", "strong"

    # Stations carburant (sans préfixe [Carb.], ex: Vercors / Cévennes)
    fuel_kw = (
        "station-service", "station service", "totalenergies", "intermarche station",
        "leclerc station", "carrefour station", "station-service", "dyneff", "esso express",
        "bp petrol", "station service eni", "station-service casino", "auchan supermarche",
        "super u et drive", "station-service super u", "total "
    )
    if nl in ("totalenergies", "total", "station-service super u") or any(k in n_norm or k in nl for k in fuel_kw):
        return "fuel", n, "station", "strong"

    # Épiceries / supermarchés (courses)
    if any(k in n_norm for k in ("supermarche", "proxi", "epicerie", "sherpa", "intermarche super")):
        return "grocery", n, "courses", "strong"

    # Hébergements (sans préfixe [Nuit], ex: Vercors / Cévennes)
    lodging_kw = (
        "camping", "hotel", "gite", "auberge", "chambre d hote", "bed breakfast",
        "b b", "domaine de", "ibis ", "zenitude", "logis ", "ranch ", "refuge",
        "ferme des noyers", "tune de l ours", "reve de causse"
    )
    if any(k in n_norm for k in lodging_kw) and not any(k in n_norm for k in ("auberge de blandas", "auberge d oul")):
        is_camping = "camping" in n_norm
        return "lodging", n, ("camping" if is_camping else "hotel"), "strong"

    # Cafés / bars
    if any(k in n_norm for k in ("cafe des sports", "le cafe", "cabane cafe", "bar la ", "kfe")):
        return "cafe", n, "cafe", "strong"

    # Restos explicites
    resto_kw = (
        "restaurant", "pizzeria", "brasserie", "bistrot", "snack", "creperie",
        "mcdonald", "kebab", "la table", "chez ", "route 61", "route 999",
        "bachop", "m baret", "feuille de chou", "roule ma poule", "la recre"
    )
    if any(k in n_norm for k in resto_kw):
        return "resto", n, "resto", "strong"

    # Cols, gorges, curiosités, routes panoramiques
    sight_kw = (
        "col ", "col d", "cormet", "gorges", "cirque de", "belvedere", "mont ",
        "pont de", "pont du", "barrage", "tunnel", "combe laval", "combe de",
        "route de la", "menhir", "chateau", "necropole", "rosace", "vue sur",
        "photo", "observatoire", "super d2", "grands goulets", "recuperer le"
    )
    if any(k in n_norm for k in sight_kw):
        return "sight", n, "col_poi", "strong"

    if from_track_file:
        return "nav", n, "nav", "weak"

    return "other", n, "other", "weak"


def _gpx_ns(root):
    if root.tag.startswith("{"):
        return {"g": root.tag[1:root.tag.index("}")]}
    return None


def _gpx_find(el, path: str, ns):
    if ns:
        return el.findall(path, ns)
    return el.findall(path.replace("g:", ""))


def _gpx_findtext(el, path: str, ns, default: str = ""):
    if ns:
        return el.findtext(path, default=default, namespaces=ns)
    return el.findtext(path.replace("g:", ""), default=default)


def _extract_track_day_code(text: str):
    if not text:
        return None
    for pat in (
        r"(?:^|[^a-zA-Z0-9])J(\d+)(?:[^a-zA-Z0-9]|$)",
        r"(?:^|[^a-zA-Z0-9])Jour\s*(\d+)(?:[^a-zA-Z0-9]|$)",
    ):
        m = re.search(pat, text, flags=re.I)
        if m:
            return f"J{int(m.group(1))}"
    return None


def load_gpx_folder(gpx_dir: str):
    tracks = {}
    waypoints = []

    gpx_files = []
    for dp, _, files in os.walk(gpx_dir):
        for fn in sorted(files):
            if fn.lower().endswith(".gpx"):
                gpx_files.append(os.path.join(dp, fn))

    # Traiter les fichiers Points GPS en premier (prioritaires sur les waypoints intégrés aux traces)
    gpx_files.sort(key=lambda p: (0 if "point" in os.path.basename(p).lower() or "poi" in os.path.basename(p).lower() else 1, os.path.basename(p)))

    for path in gpx_files:
        fname = os.path.basename(path)
        root = ET.parse(path).getroot()
        ns = _gpx_ns(root)
        trkpts = _gpx_find(root, ".//g:trkpt", ns)
        if not trkpts:
            trkpts = _gpx_find(root, ".//g:rtept", ns)
        is_track_file = len(trkpts) > 0

        for w in _gpx_find(root, "g:wpt", ns):
            lat = float(w.attrib["lat"])
            lon = float(w.attrib["lon"])
            raw_name = clean_inline(_gpx_findtext(w, "g:name", ns, default=""))
            desc = clean_spaces(_gpx_findtext(w, "g:desc", ns, default=""))
            sym = clean_inline(_gpx_findtext(w, "g:sym", ns, default=""))

            # Dédupliquer si le même point existe déjà (ex: Points GPS prioritaire vs waypoint dans un fichier trace Jx)
            is_dup = False
            for existing in waypoints:
                if haversine_km(lat, lon, existing["lat"], existing["lng"]) <= 0.35 and (
                    name_similarity(raw_name, existing["rawName"]) >= 0.5 or haversine_km(lat, lon, existing["lat"], existing["lng"]) <= 0.03
                ):
                    is_dup = True
                    break
            if is_dup:
                continue

            cat, clean_name, subcat, conf = classify_waypoint_by_text(raw_name, desc, sym, from_track_file=is_track_file)
            waypoints.append({
                "rawName": raw_name,
                "name": clean_name,
                "desc": desc or None,
                "sym": sym or None,
                "fromPointsFile": not is_track_file,
                "category": cat,
                "subcat": subcat,
                "confidence": conf,
                "lat": round(lat, 6),
                "lng": round(lon, 6),
                "matched": False,
                "dayCode": None,
            })

        if is_track_file:
            day_code = _extract_track_day_code(fname)
            trk_name = _gpx_findtext(root, ".//g:trk/g:name", ns, default="") or _gpx_findtext(root, ".//g:rte/g:name", ns, default="")
            if not day_code:
                day_code = _extract_track_day_code(trk_name)
            if day_code:
                pts = [(float(p.attrib["lat"]), float(p.attrib["lon"])) for p in trkpts]
                km_m = re.search(r"(\d+)\s*km", fname, flags=re.I)
                dur_m = re.search(r"(\d+h\d{2})", fname, flags=re.I)
                tracks[day_code] = {
                    "filename": fname,
                    "name": trk_name or fname,
                    "gpxKm": int(km_m.group(1)) if km_m else None,
                    "gpxDur": dur_m.group(1) if dur_m else None,
                    "pts": pts,
                    "pointCount": len(pts),
                    "encoded": encode_polyline(pts),
                    "mapCoords": simplify_rdp(pts, eps=0.0004),
                }

    # Propagation initiale par couche sym (icon-X.png) pour les points 'other' / 'weak'
    propagate_sym_categories(waypoints)
    return tracks, waypoints


def propagate_sym_categories(waypoints):
    """Dans Points GPS.gpx, tous les points partageant le même icon-X.png partagent généralement la même couche MyMaps."""
    sym_votes = {}
    for w in waypoints:
        if not w["fromPointsFile"] or not w["sym"]:
            continue
        if w["confidence"] == "strong" and w["category"] != "other":
            sym_votes.setdefault(w["sym"], Counter())[w["category"]] += 1

    sym_dominant = {}
    for sym, cnt in sym_votes.items():
        top_cat, top_n = cnt.most_common(1)[0]
        total = sum(cnt.values())
        if top_n / total >= 0.6:
            sym_dominant[sym] = top_cat

    for w in waypoints:
        if w["fromPointsFile"] and w["sym"] in sym_dominant and w["confidence"] == "weak":
            dom = sym_dominant[w["sym"]]
            w["category"] = dom
            if dom == "resto":
                w["subcat"] = "resto"
            elif dom == "lodging":
                w["subcat"] = "camping" if "camping" in w["name"].lower() else "hotel"
            elif dom == "fuel":
                w["subcat"] = "station"
            elif dom == "sight":
                w["subcat"] = "col_poi"


# ---------------------------------------------------------------------------
# 3. Extraction intelligente des adresses & alternatives depuis Excel
# ---------------------------------------------------------------------------

def extract_quoted_title(step_title: str):
    m = re.search(r'"([^"]+)"', step_title)
    return m.group(1).strip() if m else None


def split_alternatives_from_text(text: str, default_kind: str):
    if not text:
        return []
    text = clean_spaces(text)
    entries = []

    raw_lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    merged_lines = []
    for ln in raw_lines:
        if merged_lines and (
            ln.startswith(":")
            or ln.startswith("Tél")
            or ln.startswith("Tèl")
            or re.match(r"^(?:Il |Dans ce cas|Sinon snack|Pour manger)", ln)
        ):
            merged_lines[-1] = merged_lines[-1] + " " + ln
        else:
            merged_lines.append(ln)

    segments = []
    for ln in merged_lines:
        quotes = list(re.finditer(r'"([^"]+)"', ln))
        if len(quotes) >= 2 and not any(k in ln.lower() for k in ("proxi", "supermarch", "intermarch")):
            parts = re.split(
                r'(?:,\s*(?=")|(?:\s+ou(?:\s+encore|\s+tout simplement\s+le)?\s+)(?=")|(?:\.\s+(?:Sinon|SINON),?\s+)(?=")|(?:\.\s+Ou(?:\s+encore)?\s+)(?="))',
                ln,
                flags=re.I,
            )
            for p in parts:
                p = p.strip(" ,;")
                if p:
                    segments.append(p)
        else:
            segments.append(ln)

    skip_prefixes = (
        "dans la zone du carrefour",
        "on peut faire des courses",
        "sinon manger a valberg",
        "il y a des dizaines de campings",
        "mais dans tous les cas",
        "si les deux sont complets",
        "si vous arrivez de loin",
        "voir les stations",
        "lien du voyage",
        "pour partir avec le plein",
    )

    for seg in segments:
        sn = norm_text(seg)
        if not sn or any(sn.startswith(sp) for sp in skip_prefixes):
            continue
        if seg.endswith(":") and not re.search(r'"[^"]+"', seg) and not extract_phones(seg):
            continue
        if re.match(r"^(?:Sinon|Si camping|Camping|Hôtel|Hotel)\s*:?$", seg, flags=re.I):
            continue

        phones = extract_phones(seg)
        phone = phones[0] if phones else None

        name = None
        m_q = re.search(r'"([^"]+)"', seg)
        if m_q:
            name = m_q.group(1).strip()
            before = seg[:m_q.start()].lower()
            if "camping" in before and "camping" not in name.lower():
                name = f"Camping {name}"
        elif "mcdo" in seg.lower():
            name = "McDonald's"
        else:
            s_clean = re.sub(
                r"^(?:(?:Sinon(?:\s+aussi)?|Ou(?:\s+encore)?|Aussi|Et)\s*:?\s+|(?:Hôtel|Hotel|Camping|Dans le centre|Sur [A-Za-zÀ-ÿ\-]+|Si complet[^:]*|Pour ceux à l'hôtel|Si plateau[^:]*|Si vous êtes[^:]*)\s*:\s*)+",
                "",
                seg,
                flags=re.I,
            )
            s_clean = re.sub(r"^(?:le |la |les |un |une |l'|restaurant\s+)", "", s_clean, flags=re.I).strip()
            m_name = re.split(r"\s*(?:\(|:|(?:\+33|0[1-9])[\s\d]{8,}|,\s+mais|\.\s)", s_clean, maxsplit=1)[0].strip(" .,-")
            # N'accepter un nom non-guillemeté que s'il ressemble à un lieu (contient un mot-clé lieu ou téléphone)
            if m_name and len(m_name) <= 70 and (
                phone or any(k in norm_text(m_name) for k in ("camping", "hotel", "gite", "auberge", "pizzeria", "bistrot", "vesuvio", "brasserie", "snack"))
            ):
                name = m_name

        if not name:
            continue

        label = "Alternative"
        sl = seg.lower()
        if "camping" in sl or "camping" in name.lower():
            label = "Camping"
        elif "hôtel" in sl or "hotel" in sl or "ibis" in sl or "logis" in sl or "zenitude" in sl or "auberge" in sl:
            label = "Hôtel / Auberge"
        elif "gîte" in sl or "gite" in sl or "rêve de causse" in sl:
            label = "Gîte / B&B"
        elif "dimanche" in sl:
            label = "Si un dimanche"
        elif "pizzeria" in sl or "pizza" in sl:
            label = "Pizzeria"
        elif "snacking" in sl or "snack" in sl or "kebab" in sl:
            label = "Snack"
        elif "burger" in sl:
            label = "Burgers"
        elif "mcdo" in sl or "mcdonald" in sl:
            label = "Fast-food"
        elif "centre" in sl:
            label = "Dans le centre"

        entries.append({
            "name": name,
            "phone": phone,
            "note": seg,
            "label": label,
            "kind": default_kind,
        })

    return entries


# ---------------------------------------------------------------------------
# 4. Matching Excel <-> Waypoints GPX + Attribution par jour
# ---------------------------------------------------------------------------

def min_dist_to_track_km(lat, lon, pts, stride=15):
    if not pts:
        return 9999.0, 0.0
    best_d = 9999.0
    best_idx = 0
    for i in range(0, len(pts), stride):
        d = haversine_km(lat, lon, pts[i][0], pts[i][1])
        if d < best_d:
            best_d = d
            best_idx = i
    lo = max(0, best_idx - stride)
    hi = min(len(pts), best_idx + stride + 1)
    for i in range(lo, hi):
        d = haversine_km(lat, lon, pts[i][0], pts[i][1])
        if d < best_d:
            best_d = d
            best_idx = i
    progress = best_idx / max(1, len(pts) - 1)
    return best_d, progress


def name_similarity(a: str, b: str) -> float:
    na = norm_text(a)
    nb = norm_text(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if na in nb or nb in na:
        shorter = min(len(na), len(nb))
        longer = max(len(na), len(nb))
        if shorter >= 5:
            return 0.82 + 0.15 * (shorter / longer)
    stop = {"le", "la", "les", "de", "du", "des", "d", "l", "a", "au", "aux", "en", "et", "restaurant", "bar", "hotel", "camping", "station", "service", "gite", "detape", "relais", "motards", "by", "moto"}
    ta = {t for t in na.split() if len(t) >= 2 and t not in stop}
    tb = {t for t in nb.split() if len(t) >= 2 and t not in stop}
    if not ta or not tb:
        # Cas spécial ex: "Le Camping Moto"
        ta = {t for t in na.split() if len(t) >= 2}
        tb = {t for t in nb.split() if len(t) >= 2}
    if not ta or not tb:
        return 0.0
    inter = ta & tb
    if not inter:
        return 0.0
    return len(inter) / max(len(ta), len(tb))


def match_waypoint(name: str, allowed_cats, day_wpts, all_wpts=None, day_pts=None, near_pt=None, place_hint=None):
    def _search(pool, max_dist_km):
        best = None
        best_score = 0.0
        search_name = name
        combined_hint = f"{name} {place_hint}" if (place_hint and norm_text(place_hint) not in norm_text(name)) else name

        for w in pool:
            if allowed_cats and w["category"] not in allowed_cats and w["category"] != "other":
                continue
            sim = max(name_similarity(search_name, w["name"]), name_similarity(combined_hint, w["name"]) * 0.95)
            if sim < 0.45:
                continue
            dist_bonus = 0.0
            if near_pt:
                dkm = haversine_km(near_pt[0], near_pt[1], w["lat"], w["lng"])
                if dkm > max_dist_km:
                    continue
                dist_bonus = max(0.0, 0.20 * (1.0 - dkm / max_dist_km))
            elif day_pts:
                dkm, _ = min_dist_to_track_km(w["lat"], w["lng"], day_pts)
                if dkm > max_dist_km:
                    continue
                dist_bonus = max(0.0, 0.15 * (1.0 - dkm / max_dist_km))
            pts_file_bonus = 0.05 if w.get("fromPointsFile") else 0.0
            score = sim + dist_bonus + pts_file_bonus
            if score > best_score:
                best_score = score
                best = w
        return best if (best and best_score >= 0.55) else None

    found = _search(day_wpts, 35.0)
    if not found and all_wpts:
        found = _search(all_wpts, 35.0)
    return found


def assign_waypoints_to_days(waypoints, tracks, day_codes):
    riding_days = [dc for dc in day_codes if dc in tracks]
    if not riding_days:
        return {}

    day_end_pts = {dc: tracks[dc]["pts"][-1] for dc in riding_days}
    first_day = riding_days[0]
    last_day = riding_days[-1]
    start_pt = tracks[first_day]["pts"][0]
    end_pt = tracks[last_day]["pts"][-1]
    is_loop = haversine_km(start_pt[0], start_pt[1], end_pt[0], end_pt[1]) < 15.0

    by_day = {dc: [] for dc in day_codes}

    for w in waypoints:
        d_start = haversine_km(w["lat"], w["lng"], start_pt[0], start_pt[1])
        if is_loop and d_start <= 12.0 and w["category"] in ("lodging", "resto", "fuel", "cafe", "grocery"):
            if "J0" in by_day:
                by_day["J0"].append(w)
            by_day[last_day].append(w)
            w["dayCode"] = last_day
            continue

        if w["category"] == "lodging":
            best_dc = None
            best_d = 9999.0
            for dc in riding_days:
                d_end = haversine_km(w["lat"], w["lng"], day_end_pts[dc][0], day_end_pts[dc][1])
                if d_end < best_d:
                    best_d = d_end
                    best_dc = dc
            if best_dc and best_d <= 28.0:
                by_day[best_dc].append(w)
                w["dayCode"] = best_dc
                continue

        candidates = []
        for dc in riding_days:
            d, prog = min_dist_to_track_km(w["lat"], w["lng"], tracks[dc]["pts"])
            candidates.append((d, prog, dc))
        candidates.sort(key=lambda x: x[0])
        best_d, best_prog, best_dc = candidates[0]

        idx = riding_days.index(best_dc)
        if idx > 0 and best_prog < 0.16 and w["category"] in ("resto", "grocery", "lodging"):
            prev_dc = riding_days[idx - 1]
            d_prev_end = haversine_km(w["lat"], w["lng"], day_end_pts[prev_dc][0], day_end_pts[prev_dc][1])
            if d_prev_end <= 22.0:
                best_dc = prev_dc

        if best_d <= 30.0:
            by_day[best_dc].append(w)
            w["dayCode"] = best_dc

    return by_day


# ---------------------------------------------------------------------------
# 5. Construction complète du JSON guide
# ---------------------------------------------------------------------------

def build_guide(guide_id: str, title: str, excel_path: str, gpx_dir: str, out_path: str):
    sheet_name, cmap, grid, reds, banner_rows, raw_col_a, max_row = read_planning_sheet(excel_path)
    tracks, waypoints = load_gpx_folder(gpx_dir)

    report = {
        "sheetName": sheet_name,
        "planningSheetFound": cmap.get("planningFound", True),
        "excelTemplate": cmap["template"],
        "headerRow": cmap.get("headerRow", 1),
        "daysParsed": 0,
        "tracksLoaded": sorted(tracks.keys()),
        "totalGpxWaypoints": len(waypoints),
        "matchedExcelPlaces": 0,
        "unmatchedExcelPlaces": [],
        "bonusWaypointsAdded": 0,
        "redAlertsDetected": [],
        "warnings": [],
    }

    if not cmap.get("planningFound", True):
        report["warnings"].append(
            f"Onglet 'Planning' introuvable ; repli sur le 1er onglet '{sheet_name}' (onglets: {', '.join(cmap.get('allSheets', []))})."
        )
    if cmap.get("headerHits", 0) < 2:
        report["warnings"].append(
            f"En-têtes Excel peu reconnus (ligne {cmap.get('headerRow', 1)}: {cmap.get('headersFound', [])})."
        )
    if cmap.get("emptyFormulaCells"):
        sample = ", ".join(cmap["emptyFormulaCells"][:8])
        report["warnings"].append(
            f"{len(cmap['emptyFormulaCells'])} cellule(s) avec formule sans valeur cachée (ex: {sample})."
        )

    # --- Étape 1 : Regrouper les lignes Excel par jour ---
    raw_days = []
    current_day = None
    current_period = "journee"
    current_banner = ""
    ignored_before_first_day = 0

    for r in range(cmap["startRow"], max_row + 1):
        a = clean_inline(grid.get((cmap["day"], r), ""))
        b = clean_inline(grid.get((cmap["period"], r), ""))
        c = clean_spaces(grid.get((cmap["step"], r), ""))
        d = clean_inline(grid.get((cmap["place"], r), ""))
        e = grid.get((cmap["timeStart"], r), "") if cmap["timeStart"] else ""
        f = grid.get((cmap["timeEnd"], r), "") if cmap["timeEnd"] else ""
        g = clean_spaces(grid.get((cmap["infos"], r), "")) if cmap["infos"] else ""
        h = clean_spaces(grid.get((cmap["notes"], r), "")) if cmap["notes"] else ""
        i_km = to_int_or_none(grid.get((cmap["kmDay"], r))) if cmap["kmDay"] else None
        j_km = to_int_or_none(grid.get((cmap["kmTotal"], r))) if cmap["kmTotal"] else None
        k_km = to_int_or_none(grid.get((cmap["kmFill"], r))) if cmap["kmFill"] else None
        cat = clean_inline(grid.get((cmap["category"], r), "")) if cmap["category"] else ""

        if g == "-":
            g = ""
        if h == "-":
            h = ""

        if not any([c, d, g, h, cat, i_km is not None]):
            continue

        parsed_day_a = parse_day_code(a)
        parsed_day_raw = parse_day_code(raw_col_a.get(r, ""))
        is_banner = (r in banner_rows) or (
            bool(parsed_day_raw) and not g and not h and not cat and i_km is None
        )

        if is_banner:
            day_code = parsed_day_a or (current_day["code"] if current_day else "J0")
            bl = b.lower()
            if "matin" in bl:
                current_period = "matin"
            elif "apr" in bl:
                current_period = "aprem"
            else:
                current_period = "journee"
            current_banner = clean_inline(c)

            if current_day is None or current_day["code"] != day_code:
                current_day = {
                    "code": day_code,
                    "title": current_banner,
                    "sections": [],
                    "rows": [],
                }
                raw_days.append(current_day)

            current_day["sections"].append({
                "period": current_period,
                "title": current_banner,
            })
            continue

        if current_day is None:
            ignored_before_first_day += 1
            continue

        # Ligne sans titre en colonne C mais avec texte dans Infos (ex: Cévennes R7 note sur la 1ère nuit)
        if not c:
            if g or h:
                c = "Information"
            else:
                continue

        row_reds = []
        for col in (cmap["step"], cmap["infos"], cmap["notes"]):
            if col and (col, r) in reds:
                row_reds.extend(reds[(col, r)])

        current_day["rows"].append({
            "row": r,
            "period": current_period,
            "sectionTitle": current_banner,
            "step": clean_inline(c),
            "stepRaw": c,
            "place": d or None,
            "timeStart": excel_time_to_str(e),
            "timeEnd": excel_time_to_str(f),
            "infos": g or None,
            "notes": h or None,
            "kmDay": i_km,
            "kmTotal": j_km,
            "kmSinceFill": k_km,
            "category": cat or None,
            "alerts": row_reds,
        })

    day_codes = [d["code"] for d in raw_days]
    wpts_by_day = assign_waypoints_to_days(waypoints, tracks, day_codes)

    # --- Étape 2 : Construire chaque journée ---
    final_days = []
    running_total_km = 0
    running_fill_km = 0

    for rd in raw_days:
        dc = rd["code"]
        trk = tracks.get(dc)
        day_pts = trk["pts"] if trk else None
        day_wpts = wpts_by_day.get(dc, [])

        header_km = None
        header_dur = None
        m_km = re.search(r"(\d+)\s*km", rd["title"], flags=re.I)
        if m_km:
            header_km = int(m_km.group(1))
        m_dur = re.search(r"(\d+h\d{0,2})", rd["title"], flags=re.I)
        if m_dur:
            header_dur = m_dur.group(1)

        # Titre propre de la journée : si le bandeau commence par "J1 matin ...", préférer le total GPX + le thème
        if re.match(r"^J0?\d+\s+matin\b", rd["title"], flags=re.I) and trk and trk.get("gpxKm"):
            # Extraire le thème après la durée
            theme = re.sub(r"^J0?\d+\s+matin\s*:?\s*\d+\s*km\s*-\s*\d+h\d{0,2}\s*[-:]?\s*", "", rd["title"], flags=re.I).strip()
            dur_str = trk.get("gpxDur") or header_dur or ""
            route_label = f"{trk['gpxKm']}km" + (f" - {dur_str}" if dur_str else "") + (f" : {theme}" if theme else "")
        else:
            route_label = re.sub(r"^J0?\d+\s*[-:]\s*", "", rd["title"], flags=re.I).strip() or rd["title"]

        km_days_excel = [rw["kmDay"] for rw in rd["rows"] if rw["kmDay"] is not None]
        km_totals_excel = [rw["kmTotal"] for rw in rd["rows"] if rw["kmTotal"] is not None]
        km_fills_excel = [rw["kmSinceFill"] for rw in rd["rows"] if rw["kmSinceFill"] is not None]
        has_excel_km = len(km_days_excel) > 0

        steps = []
        restos = []
        lodgings = []
        fuel = []
        fuel_alerts = []
        lodging_advice = []
        shortcuts = []

        last_km_day = 0
        start_km_since_fill = km_fills_excel[0] if km_fills_excel else running_fill_km

        for rw in rd["rows"]:
            step_title = rw["step"]
            sl = step_title.lower()
            cat_l = (rw["category"] or "").lower()
            infos = rw["infos"] or ""
            notes = rw["notes"] or ""
            place = rw["place"]

            seg_dur = None
            seg_km = None
            infos_clean = infos
            m_it = re.search(r"Itinéraire(?:\s+au\s+col)?\s*:\s*([^\n-]+?)\s*-\s*(\d+)\s*km\.?", infos, flags=re.I)
            if m_it:
                seg_dur = m_it.group(1).strip().rstrip(".")
                seg_km = int(m_it.group(2))
                infos_clean = clean_spaces(infos[:m_it.start()] + infos[m_it.end():])
            elif rw["kmDay"] is not None and rw["kmDay"] > last_km_day:
                seg_km = rw["kmDay"] - last_km_day

            # Type d'étape
            if "départ" in sl or "depart" in sl:
                step_type = "departure"
            elif "faire le plein" in sl or cat_l in ("transports", "carburant", "essence") or re.search(r"\b(plein|carburant|essence|station[- ]service)\b", sl):
                step_type = "fuel"
            elif "nuit à" in sl or "nuit a" in sl or cat_l in ("hébergement", "hebergement", "logement") or re.match(r"^(?:nuit|h[ôo]tel|g[îi]te|camping|bivouac)\b", sl):
                step_type = "lodging"
            elif "repas" in sl or cat_l in ("repas", "restauration") or re.match(r"^(?:d[ée]jeuner|d[îi]ner|petit[- ]d[ée]jeuner)\b", sl):
                step_type = "meal"
            elif "apéro" in cat_l or "apero" in cat_l or "café" in sl or "cafe" in sl:
                step_type = "cafe"
            elif "courses" in sl:
                step_type = "grocery"
            elif "réservation" in sl or "reservation" in sl or sl in ("infos", "information") or "notes de voyage" in sl:
                step_type = "info"
            elif "rejoindre" in sl:
                step_type = "transfer"
            else:
                step_type = "poi"

            # Calculer kmDay / kmTotal / kmSinceFill (natif v2 ou cumul automatique v1)
            eff_km_day = rw["kmDay"]
            eff_km_total = rw["kmTotal"]
            eff_km_fill = rw["kmSinceFill"]

            if not has_excel_km and seg_km:
                last_km_day += seg_km
                running_total_km += seg_km
                running_fill_km += seg_km
                eff_km_day = last_km_day
                eff_km_total = running_total_km
                eff_km_fill = running_fill_km
            elif rw["kmDay"] is not None:
                last_km_day = rw["kmDay"]

            if step_type == "fuel" and not has_excel_km:
                running_fill_km = 0
                eff_km_fill = 0

            for al in rw["alerts"]:
                report["redAlertsDetected"].append({"day": dc, "step": step_title, "text": al})
                if "carburant" in al.lower() or "station" in al.lower() or step_type == "fuel":
                    fuel_alerts.append(al)

            if rw["timeStart"] and rw["timeEnd"]:
                time_display = f"{rw['timeStart']} → {rw['timeEnd']}"
            elif rw["timeEnd"]:
                time_display = rw["timeEnd"]
            elif rw["timeStart"]:
                time_display = rw["timeStart"]
            else:
                time_display = ""

            step_wpt = None
            if step_type in ("poi", "departure"):
                step_wpt = match_waypoint(step_title, ("sight", "nav", "other"), day_wpts, all_wpts=waypoints, day_pts=day_pts, place_hint=place)
                if step_wpt:
                    step_wpt["matched"] = True

            steps.append({
                "period": rw["period"],
                "sectionTitle": rw["sectionTitle"],
                "type": step_type,
                "timeStart": rw["timeStart"],
                "timeEnd": rw["timeEnd"],
                "time": time_display,
                "title": step_title,
                "place": place,
                "segmentDuration": seg_dur,
                "segmentKm": seg_km,
                "kmDay": eff_km_day,
                "kmTotal": eff_km_total,
                "kmSinceFill": eff_km_fill,
                "infos": infos_clean or None,
                "note": notes or None,
                "alerts": rw["alerts"],
                "lat": step_wpt["lat"] if step_wpt else None,
                "lng": step_wpt["lng"] if step_wpt else None,
            })

            if step_type == "info" and ("réservation" in sl or "nuit" in infos_clean.lower()):
                txt = " ".join(x for x in [infos_clean, notes] if x)
                if txt:
                    lodging_advice.append(txt)

            # --- RESTOS / CAFÉS / COURSES ---
            if step_type in ("meal", "cafe", "grocery"):
                if step_type == "cafe":
                    meal_slot = "cafe"
                elif step_type == "grocery":
                    meal_slot = "courses"
                elif "midi" in sl:
                    meal_slot = "midi"
                elif "soir" in sl:
                    meal_slot = "soir"
                else:
                    meal_slot = "midi" if rw["period"] == "matin" else "soir"

                q_name = extract_quoted_title(step_title)
                main_phones = extract_phones(infos_clean)

                if not q_name and step_type == "meal" and len(re.findall(r'"[^"]+"', infos_clean)) >= 2:
                    parsed_main = split_alternatives_from_text(infos_clean, meal_slot)
                    for idx_p, pm in enumerate(parsed_main):
                        w = match_waypoint(pm["name"], ("resto", "cafe", "grocery", "other"), day_wpts, all_wpts=waypoints, day_pts=day_pts, place_hint=place)
                        if w:
                            w["matched"] = True
                            if w["confidence"] == "weak":
                                w["category"] = "resto"
                                w["confidence"] = "strong"
                            if w not in day_wpts:
                                day_wpts.append(w)
                            report["matchedExcelPlaces"] += 1
                        else:
                            report["unmatchedExcelPlaces"].append({"day": dc, "type": "resto", "name": pm["name"]})
                        restos.append({
                            "meal": meal_slot,
                            "choice": idx_p == 0,
                            "source": "excel",
                            "time": time_display or ("Repas du soir" if meal_slot == "soir" else "Repas du midi"),
                            "name": pm["name"],
                            "place": place,
                            "note": pm["note"],
                            "phone": pm["phone"],
                            "lat": w["lat"] if w else None,
                            "lng": w["lng"] if w else None,
                            "gpxDesc": w["desc"] if w else None,
                        })
                else:
                    q_in = extract_quoted_title(infos_clean)
                    if q_name:
                        main_name = q_name
                    elif step_type == "cafe":
                        main_name = q_in or step_title
                    elif step_type == "grocery":
                        main_name = extract_quoted_title(notes) or q_in or step_title
                    elif q_in:
                        main_name = q_in
                    elif "à l'hôtel" in sl or "a l'hotel" in sl or "l'hôtel" in infos_clean.lower() or "logi" in infos_clean.lower() or "camping" in infos_clean.lower():
                        main_name = f"Sur place ({place})" if place else "Repas sur place (hébergement)"
                    else:
                        main_name = f"{step_title} ({place})" if place else step_title

                    main_note = infos_clean
                    if step_type == "grocery" and notes:
                        main_note = f"{notes} · {infos_clean}" if infos_clean else notes
                    elif step_type == "meal" and notes and not split_alternatives_from_text(notes, meal_slot):
                        main_note = f"{infos_clean} {notes}".strip()

                    allowed = ("cafe", "resto", "other") if meal_slot == "cafe" else (("grocery", "other") if meal_slot == "courses" else ("resto", "cafe", "lodging", "sight", "other"))
                    w = match_waypoint(main_name, allowed, day_wpts, all_wpts=waypoints, day_pts=day_pts, place_hint=place)
                    if w:
                        w["matched"] = True
                        if w["confidence"] == "weak":
                            w["category"] = "cafe" if meal_slot == "cafe" else "resto"
                            w["confidence"] = "strong"
                        if w not in day_wpts:
                            day_wpts.append(w)
                        report["matchedExcelPlaces"] += 1
                    else:
                        report["unmatchedExcelPlaces"].append({"day": dc, "type": meal_slot, "name": main_name})

                    restos.append({
                        "meal": meal_slot,
                        "choice": True,
                        "source": "excel",
                        "time": time_display or ("Pause café" if meal_slot == "cafe" else ("Courses" if meal_slot == "courses" else f"Repas du {meal_slot}")),
                        "name": main_name,
                        "place": place,
                        "note": main_note,
                        "phone": main_phones[0] if main_phones else None,
                        "lat": w["lat"] if w else None,
                        "lng": w["lng"] if w else None,
                        "gpxDesc": w["desc"] if w else None,
                    })

                if step_type == "meal" and notes:
                    for alt in split_alternatives_from_text(notes, meal_slot):
                        w = match_waypoint(alt["name"], ("resto", "cafe", "grocery", "other"), day_wpts, all_wpts=waypoints, day_pts=day_pts, place_hint=place)
                        if w:
                            w["matched"] = True
                            if w["confidence"] == "weak":
                                w["category"] = "resto"
                                w["confidence"] = "strong"
                            if w not in day_wpts:
                                day_wpts.append(w)
                            report["matchedExcelPlaces"] += 1
                        else:
                            report["unmatchedExcelPlaces"].append({"day": dc, "type": "resto_alt", "name": alt["name"]})
                        restos.append({
                            "meal": meal_slot,
                            "choice": False,
                            "source": "excel",
                            "time": alt["label"],
                            "name": alt["name"],
                            "place": place,
                            "note": alt["note"],
                            "phone": alt["phone"],
                            "lat": w["lat"] if w else None,
                            "lng": w["lng"] if w else None,
                            "gpxDesc": w["desc"] if w else None,
                        })

            # --- HÉBERGEMENTS ---
            if step_type == "lodging":
                main_name = extract_quoted_title(step_title) or step_title
                sinon_split = re.split(r"\n+(?=Sinon\b)", infos_clean, maxsplit=1, flags=re.I)
                main_info = sinon_split[0].strip()
                extra_info_alts = sinon_split[1].strip() if len(sinon_split) > 1 else ""

                main_phones = extract_phones(main_info)
                w = match_waypoint(main_name, ("lodging", "other"), day_wpts, all_wpts=waypoints, day_pts=day_pts, place_hint=place)
                if w:
                    w["matched"] = True
                    if w["confidence"] == "weak":
                        w["category"] = "lodging"
                        w["confidence"] = "strong"
                    if w not in day_wpts:
                        day_wpts.append(w)
                    report["matchedExcelPlaces"] += 1
                else:
                    report["unmatchedExcelPlaces"].append({"day": dc, "type": "lodging", "name": main_name})

                lodgings.append({
                    "choice": True,
                    "source": "excel",
                    "time": "Camping" if "camping" in main_name.lower() else "Hébergement",
                    "name": main_name,
                    "place": place,
                    "note": main_info,
                    "phone": main_phones[0] if main_phones else None,
                    "lat": w["lat"] if w else None,
                    "lng": w["lng"] if w else None,
                    "gpxDesc": w["desc"] if w else None,
                })

                # Hériter téléphone/coords pour "Repas sur place / à l'hôtel / au camping"
                for r_item in restos:
                    if r_item["meal"] == "soir" and r_item["choice"] and any(k in r_item["name"].lower() for k in ("l'hôtel", "hotel", "sur place", "selon votre")):
                        if not r_item["phone"] and main_phones:
                            r_item["phone"] = main_phones[0]
                        if r_item["lat"] is None and w:
                            r_item["lat"], r_item["lng"] = w["lat"], w["lng"]

                for block in [extra_info_alts, notes]:
                    if not block:
                        continue
                    if "dans ce cas" in block.lower() or "rejoindre directement" in block.lower() or "impose de s'arrêter avant" in block.lower():
                        shortcuts.append({
                            "gain": f"Alternative {place or dc}",
                            "text": block,
                        })
                    for alt in split_alternatives_from_text(block, "lodging"):
                        w_alt = match_waypoint(alt["name"], ("lodging", "resto", "other"), day_wpts, all_wpts=waypoints, day_pts=day_pts, place_hint=place)
                        if w_alt:
                            w_alt["matched"] = True
                            if w_alt["confidence"] == "weak":
                                w_alt["category"] = "lodging"
                                w_alt["confidence"] = "strong"
                            if w_alt not in day_wpts:
                                day_wpts.append(w_alt)
                            report["matchedExcelPlaces"] += 1
                        else:
                            report["unmatchedExcelPlaces"].append({"day": dc, "type": "lodging_alt", "name": alt["name"]})
                        lodgings.append({
                            "choice": False,
                            "source": "excel",
                            "time": alt["label"],
                            "name": alt["name"],
                            "place": place,
                            "note": alt["note"],
                            "phone": alt["phone"],
                            "lat": w_alt["lat"] if w_alt else None,
                            "lng": w_alt["lng"] if w_alt else None,
                            "gpxDesc": w_alt["desc"] if w_alt else None,
                        })

            # --- CARBURANT ---
            if step_type == "fuel":
                fuel_note = " ".join(x for x in [infos_clean, notes] if x).strip()
                eff_km = eff_km_day if eff_km_day is not None else last_km_day
                matched_fuel_wpts = []
                fuel_pool = [w for w in day_wpts if w["category"] == "fuel"]
                if day_pts:
                    for w in waypoints:
                        if w["category"] == "fuel" and w not in fuel_pool:
                            if min_dist_to_track_km(w["lat"], w["lng"], day_pts)[0] <= 25.0:
                                fuel_pool.append(w)

                text_l = norm_text(f"{place or ''} {fuel_note}")
                for w in fuel_pool:
                    wn = norm_text(w["name"])
                    if (place and norm_text(place) in wn) or name_similarity(fuel_note, w["name"]) >= 0.45 or wn in text_l:
                        matched_fuel_wpts.append(w)
                if not matched_fuel_wpts and place:
                    for brand in ("intermarche", "super u", "leclerc", "carrefour", "total", "relais", "dyneff", "esso", "bp", "casino", "auchan", "eni"):
                        if brand in text_l:
                            for w in fuel_pool:
                                if brand in norm_text(w["name"]) and w not in matched_fuel_wpts:
                                    matched_fuel_wpts.append(w)
                # Si toujours aucun match par nom mais qu'on connaît le km sur la trace, prendre la station la plus proche de ce km
                if not matched_fuel_wpts and fuel_pool and day_pts and eff_km > 0:
                    est_day_km = (trk["gpxKm"] if (trk and trk.get("gpxKm")) else (header_km or 200))
                    target_prog = min(1.0, max(0.0, eff_km / max(1, est_day_km)))
                    fuel_pool_sorted = sorted(
                        fuel_pool,
                        key=lambda w: abs(min_dist_to_track_km(w["lat"], w["lng"], day_pts)[1] - target_prog),
                    )
                    if fuel_pool_sorted:
                        matched_fuel_wpts = [fuel_pool_sorted[0]]
                elif len(matched_fuel_wpts) > 1 and day_pts and eff_km > 0:
                    est_day_km = (trk["gpxKm"] if (trk and trk.get("gpxKm")) else (header_km or 200))
                    target_prog = min(1.0, max(0.0, eff_km / max(1, est_day_km)))
                    matched_fuel_wpts.sort(
                        key=lambda w: abs(min_dist_to_track_km(w["lat"], w["lng"], day_pts)[1] - target_prog)
                    )
                    anchor = matched_fuel_wpts[0]
                    matched_fuel_wpts = [
                        w for w in matched_fuel_wpts
                        if haversine_km(anchor["lat"], anchor["lng"], w["lat"], w["lng"]) <= 18.0
                    ]

                primary_w = matched_fuel_wpts[0] if matched_fuel_wpts else None
                for mw in matched_fuel_wpts:
                    mw["matched"] = True
                    if mw not in day_wpts:
                        day_wpts.append(mw)

                fuel_title = f"Station à {place}" if place else "Faire le plein"
                if primary_w:
                    fuel_title = f"{primary_w['name']} — {place}" if (place and norm_text(place) not in norm_text(primary_w["name"])) else primary_w["name"]

                fuel.append({
                    "km": eff_km,
                    "kmTotal": eff_km_total,
                    "kmSinceFill": eff_km_fill,
                    "source": "excel",
                    "name": fuel_title,
                    "place": place,
                    "note": fuel_note,
                    "alerts": rw["alerts"],
                    "lat": primary_w["lat"] if primary_w else None,
                    "lng": primary_w["lng"] if primary_w else None,
                })

        table_km = max(km_days_excel) if km_days_excel else last_km_day
        day_km = trk["gpxKm"] if (trk and trk.get("gpxKm")) else (header_km if header_km is not None else table_km)
        total_km = max(km_totals_excel) if km_totals_excel else (running_total_km if running_total_km else (final_days[-1]["totalKm"] if final_days else 0))
        end_km_since_fill = km_fills_excel[-1] if km_fills_excel else running_fill_km

        first_sight = next((s for s in steps if s["type"] in ("poi", "departure") and "hébergement" not in s["title"].lower()), None)
        first_meal = next((r for r in restos if r["choice"] and r["meal"] in ("midi", "soir")), None)
        next_title = first_sight["title"] if first_sight else route_label
        next_sub = (
            f"{first_meal['time']} · {first_meal['name']}" + (f" · {first_meal['phone']}" if first_meal.get("phone") else "")
            if first_meal
            else (steps[0]["title"] if steps else route_label)
        )

        if fuel_alerts:
            fuel_advice = " ".join(fuel_alerts)
        elif fuel:
            excel_fuels = [f for f in fuel if f["source"] == "excel"]
            if excel_fuels:
                fuel_advice = " · ".join(f"{f['name']} (km {f['km']})" if f["km"] else f["name"] for f in excel_fuels)
            else:
                fuel_advice = f"{len(fuel)} station(s) repérée(s) sur les points GPS."
        else:
            fuel_advice = "Vérifiez votre niveau de carburant avant le départ."

        if trk:
            map_coords = trk["mapCoords"]
            encoded_track = trk["encoded"]
            track_points_count = trk["pointCount"]
            track_name = trk["name"]
        else:
            poi_pts = [[x["lat"], x["lng"]] for x in (lodgings + restos + fuel) if x.get("lat") and x.get("lng")]
            map_coords = poi_pts[:1] if poi_pts else []
            encoded_track = None
            track_points_count = 0
            track_name = None

        # Stocker temporairement avant la passe 2 (attribution des POIs bonus non matchés)
        final_days.append({
            "code": dc,
            "route": route_label,
            "sections": rd["sections"],
            "km": day_km,
            "tableKm": table_km,
            "totalKm": total_km,
            "dur": (trk["gpxDur"] if (trk and trk.get("gpxDur")) else None) or header_dur or ("Liaison" if dc == "J0" else ("Retour" if not trk else "")),
            "startKmSinceFill": start_km_since_fill,
            "endKmSinceFill": end_km_since_fill,
            "mapCoords": map_coords,
            "encodedTrack": encoded_track,
            "trackPointsCount": track_points_count,
            "trackName": track_name,
            "nextStop": {"title": next_title, "sub": next_sub},
            "shortcut": shortcuts[0] if shortcuts else None,
            "lodgingAdvice": " ".join(lodging_advice) if lodging_advice else None,
            "fuelAdvice": fuel_advice,
            "fuelAlerts": fuel_alerts,
            "restos": restos,
            "lodgings": lodgings,
            "fuel": fuel,
            "steps": steps,
            "gpxWaypoints": [],
            "_dayWpts": day_wpts,
            "_dayPts": day_pts,
        })

    # --- PASSE 2 : Propager les couches sym apprises puis injecter les POIs bonus (non matchés sur AUCUN jour) ---
    propagate_sym_categories(waypoints)

    for d_obj in final_days:
        day_wpts = d_obj.pop("_dayWpts")
        day_pts = d_obj.pop("_dayPts")
        day_km = d_obj["km"]

        bonus_restos = []
        bonus_lodgings = []
        bonus_fuel = []

        for w in day_wpts:
            if w["matched"] or not w["fromPointsFile"]:
                continue
            if w["category"] == "lodging":
                bonus_lodgings.append({
                    "choice": False,
                    "source": "gpx_bonus",
                    "time": "Point GPS ajouté" + (f" · {w['desc']}" if w["desc"] else ""),
                    "name": w["name"],
                    "place": None,
                    "note": w["desc"] or "Hébergement repéré sur le fichier Points GPS.",
                    "phone": None,
                    "lat": w["lat"],
                    "lng": w["lng"],
                    "gpxDesc": w["desc"],
                })
                report["bonusWaypointsAdded"] += 1
            elif w["category"] in ("resto", "cafe", "grocery"):
                slot = "cafe" if w["category"] == "cafe" else ("courses" if w["category"] == "grocery" else "bonus")
                label = "Café (Point GPS)" if slot == "cafe" else ("Courses (Point GPS)" if slot == "courses" else "Resto (Point GPS)")
                bonus_restos.append({
                    "meal": slot,
                    "choice": False,
                    "source": "gpx_bonus",
                    "time": label,
                    "name": w["name"],
                    "place": None,
                    "note": w["desc"] or "Adresse repérée sur le fichier Points GPS.",
                    "phone": None,
                    "lat": w["lat"],
                    "lng": w["lng"],
                    "gpxDesc": w["desc"],
                })
                report["bonusWaypointsAdded"] += 1
            elif w["category"] == "fuel":
                approx_km = 0
                if day_pts and day_km > 0:
                    _, prog = min_dist_to_track_km(w["lat"], w["lng"], day_pts)
                    approx_km = int(round(prog * day_km))
                bonus_fuel.append({
                    "km": approx_km,
                    "kmTotal": None,
                    "kmSinceFill": None,
                    "source": "gpx_bonus",
                    "name": w["name"],
                    "place": None,
                    "note": w["desc"] or "Station supplémentaire repérée sur le fichier Points GPS.",
                    "alerts": [],
                    "lat": w["lat"],
                    "lng": w["lng"],
                })
                report["bonusWaypointsAdded"] += 1

        d_obj["restos"].extend(bonus_restos)
        d_obj["lodgings"].extend(bonus_lodgings)
        d_obj["fuel"].extend(sorted(bonus_fuel, key=lambda x: x["km"]))

        # Mettre à jour gpxWaypoints avec les catégories finales apprises
        d_obj["gpxWaypoints"] = [
            {
                "name": w["rawName"],
                "desc": w["desc"],
                "sym": w["sym"],
                "category": w["category"],
                "lat": w["lat"],
                "lng": w["lng"],
            }
            for w in day_wpts
        ]

    report["daysParsed"] = len(final_days)
    if ignored_before_first_day:
        report["warnings"].append(
            f"{ignored_before_first_day} ligne(s) ignorée(s) avant le premier bandeau de journée."
        )
    if not final_days:
        report["warnings"].append("CRITIQUE : aucune journée parsée dans le fichier Excel (vérifier les codes J1/J2... et les bandeaux).")
    orphan_tracks = sorted(set(tracks.keys()) - set(day_codes))
    if orphan_tracks:
        report["warnings"].append(
            f"Traces GPX non associées à un jour Excel : {', '.join(orphan_tracks)}."
        )
    missing_tracks = [
        d["code"] for d in final_days
        if not d["encodedTrack"] and d["code"] != "J0" and (d["km"] or 0) > 10
    ]
    if missing_tracks:
        report["warnings"].append(
            f"Jours avec kilométrage mais sans trace GPX : {', '.join(missing_tracks)}."
        )

    total_km_all = max((d["totalKm"] for d in final_days), default=0)
    riding_days_count = sum(1 for d in final_days if d["encodedTrack"])

    guide_obj = {
        "schemaVersion": 1,
        "id": guide_id,
        "title": title,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sourceExcel": os.path.basename(excel_path),
        "ridingDays": riding_days_count,
        "totalKm": total_km_all,
        "days": final_days,
    }

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(guide_obj, f, ensure_ascii=False, separators=(",", ":"))

    # Met à jour guides/versions.json (fichier minuscule lu par l'appli pour savoir quoi retélécharger)
    try:
        vpath = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(out_path))), "versions.json")
        versions = {}
        if os.path.exists(vpath):
            with open(vpath, encoding="utf-8") as vf:
                versions = json.load(vf)
        versions[guide_id] = guide_obj["generatedAt"]
        with open(vpath, "w", encoding="utf-8") as vf:
            json.dump(versions, vf, indent=2)
    except Exception as e:
        print("Avertissement : versions.json non mis à jour :", e)

    return guide_obj, report


def main():
    p = argparse.ArgumentParser(description="Convertit un guide moto (.xlsm + .gpx) en guide.json")
    p.add_argument("--id", required=True, help="Identifiant du guide (ex: rga)")
    p.add_argument("--title", required=True, help="Titre affiché du guide")
    p.add_argument("--excel", required=True, help="Chemin vers le fichier .xlsm ou .xlsx")
    p.add_argument("--gpx-dir", required=True, help="Dossier contenant les .gpx")
    p.add_argument("--out", required=True, help="Chemin de sortie du .json")
    p.add_argument("--report", help="Chemin optionnel pour sauvegarder le rapport de contrôle JSON")
    p.add_argument("--strict", action="store_true", help="Échoue (code 2) si aucune journée parsée ou avertissement critique")
    args = p.parse_args()

    guide_obj, report = build_guide(args.id, args.title, args.excel, args.gpx_dir, args.out)
    sz = os.path.getsize(args.out)

    print(f"OK -> {args.out} ({sz / 1024:.1f} KB) [Excel {report['excelTemplate']}, en-tête L{report['headerRow']}]")
    print(f"Feuille Excel : {report['sheetName']} | Jours : {report['daysParsed']} | Traces GPX : {', '.join(report['tracksLoaded'])}")
    print(f"Waypoints GPX : {report['totalGpxWaypoints']} | Matchés Excel : {report['matchedExcelPlaces']} | Bonus GPX ajoutés : {report['bonusWaypointsAdded']}")
    if report["warnings"]:
        print(f"Avertissements ({len(report['warnings'])}) :")
        for w in report["warnings"]:
            print(f"  ! {w}")
    if report["redAlertsDetected"]:
        print(f"Alertes rouges détectées ({len(report['redAlertsDetected'])}) :")
        for al in report["redAlertsDetected"]:
            print(f"  - [{al['day']}] {al['step']}: {al['text'][:90]}")
    if report["unmatchedExcelPlaces"]:
        print(f"Adresses Excel sans point GPX exact ({len(report['unmatchedExcelPlaces'])}) :")
        for u in report["unmatchedExcelPlaces"]:
            print(f"  - [{u['day']}] ({u['type']}) {u['name']}")

    if args.report:
        with open(args.report, "w", encoding="utf-8") as rf:
            json.dump(report, rf, ensure_ascii=False, indent=2)

    if args.strict and report["daysParsed"] == 0:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
