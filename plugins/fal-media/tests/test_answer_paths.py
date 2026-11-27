"""Which places of a fal answer hold a preview rather than a file the job made."""

from __future__ import annotations

import pytest
from falkit.answer_paths import is_preview_path


class TestPreviewPaths:
    @pytest.mark.parametrize(
        "path", ["previews[0].preview_url", "previews[12]", "result.previews[1].url", "preview_url"]
    )
    def test_a_link_under_a_preview_key_is_a_preview(self, path: str) -> None:
        assert is_preview_path(path)

    @pytest.mark.parametrize(
        "path", ["result.images[0].url", "media[0].url", "preview", "previewsx[0].url", "?", ""]
    )
    def test_a_link_anywhere_else_is_not(self, path: str) -> None:
        assert not is_preview_path(path)

    def test_a_path_that_is_not_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match="path must be a text, got int"):
            is_preview_path(3)  # type: ignore[arg-type]
