"""Find an app source file wherever the SwiftPM targets put it.

The app's sources are split across targets (`Sources/CicadaApp`, `Sources/CicadaUI`, ...) and a file can move from one to
another; a test that reads one by a fixed `Sources/CicadaApp/...` path breaks the day it moves (Dev CI, 2026-12-05,
after the CicadaUI split). `app_source("Theme/Copy+SleepV5.swift")` takes the path under a target and returns the first
that exists, in any target; a missing file raises FileNotFoundError naming every place it looked.
"""
from __future__ import annotations

from pathlib import Path

SOURCES = Path(__file__).resolve().parents[2] / "app" / "CicadaApp" / "Sources"


def app_source(rel: str) -> Path:
    found = [t / rel for t in sorted(SOURCES.glob("*")) if (t / rel).exists()]
    if not found:
        raise FileNotFoundError(f"{rel} is in no target under {SOURCES}")
    return found[0]
