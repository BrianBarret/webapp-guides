#!/usr/bin/env python3
"""
Audit en lot de tous les fichiers .xlsm / .xlsx (et dossiers GPX associés)
avant conversion avec build_guide.py. Ne modifie aucun fichier source.

Usage :
  python audit_guides.py "chemin/vers/dossier_guides"
  python audit_guides.py "chemin/vers/dossier_guides" --json audit.json --md audit.md
"""

import argparse
import json
import os
from collections import Counter

import build_guide as bg


def find_excel_files(root_dir: str):
    files = []
    for dp, _, names in os.walk(root_dir):
        for fn in sorted(names):
            if fn.startswith("~$"):
                continue
            if fn.lower().endswith((".xlsm", ".xlsx")):
                files.append(os.path.join(dp, fn))
    return files


def find_nearby_gpx_dir(excel_path: str, root_dir: str):
    """Cherche un dossier GPX dans le dossier du fichier Excel ou un dossier frère correspondant."""
    parent = os.path.dirname(excel_path)
    # 1. GPX directement dans le dossier du .xlsm (ou un sous-dossier)
    for dp, _, names in os.walk(parent):
        if any(n.lower().endswith(".gpx") for n in names):
            return parent

    # 2. Dossier frère (ex: Guide-moto-RGA-... + GPX-RGA-...)
    grand = os.path.dirname(parent)
    if os.path.abspath(parent) != os.path.abspath(root_dir) and os.path.isdir(grand):
        base_tokens = set(bg.norm_text(os.path.basename(parent)).split()) - {"guide", "moto", "gpx", "classique"}
        best_dir = None
        best_score = 0
        for entry in sorted(os.listdir(grand)):
            cand = os.path.join(grand, entry)
            if not os.path.isdir(cand) or cand == parent:
                continue
            has_gpx = any(
                n.lower().endswith(".gpx")
                for _, _, fns in os.walk(cand)
                for n in fns
            )
            if not has_gpx:
                continue
            cand_tokens = set(bg.norm_text(entry).split())
            score = len(base_tokens & cand_tokens)
            if "gpx" in entry.lower() and score > best_score:
                best_score = score
                best_dir = cand
        if best_dir:
            return best_dir
    return None


def audit_excel_file(excel_path: str, root_dir: str):
    rel = os.path.relpath(excel_path, root_dir)
    res = {
        "file": rel,
        "status": "OK",
        "sheetName": None,
        "planningSheetFound": False,
        "allSheets": [],
        "template": None,
        "headerRow": None,
        "headers": [],
        "days": [],
        "rowsCount": 0,
        "ignoredBeforeFirstDay": 0,
        "badDayValues": [],
        "badTimeValues": [],
        "categories": [],
        "emptyFormulas": 0,
        "redAlertsCount": 0,
        "gpxDir": None,
        "gpxTracks": [],
        "warnings": [],
    }

    try:
        sheet_name, cmap, grid, reds, banner_rows, raw_col_a, max_row = bg.read_planning_sheet(excel_path)
    except Exception as exc:
        res["status"] = "ERREUR"
        res["warnings"].append(f"Lecture impossible : {exc}")
        return res

    res["sheetName"] = sheet_name
    res["planningSheetFound"] = cmap.get("planningFound", False)
    res["allSheets"] = cmap.get("allSheets", [])
    res["template"] = cmap["template"]
    res["headerRow"] = cmap.get("headerRow", 1)
    res["headers"] = cmap.get("headersFound", [])
    res["emptyFormulas"] = len(cmap.get("emptyFormulaCells", []))

    if not res["planningSheetFound"]:
        res["warnings"].append(f"Pas d'onglet 'Planning' (repli sur '{sheet_name}')")
    if cmap.get("headerHits", 0) < 2:
        res["warnings"].append(f"En-têtes peu reconnus en L{res['headerRow']}")
    if res["emptyFormulas"]:
        res["warnings"].append(f"{res['emptyFormulas']} formule(s) sans valeur cachée")

    days_seen = []
    current_day = None
    cats = Counter()
    bad_days = []
    bad_times = []

    for r in range(cmap["startRow"], max_row + 1):
        a = bg.clean_inline(grid.get((cmap["day"], r), ""))
        c = bg.clean_spaces(grid.get((cmap["step"], r), ""))
        d = bg.clean_inline(grid.get((cmap["place"], r), ""))
        e = grid.get((cmap["timeStart"], r), "") if cmap["timeStart"] else ""
        f = grid.get((cmap["timeEnd"], r), "") if cmap["timeEnd"] else ""
        g = bg.clean_spaces(grid.get((cmap["infos"], r), "")) if cmap["infos"] else ""
        h = bg.clean_spaces(grid.get((cmap["notes"], r), "")) if cmap["notes"] else ""
        i_km = bg.to_int_or_none(grid.get((cmap["kmDay"], r))) if cmap["kmDay"] else None
        cat = bg.clean_inline(grid.get((cmap["category"], r), "")) if cmap["category"] else ""

        if g == "-":
            g = ""
        if h == "-":
            h = ""

        if not any([c, d, g, h, cat, i_km is not None]):
            continue

        parsed_a = bg.parse_day_code(a)
        parsed_raw = bg.parse_day_code(raw_col_a.get(r, ""))
        if a and not parsed_a and len(bad_days) < 10:
            bad_days.append(f"L{r}:{a}")

        is_banner = (r in banner_rows) or (
            bool(parsed_raw) and not g and not h and not cat and i_km is None
        )
        if is_banner:
            dc = parsed_a or current_day or "J0"
            if dc not in days_seen:
                days_seen.append(dc)
            current_day = dc
            continue

        if current_day is None:
            res["ignoredBeforeFirstDay"] += 1
            continue

        res["rowsCount"] += 1
        if cat:
            cats[cat] += 1
        for col in (cmap["step"], cmap["infos"], cmap["notes"]):
            if col and (col, r) in reds:
                res["redAlertsCount"] += len(reds[(col, r)])
        for label, tv in (("debut", e), ("fin", f)):
            ts = bg.clean_inline(str(tv))
            if ts and ts != "-" and bg.excel_time_to_str(ts) is None and len(bad_times) < 8:
                bad_times.append(f"L{r}({label}):{ts}")

    res["days"] = days_seen
    res["categories"] = sorted(cats.keys())
    res["badDayValues"] = bad_days
    res["badTimeValues"] = bad_times

    if not days_seen:
        res["warnings"].append("Aucune journée (J1/J2...) détectée")
    if res["ignoredBeforeFirstDay"]:
        res["warnings"].append(f"{res['ignoredBeforeFirstDay']} ligne(s) avant le 1er jour")
    if bad_days:
        res["warnings"].append(f"Codes jour non reconnus: {', '.join(bad_days[:4])}")
    if bad_times:
        res["warnings"].append(f"Heures non reconnues: {', '.join(bad_times[:4])}")

    gpx_dir = find_nearby_gpx_dir(excel_path, root_dir)
    if gpx_dir:
        res["gpxDir"] = os.path.relpath(gpx_dir, root_dir)
        try:
            tracks, _ = bg.load_gpx_folder(gpx_dir)
            res["gpxTracks"] = sorted(tracks.keys())
            missing = [d for d in days_seen if d != "J0" and d not in tracks]
            if missing and not tracks:
                res["warnings"].append("Dossier GPX trouvé mais 0 trace Jx reconnue")
        except Exception as exc:
            res["warnings"].append(f"Erreur lecture GPX : {exc}")

    if not days_seen or not res["rowsCount"]:
        res["status"] = "ERREUR"
    elif res["warnings"]:
        res["status"] = "ATTENTION"

    return res


