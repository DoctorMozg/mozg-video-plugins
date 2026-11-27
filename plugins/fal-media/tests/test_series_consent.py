"""The consent stop: a person's source or plate in a series bible goes up only with consent."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fal_fetch_docs import FakeReply
from fal_media_check_docs import A_PICTURE, A_SONG, ProbeByName, holding, plan_in, song_take
from fal_plan_docs import Json, loose_schemas, shipped_estimator, shipped_models
from fal_upload_cli_docs import Result, run
from fal_upload_docs import CLIP_AND_SOUND, FAL_URL, PuttingTransport, putting, uploader_for
from falkit.plan_checks import PlanChecker
from falkit.plan_media import MediaChecker
from falkit.plan_schema import PlanSchemas
from falkit.series_consent import ConsentError, ConsentStop, readable_series
from falkit.upload_cli import UploadCommand

PHOTO = b"a photograph of the person"
PLATE_BYTES = b"a plate drawn from the photograph"
EMBEDDING = b"a speaker embedding of the person"
REFERENCE_LINE = b"a spoken line of the person"
CONSENT = {
    "words": "Yes, make plates of me for this series.",
    "recorded_at": "2026-11-01T18:00:00Z",
    "scope": "plates and takes of this series",
}


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def person(subject: str, *sources: bytes, consent: object = None) -> Json:
    entry: Json = {
        "sources": [{"file": f"../{subject}.jpg", "sha256": sha(each)} for each in sources]
    }
    if consent is not None:
        entry["consent"] = consent
    return {"id": subject, "name": subject, "person": entry}


def plate_of(subject: str, content: bytes, plate_id: str = "front") -> Json:
    return {
        "id": plate_id,
        "subject": subject,
        "state": "base",
        "view": "front",
        "file": f"../library/{plate_id}.png",
        "sha256": sha(content),
    }


def voice_of(
    character: str,
    voice_id: str = "voice-1",
    embedding: bytes | None = None,
    line: bytes | None = None,
    origin: str | None = None,
) -> Json:
    entry: Json = {"id": voice_id, "character": character, "profile": "qwen3_tts"}
    if origin is not None:
        entry["origin"] = origin
    if embedding is not None:
        entry["embedding"] = {
            "file": f"../library/{voice_id}.safetensors",
            "sha256": sha(embedding),
        }
    if line is not None:
        entry["reference_line"] = {"file": f"../library/{voice_id}.wav", "sha256": sha(line)}
    return entry


def with_voices(document: Json, *voices: Json) -> Json:
    return {**document, "library": {**document["library"], "voices": list(voices)}}  # type: ignore[dict-item]


# A state of 0.2.0: it ends, and the outfit is not shown while it lasts.
SWIM_STATE: Json = {
    "id": "swim",
    "from_story_time": {"day": 120, "order": 1},
    "until": {"day": 121},
    "changes": {"marks": "a towel round her shoulders", "drops": ["outfit"]},
    "reason": "The summer song is shot at the water.",
}


def bible(*cast: Json, plates: tuple[Json, ...] = (), version: str = "0.1.0") -> Json:
    return {
        "contract_version": version,
        "series_id": "harbour",
        "cast": list(cast),
        "library": {"plates": list(plates)},
    }


def write_bible(series: Path, document: object) -> Path:
    path = series / "series" / "bible.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def a_file(folder: Path, content: bytes = PHOTO, name: str = "photo.jpg") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(content)
    return path


@pytest.fixture
def series(tmp_path: Path) -> Path:
    return tmp_path / "harbour"


@pytest.fixture
def stop(tmp_path: Path) -> ConsentStop:
    """Counts from a working folder outside the series, so only the file's own bibles count."""
    return ConsentStop(tmp_path / "elsewhere")


