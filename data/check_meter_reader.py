"""Accuracy check of tools/meter_reader.py on data/meter_photos (build step 6).

    python data/check_meter_reader.py

labels.csv columns: file,reading_kwh   (true reading; serials already blurred in the photos)
Makes real API calls (one per photo). Photos are kept (keep_photo=True).
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
from tools.meter_reader import read_meter  # noqa: E402

PHOTOS = Path(__file__).resolve().parent / "meter_photos"


def main() -> None:
    labels = PHOTOS / "labels.csv"
    if not labels.exists():
        raise SystemExit("data/meter_photos/labels.csv not found (columns: file,reading_kwh)")
    rows = list(csv.DictReader(open(labels, encoding="utf-8")))
    exact = refused = 0
    for r in rows:
        out = read_meter(PHOTOS / r["file"], keep_photo=True)
        truth = int(r["reading_kwh"])
        got = out.get("reading_kwh")
        ok = out.get("ok") and got == truth
        exact += bool(ok)
        refused += not out.get("ok")
        print(f"{r['file']:<28} truth {truth:>7}  read {got if got is not None else '-':>7}  "
              f"{'OK' if ok else ('asked to retype' if not out.get('ok') else 'WRONG')}  {out.get('error', '')}")
    wrong = len(rows) - exact - refused
    print(f"\n{len(rows)} photos: {exact} exact, {refused} refused (asked to retype or confirm), {wrong} wrong")


if __name__ == "__main__":
    main()
