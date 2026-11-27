"""SHT-058 to SHT-061 on a music video whose first frames were judged for the face, 2026-11-01.

The package is the one the frames were drawn from; names, paths and unread texts are replaced.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from dramakit.catalog import Catalog
from dramakit.package import Package
from dramakit.package_loader import read_package
from dramakit.strict_json import read_json_file
from dramakit.subject import Subject
from vocab_docs import found

PACKAGE = Path(__file__).parent / "packages" / "rejected-frames.json"
PLACE = re.compile(r"(shots|assets)\[(\d+)\]")
# What each rule flagged when the frames were judged; a rule that drops one does so on purpose.
FLAGGED = {
    "vocab.face_source_turn": {"ff-verse1", "ff-tail"},
    "vocab.face_source_distance": set(),
    "vocab.face_source_mouth": {
        "ff-chorus1",
        "ff-verse2",
        "ff-chorus2",
        "ff-chorus2-lights",
        "ff-chorus3",
        "ff-chorus3-shard",
    },
    "vocab.performance_variety": {"ff-chorus1"},
}
REJECTED = {"ff-verse1", "ff-chorus1", "ff-verse2", "ff-chorus3-shard", "ff-outro"}
# Medium, facing the lens, lips closed: it breaks none of the four rules; its cause lies elsewhere.
MISSED = "ff-outro"


@pytest.fixture(scope="module")
def judged(shipped_catalog: Catalog) -> Subject:
    source = "the package of the judged frames"
    return Subject(read_package(read_json_file(PACKAGE, source), source), None, shipped_catalog)


def frame_at(package: Package, path: str) -> str | None:
    """The first frame a finding points at: that of its shot, or the frame whose brief it reads."""
    place = PLACE.match(path)
    assert place is not None, f"a finding at {path} names no shot or asset"
    kind, index = place.group(1), int(place.group(2))
    return package.shots[index].first_frame if kind == "shots" else package.assets[index].id


def flagged_by(check: str, subject: Subject) -> set[str | None]:
    return {frame_at(subject.package, issue.path) for issue in found(check, subject)}


class TestJudgedFrames:
    @pytest.mark.parametrize("check", sorted(FLAGGED))
    def test_each_rule_flags_the_frames_it_flagged_when_they_were_judged(
        self, judged: Subject, check: str
    ) -> None:
        assert flagged_by(check, judged) == FLAGGED[check]

    def test_every_rejected_frame_but_one_is_flagged(self, judged: Subject) -> None:
        flagged = set().union(*(flagged_by(check, judged) for check in FLAGGED))

        assert REJECTED - flagged == {MISSED}

    def test_the_package_holds_the_nine_frames_that_were_judged(self, judged: Subject) -> None:
        frames = {asset.id for asset in judged.package.assets if asset.is_first_frame}

        assert frames >= REJECTED
        assert len(frames) == 9
