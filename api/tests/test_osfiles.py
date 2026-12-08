"""`osfiles` (G187): the file calls Windows lacks, each with a Windows form that keeps the same promise."""
from __future__ import annotations

import errno
import os
import sys

import pytest

from api.services import osfiles


def test_a_link_is_never_opened_through(tmp_path):
    target = tmp_path / "bank" / "page.md"
    target.parent.mkdir()
    target.write_text("in the bank\n", encoding="utf-8")
    link = tmp_path / "planted.json"
    try:
        os.symlink(target, link)
    except OSError:
        pytest.skip("this account may not make a symlink")
    assert osfiles.is_link(link) and not osfiles.is_link(target) and not osfiles.is_link(tmp_path / "absent")
    with pytest.raises(OSError) as refused:
        osfiles.open_nofollow(link, os.O_RDONLY)
    assert refused.value.errno in (errno.ELOOP, errno.EMLINK)
    with pytest.raises(OSError):
        osfiles.open_nofollow(link, os.O_WRONLY)
    assert target.read_text(encoding="utf-8") == "in the bank\n"


def test_a_plain_file_opens_and_is_created_private(tmp_path):
    path = tmp_path / "state.json"
    fd = osfiles.open_nofollow(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        osfiles.make_private(fd)
        os.write(fd, b"{}")
    finally:
        os.close(fd)
    assert path.read_bytes() == b"{}"
    if sys.platform != "win32":
        assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        osfiles.open_nofollow(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)


def test_disk_bytes_is_blocks_where_reported_and_length_where_not(tmp_path):
    path = tmp_path / "f"
    path.write_bytes(b"x" * 5000)
    st = path.stat()
    assert osfiles.disk_bytes(st) == (st.st_blocks * 512 if hasattr(st, "st_blocks") else 5000)

    class NoBlocks:
        st_size = 5000

    assert osfiles.disk_bytes(NoBlocks()) == 5000
