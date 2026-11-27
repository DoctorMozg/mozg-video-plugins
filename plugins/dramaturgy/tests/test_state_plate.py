"""The plate of a state an episode starts: the delta names the asset that shows it, and the
asset is an edit of the plate of the state it changes."""

from __future__ import annotations

import pytest
from document_edits import Json
from dramakit.errors import PackageError
from dramakit.view_shots import shots_view
from fixtures_package import MakeDocument, MakePackage, MakeSubject, PackageErrors
from view_docs import rows_of, sections

CHANGED = "yellow oilskin coat soaked through, dark trousers, rubber boots"
PLATE: Json = {
    "id": "fisherman-soaked",
    "kind": "character reference",
    "subject_id": "fisherman",
    "depends_on": ["fisherman-ref"],
    "source": "generate",
    "brief": (
        f"The fisherman on the same plain ground, the sheet edited for one change only: {CHANGED}."
    ),
}
STARTED: Json = {
    "subject": "fisherman",
    "state": "soaked",
    "parent": "base",
    "changes": {"outfit": CHANGED},
    "plate": "fisherman-soaked",
    "at": "s02",
}


def with_state(asset: Json = PLATE, **started: object) -> Json:
    return {
        "assets": lambda old: [*old, asset],
        "series_delta": {"states_started": [{**STARTED, **started}]},
    }


class TestThePlateOfAState:
    def test_the_contract_takes_a_plate_on_a_started_state(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        assert package_errors(make_document(with_state())) == []

    def test_the_package_reads_the_asset_id_of_the_plate(self, make_package: MakePackage) -> None:
        package = make_package(with_state())

        assert package.series_delta is not None
        assert package.series_delta.states_started[0].plate == "fisherman-soaked"

    def test_a_state_with_no_plate_still_reads(self, make_package: MakePackage) -> None:
        bare = {key: value for key, value in STARTED.items() if key != "plate"}

        package = make_package({"series_delta": {"states_started": [bare]}})

        assert package.series_delta is not None
        assert package.series_delta.states_started[0].plate is None


class TestAPlateTheStateCannotUse:
    @pytest.mark.parametrize(
        ("edits", "words"),
        [
            pytest.param(
                with_state(plate="no-such-asset") | {"assets": lambda old: old},
                "names no asset",
                id="an asset the package lacks",
            ),
            pytest.param(
                with_state({**PLATE, "subject_id": "harbour"}),
                "not of 'fisherman'",
                id="the plate of another subject",
            ),
            pytest.param(
                with_state({**PLATE, "depends_on": []}),
                "depends on no plate",
                id="a plate drawn from nothing",
            ),
        ],
    )
    def test_the_package_is_refused_with_the_path_of_the_state(
        self, make_package: MakePackage, edits: Json, words: str
    ) -> None:
        with pytest.raises(PackageError) as refused:
            make_package(edits)

        assert "series_delta.states_started[0].plate" in str(refused.value)
        assert words in str(refused.value)


class TestWhereTheStateIsUsed:
    """The state starts at s02; s03 shows the fisherman after it."""

    def test_the_shot_list_names_the_state_a_shot_shows(self, make_subject: MakeSubject) -> None:
        view = shots_view(make_subject(with_state()))

        rows = {row["Shot"].split()[0]: row for row in rows_of(sections(view)["Shot list"])}
        assert rows["s02"]["State"] == "fisherman soaked starts"
        assert rows["s03"]["State"] == "fisherman soaked"
        assert "State" not in rows["s01"] or rows["s01"]["State"] == ""

    def test_a_package_that_starts_no_state_has_no_state_column(
        self, make_subject: MakeSubject
    ) -> None:
        rows = rows_of(sections(shots_view(make_subject()))["Shot list"])

        assert all("State" not in row for row in rows)
