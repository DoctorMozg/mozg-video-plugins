"""PKG-005: the revisions of the profiles the provenance records against those the brief names."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.package_revisions import profile_revisions
from dramakit.subject import Unavailable
from issue_docs import skipped
from package_docs import Json, MakeSubject, dropping, one, paths

PREFIX = "tail.provenance.profile_revs."

# The harbour example names and records one-act@1, seedance-2.5@1, eleven_v3@1, nano-banana-pro@1
# and eleven_music_v2.5@1.
DIFFERENT = [
    pytest.param(
        {"brief.structure_template": "one-act@2"},
        "structure_template",
        "The provenance records the structure template one-act@1, but the brief names one-act@2.",
        id="a newer template",
    ),
    pytest.param(
        {"brief.generator_profile": "seedance-2.5@2"},
        "generator_profile",
        "The provenance records the generator profile seedance-2.5@1, "
        "but the brief names seedance-2.5@2.",
        id="a newer generator",
    ),
    pytest.param(
        {"brief.voice_profile": "other_voice@1"},
        "voice_profile",
        "The provenance records the voice profile eleven_v3@1, but the brief names other_voice@1.",
        id="another voice",
    ),
    pytest.param(
        {"brief.voice_profile": None},
        "voice_profile",
        "The provenance records the voice profile eleven_v3@1, "
        "but the brief names no voice profile.",
        id="no voice in the brief",
    ),
    pytest.param(
        {"brief.image_profile": "nano-banana-pro@2"},
        "image_profile",
        "The provenance records the image profile nano-banana-pro@1, "
        "but the brief names nano-banana-pro@2.",
        id="a newer image model",
    ),
    pytest.param(
        {"brief.music_profile": None},
        "music_profile",
        "The provenance records the music profile eleven_music_v2.5@1, "
        "but the brief names no music profile.",
        id="no music in the brief",
    ),
    pytest.param(
        {PREFIX + "generator_profile": "seedance-2.0@1"},
        "generator_profile",
        "The provenance records the generator profile seedance-2.0@1, "
        "but the brief names seedance-2.5@1.",
        id="an older record",
    ),
]


class TestRevisionsThatAgree:
    def test_the_generated_example_records_the_profiles_its_brief_names(
        self, make_subject: MakeSubject
    ) -> None:
        assert profile_revisions(make_subject()) == []

    def test_a_profile_the_brief_names_and_the_provenance_does_not_record_is_let_by(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(dropping("tail.provenance.profile_revs", "voice_profile"))

        assert profile_revisions(subject) == []

    def test_a_record_of_a_kind_of_profile_the_brief_cannot_name_is_not_compared(
        self, make_subject: MakeSubject
    ) -> None:
        assert profile_revisions(make_subject({PREFIX + "lighting_profile": "key@3"})) == []


class TestRevisionsThatDiffer:
    @pytest.mark.parametrize(("edits", "key", "message"), DIFFERENT)
    def test_a_record_that_differs_is_a_finding_at_the_record(
        self, make_subject: MakeSubject, edits: Json, key: str, message: str
    ) -> None:
        issue = one(profile_revisions(make_subject(edits)))

        assert (issue.path, issue.message) == (PREFIX + key, message)

    def test_the_quote_gives_the_record_and_the_brief_member(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(profile_revisions(make_subject({"brief.generator_profile": "seedance-2.5@2"})))

        assert issue.quote == (
            "tail.provenance.profile_revs.generator_profile is seedance-2.5@1; "
            "brief.generator_profile is seedance-2.5@2, and the two name the revision in use"
        )

    def test_the_quote_of_a_profile_the_brief_leaves_out_says_it_is_not_set(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(profile_revisions(make_subject({"brief.voice_profile": None})))

        assert "brief.voice_profile is not set" in issue.quote

    def test_the_fix_is_for_the_writer_to_decide_which_side_is_right(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(profile_revisions(make_subject({"brief.structure_template": "one-act@2"})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Build the package again with the structure template the brief names, "
            "or name one-act@1 in the brief.",
        )

    def test_every_profile_that_differs_is_reported_in_the_order_of_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"brief.voice_profile": "eleven_v3@2", "brief.structure_template": "one-act@2"}
        )

        assert paths(profile_revisions(subject)) == [
            PREFIX + "structure_template",
            PREFIX + "voice_profile",
        ]


class TestNothingRecorded:
    def test_a_package_that_records_no_revisions_has_nothing_to_compare(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="records no profile revisions"):
            profile_revisions(make_subject(base="kitchen"))

    def test_an_empty_record_is_no_record(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match="records no profile revisions"):
            profile_revisions(make_subject({"tail.provenance.profile_revs": {}}))

    def test_records_of_kinds_the_brief_cannot_name_leave_nothing_to_compare(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"tail.provenance.profile_revs": {"lighting_profile": "key@3"}})

        reason = skipped(lambda: profile_revisions(subject))

        assert reason == "the provenance records no revision of a profile the brief can name"