class TestWhatIsRefused:
    def test_a_source_of_a_person_without_consent_is_refused_by_their_id(
        self, series: Path, stop: ConsentStop
    ) -> None:
        bible_file = write_bible(series, bible(person("diver", PHOTO)))
        photo = a_file(series / "footage")

        problem = stop.problem(photo)

        assert problem == (
            f"{photo} is a source of diver in the series bible {bible_file}, which records no "
            "consent of theirs; nothing of diver goes up until it does"
        )

    def test_a_plate_of_a_person_without_consent_is_refused_by_its_id(
        self, series: Path, stop: ConsentStop
    ) -> None:
        plates = (plate_of("diver", PLATE_BYTES, "diver-front"),)
        write_bible(series, bible(person("diver", PHOTO), plates=plates))

        problem = stop.problem(a_file(series / "library", PLATE_BYTES, "front.png"))

        assert problem is not None
        assert "is the plate diver-front of diver" in problem

    def test_a_person_with_no_sources_still_has_their_plates_kept_back(
        self, series: Path, stop: ConsentStop
    ) -> None:
        write_bible(series, bible(person("diver"), plates=(plate_of("diver", PLATE_BYTES),)))

        assert stop.problem(a_file(series / "library", PLATE_BYTES)) is not None

    def test_a_consent_of_blank_words_is_no_consent(self, series: Path, stop: ConsentStop) -> None:
        write_bible(series, bible(person("diver", PHOTO, consent={**CONSENT, "words": "  "})))

        assert stop.problem(a_file(series / "footage")) is not None

    def test_every_bible_above_is_asked_not_only_the_nearest(
        self, series: Path, stop: ConsentStop
    ) -> None:
        write_bible(series, bible(person("diver", PHOTO)))
        write_bible(series / "episodes", bible())

        assert stop.problem(a_file(series / "episodes" / "e01")) is not None


class TestWhatGoesUp:
    def test_a_source_of_a_person_who_consented_goes_up(
        self, series: Path, stop: ConsentStop
    ) -> None:
        plates = (plate_of("diver", PLATE_BYTES),)
        write_bible(series, bible(person("diver", PHOTO, consent=CONSENT), plates=plates))

        assert stop.problem(a_file(series / "footage")) is None
        assert stop.problem(a_file(series / "library", PLATE_BYTES)) is None

    def test_a_plate_of_a_designed_character_goes_up(self, series: Path, stop: ConsentStop) -> None:
        designed: Json = {"id": "keeper", "name": "the keeper"}
        write_bible(series, bible(designed, plates=(plate_of("keeper", PLATE_BYTES),)))

        assert stop.problem(a_file(series / "library", PLATE_BYTES)) is None

    def test_a_plate_of_someone_else_goes_up_beside_a_person_without_consent(
        self, series: Path, stop: ConsentStop
    ) -> None:
        plates = (plate_of("keeper", PLATE_BYTES),)
        write_bible(series, bible(person("diver", PHOTO), {"id": "keeper"}, plates=plates))

        assert stop.problem(a_file(series / "library", PLATE_BYTES)) is None

    def test_a_file_whose_bytes_the_bible_does_not_list_goes_up(
        self, series: Path, stop: ConsentStop
    ) -> None:
        write_bible(series, bible(person("diver", PHOTO)))

        assert stop.problem(a_file(series / "footage", b"another photograph")) is None

    def test_a_file_with_no_bible_above_it_is_never_read(
        self, tmp_path: Path, stop: ConsentStop
    ) -> None:
        unreadable = a_file(tmp_path / "film")
        unreadable.chmod(0)
        try:
            assert stop.problem(unreadable) is None
        finally:
            unreadable.chmod(0o600)

    def test_a_missing_file_is_left_to_the_checks_of_the_upload(
        self, series: Path, stop: ConsentStop
    ) -> None:
        write_bible(series, bible(person("diver", PHOTO)))

        assert stop.problem(series / "footage" / "gone.jpg") is None


