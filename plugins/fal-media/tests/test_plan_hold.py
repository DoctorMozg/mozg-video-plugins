"""A request is held while a picture it takes by `@ref:`, or a take it cuts from, has an open
blocker or is to be redone."""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

import pytest
from fal_plan_docs import (
    CLIP,
    CLIP_A1,
    CLIP_A2,
    FILE_URL,
    LINK,
    OTHER_LINK,
    PIER,
    PLATE,
    Call,
    Json,
    MakeFile,
    clip_from,
    linked,
    plan_of,
    plate,
    request,
    status_for,
)
from fal_qc_docs import Fault, lay, record_of, verdict
from fal_review_docs import PICTURE, digest
from falkit.journal_rows import Row
from falkit.plan_hold import NO_HOLDS, Hold, QcReader, holds_of, journal_qc, mark_held
from falkit.qc_record import FileQc, QcRecord

SHA = digest(PICTURE)
SUPPORT = Fault("support")
SIGN = Fault("sign", "major")
JUDGED = verdict(10.0, "judge", "redo", sha256=SHA)


@pytest.fixture
def picture(make_file: MakeFile) -> Path:
    return make_file("generated/plate.png", PICTURE)


def made(
    picture: Path,
    call: str = "p1",
    payload: Json = PIER,
    /,
    *,
    sha256: str | None = SHA,
    path: str | None = None,
    link: str | None = LINK,
) -> Call:
    """The verified call of the plate, with its fetched file and the link `@ref:` gives."""
    return Call(
        call,
        PLATE,
        payload,
        url=FILE_URL if link is not None else None,
        file_url=link,
        file_path=str(picture) if path is None else path,
        file_sha256=sha256,
    )


def holds(picture: Path, *rows: Row, requests: tuple[Json, ...] | None = None) -> dict[str, Hold]:
    document = plan_of(*(requests or (plate(), clip_from("plate"))))
    status = status_for(document, made(picture))
    return dict(holds_of(status, journal_qc(rows)))


class TestANumberedPicture:
    @pytest.fixture
    def pair(self, picture: Path, make_file: MakeFile) -> tuple[Path, Path]:
        return picture, make_file("generated/plate-2.png", b"the second picture")

    def held_by_number(self, pair: tuple[Path, Path], number: int) -> dict[str, Hold]:
        first, second = pair
        lay(first, record_of("flag", SUPPORT, sha256=SHA))
        call = replace(
            made(first),
            more_files=((str(second), digest(b"the second picture"), OTHER_LINK),),
        )
        taker = request(
            id="shot", depends_on=["plate"], input={"image_urls": [f"@ref:plate#{number}"]}
        )
        status = status_for(plan_of(plate(), taker), call)
        return dict(holds_of(status, journal_qc([JUDGED])))

    def test_a_blocker_on_the_picture_taken_holds_the_request(
        self, pair: tuple[Path, Path]
    ) -> None:
        assert self.held_by_number(pair, 1) == {
            "shot": Hold("shot", "plate", str(pair[0]), "support")
        }

    def test_a_blocker_on_another_picture_of_the_call_holds_nothing(
        self, pair: tuple[Path, Path]
    ) -> None:
        assert self.held_by_number(pair, 2) == {}


class TestWhatHoldsARequest:
    def test_a_blocker_on_the_picture_holds_the_request_that_takes_it(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))

        assert holds(picture, JUDGED) == {"shot": Hold("shot", "plate", str(picture), "support")}

    def test_the_hold_names_the_file_and_the_finding(self, picture: Path) -> None:
        assert Hold("shot", "plate", str(picture), "support").reason == (
            "held by plate.png: support"
        )

    def test_an_issue_shows_and_holds_nothing(self, picture: Path) -> None:
        lay(picture, record_of("flag", SIGN, sha256=SHA))

        assert holds(picture, JUDGED) == {}

    def test_a_picture_the_judge_passed_holds_nothing(self, picture: Path) -> None:
        lay(picture, record_of("pass", sha256=SHA))

        assert holds(picture, verdict(10.0, "judge", sha256=SHA)) == {}

    def test_a_picture_nobody_judged_holds_nothing(self, picture: Path) -> None:
        assert holds(picture) == {}

    def test_a_fix_under_way_holds_even_an_issue(self, picture: Path) -> None:
        lay(picture, record_of("fix", SIGN, sha256=SHA))

        assert holds(picture, JUDGED)["shot"].code == "sign"

    def test_a_redo_of_the_user_holds_with_the_fault_it_named(self, picture: Path) -> None:
        sent_back = verdict(20.0, "user", "redo", sha256=SHA, reason="x", tags=["framing"])

        assert holds(picture, sent_back)["shot"].code == "framing"

    def test_the_blockers_of_other_bytes_hold_nothing(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256="b" * 64))

        assert holds(picture, JUDGED) == {}


