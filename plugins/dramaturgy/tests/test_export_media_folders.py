"""The folder of the film that each request of a generation plan puts its files in."""

from __future__ import annotations

from dataclasses import replace

import pytest
from dramakit.export_media_folders import out_of, placed
from dramakit.export_requests import Request, RequestKind


def request_of(kind: RequestKind, request_id: str = "r1") -> Request:
    return Request(
        id=request_id, kind=kind, endpoint="vendor/model", input={"prompt": "x"}, origin="parts[0]"
    )


class TestWhereAKindGoes:
    @pytest.mark.parametrize(
        ("kind", "request_id", "folder"),
        [
            pytest.param(RequestKind.IMAGE, "harbour-plate", "media/plates", id="a plate"),
            pytest.param(RequestKind.SPEECH, "narration_s01", "media/audio/voice", id="a voice"),
            pytest.param(RequestKind.MUSIC, "cue_bed", "media/audio/music", id="a cue"),
            pytest.param(RequestKind.VIDEO, "s01", "media/takes/s01", id="a take"),
        ],
    )
    def test_each_kind_has_its_own_folder(
        self, kind: RequestKind, request_id: str, folder: str
    ) -> None:
        assert out_of(request_of(kind, request_id), frozenset()) == folder

    def test_each_shot_has_a_folder_of_its_own(self) -> None:
        folders = {out_of(request_of(RequestKind.VIDEO, name), frozenset()) for name in ("a", "b")}

        assert folders == {"media/takes/a", "media/takes/b"}

    def test_a_drawn_first_frame_is_no_plate(self) -> None:
        frame = request_of(RequestKind.IMAGE, "frame-1")

        assert out_of(frame, frozenset({"frame-1"})) == "media/frames"

    def test_a_plate_beside_a_first_frame_stays_a_plate(self) -> None:
        plate = request_of(RequestKind.IMAGE, "harbour-plate")

        assert out_of(plate, frozenset({"frame-1"})) == "media/plates"

    def test_only_an_image_can_be_a_first_frame(self) -> None:
        shot = request_of(RequestKind.VIDEO, "frame-1")

        assert out_of(shot, frozenset({"frame-1"})) == "media/takes/frame-1"


class TestPlacingRequests:
    def test_every_request_gets_its_folder_in_the_order_it_came(self) -> None:
        found = placed(
            [request_of(RequestKind.IMAGE, "p"), request_of(RequestKind.VIDEO, "s")], frozenset()
        )

        assert [(each.id, each.out) for each in found] == [
            ("p", "media/plates"),
            ("s", "media/takes/s"),
        ]

    def test_nothing_else_of_a_request_changes(self) -> None:
        before = request_of(RequestKind.MUSIC, "bed")

        (after,) = placed([before], frozenset())

        assert after.as_dict() == {**before.as_dict(), "out": "media/audio/music"}

    def test_no_requests_are_no_folders(self) -> None:
        assert placed([], frozenset()) == []


class TestTheRequestAsTheContractStatesIt:
    def test_a_request_with_a_folder_writes_out_between_its_links_and_its_priority(self) -> None:
        request = replace(
            request_of(RequestKind.IMAGE), links={"asset_id": "p"}, priority=1, out="media/plates"
        )

        assert list(request.as_dict()) == [
            "id",
            "kind",
            "endpoint",
            "input",
            "links",
            "out",
            "priority",
        ]

    def test_a_request_without_one_writes_no_out(self) -> None:
        assert "out" not in request_of(RequestKind.IMAGE).as_dict()