class TestAVoiceIsAPersonsVoice:
    def test_the_embedding_of_a_person_without_consent_is_refused_by_the_voice_id(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO), version="0.3.0"),
            voice_of("diver", "diver-qwen", embedding=EMBEDDING),
        )
        bible_file = write_bible(series, document)
        embedding = a_file(series / "library", EMBEDDING, "diver-qwen.safetensors")

        assert stop.problem(embedding) == (
            f"{embedding} is the embedding of the voice diver-qwen of diver in the series bible "
            f"{bible_file}, which records no consent of theirs; "
            "nothing of diver goes up until it does"
        )

    def test_the_reference_line_of_a_person_without_consent_is_refused_too(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO), version="0.3.0"),
            voice_of("diver", "diver-qwen", embedding=EMBEDDING, line=REFERENCE_LINE),
        )
        write_bible(series, document)

        problem = stop.problem(a_file(series / "library", REFERENCE_LINE, "line.wav"))

        assert problem is not None
        assert "is the reference line of the voice diver-qwen of diver" in problem

    def test_a_voice_with_a_reference_line_alone_is_kept_back(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO), version="0.3.0"), voice_of("diver", line=REFERENCE_LINE)
        )
        write_bible(series, document)

        assert stop.problem(a_file(series / "library", REFERENCE_LINE, "line.wav")) is not None

    def test_the_voice_of_a_person_who_consented_goes_up(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO, consent=CONSENT), version="0.3.0"),
            voice_of("diver", embedding=EMBEDDING, line=REFERENCE_LINE),
        )
        write_bible(series, document)

        assert stop.problem(a_file(series / "library", EMBEDDING, "v.safetensors")) is None
        assert stop.problem(a_file(series / "library", REFERENCE_LINE, "line.wav")) is None

    def test_the_voice_of_a_designed_character_goes_up(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible({"id": "keeper", "name": "the keeper"}, version="0.3.0"),
            voice_of("keeper", embedding=EMBEDDING),
        )
        write_bible(series, document)

        assert stop.problem(a_file(series / "library", EMBEDDING, "v.safetensors")) is None

    def test_the_voice_of_someone_else_goes_up_beside_a_person_without_consent(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO), {"id": "keeper", "name": "keeper"}, version="0.3.0"),
            voice_of("keeper", embedding=EMBEDDING),
        )
        write_bible(series, document)

        assert stop.problem(a_file(series / "library", EMBEDDING, "v.safetensors")) is None

    def test_a_voice_of_a_character_the_bible_lacks_is_left_to_dramakit(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO), version="0.3.0"), voice_of("ghost", embedding=EMBEDDING)
        )
        write_bible(series, document)

        assert stop.problem(a_file(series / "library", EMBEDDING, "v.safetensors")) is None

    def test_a_voice_leaves_the_sources_and_plates_of_the_person_kept_back(
        self, series: Path, stop: ConsentStop
    ) -> None:
        plates = (plate_of("diver", PLATE_BYTES),)
        document = with_voices(
            bible(person("diver", PHOTO), plates=plates, version="0.3.0"),
            voice_of("diver", embedding=EMBEDDING),
        )
        write_bible(series, document)

        assert stop.problem(a_file(series / "footage")) is not None
        assert stop.problem(a_file(series / "library", PLATE_BYTES)) is not None
        assert stop.problem(a_file(series / "library", EMBEDDING, "v.safetensors")) is not None

    def test_a_bible_without_voices_is_read_as_before(
        self, series: Path, stop: ConsentStop
    ) -> None:
        write_bible(series, bible(person("diver", PHOTO), version="0.3.0"))

        assert stop.problem(a_file(series / "footage")) is not None

    @pytest.mark.parametrize(
        ("voices", "place"),
        [
            ({}, "library/voices"),
            ([[]], "library/voices[0]"),
            ([{"id": "v", "profile": "qwen3_tts"}], "library/voices[0]/character"),
            (
                [{"id": "v", "character": "diver", "embedding": []}],
                "an object at library/voices[0]/embedding,",
            ),
            (
                [{"id": "v", "character": "diver", "embedding": {"file": "a"}}],
                "voices[0]/embedding/sha256",
            ),
            (
                [{"id": "v", "character": "diver", "reference_line": {"sha256": "zz"}}],
                "voices[0]/reference_line/sha256",
            ),
        ],
        ids=["voices", "voice", "character", "embedding", "embedding hash", "line hash"],
    )
    def test_a_voice_in_the_wrong_shape_stops_every_file_under_it(
        self, series: Path, stop: ConsentStop, voices: object, place: str
    ) -> None:
        document = bible(person("diver", PHOTO), version="0.3.0")
        write_bible(series, {**document, "library": {"plates": [], "voices": voices}})

        with pytest.raises(ConsentError, match="no file under it goes up until it reads") as raised:
            stop.problem(a_file(series / "footage"))

        assert place in str(raised.value)

    def test_the_embedding_of_a_voice_without_consent_is_not_uploaded(self, series: Path) -> None:
        document = with_voices(
            bible(person("diver", PHOTO), version="0.3.0"), voice_of("diver", embedding=EMBEDDING)
        )
        write_bible(series, document)
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)
        command = UploadCommand(
            lambda: uploader, consent=lambda: ConsentStop(series.parent / "elsewhere")
        )

        result = run(
            command, str(a_file(series / "library", EMBEDDING, "v.safetensors")), "--url", FAL_URL
        )

        assert result.status == 3
        assert "is the embedding of the voice voice-1 of diver" in result.err
        assert transport.puts == []


