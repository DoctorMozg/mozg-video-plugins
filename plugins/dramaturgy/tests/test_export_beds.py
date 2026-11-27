"""Sound past a cut: the bed of a location under its scenes, and a voice-over that leads a scene."""

from __future__ import annotations

from dramakit.contract_schema import bundled_contract
from dramakit.export_model import Export
from export_docs import Json, MakeSubject, adding, entry, manifest_of, problems_at, section

QUAY: Json = {"id": "quay", "name": "Fish quay", "spec": "concrete quay with crates of ice"}
# The harbour, then the quay, then the harbour again: scenes sc1, sc2 and sc3, shot s04 in sc3.
A_B_A: Json = {
    **adding("locations", QUAY),
    "scenes": lambda old: [
        old[0],
        {**old[1], "location_id": "quay"},
        {**old[1], "id": "sc3", "title": "Back on the pier", "location_id": "harbour"},
    ],
    "shots[3].scene_id": "sc3",
}
BED = "audio_cues[1]"


def bed(location: str, **fields: object) -> Json:
    """Edits that add a generated bed of a location after the music cue of the example."""
    return adding(
        "audio_cues",
        {"id": f"bed_{location}", "kind": "ambience", "bed": location, "source": "generate"}
        | fields,
    )


def stem(export: Export, stem_id: str) -> Json:
    return entry(export, "stems", "stem_id", stem_id)


def narrator_in(shot_id: str, **changes: object) -> Json:
    """Edits that move the narrator's line to a shot."""
    moved = {f"narration[0].{key}": value for key, value in changes.items()}
    return {"narration[0].shot_id": shot_id, **moved}


def second_line_in(shot_id: str) -> Json:
    """Edits that add a voice-over line, narration_s02, to a shot after the narrator's."""
    return {
        "narration": lambda old: [
            *old,
            {**old[0], "id": "narration_s02", "shot_id": shot_id, "text": "Gulls answer."},
        ]
    }


class TestBeds:
    def test_a_bed_of_a_place_the_film_returns_to_plays_under_both_of_its_scenes(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {**A_B_A, **bed("harbour")})

        assert stem(export, "bed_harbour") == {
            "stem_id": "bed_harbour",
            "kind": "ambience",
            "status": "planned",
            "bed_for": ["sc1", "sc3"],
            "lead_s": 0.5,
            "tail_s": 0.5,
        }
        assert bundled_contract("assembly-manifest").validate(export.document) == []

    def test_a_bed_between_two_cuts_to_other_places_leads_and_trails(
        self, make_subject: MakeSubject
    ) -> None:
        found = stem(manifest_of(make_subject, {**A_B_A, **bed("quay")}), "bed_quay")

        assert (found["bed_for"], found["lead_s"], found["tail_s"]) == (["sc2"], 0.5, 0.5)

    def test_a_place_that_never_changes_runs_its_bed_from_end_to_end_without_lead_or_tail(
        self, make_subject: MakeSubject
    ) -> None:
        found = stem(manifest_of(make_subject, bed("harbour")), "bed_harbour")

        assert found["bed_for"] == ["sc1", "sc2"]
        assert ("lead_s" in found, "tail_s" in found) == (False, False)

    def test_a_place_that_opens_the_film_and_ends_it_leads_only_where_it_returns(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**A_B_A, **bed("harbour"), "scenes[2].location_id": "quay"}
        found = stem(manifest_of(make_subject, edits), "bed_harbour")

        assert (found["bed_for"], "lead_s" in found, found["tail_s"]) == (["sc1"], False, 0.5)

    def test_the_family_gives_the_seconds(self, make_subject: MakeSubject) -> None:
        edits = {**A_B_A, **bed("harbour"), "brief.family": "narrative"}
        found = stem(manifest_of(make_subject, edits), "bed_harbour")

        assert (found["lead_s"], found["tail_s"]) == (1, 1)

    def test_a_music_video_keeps_its_beds_on_the_cut(self, make_subject: MakeSubject) -> None:
        edits = {**A_B_A, **bed("harbour"), "brief.family": "music-video"}
        found = stem(manifest_of(make_subject, edits), "bed_harbour")

        assert ("lead_s" in found, "tail_s" in found) == (False, False)

    def test_a_bed_from_the_user_keeps_its_file_and_its_mix_fields(
        self, make_subject: MakeSubject
    ) -> None:
        edits = bed("harbour", source="user", duck_priority=1, intent="gulls and slack water")
        found = stem(manifest_of(make_subject, edits), "bed_harbour")

        assert found["note"] == "From the user: gulls and slack water"
        assert (found["duck_priority"], "shot_id" in found, "duration_s" in found) == (
            1,
            False,
            False,
        )


class TestBedRefusals:
    def test_a_bed_that_also_names_a_shot_is_a_problem_at_its_bed(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, bed("harbour", shot_id="s01"))

        assert problems_at(export, BED) == [
            f"{BED}.bed: a bed plays under every scene of its location, so it takes no shot_id "
            "or range_s"
        ]

    def test_a_bed_of_a_place_no_scene_is_at_has_nowhere_to_play(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {**adding("locations", QUAY), **bed("quay")})

        assert problems_at(export, BED) == [
            f"{BED}.bed: no scene is at quay, so the bed has nowhere to play"
        ]
        assert [each["stem_id"] for each in section(export, "stems")] == [
            "narration_s01",
            "cue_bed",
        ]


class TestVoiceOverLeads:
    def test_a_voice_over_that_opens_a_scene_comes_in_ahead_of_the_cut(
        self, make_subject: MakeSubject
    ) -> None:
        found = stem(manifest_of(make_subject, narrator_in("s03")), "narration_s01")

        assert (found["shot_id"], found["lead_s"]) == ("s03", 0.25)

    def test_a_voice_over_inside_a_scene_keeps_to_its_shot(self, make_subject: MakeSubject) -> None:
        assert "lead_s" not in stem(manifest_of(make_subject, narrator_in("s02")), "narration_s01")

    def test_the_first_line_of_the_film_has_no_cut_to_lead(self, make_subject: MakeSubject) -> None:
        assert "lead_s" not in stem(manifest_of(make_subject), "narration_s01")

    def test_a_second_line_of_the_shot_does_not_lead(self, make_subject: MakeSubject) -> None:
        edits = {**narrator_in("s03"), **second_line_in("s03")}
        found = manifest_of(make_subject, edits)

        assert stem(found, "narration_s01")["lead_s"] == 0.25
        assert "lead_s" not in stem(found, "narration_s02")

    def test_a_line_after_a_shot_that_holds_a_voice_waits_for_the_cut(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**narrator_in("s02"), **second_line_in("s03")}

        assert "lead_s" not in stem(manifest_of(make_subject, edits), "narration_s02")

    def test_a_lip_sync_line_keeps_to_the_lips_that_say_it(self, make_subject: MakeSubject) -> None:
        edits = {
            "characters[0].voice": {"profile": "eleven_v3@1", "voice_id": "Rachel"},
            "shots[2].audio_content": "speech_lipsync",
            **narrator_in("s03", delivery_mode="lip_sync", speaker_ref="fisherman"),
        }

        assert "lead_s" not in stem(manifest_of(make_subject, edits), "narration_s01")

    def test_a_music_video_keeps_its_voice_on_the_cut(self, make_subject: MakeSubject) -> None:
        edits = {**narrator_in("s03"), "brief.family": "music-video"}

        assert "lead_s" not in stem(manifest_of(make_subject, edits), "narration_s01")
