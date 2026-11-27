"""The song-analysis writer: the document it builds, the contract it holds it to, the new file."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from dvrkit.song_analysis import (
    SCHEMA_PATH,
    BeatGrid,
    HitMap,
    SongAnalysis,
    SongAnalysisRefused,
    SongAnalysisSchema,
    Tool,
    VocalMap,
    write_song_analysis,
)

EXAMPLE = (
    Path(__file__).resolve().parents[3] / "contracts" / "song-analysis" / "examples" / "song.json"
)
SONG_SHA = "a" * 64
WEIGHTS_SHA = "b" * 64
RULE = Tool("dvrkit vocal intervals", "0.12.0")
SEPARATOR = Tool("htdemucs", "4.0.1", WEIGHTS_SHA)
TRACKER = Tool("beat_this final0", "0.1", WEIGHTS_SHA)
RANKER = Tool("dvrkit onset strength", "0.15.0")
Doc = dict[str, Any]


def vocals(*spans: tuple[float, float], separated: bool = False) -> VocalMap:
    if separated:
        return VocalMap("separated", spans, RULE, SEPARATOR)
    return VocalMap("stem", spans, RULE)


def beats(beats_s: tuple[float, ...] = (0.5, 1.0, 1.5, 2.0, 2.5), every: int = 4) -> BeatGrid:
    return BeatGrid(beats_s, beats_s[::every], TRACKER)


def analysis(
    vocal_map: VocalMap | None = None, grid: BeatGrid | None = None, hits: HitMap | None = None
) -> SongAnalysis:
    return SongAnalysis("song.wav", SONG_SHA, vocal_map, grid, hits)


@pytest.fixture(scope="module")
def schema() -> SongAnalysisSchema:
    return SongAnalysisSchema.bundled()


class TestTheBundledContract:
    def test_the_synced_copy_pins_the_current_version(self, schema: SongAnalysisSchema) -> None:
        assert SCHEMA_PATH.is_file()
        assert schema.version == "0.2.0"

    def test_the_contract_example_keeps_it(self, schema: SongAnalysisSchema) -> None:
        assert schema.problems(json.loads(EXAMPLE.read_text(encoding="utf-8"))) == ()


class TestOfSong:
    def test_the_song_is_named_as_given_and_tied_to_its_bytes(self, tmp_path: Path) -> None:
        song = tmp_path / "song.wav"
        song.write_bytes(b"not really sound")

        made = SongAnalysis.of_song(song, beats=beats())

        assert made == SongAnalysis(
            str(song), hashlib.sha256(b"not really sound").hexdigest(), None, beats()
        )


class TestDocument:
    def test_a_vocal_map_from_a_stem_names_its_rule_and_no_separation(self) -> None:
        document = analysis(vocals((1, 2.5), (4, 6))).document("0.2.0")

        assert document == {
            "contract_version": "0.2.0",
            "song": {"file": "song.wav", "sha256": SONG_SHA},
            "vocal_source": "stem",
            "vocal_activity": [{"from_s": 1, "to_s": 2.5}, {"from_s": 4, "to_s": 6}],
            "method": {"vocal_activity": {"name": "dvrkit vocal intervals", "version": "0.12.0"}},
        }

    def test_both_measures_keep_the_order_of_the_schema(self, schema: SongAnalysisSchema) -> None:
        document = analysis(vocals((1, 2), separated=True), beats()).document("0.2.0")

        assert list(document) == [
            "contract_version",
            "song",
            "vocal_source",
            "vocal_activity",
            "beats_s",
            "downbeats_s",
            "method",
        ]
        assert document["downbeats_s"] == [0.5, 2.5]
        assert document["method"] == {
            "vocal_activity": RULE.as_dict(),
            "separation": {"name": "htdemucs", "version": "4.0.1", "weights_sha256": WEIGHTS_SHA},
            "beats": TRACKER.as_dict(),
        }
        assert schema.problems(document) == ()

    def test_hits_follow_the_downbeats_and_name_their_share_and_measure(
        self, schema: SongAnalysisSchema
    ) -> None:
        grid = beats((0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5), every=4)
        document = analysis(None, grid, HitMap((2.5,), 0.25, RANKER)).document(schema.version)

        assert list(document) == [
            "contract_version",
            "song",
            "beats_s",
            "downbeats_s",
            "hits_s",
            "hits_share",
            "method",
        ]
        assert (document["hits_s"], document["hits_share"]) == ([2.5], 0.25)
        assert document["method"] == {"beats": TRACKER.as_dict(), "hits": RANKER.as_dict()}
        assert schema.problems(document) == ()

    def test_a_grid_without_hits_names_none(self) -> None:
        document: Doc = analysis(None, beats()).document("0.2.0")

        assert not {"hits_s", "hits_share"} & document.keys()
        assert "hits" not in document["method"]

    @pytest.mark.parametrize(
        "measures",
        [
            pytest.param((vocals(), None), id="a song where the voice never sings"),
            pytest.param((None, beats()), id="beats alone"),
        ],
    )
    def test_one_measure_alone_keeps_the_contract(
        self, schema: SongAnalysisSchema, measures: tuple[VocalMap | None, BeatGrid | None]
    ) -> None:
        assert schema.problems(analysis(*measures).document(schema.version)) == ()


class TestProblems:
    def problems(self, schema: SongAnalysisSchema, **changes: object) -> tuple[str, ...]:
        document: Doc = analysis(vocals((1, 2)), beats()).document(schema.version)
        document.update(changes)
        return schema.problems({key: value for key, value in document.items() if value is not None})

    def test_a_song_with_no_measure_is_refused(self, schema: SongAnalysisSchema) -> None:
        found = schema.problems(analysis().document(schema.version))

        assert sorted(problem.split(":")[0] for problem in found) == ["(document)", "/method"]

    @pytest.mark.parametrize(
        ("changes", "place"),
        [
            pytest.param({"vocal_source": None}, "(document)", id="spans without their source"),
            pytest.param({"downbeats_s": None}, "(document)", id="beats without downbeats"),
            pytest.param({"vocal_source": "separated"}, "/method", id="a separation unnamed"),
            pytest.param({"method": {"beats": TRACKER.as_dict()}}, "/method", id="a rule unnamed"),
            pytest.param({"vocal_source": "mixed"}, "/vocal_source", id="an unknown source"),
            pytest.param({"song": {"file": "s.wav", "sha256": "abc"}}, "/song/sha256", id="hash"),
        ],
    )
    def test_a_shape_the_schema_refuses_is_named_where_it_is(
        self, schema: SongAnalysisSchema, changes: Doc, place: str
    ) -> None:
        found = self.problems(schema, **changes)

        assert [problem.split(":")[0] for problem in found] == [place]

    @pytest.mark.parametrize(
        ("spans", "expected"),
        [
            pytest.param(
                [{"from_s": 2, "to_s": 2}],
                "/vocal_activity/0: ends at 2 s, not after its start",
                id="an empty span",
            ),
            pytest.param(
                [{"from_s": 1, "to_s": 3}, {"from_s": 2.5, "to_s": 4}],
                "/vocal_activity/1: starts at 2.5 s, before the span before it ends at 3 s",
                id="overlapping spans",
            ),
            pytest.param(
                [{"from_s": 1, "to_s": float("nan")}],
                "/vocal_activity/0: from_s and to_s must be finite numbers",
                id="not a number",
            ),
        ],
    )
    def test_spans_out_of_order_are_named(
        self, schema: SongAnalysisSchema, spans: list[Doc], expected: str
    ) -> None:
        assert self.problems(schema, vocal_activity=spans) == (expected,)

    def test_spans_that_touch_keep_the_contract(self, schema: SongAnalysisSchema) -> None:
        spans = [{"from_s": 1, "to_s": 2}, {"from_s": 2, "to_s": 3}]

        assert self.problems(schema, vocal_activity=spans) == ()

    @pytest.mark.parametrize("name", ["beats_s", "downbeats_s"])
    def test_times_that_do_not_rise_are_named(self, schema: SongAnalysisSchema, name: str) -> None:
        found = self.problems(schema, **{name: [0.5, 1.5, 1.5, 1.0, float("inf")]})

        assert found == (
            f"/{name}/2: 1.5 s does not come after 1.5 s",
            f"/{name}/3: 1 s does not come after 1.5 s",
            f"/{name}/4: inf is not a finite number",
        )


class TestHitProblems:
    def problems(self, schema: SongAnalysisSchema, **changes: object) -> tuple[str, ...]:
        grid = beats((0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5), every=4)
        document: Doc = analysis(None, grid, HitMap((2.5, 4.5), 0.5, RANKER)).document(
            schema.version
        )
        document.update(changes)
        return schema.problems({key: value for key, value in document.items() if value is not None})

    def test_hits_on_downbeats_keep_the_contract(self, schema: SongAnalysisSchema) -> None:
        assert self.problems(schema) == ()

    def test_a_hit_that_is_not_a_downbeat_is_named(self, schema: SongAnalysisSchema) -> None:
        assert self.problems(schema, hits_s=[2.5, 3.0]) == ("/hits_s/1: 3 s is not a downbeat",)

    def test_hits_that_do_not_rise_are_named(self, schema: SongAnalysisSchema) -> None:
        assert self.problems(schema, hits_s=[4.5, 2.5]) == (
            "/hits_s/1: 2.5 s does not come after 4.5 s",
        )

    @pytest.mark.parametrize("share", [0, 1.5])
    def test_a_share_outside_zero_to_one_is_named(
        self, schema: SongAnalysisSchema, share: float
    ) -> None:
        (problem,) = self.problems(schema, hits_share=share)

        assert problem.startswith("/hits_share:")

    @pytest.mark.parametrize(
        ("changes", "place"),
        [
            pytest.param({"hits_share": None}, "(document)", id="hits without their share"),
            pytest.param({"downbeats_s": None, "beats_s": None}, "(document)", id="no grid"),
            pytest.param({"method": {"beats": TRACKER.as_dict()}}, "/method", id="measure unnamed"),
        ],
    )
    def test_hits_without_what_they_need_are_named(
        self, schema: SongAnalysisSchema, changes: Doc, place: str
    ) -> None:
        found = self.problems(schema, **changes)

        assert place in {problem.split(":")[0] for problem in found}


class TestWrite:
    def test_a_new_file_holds_the_document_it_gives_back(self, tmp_path: Path) -> None:
        path = tmp_path / "song-analysis.json"

        written = write_song_analysis(analysis(vocals((1, 2)), beats()), path)

        assert json.loads(path.read_text(encoding="utf-8")) == written
        assert written["contract_version"] == "0.2.0"

    def test_a_file_that_exists_is_never_replaced(self, tmp_path: Path) -> None:
        path = tmp_path / "song-analysis.json"
        path.write_text("kept", encoding="utf-8")

        with pytest.raises(ValueError, match="already exists and is never overwritten"):
            write_song_analysis(analysis(vocals((1, 2))), path)
        assert path.read_text(encoding="utf-8") == "kept"

    def test_a_broken_analysis_writes_nothing_and_lists_at_most_five_problems(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "song-analysis.json"
        empty = tuple((float(start), float(start)) for start in range(1, 8))

        with pytest.raises(SongAnalysisRefused) as refused:
            write_song_analysis(analysis(vocals(*empty)), path)

        assert len(refused.value.problems) == 7
        assert str(refused.value).count("/vocal_activity/") == 5
        assert str(refused.value).endswith(" and 2 more")
        assert not path.exists()

    @pytest.mark.parametrize(
        ("given", "message"),
        [
            pytest.param({"analysis": {"song": "x"}}, "analysis must be a SongAnalysis", id="dict"),
            pytest.param({"path": "song.json"}, "path must be a Path", id="text path"),
        ],
    )
    def test_arguments_of_the_wrong_kind_are_refused(
        self, tmp_path: Path, given: Doc, message: str
    ) -> None:
        arguments: Doc = {"analysis": analysis(vocals((1, 2))), "path": tmp_path / "a.json"}
        arguments.update(given)

        with pytest.raises(ValueError, match=message):
            write_song_analysis(**arguments)