class TestWhatReleasesIt:
    def test_the_user_passing_the_blocker(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))

        assert holds(picture, JUDGED, verdict(20.0, "user", sha256=SHA)) == {}

    def test_not_a_pass_of_the_agent_on_a_blocker(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))

        passed = verdict(20.0, "agent", sha256=SHA, reason="looks fine")

        assert set(holds(picture, JUDGED, passed)) == {"shot"}

    def test_not_a_newer_pass_of_the_judge_after_a_redo_of_the_user(self, picture: Path) -> None:
        lay(picture, record_of("pass", sha256=SHA))
        sent_back = verdict(20.0, "user", "redo", sha256=SHA, reason="x", tags=["framing"])

        assert set(holds(picture, sent_back, verdict(30.0, "judge", sha256=SHA))) == {"shot"}

    def test_a_pass_of_the_user_after_their_redo(self, picture: Path) -> None:
        sent_back = verdict(20.0, "user", "redo", sha256=SHA, reason="x", tags=["framing"])

        assert holds(picture, sent_back, verdict(30.0, "user", sha256=SHA)) == {}


class TestWhichRequestsAreHeld:
    def test_only_the_requests_that_take_the_picture_by_ref(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        requests = (plate(), linked("second", "plate"), clip_from("second"), request())

        assert set(holds(picture, JUDGED, requests=requests)) == {"second"}

    def test_a_request_that_only_waits_for_it_by_depends_on_is_not_held(
        self, picture: Path
    ) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        requests = (plate(), linked("second", "plate", by="depends_on"))

        assert holds(picture, JUDGED, requests=requests) == {}

    def test_every_request_that_takes_it_is_held(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        requests = (plate(), clip_from("plate"), clip_from("plate", id="wide"))

        assert set(holds(picture, JUDGED, requests=requests)) == {"shot", "wide"}

    def test_the_first_picture_of_the_input_that_holds_names_the_hold(
        self, picture: Path, make_file: MakeFile
    ) -> None:
        pier = make_file("generated/pier.png", b"another picture")
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        lay(pier, record_of("flag", Fault("hands"), sha256=digest(b"another picture")))
        first = plate(id="pier", input={"prompt": "a pier"})
        document = plan_of(first, plate(), clip_from("pier", "plate"))
        calls = (
            made(pier, "p0", {"prompt": "a pier"}, sha256=digest(b"another picture")),
            made(picture),
        )

        found = holds_of(status_for(document, *calls), journal_qc([]))

        assert (found["shot"].source, found["shot"].code) == ("pier", "hands")


def repair(name: str, target: str, *also: str) -> Json:
    """An edit that fixes the picture of `target`, which it starts from, and takes `also`."""
    return linked(name, target, *also) | {"fixes": target}


class TestARequestThatFixesAPicture:
    def test_the_finding_it_repairs_does_not_hold_it(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))

        assert holds(picture, JUDGED, requests=(plate(), repair("repair", "plate"))) == {}

    def test_the_picture_it_repairs_still_holds_a_request_that_only_takes_it(
        self, picture: Path
    ) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        requests = (plate(), repair("repair", "plate"), clip_from("plate"))

        assert set(holds(picture, JUDGED, requests=requests)) == {"shot"}

    def test_a_finding_on_another_picture_it_takes_holds_it(
        self, picture: Path, make_file: MakeFile
    ) -> None:
        pier = make_file("generated/pier.png", b"another picture")
        lay(pier, record_of("flag", Fault("hands"), sha256=digest(b"another picture")))
        first = plate(id="pier", input={"prompt": "a pier"})
        document = plan_of(first, plate(), repair("repair", "plate", "pier"))
        calls = (
            made(pier, "p0", {"prompt": "a pier"}, sha256=digest(b"another picture")),
            made(picture),
        )

        found = holds_of(status_for(document, *calls), journal_qc([]))

        assert (found["repair"].source, found["repair"].code) == ("pier", "hands")

    def test_a_finding_on_the_fixed_picture_and_another_names_the_other(
        self, picture: Path, make_file: MakeFile
    ) -> None:
        pier = make_file("generated/pier.png", b"another picture")
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        lay(pier, record_of("flag", Fault("hands"), sha256=digest(b"another picture")))
        first = plate(id="pier", input={"prompt": "a pier"})
        document = plan_of(first, plate(), repair("repair", "plate", "pier"))
        calls = (
            made(pier, "p0", {"prompt": "a pier"}, sha256=digest(b"another picture")),
            made(picture),
        )

        found = holds_of(status_for(document, *calls), journal_qc([]))

        assert found["repair"].source == "pier"

    def test_the_fixed_picture_need_not_be_the_first_of_its_input(
        self, picture: Path, make_file: MakeFile
    ) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        pier = make_file("generated/pier.png", b"another picture")
        edit = linked("repair", "pier", "plate") | {"fixes": "plate"}
        document = plan_of(plate(), plate(id="pier", input={"prompt": "a pier"}), edit)
        calls = (
            made(picture),
            made(pier, "p0", {"prompt": "a pier"}, sha256=digest(b"another picture")),
        )

        found = holds_of(status_for(document, *calls), journal_qc([]))

        assert dict(found) == {}

    def test_a_request_that_redraws_a_picture_is_held_by_it_when_it_takes_it(
        self, picture: Path
    ) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        again = linked("again", "plate") | {"redraws": "plate"}

        assert set(holds(picture, JUDGED, requests=(plate(), again))) == {"again"}

    def test_a_fix_of_a_fix_is_not_held_by_the_finding_on_the_first_fix(
        self, picture: Path, make_file: MakeFile
    ) -> None:
        edited = make_file("generated/repair.png", b"the first fix")
        lay(edited, record_of("flag", Fault("hands"), sha256=digest(b"the first fix")))
        document = plan_of(plate(), repair("first", "plate"), repair("second", "first"))
        first = made(
            edited, "p2", {"prompt": "first", "image_urls": [LINK]}, sha256=digest(b"the first fix")
        )
        status = status_for(document, made(picture), first)

        assert dict(holds_of(status, journal_qc([]))) == {}

    def test_a_request_that_fixes_nothing_is_held_by_the_picture_it_takes(
        self, picture: Path
    ) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))

        found = holds(picture, JUDGED, requests=(plate(), linked("again", "plate")))

        assert set(found) == {"again"}


