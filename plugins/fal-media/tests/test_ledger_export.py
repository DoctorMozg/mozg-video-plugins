"""The generation-ledger document: its header, which calls it ties to the plan, and its order."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from fal_contract_docs import pinned_version
from fal_ledger_cli_docs import objects_at
from fal_ledger_docs import ENDPOINT, NOON, budget_row, reserved, state_of
from fal_ledger_export_docs import (
    HASH,
    START,
    contract_errors,
    entries_in,
    entry_in,
    export_of,
    fetched,
    file_record,
    reviewed,
    with_files,
)
from fal_plan_cli_docs import PLATE_DONE, SHOT_DONE
from fal_plan_docs import (
    CLIP,
    FROM_IMAGES,
    LINK,
    PIER,
    Call,
    clip_from,
    demo_marker,
    plan_of,
    plate,
    request,
    rows_of,
    shipped_schemas,
    shot_payload,
    voice,
)
from fal_plan_docs import plate as plate_request
from fal_qc_docs import Fault, lay, record_of, verdict
from falkit.estimate_render import JsonObject
from falkit.ledger_events import Event
from falkit.ledger_export import CONTRACT_VERSION, Export, QcSource, export_document
from falkit.ledger_export_qc import QcBuilder
from falkit.plan_model import Plan
from falkit.plan_status import status_as_sent

PLAN = plan_of(
    plate(links={"asset_id": "harbour-plate"}),
    clip_from("plate", links={"shot_id": "s01"}),
    voice(),
)
RETAKE = Call("s2", FROM_IMAGES, shot_payload(LINK, take=2), url=None)
SECOND_PLATE = Call("p2", PLATE_DONE.endpoint, PIER, url=LINK)
# Marked for the request `shot`, but not what the plan sends: the model changed the duration.
ALTERED = Call("x1", FROM_IMAGES, {**shot_payload(LINK), "duration": "5"}, "failed")
STRANGER = Call("h1", CLIP, {"prompt": "a harbour"})


def exported(*calls: Call, plan: Plan = PLAN) -> Export:
    return export_of(plan, *rows_of(*calls))


BLOCKER: JsonObject = {
    "code": "support",
    "category": "picture",
    "severity": "blocker",
    "disposition": "open",
    "source": "judge",
    "decided_by": "none",
}


class FakeQc:
    """Gives the records it was handed for a path, and remembers what it was asked."""

    def __init__(
        self, by_path: Mapping[str, list[JsonObject]], left_out: tuple[str, ...] = ()
    ) -> None:
        self._by_path = by_path
        self._left_out = left_out
        self.asked: list[tuple[str, str, str | None]] = []

    @property
    def left_out(self) -> tuple[str, ...]:
        return self._left_out

    def records(self, path: str, sha256: str, cwd: str | None = None) -> list[JsonObject]:
        self.asked.append((path, sha256, cwd))
        return list(self._by_path.get(path, []))


def fetched_call(*files: Mapping[str, object], cwd: str | None = None) -> list[Event]:
    """The call `c1`, made in `cwd`, with these files fetched a second after it was reserved."""
    begun = reserved("c1", START, usd_reserved=2.0, **({"cwd": cwd} if cwd else {}))
    return [begun, fetched(*files)]


def export_with(qc: QcSource | None, *rows: Event) -> Export:
    state = state_of(*rows)
    status = status_as_sent(plan_of(plate_request()), state, shipped_schemas())
    return export_document([status], state, NOON, qc, named=frozenset(state.entries))


def only_file(export: Export) -> dict[str, object]:
    [file] = objects_at(entry_in(export, "c1"), "files")
    return file


class TestTheHeader:
    def test_it_names_the_contract_version_the_plan_and_the_moment_of_the_export(self) -> None:
        export = exported(PLATE_DONE)

        assert export.document["contract_version"] == pinned_version("generation-ledger")
        assert pinned_version("generation-ledger") == CONTRACT_VERSION
        assert export.document["plan_id"] == "demo"
        assert export.document["created_at"] == "2026-10-24T12:00:00Z"

    def test_it_has_these_five_fields_and_no_other(self) -> None:
        document = exported(PLATE_DONE).document

        assert sorted(document) == [
            "contract_version",
            "created_at",
            "entries",
            "ledger_id",
            "plan_id",
        ]

    def test_the_moment_is_the_one_given_not_the_clock_of_the_machine(self) -> None:
        later = export_of(PLAN, created=NOON + 3600)

        assert later.document["created_at"] == "2026-10-24T13:00:00Z"

    def test_the_id_is_the_plan_and_twelve_hex_digits_of_what_the_ledger_holds(self) -> None:
        found = exported(PLATE_DONE).document["ledger_id"]

        assert isinstance(found, str)
        assert re.fullmatch(r"demo-ledger-[0-9a-f]{12}", found)


class TestTheIdOfTheLedger:
    def test_the_same_calls_give_the_same_id_whenever_they_are_exported(self) -> None:
        first = export_of(PLAN, *rows_of(PLATE_DONE), created=NOON)
        later = export_of(PLAN, *rows_of(PLATE_DONE), created=NOON + 86400)

        assert first.document["ledger_id"] == later.document["ledger_id"]

    def test_another_call_gives_another_id(self) -> None:
        assert (
            exported(PLATE_DONE).document["ledger_id"]
            != exported(PLATE_DONE, SHOT_DONE).document["ledger_id"]
        )

    def test_a_call_that_went_further_gives_another_id(self) -> None:
        pending = Call("p1", PLATE_DONE.endpoint, PIER, "pending")

        assert exported(pending).document["ledger_id"] != exported(PLATE_DONE).document["ledger_id"]

    def test_the_plan_is_part_of_the_name(self) -> None:
        other = plan_of(plate(), plan_id="other")

        found = exported(PLATE_DONE, plan=other).document["ledger_id"]

        assert isinstance(found, str)
        assert found.startswith("other-ledger-")

    def test_the_order_of_the_calls_is_part_of_what_the_ledger_holds(self) -> None:
        assert (
            exported(PLATE_DONE, STRANGER).document["ledger_id"]
            != exported(STRANGER, PLATE_DONE).document["ledger_id"]
        )


class TestWhichCallsBelongToThePlan:
    def test_a_call_with_the_input_of_a_request_carries_the_request_and_the_plan(self) -> None:
        export = exported(PLATE_DONE, SHOT_DONE)

        assert entry_in(export, "p1")["step_id"] == "plate"
        assert entry_in(export, "p1")["plan_id"] == "demo"
        assert entry_in(export, "s1")["step_id"] == "shot"

    def test_the_links_of_the_request_go_to_its_calls(self) -> None:
        export = exported(PLATE_DONE, SHOT_DONE)

        assert entry_in(export, "p1")["links"] == {"asset_id": "harbour-plate"}
        assert entry_in(export, "s1")["links"] == {"shot_id": "s01"}

    def test_a_request_without_links_gives_its_calls_none(self) -> None:
        export = exported(Call("v1", "fal-ai/elevenlabs/tts/eleven-v3", {"text": "Good morning"}))

        assert entry_in(export, "v1")["step_id"] == "voice"
        assert "links" not in entry_in(export, "v1")

    def test_the_take_is_named_where_the_endpoint_takes_a_marker(self) -> None:
        export = exported(PLATE_DONE, SHOT_DONE)

        assert entry_in(export, "s1")["attempt"] == 1
        assert entry_in(export, "s1")["marker"] == demo_marker("shot", 1)

    def test_an_endpoint_without_a_marker_has_no_take(self) -> None:
        entry = entry_in(exported(PLATE_DONE), "p1")

        assert "attempt" not in entry
        assert "marker" not in entry

    def test_a_retake_is_another_entry_of_the_same_request_with_its_own_number(self) -> None:
        export = exported(PLATE_DONE, SHOT_DONE, RETAKE)

        assert [
            (item["tool_use_id"], item["step_id"], item.get("attempt"))
            for item in entries_in(export)
        ] == [("p1", "plate", None), ("s1", "shot", 1), ("s2", "shot", 2)]

    def test_two_identical_calls_of_an_unmarked_request_both_belong_to_it(self) -> None:
        export = exported(PLATE_DONE, SECOND_PLATE)

        assert [item["step_id"] for item in entries_in(export)] == ["plate", "plate"]

    def test_a_call_that_matches_no_request_stays_ad_hoc(self) -> None:
        entry = entry_in(exported(PLATE_DONE, STRANGER), "h1")

        assert not {"step_id", "plan_id", "links", "attempt"} & set(entry)

    def test_an_ad_hoc_call_keeps_its_marker(self) -> None:
        marked = Call("h2", CLIP, {"prompt": "a harbour", "end_user_id": "adhoc-1"})

        assert entry_in(exported(marked), "h2")["marker"] == "adhoc-1"

    def test_a_call_whose_input_the_model_changed_stays_ad_hoc_and_keeps_the_marker(self) -> None:
        export = exported(PLATE_DONE, ALTERED)

        entry = entry_in(export, "x1")
        assert not {"step_id", "plan_id", "links", "attempt"} & set(entry)
        assert entry["marker"] == demo_marker("shot", 1)

    def test_a_call_to_another_endpoint_with_the_same_input_stays_ad_hoc(self) -> None:
        other = Call("o1", ENDPOINT, PIER, url=LINK)

        assert "step_id" not in entry_in(exported(other), "o1")

    def test_a_request_with_no_call_yet_adds_no_entry(self) -> None:
        assert [item["tool_use_id"] for item in entries_in(exported(PLATE_DONE))] == ["p1"]


class TestTheQcOfAFile:
    def test_a_file_carries_the_records_its_source_gives(self) -> None:
        qc = FakeQc({"/srv/out/clip.mp4": [BLOCKER]})

        assert only_file(export_with(qc, *fetched_call(file_record())))["qc"] == [BLOCKER]

    def test_a_file_without_records_has_no_qc(self) -> None:
        assert "qc" not in only_file(export_with(FakeQc({}), *fetched_call(file_record())))

    def test_without_a_source_no_file_has_a_qc(self) -> None:
        export = export_with(None, *fetched_call(file_record()))

        assert ("qc" not in only_file(export), export.qc_left_out) == (True, ())

    def test_the_source_is_asked_with_the_path_the_bytes_and_the_folder_of_the_call(self) -> None:
        qc = FakeQc({})

        export_with(qc, *fetched_call(file_record(path="out/clip.mp4"), cwd="/films/harbour"))

        assert qc.asked == [("out/clip.mp4", HASH, "/films/harbour")]

    def test_a_file_the_contract_cannot_hold_is_not_asked_about(self) -> None:
        qc = FakeQc({})

        export_with(qc, *fetched_call(file_record(sha256="not a hash")))

        assert qc.asked == []

    def test_the_review_stays_beside_the_qc(self) -> None:
        rows = (*fetched_call(file_record()), reviewed(HASH, "redo", reason="floats"))

        file = only_file(export_with(FakeQc({"/srv/out/clip.mp4": [BLOCKER]}), *rows))

        assert (file["review"], file["qc"]) == ({"verdict": "redo", "reason": "floats"}, [BLOCKER])

    def test_the_records_left_out_are_named_in_the_export(self) -> None:
        qc = FakeQc({}, ("beside /srv/out/clip.mp4: clip.mp4.judge.json is left out: why",))

        export = export_with(qc, *fetched_call(file_record()))

        assert export.qc_left_out == qc.left_out

    def test_a_judged_file_on_disk_gives_a_document_the_contract_holds(
        self, tmp_path: Path
    ) -> None:
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"x")
        lay(clip, record_of("flag", Fault("support"), sha256=HASH))
        builder = QcBuilder([verdict(START + 2, "judge", "redo", sha256=HASH)])

        export = export_with(builder, *fetched_call(file_record(path=str(clip))))

        assert objects_at(only_file(export), "qc")[0]["code"] == "support"
        assert contract_errors(export) == []


class TestTheEntries:
    def test_every_call_of_the_ledger_is_one_entry_in_the_order_it_began(self) -> None:
        export = exported(STRANGER, PLATE_DONE, ALTERED, SHOT_DONE)

        assert [item["tool_use_id"] for item in entries_in(export)] == ["h1", "p1", "x1", "s1"]

    def test_a_call_with_many_rows_is_still_one_entry(self) -> None:
        assert len(entries_in(exported(SHOT_DONE))) == 1

    def test_the_ledger_holds_no_call_yet(self) -> None:
        export = export_of(PLAN, budget_row(50.0))

        assert export.document["entries"] == []
        assert (export.entries, export.matched, export.ad_hoc) == (0, 0, 0)

    def test_the_counts_say_how_many_calls_the_plan_took_and_how_many_are_ad_hoc(self) -> None:
        export = exported(STRANGER, PLATE_DONE, ALTERED, SHOT_DONE, RETAKE)

        assert (export.entries, export.matched, export.ad_hoc) == (5, 3, 2)

    def test_a_ledger_of_every_kind_fits_the_contract(self) -> None:
        export = exported(PLATE_DONE, SHOT_DONE, RETAKE, ALTERED, STRANGER, SECOND_PLATE)

        assert contract_errors(export) == []

    def test_an_empty_ledger_fits_the_contract(self) -> None:
        assert contract_errors(export_of(PLAN)) == []


VOICE_URL = "https://v3.fal.media/files/line.mp3"


class RecordingFacts:
    """Gives no facts, and remembers whether each file was asked for as a voice-pinned take."""

    def __init__(self) -> None:
        self.voice_pinned: list[bool] = []

    def facts(
        self, path: str, sha256: str, cwd: str | None, qc: Sequence[JsonObject], voice_pinned: bool
    ) -> JsonObject:
        self.voice_pinned.append(voice_pinned)
        return {}


def asked_for(sent: Mapping[str, object]) -> list[bool]:
    people = [{"name": "Mara", "speaks": True, "voice": VOICE_URL}]
    plan = plan_of(
        request(id="shot", endpoint=FROM_IMAGES, input=dict(sent), shows={"people": people})
    )
    call = Call("c1", FROM_IMAGES, {**sent, "end_user_id": demo_marker("shot", 1)})
    state = state_of(*with_files(call.rows(), [file_record()]))
    status = status_as_sent(plan, state, shipped_schemas())
    source = RecordingFacts()
    export_document([status], state, NOON, facts=source, named=frozenset(state.entries))
    return source.voice_pinned


class TestVoicePinnedTakes:
    def test_a_take_made_against_the_voice_of_a_speaker_is_asked_for_as_pinned(self) -> None:
        sent = {"duration": "4", "image_urls": [LINK], "target_audio_url": VOICE_URL}

        assert asked_for(sent) == [True]

    def test_a_take_that_speaks_in_its_own_sound_is_not(self) -> None:
        assert asked_for({"duration": "4", "image_urls": [LINK]}) == [False]