SHOT = b"an establishing shot with the diver in it"


def footage_of(shot_id: str, content: bytes, *shows: str) -> Json:
    return {
        "id": shot_id,
        "file": f"../library/{shot_id}.mp4",
        "sha256": sha(content),
        "length_s": 4,
        "size": {"width": 1920, "height": 1080},
        "fps": 24,
        "has_audio": False,
        "shows": list(shows),
    }


def with_footage(document: Json, *shots: Json) -> Json:
    return {**document, "library": {**document["library"], "footage": list(shots)}}  # type: ignore[dict-item]


class TestAClonedVoiceNeedsAPerson:
    def test_a_clone_of_a_character_with_no_person_is_refused(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible({"id": "keeper", "name": "the keeper"}, version="0.3.0"),
            voice_of("keeper", "keeper-clone", embedding=EMBEDDING, origin="cloned"),
        )
        bible_file = write_bible(series, document)
        embedding = a_file(series / "library", EMBEDDING, "keeper.safetensors")

        assert stop.problem(embedding) == (
            f"{embedding} is the embedding of the cloned voice keeper-clone of keeper in the "
            f"series bible {bible_file}, which records no person for them and so no consent of "
            "theirs; nothing of keeper goes up until it does"
        )

    def test_a_clone_of_a_character_the_bible_lacks_is_refused(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO, consent=CONSENT), version="0.3.0"),
            voice_of("ghost", line=REFERENCE_LINE, origin="cloned"),
        )
        write_bible(series, document)

        problem = stop.problem(a_file(series / "library", REFERENCE_LINE, "line.wav"))

        assert problem is not None
        assert "is the reference line of the cloned voice voice-1 of ghost" in problem

    def test_a_clone_of_a_person_without_consent_is_refused_as_the_voice_of_a_person(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO), version="0.3.0"),
            voice_of("diver", embedding=EMBEDDING, origin="cloned"),
        )
        write_bible(series, document)

        problem = stop.problem(a_file(series / "library", EMBEDDING, "v.safetensors"))

        assert problem is not None
        assert "is the embedding of the cloned voice voice-1 of diver" in problem
        assert "which records no consent of theirs;" in problem

    def test_a_clone_of_a_person_who_consented_goes_up(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO, consent=CONSENT), version="0.3.0"),
            voice_of("diver", embedding=EMBEDDING, line=REFERENCE_LINE, origin="cloned"),
        )
        write_bible(series, document)

        assert stop.problem(a_file(series / "library", EMBEDDING, "v.safetensors")) is None
        assert stop.problem(a_file(series / "library", REFERENCE_LINE, "line.wav")) is None

    @pytest.mark.parametrize("origin", ["designed", "preset", None])
    def test_a_voice_that_is_no_clone_needs_no_person(
        self, series: Path, stop: ConsentStop, origin: str | None
    ) -> None:
        document = with_voices(
            bible({"id": "keeper", "name": "the keeper"}, version="0.3.0"),
            voice_of("keeper", embedding=EMBEDDING, origin=origin),
        )
        write_bible(series, document)

        assert stop.problem(a_file(series / "library", EMBEDDING, "v.safetensors")) is None

    def test_a_voice_that_is_no_clone_of_a_person_without_consent_is_still_kept_back(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO), version="0.3.0"),
            voice_of("diver", embedding=EMBEDDING, origin="preset"),
        )
        write_bible(series, document)

        problem = stop.problem(a_file(series / "library", EMBEDDING, "v.safetensors"))

        assert problem is not None
        assert "the embedding of the voice voice-1 of diver" in problem

    def test_an_origin_that_is_no_text_stops_every_file_under_the_bible(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_voices(
            bible(person("diver", PHOTO), version="0.3.0"),
            {**voice_of("diver", embedding=EMBEDDING), "origin": 5},
        )
        write_bible(series, document)

        with pytest.raises(ConsentError, match="library/voices\\[0\\]/origin"):
            stop.problem(a_file(series / "footage"))

    def test_the_embedding_of_a_clone_with_no_person_is_not_uploaded(self, series: Path) -> None:
        document = with_voices(
            bible({"id": "keeper", "name": "keeper"}, version="0.3.0"),
            voice_of("keeper", embedding=EMBEDDING, origin="cloned"),
        )
        write_bible(series, document)
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)
        command = UploadCommand(
            lambda: uploader, consent=lambda: ConsentStop(series.parent / "elsewhere")
        )

        result = run(
            command, str(a_file(series / "library", EMBEDDING, "v.safetensors")), "--url", FAL_URL
        )

        assert result.status == 3
        assert "records no person for them" in result.err
        assert transport.puts == []


