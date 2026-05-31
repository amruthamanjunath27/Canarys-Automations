"""Copy the HourlyRecruit master logo into every sub-app's logo slot.

Run once after saving the master logo to:
    launcher/static/hourlyrecruit-logo.png

Usage:
    python setup_branding.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MASTER = ROOT / "launcher" / "static" / "logo.png"

TARGETS = [
    ROOT / "ats2026" / "static" / "logo.png",
    ROOT / "Talentwiz" / "TalentWiz" / "static" / "logo.png",
    ROOT / "voiceagent" / "static" / "images" / "logo.png",
]


def main() -> int:
    if not MASTER.exists():
        print(f"ERROR: master logo missing at {MASTER}")
        print("Save the HourlyRecruit PNG to that path, then rerun this script.")
        return 1

    for target in TARGETS:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(MASTER, target)
        print(f"  wrote {target.relative_to(ROOT)}")

    print(f"\nDone. {len(TARGETS)} logos replaced from {MASTER.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