class TestWhatCountsAsAPicture:
    def test_a_request_not_yet_made_holds_nothing(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        status = status_for(plan_of(plate(), clip_from("plate")))

        assert holds_of(status, journal_qc([JUDGED])) == {}

    def test_the_output_of_a_video_holds_nothing(self, picture: Path) -> None:
        clip = request(id="clip")
        taker = request(id="next", input={"duration": "4", "video_url": "@ref:clip"})
        seen: list[Path] = []

        def read(file: Path, sha256: str) -> FileQc:
            seen.append(file)
            return FileQc(sha256)

        made_clip = Call("c1", CLIP, CLIP_A1, file_path=str(picture), file_sha256=SHA)
        status = status_for(plan_of(clip, taker), made_clip)

        assert (holds_of(status, read), seen) == ({}, [])

    @pytest.mark.parametrize(
        "more",
        [{"sha256": None}, {"path": ""}, {"link": None}],
        ids=["no hash", "no path", "no link"],
    )
    def test_a_fetched_file_without_its_hash_path_or_link_is_not_read(
        self, picture: Path, more: dict[str, str | None]
    ) -> None:
        seen: list[Path] = []

        def read(file: Path, sha256: str) -> FileQc:
            seen.append(file)
            return FileQc(sha256, (QcRecord("support", "picture", "blocker", "open", "judge"),))

        status = status_for(plan_of(plate(), clip_from("plate")), made(picture, **more))

        assert (holds_of(status, read), seen) == ({}, [])


class TestHowItReads:
    def test_the_file_read_is_the_one_whose_link_the_ref_gives(self, picture: Path) -> None:
        status = status_for(plan_of(plate(), clip_from("plate")), made(picture))
        item = status.steps[0]
        [take] = item.takes
        unlinked = {"path": "generated/plate-mask.png", "sha256": "c" * 64}
        entry = replace(take.entry, files=(unlinked, *take.entry.files))
        steps = (replace(item, takes=(replace(take, entry=entry),)), *status.steps[1:])
        asked: list[Path] = []

        def read(file: Path, sha256: str) -> FileQc:
            asked.append(file)
            return FileQc(sha256)

        holds_of(replace(status, steps=steps), read)

        assert asked == [picture]

    def test_a_picture_that_two_requests_take_is_read_once(self, picture: Path) -> None:
        asked: list[str] = []

        def read(file: Path, sha256: str) -> FileQc:
            asked.append(sha256)
            return FileQc(sha256)

        requests = plan_of(plate(), clip_from("plate"), clip_from("plate", id="wide"))
        holds_of(status_for(requests, made(picture)), read)

        assert asked == [SHA]

    def test_the_file_and_the_bytes_of_the_fetched_picture_are_read(self, picture: Path) -> None:
        asked: list[tuple[Path, str]] = []

        def read(file: Path, sha256: str) -> FileQc:
            asked.append((file, sha256))
            return FileQc(sha256)

        holds_of(status_for(plan_of(plate(), clip_from("plate")), made(picture)), read)

        assert asked == [(picture, SHA)]

    def test_no_holds_is_empty_and_cannot_be_changed(self) -> None:
        assert dict(NO_HOLDS) == {}
        with pytest.raises(TypeError):
            NO_HOLDS["shot"] = Hold("shot", "plate", "plate.png", "x")  # type: ignore[index]

    def test_a_status_is_required(self) -> None:
        reader: QcReader = journal_qc([])

        with pytest.raises(ValueError, match="status must be a PlanStatus"):
            holds_of("plan.json", reader)  # type: ignore[arg-type]

    def test_the_holds_are_logged(self, picture: Path, caplog: pytest.LogCaptureFixture) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))

        with caplog.at_level(logging.INFO, logger="falkit.plan_hold"):
            holds(picture, JUDGED)

        assert "plate: support holds what takes it (blocker" in caplog.text
        assert "held until a finding is decided: shot" in caplog.text


