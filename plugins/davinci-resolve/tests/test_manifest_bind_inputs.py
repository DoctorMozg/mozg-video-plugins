"""dvr-manifest bind, the inputs: the skeleton and the evidence each shot gets from the sources."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import cast

import pytest
from bind_docs import entry_of, stand_in
from dvrkit.manifest import ManifestChecker
from dvrkit.manifest_bind_folder import FolderScan, Ignored, NameBook, scan_folder
from dvrkit.manifest_bind_inputs import (
    Inventory,
    InventoryBuilder,
    Skeleton,
    load_skeleton,
)
from dvrkit.manifest_bind_io import BindInputError, BindRefused, safe_resolve
from dvrkit.manifest_bind_judge import Evidence, FileClaim, Source
from dvrkit.manifest_bind_ledger import Ledger, LedgerFile
from dvrkit.report import quoted
from ledger_docs import Doc
from manifest_docs import cue, manifest, shot, stem


@pytest.fixture(scope="module")
def checker() -> ManifestChecker:
    return ManifestChecker.bundled()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


def exactly(message: str) -> str:
    return f"^{re.escape(message)}$"


def write_json(home: Path, document: object, name: str = "skeleton.json") -> Path:
    path = home / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def skeleton_of(home: Path, shots: list[Doc], **project: object) -> Skeleton:
    document = manifest(shots)
    cast("Doc", document["project"]).update(project)
    return Skeleton(home / "skeleton.json", document)


def scored(home: Path, *stems: Doc) -> Skeleton:
    """A skeleton of one shot that has these stems."""
    return Skeleton(home / "skeleton.json", manifest([shot("s1", 1)], stems=list(stems)))


def footage(shot_id: str, clip_id: str | None = "cam1", **fields: object) -> Doc:
    extra: Doc = {"origin": "footage", "in_s": 1, "out_s": 3, "planned_s": 2}
    if clip_id is not None:
        extra["clip_id"] = clip_id
    return shot(shot_id, 1, **{**extra, **fields})


def scanned(home: Path, skeleton: Skeleton | None, *names: str) -> FolderScan:
    clips = home / "clips"
    for name in names:
        stand_in(clips, name)
    book = NameBook.open("generated") if skeleton is None else skeleton.names()
    return scan_folder(clips, book)


def ledger_of(*entries: object, unreadable: tuple[Ignored, ...] = ()) -> Ledger:
    return Ledger(("ledger-1",), tuple(entries), unreadable)  # type: ignore[arg-type]


class TestLoadingASkeleton:
    def test_a_valid_skeleton_comes_with_its_shots_project_and_sources(
        self, home: Path, checker: ManifestChecker
    ) -> None:
        document = manifest([shot("s1", 1), shot("s2", 2)], name="Demo")
        document["sources"] = {"plan_id": "plan-1"}
        path = write_json(home, document)

        skeleton = load_skeleton(path, checker)

        assert skeleton.path == path
        assert [item["shot_id"] for item in skeleton.shots] == ["s1", "s2"]
        assert skeleton.project["name"] == "Demo"
        assert skeleton.sources == {"plan_id": "plan-1"}

    def test_a_skeleton_without_sources_has_an_empty_block(
        self, home: Path, checker: ManifestChecker
    ) -> None:
        assert load_skeleton(write_json(home, manifest()), checker).sources == {}

    def test_warnings_do_not_stop_a_skeleton(self, home: Path, checker: ManifestChecker) -> None:
        document = manifest(timeline_fps=23.976)

        assert load_skeleton(write_json(home, document), checker).project["timeline_fps"] == 23.976

    def test_the_loading_is_logged(
        self, home: Path, checker: ManifestChecker, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = write_json(home, manifest([shot("s1", 1), shot("s2", 2)]))

        with caplog.at_level("INFO", logger="dvrkit.manifest_bind_inputs"):
            load_skeleton(path, checker)

        assert f"skeleton {path}: 2 shot(s)" in [r.getMessage() for r in caplog.records]

    def test_a_skeleton_that_is_not_there_is_an_input_error(
        self, home: Path, checker: ManifestChecker
    ) -> None:
        with pytest.raises(BindInputError, match="skeleton not found"):
            load_skeleton(home / "gone.json", checker)

    def test_a_skeleton_that_is_no_json_is_an_input_error(
        self, home: Path, checker: ManifestChecker
    ) -> None:
        path = home / "skeleton.json"
        path.write_text("{", encoding="utf-8")

        with pytest.raises(BindInputError, match="is not JSON"):
            load_skeleton(path, checker)

    def test_a_skeleton_that_is_a_list_is_an_input_error(
        self, home: Path, checker: ManifestChecker
    ) -> None:
        with pytest.raises(BindInputError, match="must hold a JSON object"):
            load_skeleton(write_json(home, []), checker)

    def test_a_skeleton_that_breaks_a_rule_is_refused_with_the_findings(
        self, home: Path, checker: ManifestChecker
    ) -> None:
        path = write_json(home, manifest([shot("s1", 1), shot("s1", 2)]))

        with pytest.raises(BindRefused) as raised:
            load_skeleton(path, checker)

        assert str(raised.value) == (
            f"the skeleton {path} fails the manifest checker: duplicate_id at "
            "/shots/1/shot_id: shot_id 's1' already appears at index 0"
        )
        assert [finding.code for finding in raised.value.findings] == ["duplicate_id"]

    def test_a_skeleton_that_breaks_the_schema_is_refused_at_the_root(
        self, home: Path, checker: ManifestChecker
    ) -> None:
        document = manifest()
        del document["project"]

        with pytest.raises(BindRefused) as raised:
            load_skeleton(write_json(home, document), checker)

        assert " fails the manifest checker: schema.required at /: " in str(raised.value)

    def test_the_number_of_further_problems_is_told(
        self, home: Path, checker: ManifestChecker
    ) -> None:
        shots = [shot("s1", 1), shot("s1", 1), shot("s1", 1)]

        path = write_json(home, manifest(shots))

        with pytest.raises(BindRefused) as raised:
            load_skeleton(path, checker)

        assert str(raised.value) == (
            f"the skeleton {path} fails the manifest checker: duplicate_order at /shots/1/order: "
            "order 1 already belongs to shot 's1' at index 0 and 3 more"
        )
        assert len(raised.value.findings) == 4

    def test_a_backwards_footage_range_does_not_make_a_skeleton_unfit(
        self, home: Path, checker: ManifestChecker
    ) -> None:
        document = manifest([footage("f1", in_s=5, out_s=2)])

        skeleton = load_skeleton(write_json(home, document), checker)

        assert skeleton.shots[0]["in_s"] == 5

    def test_a_backwards_range_does_not_hide_another_problem(
        self, home: Path, checker: ManifestChecker
    ) -> None:
        document = manifest([footage("f1", in_s=5, out_s=2), shot("f1", 2)])

        with pytest.raises(BindRefused) as raised:
            load_skeleton(write_json(home, document), checker)

        assert [finding.code for finding in raised.value.findings] == ["duplicate_id"]

    def test_the_path_must_be_a_path(self, checker: ManifestChecker) -> None:
        with pytest.raises(ValueError, match=exactly("path must be a Path, got 'skeleton.json'")):
            load_skeleton("skeleton.json", checker)  # type: ignore[arg-type]


class TestTheSkeletonValue:
    PATH = Path("/work/skeleton.json")

    @pytest.mark.parametrize(
        ("path", "document", "message"),
        [
            ("sk.json", {"project": {}, "shots": [{}]}, "path must be a Path, got 'sk.json'"),
            (PATH, [], "document must be an object, got a list"),
            (PATH, {"shots": [{}]}, "a skeleton needs a project and at least one shot"),
            (PATH, {"project": {}}, "a skeleton needs a project and at least one shot"),
            (
                PATH,
                {"project": {}, "shots": []},
                "a skeleton needs a project and at least one shot",
            ),
            (
                PATH,
                {"project": [], "shots": [{}]},
                "a skeleton needs a project and at least one shot",
            ),
            (
                PATH,
                {"project": {}, "shots": ["s1"]},
                "a skeleton needs a project and at least one shot",
            ),
        ],
    )
    def test_a_skeleton_without_a_project_or_shots_is_refused(
        self, path: object, document: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=exactly(message)):
            Skeleton(path, document)  # type: ignore[arg-type]

    def test_the_base_of_a_skeleton_is_its_folder(self, home: Path) -> None:
        assert skeleton_of(home, [shot()]).base == home.resolve()

    def test_a_relative_media_root_starts_at_the_folder_of_the_skeleton(self, home: Path) -> None:
        assert skeleton_of(home, [shot()], media_root="clips/final").base == (
            home.resolve() / "clips" / "final"
        )

    def test_an_absolute_media_root_is_kept(self, home: Path, tmp_path: Path) -> None:
        elsewhere = tmp_path / "elsewhere"

        assert skeleton_of(home, [shot()], media_root=str(elsewhere)).base == elsewhere.resolve()

    def test_a_media_root_that_is_a_link_is_followed(self, home: Path) -> None:
        real = home / "real"
        real.mkdir()
        (home / "link").symlink_to(real)

        assert skeleton_of(home, [shot()], media_root="link").base == real.resolve()

    @pytest.mark.parametrize("root", ["", None, 5])
    def test_no_usable_media_root_means_the_folder(self, home: Path, root: object) -> None:
        assert skeleton_of(home, [shot()], media_root=root).base == home.resolve()

    def test_a_skeleton_gives_its_stems_cues_and_sources_and_nothing_that_is_no_object(
        self, home: Path
    ) -> None:
        document = manifest([shot()])
        document.update(
            stems=[stem("v1"), "junk"], cues=[cue("c1"), 7], sources={"plan_id": "plan-1"}
        )

        skeleton = Skeleton(home / "skeleton.json", document)

        assert [item["stem_id"] for item in skeleton.stems] == ["v1"]
        assert [item["cue_id"] for item in skeleton.cues] == ["c1"]
        assert skeleton.sources == {"plan_id": "plan-1"}

    def test_a_skeleton_without_stems_cues_or_sources_has_none(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot()])

        assert (skeleton.stems, skeleton.cues, dict(skeleton.sources)) == ((), (), {})

    @pytest.mark.parametrize(
        ("written", "expected"),
        [("..", ".."), ("", None), (7, None), (None, None)],
        ids=["a folder", "empty", "a number", "null"],
    )
    def test_the_film_folder_is_the_text_the_skeleton_wrote_or_none(
        self, home: Path, written: object, expected: str | None
    ) -> None:
        document = manifest([shot()])
        document["film_folder"] = written

        assert Skeleton(home / "skeleton.json", document).film_folder == expected

    def test_a_skeleton_without_a_film_folder_has_none(self, home: Path) -> None:
        assert skeleton_of(home, [shot()]).film_folder is None

    def test_the_names_of_a_skeleton_are_its_shot_ids_and_its_clip_ids(self, home: Path) -> None:
        skeleton = skeleton_of(
            home,
            [
                shot("s1", 1),
                shot("t1", 2, origin="title"),
                footage("f1", "cam1"),
                footage("f2", None),
            ],
        )

        book = skeleton.names()

        assert [claim.key for claim in book.claims("s1_a2")] == ["s1"]
        assert [(claim.key, claim.clip) for claim in book.claims("cam1")] == [("cam1", True)]
        assert book.claims("f1") == ()
        assert [claim.origin for claim in book.claims("t1")] == ["title"]
        assert "no clip_id" in book.why_not("f2")


class TestEvidenceWithoutASkeleton:
    def test_a_file_makes_a_shot_of_its_stem(self, home: Path) -> None:
        scan = scanned(home, None, "s1.mp4")

        inventory = InventoryBuilder().build(scan)

        (evidence,) = inventory.evidence["s1"].claims
        assert evidence == FileClaim(
            safe_resolve(home / "clips" / "s1.mp4"), "s1.mp4", 1, Source.FOLDER
        )
        assert list(inventory.evidence) == ["s1"]

    def test_the_shots_come_in_natural_order(self, home: Path) -> None:
        names = ("s10.mp4", "s100.mp4", "s2.mp4", "s1.mp4", "a1.mp4")

        inventory = InventoryBuilder().build(scanned(home, None, *names))

        assert list(inventory.evidence) == ["a1", "s1", "s2", "s10", "s100"]

    def test_attempts_of_a_shot_are_claims_of_one_shot(self, home: Path) -> None:
        scan = scanned(home, None, "s1_a1.mp4", "s1-a2.mov", "s1.a3.mkv")

        claims = InventoryBuilder().build(scan).evidence["s1"].claims

        assert sorted((claim.attempt, claim.name) for claim in claims) == [
            (1, "s1_a1.mp4"),
            (2, "s1-a2.mov"),
            (3, "s1.a3.mkv"),
        ]

    def test_a_file_that_is_a_link_is_claimed_by_the_path_it_leads_to(self, home: Path) -> None:
        real = stand_in(home / "real", "x.mp4")
        (home / "clips").mkdir()
        (home / "clips" / "s1.mp4").symlink_to(real)
        scan = scan_folder(home / "clips", NameBook.open("generated"))

        (claim,) = InventoryBuilder().build(scan).evidence["s1"].claims

        assert claim.path == real.resolve()
        assert claim.name == "s1.mp4"

    def test_what_the_folder_leaves_over_is_passed_on(self, home: Path) -> None:
        inventory = InventoryBuilder().build(scanned(home, None, "s1.mp4", "notes.txt"))

        assert inventory.ignored == (Ignored("folder", "notes.txt", "unknown extension '.txt'"),)

    def test_ledger_entries_make_shots_and_their_files_are_claims(self, home: Path) -> None:
        file = LedgerFile(home / "clips" / "gen.mp4", "a" * 64)
        entry = entry_of("verified", shot_id="s7", files=[file])

        inventory = InventoryBuilder().build(ledger=ledger_of(entry))

        evidence = inventory.evidence["s7"]
        assert evidence.entries == (entry,)
        assert evidence.claims == (
            FileClaim(file.path, "gen.mp4", 1, Source.LEDGER, entry, "a" * 64),
        )

    def test_a_ledger_claim_is_of_the_attempt_the_entry_has(self, home: Path) -> None:
        entry = entry_of(
            "fetched", attempt=3, shot_id="s7", files=[LedgerFile(home / "a.mp4", None)]
        )

        (claim,) = InventoryBuilder().build(ledger=ledger_of(entry)).evidence["s7"].claims

        assert (claim.attempt, claim.ledger_sha256) == (3, None)

    @pytest.mark.parametrize(
        "state",
        [
            "refused",
            "failed",
            "cancelled",
            "orphaned",
            "released",
            "reserved",
            "pending",
            "completed",
        ],
    )
    def test_an_entry_that_delivered_nothing_is_evidence_without_a_file(
        self, home: Path, state: str
    ) -> None:
        entry = entry_of(state, shot_id="s7", files=[LedgerFile(home / "a.mp4", None)])

        evidence = InventoryBuilder().build(ledger=ledger_of(entry)).evidence["s7"]

        assert (evidence.entries, evidence.claims) == ((entry,), ())

    def test_the_entries_of_a_shot_keep_the_order_of_the_ledger(self, home: Path) -> None:
        first, second = entry_of("failed", index=0, shot_id="s1"), entry_of("verified", index=1)

        evidence = InventoryBuilder().build(ledger=ledger_of(first, second)).evidence["s1"]

        assert evidence.entries == (first, second)

    def test_the_folder_and_the_ledger_add_up_on_one_shot(self, home: Path) -> None:
        entry = entry_of("verified", shot_id="s1")

        inventory = InventoryBuilder().build(
            scanned(home, None, "s1.mp4", "s2.mp4"), ledger_of(entry)
        )

        assert list(inventory.evidence) == ["s1", "s2"]
        assert len(inventory.evidence["s1"].claims) == 1
        assert inventory.evidence["s1"].entries == (entry,)

    def test_an_entry_without_a_shot_is_ad_hoc_and_listed(self, home: Path) -> None:
        entry = entry_of("verified", shot_id=None)

        inventory = InventoryBuilder().build(ledger=ledger_of(entry))

        assert inventory.evidence == {}
        assert inventory.ignored == (
            Ignored("ledger", entry.label, "has no links.shot_id, so it belongs to no shot"),
        )

    @pytest.mark.parametrize("shot_id", ["a b", "-s1", "s/1", "x" * 129, "кадр"])
    def test_a_shot_id_the_schema_would_refuse_is_listed(self, home: Path, shot_id: str) -> None:
        entry = entry_of("verified", shot_id=shot_id)

        inventory = InventoryBuilder().build(ledger=ledger_of(entry))

        assert inventory.evidence == {}
        (ignored,) = inventory.ignored
        assert ignored.reason.startswith("names ")
        assert ", which is not a valid shot id: letters, digits," in ignored.reason

    def test_the_leftovers_come_folder_first_then_the_unreadable_then_the_ad_hoc(
        self, home: Path
    ) -> None:
        unreadable = Ignored("ledger", "entry 4", "is 5 and not an object")
        adhoc = entry_of("verified", shot_id=None)

        inventory = InventoryBuilder().build(
            scanned(home, None, "notes.txt"), ledger_of(adhoc, unreadable=(unreadable,))
        )

        assert [(item.source, item.name) for item in inventory.ignored] == [
            ("folder", "notes.txt"),
            ("ledger", "entry 4"),
            ("ledger", adhoc.label),
        ]

    def test_nothing_gives_an_empty_inventory(self) -> None:
        assert InventoryBuilder().build() == Inventory({}, ())

    def test_two_thousand_shots_are_sorted_in_good_time(self, home: Path) -> None:
        entries = [entry_of("pending", index=n, shot_id=f"s{n}") for n in range(2000)]

        inventory = InventoryBuilder().build(ledger=ledger_of(*entries))

        assert list(inventory.evidence)[:3] == ["s0", "s1", "s2"]
        assert len(inventory.evidence) == 2000


class TestEvidenceWithASkeleton:
    def test_every_shot_of_the_skeleton_has_a_record_in_its_own_order(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot("s10", 1), shot("s2", 2), shot("s1", 3)])

        inventory = InventoryBuilder(skeleton).build()

        assert list(inventory.evidence) == ["s10", "s2", "s1"]
        assert all(not e.claims and not e.entries for e in inventory.evidence.values())

    def test_files_go_to_the_shots_they_name(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot("s1", 1), shot("s2", 2)])
        scan = scanned(home, skeleton, "s1_a2.mp4", "s2.mp4")

        inventory = InventoryBuilder(skeleton).build(scan)

        assert [(c.name, c.attempt) for c in inventory.evidence["s1"].claims] == [("s1_a2.mp4", 2)]
        assert [(c.name, c.attempt) for c in inventory.evidence["s2"].claims] == [("s2.mp4", 1)]

    def test_a_file_the_skeleton_does_not_name_is_left_over_by_the_scan(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot("s1", 1)])
        scan = scanned(home, skeleton, "s1.mp4", "extra.mp4")

        inventory = InventoryBuilder(skeleton).build(scan)

        assert inventory.ignored == (
            Ignored("folder", "extra.mp4", "names no shot or clip of the skeleton"),
        )
        assert list(inventory.evidence) == ["s1"]

    def test_a_clip_goes_to_every_footage_shot_that_cuts_from_it(self, home: Path) -> None:
        skeleton = skeleton_of(
            home, [footage("f1", "cam1"), footage("f2", "cam1", out_s=4), footage("f3", "cam2")]
        )
        scan = scanned(home, skeleton, "cam1.mov")

        inventory = InventoryBuilder(skeleton).build(scan)

        assert [len(inventory.evidence[key].claims) for key in ("f1", "f2", "f3")] == [1, 1, 0]
        assert inventory.evidence["f1"].claims == inventory.evidence["f2"].claims

    def test_a_file_whose_stem_is_a_shot_and_a_clip_goes_to_both(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot("cam1", 1), footage("f1", "cam1")])
        scan = scanned(home, skeleton, "cam1.mov")

        inventory = InventoryBuilder(skeleton).build(scan)

        assert len(inventory.evidence["cam1"].claims) == 1
        assert len(inventory.evidence["f1"].claims) == 1

    def test_a_file_the_skeleton_lists_is_a_claim_as_written_that_keeps_its_attempt(
        self, home: Path
    ) -> None:
        skeleton = skeleton_of(home, [shot("s1", 1, file="clips/s1.mp4", attempt=3)])

        (claim,) = InventoryBuilder(skeleton).build().evidence["s1"].claims

        assert claim == FileClaim(
            safe_resolve(home / "clips" / "s1.mp4"), "clips/s1.mp4", 3, Source.SKELETON, kept=True
        )

    def test_a_listed_file_without_an_attempt_is_the_first_and_keeps_none(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot("s1", 1, file="s1.mp4")])

        (claim,) = InventoryBuilder(skeleton).build().evidence["s1"].claims

        assert (claim.attempt, claim.kept) == (1, False)

    @pytest.mark.parametrize("attempt", [0, -2, True, "2", 1.5, None])
    def test_an_attempt_that_is_no_count_is_the_first(self, home: Path, attempt: object) -> None:
        # The schema would refuse the odd value, so the skeleton is made without the checker.
        odd = skeleton_of(home, [shot("s1", 1, file="s1.mp4", attempt=attempt)])

        (claim,) = InventoryBuilder(odd).build().evidence["s1"].claims

        assert (claim.attempt, claim.kept) == (1, False)

    def test_a_listed_file_of_a_footage_shot_is_always_the_first_take(self, home: Path) -> None:
        skeleton = skeleton_of(home, [footage("f1", "cam1", file="cam1.mov", attempt=4)])

        (claim,) = InventoryBuilder(skeleton).build().evidence["f1"].claims

        assert (claim.attempt, claim.kept) == (1, False)

    def test_a_listed_absolute_path_is_kept_and_a_relative_one_follows_the_media_root(
        self, home: Path, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere" / "s2.mp4"
        skeleton = skeleton_of(
            home,
            [shot("s1", 1, file="s1.mp4"), shot("s2", 2, file=str(elsewhere))],
            media_root="media",
        )

        evidence = InventoryBuilder(skeleton).build().evidence

        assert evidence["s1"].claims[0].path == home.resolve() / "media" / "s1.mp4"
        assert evidence["s2"].claims[0].path == elsewhere.resolve()

    def test_the_folder_and_the_skeleton_may_name_the_same_file(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot("s1", 1, file="clips/s1.mp4")])
        scan = scanned(home, skeleton, "s1.mp4")

        claims = InventoryBuilder(skeleton).build(scan).evidence["s1"].claims

        assert sorted(claim.source for claim in claims) == [Source.FOLDER, Source.SKELETON]
        assert len({claim.path for claim in claims}) == 1

    def test_an_entry_goes_to_the_shot_it_links(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot("s1", 1), shot("s2", 2)])
        entry = entry_of("verified", shot_id="s2", files=[LedgerFile(home / "g.mp4", None)])

        evidence = InventoryBuilder(skeleton).build(ledger=ledger_of(entry)).evidence

        assert evidence["s1"].entries == ()
        assert evidence["s2"].entries == (entry,)
        assert len(evidence["s2"].claims) == 1

    def test_an_entry_for_a_shot_the_skeleton_lacks_is_listed(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot("s1", 1)])
        entry = entry_of("verified", shot_id="s9")

        inventory = InventoryBuilder(skeleton).build(ledger=ledger_of(entry))

        assert inventory.ignored == (
            Ignored("ledger", entry.label, "names shot 's9', which the skeleton does not have"),
        )

    def test_an_entry_for_a_footage_shot_is_listed(self, home: Path) -> None:
        skeleton = skeleton_of(home, [footage("f1", "cam1")])
        entry = entry_of("verified", shot_id="f1")

        inventory = InventoryBuilder(skeleton).build(ledger=ledger_of(entry))

        assert inventory.ignored == (
            Ignored(
                "ledger", entry.label, "is for the footage shot 'f1', which is found by its clip"
            ),
        )
        assert inventory.evidence["f1"].entries == ()

    def test_an_entry_with_a_shot_id_the_schema_would_refuse_is_just_unknown(
        self, home: Path
    ) -> None:
        skeleton = skeleton_of(home, [shot("s1", 1)])

        inventory = InventoryBuilder(skeleton).build(ledger=ledger_of(entry_of(shot_id="a b")))

        assert inventory.ignored[0].reason == "names shot 'a b', which the skeleton does not have"

    def test_an_ad_hoc_entry_is_listed_with_a_skeleton_too(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot("s1", 1)])

        inventory = InventoryBuilder(skeleton).build(ledger=ledger_of(entry_of(shot_id=None)))

        assert [item.reason for item in inventory.ignored] == [
            "has no links.shot_id, so it belongs to no shot"
        ]


class TestSoundEntries:
    @pytest.fixture
    def skeleton(self, home: Path) -> Skeleton:
        return scored(
            home,
            stem("v1"),
            stem("bed", kind="music"),
            stem("door", kind="sfx"),
            stem("sound", kind="native"),
        )

    def test_every_stem_of_the_skeleton_has_evidence_even_when_nothing_names_it(
        self, skeleton: Skeleton
    ) -> None:
        inventory = InventoryBuilder(skeleton).build()

        assert list(inventory.stems) == ["v1", "bed", "door", "sound"]
        assert all(found == Evidence() for found in inventory.stems.values())

    def test_a_narration_entry_goes_to_the_voice_stem_it_names(
        self, home: Path, skeleton: Skeleton
    ) -> None:
        entry = entry_of(shot_id=None, narration_id="v1", files=[LedgerFile(home / "v1.wav", None)])

        stems = InventoryBuilder(skeleton).build(ledger=ledger_of(entry)).stems

        assert stems["v1"].entries == (entry,)
        assert [claim.path for claim in stems["v1"].claims] == [home / "v1.wav"]
        assert (stems["bed"], stems["door"]) == (Evidence(), Evidence())

    @pytest.mark.parametrize("stem_id", ["bed", "door"])
    def test_a_cue_entry_goes_to_the_music_or_sfx_stem_it_names(
        self, home: Path, skeleton: Skeleton, stem_id: str
    ) -> None:
        entry = entry_of(shot_id=None, cue_id=stem_id)

        stems = InventoryBuilder(skeleton).build(ledger=ledger_of(entry)).stems

        assert stems[stem_id].entries == (entry,)
        assert stems["v1"] == Evidence()

    def test_the_claim_of_a_delivered_file_is_the_ledgers_with_its_entry_and_hash(
        self, home: Path, skeleton: Skeleton
    ) -> None:
        entry = entry_of(
            "verified", shot_id=None, cue_id="bed", files=[LedgerFile(home / "b.mp3", "ab" * 32)]
        )

        (claim,) = InventoryBuilder(skeleton).build(ledger=ledger_of(entry)).stems["bed"].claims

        assert (claim.source, claim.entry, claim.ledger_sha256) == (Source.LEDGER, entry, "ab" * 32)
        assert claim.attempt == entry.attempt

    @pytest.mark.parametrize("state", ["failed", "pending", "refused"])
    def test_an_entry_that_delivered_nothing_brings_no_claim(
        self, home: Path, skeleton: Skeleton, state: str
    ) -> None:
        entry = entry_of(
            state, shot_id=None, cue_id="bed", files=[LedgerFile(home / "b.mp3", None)]
        )

        found = InventoryBuilder(skeleton).build(ledger=ledger_of(entry)).stems["bed"]

        assert (found.claims, found.entries) == ((), (entry,))

    def test_the_attempts_of_a_stem_all_reach_it(self, home: Path, skeleton: Skeleton) -> None:
        first = entry_of(shot_id=None, narration_id="v1", attempt=1, index=0)
        second = entry_of(shot_id=None, narration_id="v1", attempt=2, index=1)

        stems = InventoryBuilder(skeleton).build(ledger=ledger_of(first, second)).stems

        assert stems["v1"].entries == (first, second)

    def test_a_request_for_sound_is_no_take_of_a_shot_even_when_it_links_one(
        self, home: Path, skeleton: Skeleton
    ) -> None:
        entry = entry_of(shot_id="s1", narration_id="v1", files=[LedgerFile(home / "v1.wav", None)])

        inventory = InventoryBuilder(skeleton).build(ledger=ledger_of(entry))

        assert inventory.evidence["s1"] == Evidence()
        assert inventory.stems["v1"].entries == (entry,)
        assert inventory.ignored == ()

    def test_an_entry_for_a_narration_line_without_a_voice_stem_is_listed(
        self, skeleton: Skeleton
    ) -> None:
        entry = entry_of(shot_id=None, narration_id="ghost")

        inventory = InventoryBuilder(skeleton).build(ledger=ledger_of(entry))

        assert inventory.ignored == (
            Ignored(
                "ledger",
                entry.label,
                "names narration 'ghost', which the skeleton has no voice stem for",
            ),
        )
        assert all(found == Evidence() for found in inventory.stems.values())

    @pytest.mark.parametrize(
        ("narration_id", "cue_id", "reason"),
        [
            ("bed", None, "names narration 'bed', which the skeleton has no voice stem for"),
            (
                None,
                "v1",
                "names cue 'v1', which the skeleton has no music, sfx or ambience stem for",
            ),
            (
                None,
                "sound",
                "names cue 'sound', which the skeleton has no music, sfx or ambience stem for",
            ),
        ],
        ids=["a music stem for a line", "a voice stem for a cue", "a native stem for a cue"],
    )
    def test_a_stem_of_the_wrong_kind_is_not_the_one_an_entry_names(
        self, skeleton: Skeleton, narration_id: str | None, cue_id: str | None, reason: str
    ) -> None:
        entry = entry_of(shot_id=None, narration_id=narration_id, cue_id=cue_id)

        inventory = InventoryBuilder(skeleton).build(ledger=ledger_of(entry))

        assert [item.reason for item in inventory.ignored] == [reason]

    def test_without_a_skeleton_there_is_no_stem_and_the_entry_is_listed(self) -> None:
        entry = entry_of(shot_id=None, narration_id="v1")

        inventory = InventoryBuilder().build(ledger=ledger_of(entry))

        assert inventory.stems == {}
        assert inventory.evidence == {}
        assert [item.reason for item in inventory.ignored] == [
            "names a narration line or a cue, and only a skeleton has stems to give it to"
        ]

    def test_a_skeleton_without_stems_gives_none_and_lists_the_entry(self, home: Path) -> None:
        skeleton = skeleton_of(home, [shot("s1", 1)])

        inventory = InventoryBuilder(skeleton).build(
            ledger=ledger_of(entry_of(shot_id=None, cue_id="bed"))
        )

        assert inventory.stems == {}
        assert len(inventory.ignored) == 1

    def test_a_sound_entry_and_a_shot_entry_find_their_own_homes(
        self, home: Path, skeleton: Skeleton
    ) -> None:
        picture = entry_of(shot_id="s1", index=0)
        sound = entry_of(shot_id=None, narration_id="v1", index=1)

        inventory = InventoryBuilder(skeleton).build(ledger=ledger_of(picture, sound))

        assert inventory.evidence["s1"].entries == (picture,)
        assert inventory.stems["v1"].entries == (sound,)


class TestTheCallsOfTheBuilder:
    @pytest.mark.parametrize("skeleton", ["sk", 5, []])
    def test_a_skeleton_must_be_one(self, skeleton: object) -> None:
        message = f"skeleton must be a Skeleton or None, got {quoted(skeleton)}"

        with pytest.raises(ValueError, match=exactly(message)):
            InventoryBuilder(skeleton)  # type: ignore[arg-type]

    @pytest.mark.parametrize("scan", ["folder", 5, ()])
    def test_a_scan_must_be_one(self, scan: object) -> None:
        message = f"scan must be a FolderScan or None, got {quoted(scan)}"

        with pytest.raises(ValueError, match=exactly(message)):
            InventoryBuilder().build(scan)  # type: ignore[arg-type]

    @pytest.mark.parametrize("ledger", ["ledger", 5, ()])
    def test_a_ledger_must_be_one(self, ledger: object) -> None:
        message = f"ledger must be a Ledger or None, got {quoted(ledger)}"

        with pytest.raises(ValueError, match=exactly(message)):
            InventoryBuilder().build(ledger=ledger)  # type: ignore[arg-type]
