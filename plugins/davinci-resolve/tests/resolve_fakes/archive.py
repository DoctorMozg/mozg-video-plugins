"""Project backups as Resolve writes them."""

from __future__ import annotations

import io
import zipfile


def make_drp(entries: dict[str, bytes] | None = None) -> bytes:
    """A project backup as Resolve writes it: a zip archive whose first entry is project.xml."""
    files = {"project.xml": b"<project/>"} if entries is None else entries
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(zipfile.ZipInfo(name, date_time=(2026, 10, 19, 6, 0, 0)), data)
    return buffer.getvalue()


DRP = make_drp()