class TestFootageIsAPersonsLikeness:
    def test_footage_that_shows_a_person_without_consent_is_refused_by_its_id(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_footage(
            bible(person("diver", PHOTO), version="0.3.0"),
            footage_of("dock", SHOT, "quay", "diver"),
        )
        bible_file = write_bible(series, document)
        shot = a_file(series / "library", SHOT, "dock.mp4")

        assert stop.problem(shot) == (
            f"{shot} is the footage dock of diver in the series bible {bible_file}, which "
            "records no consent of theirs; nothing of diver goes up until it does"
        )

    def test_every_person_the_footage_shows_without_consent_is_named(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_footage(
            bible(person("diver", PHOTO), person("keeper", b"k"), version="0.3.0"),
            footage_of("dock", SHOT, "keeper", "diver", "keeper"),
        )
        write_bible(series, document)

        problem = stop.problem(a_file(series / "library", SHOT, "dock.mp4"))

        assert problem is not None
        assert "is the footage dock of keeper, diver in" in problem

    def test_footage_of_a_place_and_footage_of_a_person_who_consented_go_up(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_footage(
            bible(person("diver", PHOTO, consent=CONSENT), person("keeper", b"k"), version="0.3.0"),
            footage_of("dock", SHOT, "diver"),
            footage_of("quay", b"the quay alone", "quay"),
            footage_of("blank", b"nothing named"),
        )
        write_bible(series, document)

        assert stop.problem(a_file(series / "library", SHOT, "dock.mp4")) is None
        assert stop.problem(a_file(series / "library", b"the quay alone", "quay.mp4")) is None
        assert stop.problem(a_file(series / "library", b"nothing named", "blank.mp4")) is None

    def test_footage_leaves_the_sources_and_voices_of_the_person_kept_back(
        self, series: Path, stop: ConsentStop
    ) -> None:
        document = with_footage(
            with_voices(
                bible(person("diver", PHOTO), version="0.3.0"),
                voice_of("diver", embedding=EMBEDDING),
            ),
            footage_of("dock", SHOT, "diver"),
        )
        write_bible(series, document)

        assert stop.problem(a_file(series / "footage")) is not None
        assert stop.problem(a_file(series / "library", EMBEDDING, "v.safetensors")) is not None
        assert stop.problem(a_file(series / "library", SHOT, "dock.mp4")) is not None

    @pytest.mark.parametrize(
        ("shots", "place"),
        [
            ({}, "library/footage"),
            ([[]], "library/footage[0]"),
            ([{"id": "d", "shows": "diver"}], "library/footage[0]/shows"),
            ([{"id": "d", "shows": [5]}], "library/footage[0]/shows[0]"),
            ([{"shows": ["diver"], "sha256": "ab" * 32}], "library/footage[0]/id"),
            ([{"id": "d", "shows": ["diver"]}], "library/footage[0]/sha256"),
        ],
        ids=["footage", "shot", "shows", "shown id", "id", "hash"],
    )
    def test_footage_in_the_wrong_shape_stops_every_file_under_it(
        self, series: Path, stop: ConsentStop, shots: object, place: str
    ) -> None:
        document = bible(person("diver", PHOTO), version="0.3.0")
        write_bible(series, {**document, "library": {"plates": [], "footage": shots}})

        with pytest.raises(ConsentError, match="no file under it goes up until it reads") as raised:
            stop.problem(a_file(series / "footage"))

        assert place in str(raised.value)

    def test_the_footage_of_a_person_without_consent_is_not_uploaded(self, series: Path) -> None:
        document = with_footage(
            bible(person("diver", PHOTO), version="0.3.0"), footage_of("dock", SHOT, "diver")
        )
        write_bible(series, document)
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)
        command = UploadCommand(
            lambda: uploader, consent=lambda: ConsentStop(series.parent / "elsewhere")
        )

        result = run(command, str(a_file(series / "library", SHOT, "dock.mp4")), "--url", FAL_URL)

        assert result.status == 3
        assert "is the footage dock of diver" in result.err
        assert transport.puts == []


class TestWhereTheBibleIsFound:
    def test_a_bible_in_the_folder_of_the_file_counts(
        self, series: Path, stop: ConsentStop
    ) -> None:
        write_bible(series, bible(person("diver", PHOTO)))

        assert stop.problem(a_file(series)) is not None

    def test_a_bible_above_the_working_folder_counts_for_a_file_elsewhere(
        self, tmp_path: Path, series: Path
    ) -> None:
        write_bible(series, bible(person("diver", PHOTO)))
        working = series / "episodes" / "e01"
        working.mkdir(parents=True)

        problem = ConsentStop(working).problem(a_file(tmp_path / "downloads"))

        assert problem is not None

    def test_the_bibles_come_nearest_first_and_once_each(self, series: Path) -> None:
        outer = write_bible(series, bible())
        inner = write_bible(series / "spinoff", bible())
        working = series / "spinoff" / "e01"

        found = ConsentStop(working).bibles_for(series / "spinoff" / "e01" / "photo.jpg")

        assert found == (inner, outer)


class TestABibleThatCannotBeRead:
    @pytest.mark.parametrize("version", ["0.9.0", "0.10.0", "1.1.0", "0.1", "v0.2.0"])
    def test_a_bible_of_another_series_of_the_contract_stops_every_file_under_it(
        self, series: Path, stop: ConsentStop, version: str
    ) -> None:
        bible_file = write_bible(series, bible(version=version))

        with pytest.raises(ConsentError) as raised:
            stop.problem(a_file(series / "footage"))

        assert str(raised.value) == (
            f"the series bible {bible_file} is series-bible '{version}', and falkit reads "
            "0.1.x, 0.2.x, 0.3.x, 0.4.x, 0.5.x, 0.6.x, 0.7.x and 0.8.x; "
            "no file under it goes up until falkit reads it"
        )

    def test_a_later_patch_of_the_series_is_read(self, series: Path, stop: ConsentStop) -> None:
        write_bible(series, bible(person("diver", PHOTO), version="0.1.7"))

        assert stop.problem(a_file(series / "footage")) is not None

    def test_a_bible_of_the_earlier_and_of_the_bundled_series_are_both_read(
        self, series: Path, stop: ConsentStop
    ) -> None:
        photo = a_file(series / "footage")
        write_bible(series, bible(person("diver", PHOTO), version="0.1.0"))
        assert stop.problem(photo) is not None

        diver = person("diver", PHOTO) | {"states": [SWIM_STATE]}
        write_bible(series, bible(diver, version="0.2.0"))
        assert ConsentStop(series / "footage").problem(photo) is not None

    def test_the_library_files_of_minor_three_are_left_to_dramakit(
        self, series: Path, stop: ConsentStop
    ) -> None:
        photo = a_file(series / "footage")
        theme = {"id": "theme", "file": "theme.wav", "sha256": "ab" * 32}
        document = bible(person("diver", PHOTO), version="0.3.0")
        write_bible(series, {**document, "library": {"plates": [], "music": [theme]}})

        assert stop.problem(photo) is not None

    def test_a_state_that_ends_and_drops_an_anchor_does_not_hide_a_consent(
        self, series: Path
    ) -> None:
        photo = a_file(series / "footage")
        diver = person("diver", PHOTO, consent=CONSENT) | {"states": [SWIM_STATE]}
        write_bible(series, bible(diver, version="0.2.0"))

        assert ConsentStop(series / "footage").problem(photo) is None

    def test_the_series_read_is_the_one_of_the_bundled_schema(self) -> None:
        assert readable_series() == ("0.8", "0.7", "0.6", "0.5", "0.4", "0.3", "0.2", "0.1")

    @pytest.mark.parametrize(
        ("document", "place"),
        [
            ([], "the document"),
            (bible() | {"cast": {}}, "cast"),
            (bible({"id": "diver", "person": []}), "cast[0]/person"),
            (bible(person("diver", PHOTO, consent="yes")), "cast[0]/person/consent"),
            (bible(person("diver", PHOTO, consent={"words": 5})), "cast[0]/person/consent"),
            (bible({"person": {}}), "cast[0]/id"),
            (bible({"id": "diver", "person": {"sources": [{"file": "a"}]}}), "sources[0]/sha256"),
            (bible() | {"library": []}, "library"),
            (bible(person("diver"), plates=({"subject": "diver", "id": "p"},)), "plates[0]/sha256"),
        ],
        ids=[
            "no object",
            "cast",
            "person",
            "consent",
            "consent words",
            "cast id",
            "source hash",
            "library",
            "plate hash",
        ],
    )
    def test_a_part_the_stop_needs_in_the_wrong_shape_stops_every_file_under_it(
        self, series: Path, stop: ConsentStop, document: object, place: str
    ) -> None:
        write_bible(series, document)

        with pytest.raises(ConsentError, match="no file under it goes up until it reads") as raised:
            stop.problem(a_file(series / "footage"))

        assert place in str(raised.value)

    def test_a_bible_that_is_no_json_stops_every_file_under_it(
        self, series: Path, stop: ConsentStop
    ) -> None:
        write_bible(series, bible()).write_text("{", encoding="utf-8")

        with pytest.raises(ConsentError, match="is not valid JSON"):
            stop.problem(a_file(series / "footage"))


class TestTheUploadCommand:
    @pytest.fixture
    def transport(self) -> PuttingTransport:
        return putting(FakeReply(200))

    def upload(self, series: Path, transport: PuttingTransport) -> Result:
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)
        command = UploadCommand(
            lambda: uploader, consent=lambda: ConsentStop(series.parent / "elsewhere")
        )
        return run(command, str(a_file(series / "footage")), "--url", FAL_URL)

    def test_a_file_without_consent_is_refused_and_nothing_is_sent(
        self, series: Path, transport: PuttingTransport
    ) -> None:
        write_bible(series, bible(person("diver", PHOTO)))

        result = self.upload(series, transport)

        assert result.status == 3
        assert result.err.startswith(
            f"falkit: {series / 'footage' / 'photo.jpg'} is a source of diver in the series bible"
        )
        assert (result.out, transport.puts) == ("", [])

    def test_a_file_with_consent_goes_up(self, series: Path, transport: PuttingTransport) -> None:
        write_bible(series, bible(person("diver", PHOTO, consent=CONSENT)))

        result = self.upload(series, transport)

        assert result.status == 0
        assert len(transport.puts) == 1

    def test_an_unreadable_bible_refuses_the_upload(
        self, series: Path, transport: PuttingTransport
    ) -> None:
        write_bible(series, bible(version="0.9.0"))

        result = self.upload(series, transport)

        assert result.status == 3
        readable = "0.1.x, 0.2.x, 0.3.x, 0.4.x, 0.5.x, 0.6.x, 0.7.x and 0.8.x"
        assert f"falkit reads {readable}" in result.err
        assert transport.puts == []


class TestThePlanCheck:
    @pytest.fixture
    def checker(self, tmp_path: Path) -> PlanChecker:
        probe = ProbeByName({"photo.jpg": A_PICTURE, "song.wav": A_SONG})
        media = MediaChecker(shipped_models(), probe, ConsentStop(tmp_path / "elsewhere"))
        return PlanChecker(
            shipped_models(), shipped_estimator(), PlanSchemas(loose_schemas()), media
        )

    def test_a_file_without_consent_stops_the_whole_plan(
        self, checker: PlanChecker, series: Path
    ) -> None:
        write_bible(series, bible(person("diver", PHOTO)))
        a_file(series / "footage")
        plan = plan_in(series / "footage", holding("shot", image_urls=["@file:photo.jpg"]))

        found = checker.review(plan)

        (problem,) = found.plan_problems
        assert problem.startswith('shot: input/image_urls[0] holds "@file:photo.jpg", but ')
        assert "is a source of diver" in problem
        assert found.problems == found.plan_problems

    def test_a_slice_of_a_source_without_consent_stops_the_plan(
        self, checker: PlanChecker, series: Path
    ) -> None:
        write_bible(series, bible(person("diver", PHOTO)))
        a_file(series / "footage", PHOTO, "song.wav")
        plan = plan_in(series / "footage", song_take("@slice:song.wav:1:9"))

        found = checker.review(plan)

        assert any("is a source of diver" in each for each in found.plan_problems)

    def test_a_file_with_consent_stops_nothing(self, checker: PlanChecker, series: Path) -> None:
        write_bible(series, bible(person("diver", PHOTO, consent=CONSENT)))
        a_file(series / "footage")
        plan = plan_in(series / "footage", holding("shot", image_urls=["@file:photo.jpg"]))

        assert checker.review(plan).problems == ()

    def test_an_unreadable_bible_stops_the_plan_without_ending_the_check(
        self, checker: PlanChecker, series: Path
    ) -> None:
        write_bible(series, bible(version="0.9.0"))
        a_file(series / "footage")
        plan = plan_in(series / "footage", holding("shot", image_urls=["@file:photo.jpg"]))

        (problem,) = checker.review(plan).plan_problems

        assert problem.endswith(
            "and falkit reads 0.1.x, 0.2.x, 0.3.x, 0.4.x, 0.5.x, 0.6.x, 0.7.x and 0.8.x; "
            "no file under it goes up until falkit reads it"
        )