TAKE = b"the fetched take of clip"
TAKE_SHA = digest(TAKE)
TAKE_JUDGED = verdict(10.0, "judge", "redo", sha256=TAKE_SHA)
CUTS: list[Json] = [
    {"video_urls": ["@tail:clip:3"]},
    {"audio_url": "@part:clip:0:3"},
    {"image_url": "@frame:clip:2"},
]
CUT_IDS = ["a tail", "a part", "a frame"]


@pytest.fixture
def take(make_file: MakeFile) -> Path:
    return make_file("out/clip.mp4", TAKE)


def made_take(take: Path, sha256: str | None = TAKE_SHA) -> Call:
    """The verified call of the take `clip`, with its fetched file."""
    return Call("c1", CLIP, CLIP_A1, file_path=str(take), file_sha256=sha256)


def cutting(**fields: object) -> Json:
    """The request `next`, whose input takes these strings."""
    return request(id="next", input={"duration": "4", **fields})


def take_holds(*rows: Row, calls: tuple[Call, ...], **fields: object) -> dict[str, Hold]:
    status = status_for(plan_of(plate(), request(id="clip"), cutting(**fields)), *calls)
    return dict(holds_of(status, journal_qc(rows)))


class TestATakeACutIsMadeFrom:
    @pytest.mark.parametrize("fields", CUTS, ids=CUT_IDS)
    def test_a_blocker_on_the_take_holds_the_request_that_cuts_from_it(
        self, take: Path, fields: Json
    ) -> None:
        lay(take, record_of("flag", SUPPORT, sha256=TAKE_SHA))

        found = take_holds(TAKE_JUDGED, calls=(made_take(take),), **fields)

        assert found == {"next": Hold("next", "clip", str(take), "support")}
        assert found["next"].reason == "held by clip.mp4: support"

    @pytest.mark.parametrize("fields", CUTS, ids=CUT_IDS)
    def test_a_redo_of_the_user_on_the_take_holds_with_the_fault_it_named(
        self, take: Path, fields: Json
    ) -> None:
        sent_back = verdict(20.0, "user", "redo", sha256=TAKE_SHA, reason="x", tags=["drift"])

        found = take_holds(sent_back, calls=(made_take(take),), **fields)

        assert found["next"].code == "drift"

    def test_the_user_passing_the_blocker_releases_the_cut(self, take: Path) -> None:
        lay(take, record_of("flag", SUPPORT, sha256=TAKE_SHA))
        passed = verdict(20.0, "user", sha256=TAKE_SHA)

        assert take_holds(TAKE_JUDGED, passed, calls=(made_take(take),), **CUTS[2]) == {}

    def test_a_take_the_judge_passed_holds_nothing(self, take: Path) -> None:
        lay(take, record_of("pass", sha256=TAKE_SHA))
        judged = verdict(10.0, "judge", sha256=TAKE_SHA)

        assert take_holds(judged, calls=(made_take(take),), **CUTS[0]) == {}

    @pytest.mark.parametrize(
        "calls", [0, 1], ids=["a take not yet made", "a fetched file without its hash"]
    )
    def test_a_take_without_a_fetched_file_and_its_hash_is_not_read(
        self, take: Path, calls: int
    ) -> None:
        seen: list[Path] = []

        def read(file: Path, sha256: str) -> FileQc:
            seen.append(file)
            return FileQc(sha256, (QcRecord("support", "motion", "blocker", "open", "judge"),))

        made = (made_take(take, None),) * calls
        document = plan_of(request(id="clip"), cutting(**CUTS[1]))

        assert (holds_of(status_for(document, *made), read), seen) == ({}, [])

    def test_the_fetched_file_and_the_bytes_of_the_take_are_read(self, take: Path) -> None:
        asked: list[tuple[Path, str]] = []

        def read(file: Path, sha256: str) -> FileQc:
            asked.append((file, sha256))
            return FileQc(sha256)

        document = plan_of(request(id="clip"), cutting(**CUTS[2]))
        holds_of(status_for(document, made_take(take)), read)

        assert asked == [(take, TAKE_SHA)]

    def test_a_take_taken_by_ref_holds_nothing_and_cut_from_it_holds(self, take: Path) -> None:
        lay(take, record_of("flag", SUPPORT, sha256=TAKE_SHA))

        by_ref = take_holds(TAKE_JUDGED, calls=(made_take(take),), video_url="@ref:clip")
        both = take_holds(
            TAKE_JUDGED, calls=(made_take(take),), video_url="@ref:clip", image_url="@frame:clip:2"
        )

        assert (by_ref, set(both)) == ({}, {"next"})

    @pytest.mark.parametrize("text", ["@tail:clip", "@frame:clip", "@part:clip:3:1", "@frame:"])
    def test_a_cut_that_breaks_its_grammar_holds_nothing(self, take: Path, text: str) -> None:
        lay(take, record_of("flag", SUPPORT, sha256=TAKE_SHA))

        assert take_holds(TAKE_JUDGED, calls=(made_take(take),), image_url=text) == {}

    def test_the_first_output_of_the_input_that_holds_names_the_hold(
        self, take: Path, picture: Path
    ) -> None:
        lay(take, record_of("flag", Fault("drift"), sha256=TAKE_SHA))
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        calls = (made(picture), made_take(take))

        frame_first = take_holds(
            TAKE_JUDGED, JUDGED, calls=calls, image_url="@frame:clip:2", image_urls=["@ref:plate"]
        )
        plate_first = take_holds(
            TAKE_JUDGED, JUDGED, calls=calls, image_urls=["@ref:plate"], image_url="@frame:clip:2"
        )

        assert (frame_first["next"].source, frame_first["next"].code) == ("clip", "drift")
        assert (plate_first["next"].source, plate_first["next"].code) == ("plate", "support")


