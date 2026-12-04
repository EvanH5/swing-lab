"""Label corrections for sessions whose club name or notes were typed wrong while logging.

Raw data is never edited (data/raw/ stays exactly as the logger wrote it). Instead, the table
scripts read data/session_corrections.csv and show the corrected club / notes:

    session,swing,club,notes,reason
    2026-11-08_7iron_01,,Approach Wedge,Step 6 Health Check,logged with the wrong --club

swing blank = applies to the whole session (session.json and every swing row);
a swing number = only that swing's notes/club. Empty club or notes = leave as logged.
Used by tools/vault_tables.py, analysis/notebook_figures.py and analysis/swing_set.py.
"""
import csv
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "data" / "session_corrections.csv"


def load(path=FILE):
    out = {}
    if not Path(path).exists():
        return out
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = (r.get("session", "").strip(), (r.get("swing") or "").strip())
            out[key] = {k: (r.get(k) or "").strip() for k in ("club", "notes")}
    return out


def apply(corr, session, d, swing=None):
    """Correct d['club'] / d['notes'] in place.

    swing=None: d is the session (session.json); the session row's club and notes apply.
    swing=N:    d is a swing row; the session row's club applies, and a row for that swing
                can set its club and notes (session notes are not copied onto swings).
    """
    s = corr.get((session, ""))
    if s:
        if s["club"]:
            d["club"] = s["club"]
        if swing is None and s["notes"]:
            d["notes"] = s["notes"]
    w = corr.get((session, str(swing))) if swing is not None else None
    if w:
        if w["club"]:
            d["club"] = w["club"]
        if w["notes"]:
            d["notes"] = w["notes"]
    return d
