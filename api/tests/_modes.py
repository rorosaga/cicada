"""Mode bits as a test asserts them (G187). Windows keeps none (a file reads 0o666, a folder 0o777): there a file is
private by its place under the person's profile, so a mode assertion holds trivially and the product's own checks go
through ``osproc.others_can_read``."""
from __future__ import annotations

import os
from pathlib import Path


def has_mode(path, want: int) -> bool:
    return os.name == "nt" or (Path(path).stat().st_mode & 0o777) == want