def render_markdown(results):
    lines = [
        "# Audit des fichiers Excel / GPX",
        "",
        "| Fichier | Statut | Gabarit | En-tête | Onglet | Jours | Lignes | GPX | Alertes / Remarques |",
        "|---|---|---|---|---|---:|---:|---|---|",
    ]
    for r in results:
        warn = "; ".join(r["warnings"]) if r["warnings"] else "RAS"
        gpx = f"{len(r['gpxTracks'])} trace(s)" if r["gpxDir"] else "—"
        lines.append(
            f"| `{r['file']}` | **{r['status']}** | {r['template'] or '-'} | L{r['headerRow'] or '-'} | "
            f"`{r['sheetName'] or '-'}` | {len(r['days'])} | {r['rowsCount']} | {gpx} | {warn} |"
        )
    return "\n".join(lines) + "\n"


def main():
    p = argparse.ArgumentParser(description="Audite en lot des fichiers .xlsm/.xlsx de guides moto")
    p.add_argument("root", help="Dossier contenant les guides (.xlsm/.xlsx et éventuels .gpx)")
    p.add_argument("--json", help="Chemin optionnel pour enregistrer le rapport complet JSON")
    p.add_argument("--md", help="Chemin optionnel pour enregistrer le tableau Markdown")
    args = p.parse_args()

    excel_files = find_excel_files(args.root)
    if not excel_files:
        print(f"Aucun fichier .xlsm/.xlsx trouvé dans : {args.root}")
        raise SystemExit(1)

    results = [audit_excel_file(f, args.root) for f in excel_files]

    header_signatures = Counter(tuple(r["headers"]) for r in results if r["headers"])
    all_categories = sorted({c for r in results for c in r["categories"]})
    counts = Counter(r["status"] for r in results)

    print(f"Fichiers analysés : {len(results)} (OK={counts['OK']}, ATTENTION={counts['ATTENTION']}, ERREUR={counts['ERREUR']})")
    print("-" * 90)
    for r in results:
        gpx_info = f"GPX:{len(r['gpxTracks'])}" if r["gpxDir"] else "GPX:aucun"
        warn_txt = " | ".join(r["warnings"]) if r["warnings"] else "RAS"
        print(f"[{r['status']:9}] {r['file']} -> {r['template']} L{r['headerRow']} '{r['sheetName']}' | {len(r['days'])}j, {r['rowsCount']} lig | {gpx_info} | {warn_txt}")

    print("-" * 90)
    print(f"Jeux d'en-têtes distincts ({len(header_signatures)}) :")
    for hdrs, n in header_signatures.most_common():
        print(f"  ({n}x) {' | '.join(hdrs)}")

    print(f"Catégories Excel rencontrées ({len(all_categories)}) : {', '.join(all_categories) or 'aucune'}")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as jf:
            json.dump(results, jf, ensure_ascii=False, indent=2)
        print(f"Rapport JSON -> {args.json}")

    if args.md:
        with open(args.md, "w", encoding="utf-8") as mf:
            mf.write(render_markdown(results))
        print(f"Rapport Markdown -> {args.md}")


if __name__ == "__main__":
    main()
