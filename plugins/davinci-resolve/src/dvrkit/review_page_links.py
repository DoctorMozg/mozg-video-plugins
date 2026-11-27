"""Links the files a section shows, the way the page reads them: relative to review/."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dvrkit.cli_io import shown_path
from dvrkit.report import quoted
from dvrkit.review_page_io import ReviewFolder

LOG = logging.getLogger(__name__)


class FileLinks:
    """Gives the link of a file that is on disk and says nothing of one that is not."""

    def __init__(self, folder: ReviewFolder) -> None:
        if not isinstance(folder, ReviewFolder):
            raise ValueError(f"folder must be a ReviewFolder, got {quoted(folder)}")
        self._folder = folder

    def link(self, path: Path) -> str | None:
        """The link of `path` from review/ with forward slashes; None when it is no file."""
        if not isinstance(path, Path):
            raise ValueError(f"path must be a Path, got {quoted(path)}")
        # The review folder stands at the real path of the film, so a link has to start there too.
        real = Path(os.path.realpath(path))
        if not real.is_file():
            LOG.warning(
                "%s is not a file on disk, so the page gets no link to it", shown_path(path)
            )
            return None
        return self._folder.link(real)