class TestTheTakeTheCutUses:
    """Two takes of one shot, none reviewed in the ledger; the newer one is held by a finding."""

    OTHER = "c" * 64

    def two_takes(self, make_file: MakeFile) -> tuple[Path, Path]:
        older = make_file("generated/clip-t1.mp4", b"older take")
        newer = make_file("generated/clip-t2.mp4", b"newer take")
        return older, newer

    def status(self, older: Path, newer: Path) -> object:
        return status_for(
            plan_of(request()),
            Call("t1", CLIP, CLIP_A1, file_path=str(older), file_sha256=SHA, started=100.0),
            Call("t2", CLIP, CLIP_A2, file_path=str(newer), file_sha256=self.OTHER, started=200.0),
        )

    def test_a_held_newer_take_does_not_stand_for_the_request(self, make_file: MakeFile) -> None:
        older, newer = self.two_takes(make_file)
        lay(newer, record_of("flag", SUPPORT, sha256=self.OTHER))
        rows = [verdict(300.0, "judge", "redo", sha256=self.OTHER)]
        status = self.status(older, newer)
        assert status.steps[0].chosen.entry.tool_use_id == "t2"  # type: ignore[attr-defined]

        marked = mark_held(status, journal_qc(rows))  # type: ignore[arg-type]

        assert marked.steps[0].chosen.entry.tool_use_id == "t1"  # type: ignore[union-attr]
        assert marked.sources["clip"].path == str(older)

    def test_with_no_finding_the_newer_take_stands(self, make_file: MakeFile) -> None:
        older, newer = self.two_takes(make_file)
        status = self.status(older, newer)

        marked = mark_held(status, journal_qc([]))  # type: ignore[arg-type]

        assert marked.steps[0].chosen.entry.tool_use_id == "t2"  # type: ignore[union-attr]
