"""No file a plugin ships, and no contract or tool they are built from, names internal material."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple, TypedDict, cast

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
# Every plugin folder ships whole; contracts/ is copied into them and tools/ holds their rules.
TREES = (
    *sorted(path for path in (REPO_ROOT / "plugins").iterdir() if path.is_dir()),
    REPO_ROOT / "contracts",
    REPO_ROOT / "tools",
)
# The wrappers in bin/ have no suffix; the other kinds of text file the trees hold are listed.
SUFFIXES = {"", ".css", ".fountain", ".html", ".js", ".json", ".md", ".py", ".sh", ".yaml"}
# These dot entries ship with a plugin; every other one is a tool cache.
SHIPPED_DOT_ENTRIES = {".claude-plugin", ".mcp.json"}
# A character class in each pattern keeps a plain search of the repo from landing on this file.
# Marks that ignore case are written in lower case and search the folded text: folding each file
# once costs half of what re.IGNORECASE costs on every mark.
CASELESS_MARKS = {
    "a design or research record": (
        r"design (?:rec[o]rd|sha[2]56|of 20[0-9]{2})|research (?:rep[o]rt|sha[2]56)"
        r"|dramaturgy des[i]gn|\.m[z]/des[i]gn"
    ),
    "the words for the id of a sweep run": r"\brun i[d]s?\b",
    "a pointer into the design notes of the author": r"design sect[i]on",
    # A queue item by its id; `dramakit queue` and its review queue are a feature of the product.
    "the work queue of the author": r"review[ _]que[u]e(?:\.md)?[^a-z0-9\n]{0,4}q[0-9]+",
    "a film of the author called the user's film": r"the user's (?:own )?fil[m]\b",
    "a production of another session": r"pee[r] (?:production|session)",
    "a lane of the author's sessions": r"\blan[e] [0-9]{3}\b",
    "an item of the author's queue": r"\bqueue[d] as q[0-9]+",
    # The suite's rules are the suite's; who among its makers asked for one stays out.
    "the owner of the suite as the source of a rule": (
        r"the owne[r] (?:asked|decided|waived|chose)|owne[r]'s (?:rule|waiver|thresholds)"
        r"|owne[r] decision"
    ),
}
CASED_MARKS = {
    "the tracker by name": r"Linear (?:issue|project|ticket|comment)|linear\.app",
    # The sweep stamped its runs month, day, dash, time; a valid date keeps plain ranges out.
    "a sweep run stamp": (
        r"(?<![0-9])(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])"
        r"-(?:[01][0-9]|2[0-3])[0-5][0-9][0-5][0-9](?![0-9])"
    ),
    # The folder name it leads to is part of the hit, so the product's own folders can be told.
    "a path into a private notes folder": r"\.m[z]/[\w.-]*",
    # Case matters: a lower-case dp or a DPI figure is ordinary wording.
    "a build phase id of the author": r"\bD[P][0-9]+[a-z]?\b",
}


class PrivateMarks(TypedDict):
    caseless: dict[str, str]
    cased: dict[str, str]
    caught: list[tuple[str, list[str]]]


def private_marks(path: Path) -> PrivateMarks:
    """The marks that name the author's own projects; the file is git-ignored, so none ships."""
    if not path.is_file():
        return {"caseless": {}, "cased": {}, "caught": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    missing = {"caseless", "cased", "caught"} - set(data)
    if missing:
        raise ValueError(f"{path} lacks {sorted(missing)}")
    return cast(PrivateMarks, data)


# Names of the author's projects, people and folders live in this git-ignored file, so that only
# the machine that holds it checks them; the marks above are kinds of internal material.
PRIVATE = private_marks(REPO_ROOT / ".mz" / "private_marks.json")
CASELESS_MARKS |= PRIVATE["caseless"]
CASED_MARKS |= PRIVATE["cased"]
INTERNAL_MARKS = {name: re.compile(p) for name, p in (CASELESS_MARKS | CASED_MARKS).items()}
RELEASED = re.compile(r"## [0-9]+\.[0-9]+\.[0-9]+\b")
# dramakit and fal-run keep their run state in the project's `.mz/` folder, under `task/` (dramakit
# formerly under `dramaturgy/`); any other folder there is the author's own.
RUN_STATE_PATHS = frozenset({".mz/", ".mz/task", ".mz/dramaturgy"})


class Hit(NamedTuple):
    path: str
    line: int
    found: str
    # The `## ` heading above the hit, so that a changelog entry is known by its release.
    section: str

    @property
    def place(self) -> str:
        return f"{self.path}:{self.line}"


class Exemption(NamedTuple):
    """A file, or a folder ending in a slash, excused from one mark: wholly, or for some hits."""

    prefix: str
    excuses: Callable[[Hit], bool] | None = None

    def covers(self, hit: Hit) -> bool:
        return hit.path.startswith(self.prefix) and (self.excuses is None or self.excuses(hit))


def under_a_release(hit: Hit) -> bool:
    return RELEASED.match(hit.section) is not None


def a_run_state_path(hit: Hit) -> bool:
    return hit.found in RUN_STATE_PATHS


# Each with its reason.
EXEMPT: dict[str, tuple[Exemption, ...]] = {
    "a path into a private notes folder": (
        # The skills and the code name the run state, and the skill rules in tools/ name it too.
        Exemption("plugins/dramaturgy/", a_run_state_path),
        # fal-run writes its state there, and the session-start hook looks for it there.
        Exemption("plugins/fal-media/", a_run_state_path),
        # resolve-assemble-ai-media keeps its run state there.
        Exemption("plugins/davinci-resolve/", a_run_state_path),
        # publish-listing keeps its run folder there.
        Exemption("plugins/publish/", a_run_state_path),
        Exemption("tools/skill_rules.json", a_run_state_path),
    ),
    # A released entry lists the kinds of source it removed; a new entry is still held to the mark.
    "the words for the id of a sweep run": (
        Exemption("plugins/dramaturgy/CHANGELOG.md", under_a_release),
    ),
}
# Implicit string concatenation and wrapped comments can split a phrase across two lines.
STRING_SEAM = re.compile(r"""(["'])[ \t]*\n[ \t]*[rbfRBF]*\1""")
COMMENT_SEAM = re.compile(r"[ \t]*\n[ \t]*#[ \t]*")
# Each sample is split so that this file does not carry the words it forbids.
CAUGHT = [
    ("a design or research record", ("research ", "report of 2026-10-18")),
    ("a design or research record", ("research ", "report story_craft")),
    ("a design or research record", ("design ", "record, section 5")),
    ("a design or research record", ("design ", "of 2026-10-18")),
    ("a design or research record", ("design ", "sha256 bc9aa0c76afbfb31")),
    ("a design or research record", ("dramaturgy ", "design ", "of 2026-10-18, section 4.4")),
    ("a design or research record", ("notes in .m", "z/des", "ign/plan.md")),
    ("the tracker by name", ("Linear ", "issue of the run")),
    ("the words for the id of a sweep run", ("Run i", "ds point into the results")),
    ("the words for the id of a sweep run", ("the run i", "d of the sweep")),
    ("a sweep run stamp", ("sweep run 10", "17-174145: clone status")),
    ("a sweep run stamp", ("runs 10", "17-231301, 10", "17-153039")),
    ("a sweep run stamp", ("delivered files stamped 10", "19-075240")),
    ("a sweep run stamp", ("the last run of the year, 12", "31-235959")),
    ("a path into a private notes folder", ("evidence in the .m", "z/evidence/results.jsonl")),
    ("a pointer into the design notes of the author", ("design ", "section 4")),
    ("a pointer into the design notes of the author", ("Design ", "section 6 names six")),
    ("the work queue of the author", ("(the review ", "queue Q1)")),
    ("the work queue of the author", ("UNTESTED (review ", "queue Q5)")),
    ("the work queue of the author", ("queued in `docs/review", "_queue.md`, Q5")),
    ("a film of the author called the user's film", ("the user's ", "film put a note in front")),
    ("a film of the author called the user's film", ("the user's own ", "film")),
    (
        "a build phase id of the author",
        ("`dramakit package export`, D", "P9b, built on 2026-10-25"),
    ),
    ("a build phase id of the author", ("the exporter of phase D", "P11 reads the plan")),
    ("a production of another session", ("one insert of a pee", "r production")),
    ("a production of another session", ("the Peer ", "session's report")),
    ("a lane of the author's sessions", ("(lan", "e 247)")),
    ("an item of the author's queue", ("UNTESTED, queue", "d as Q92")),
    ("the owner of the suite as the source of a rule", ("the owne", "r asked for cartoons")),
    ("the owner of the suite as the source of a rule", ("by the owne", "r's rule of 2026-11-07")),
    ("the owner of the suite as the source of a rule", ("owne", "r decision, 2026-11-15")),
    *((name, tuple(parts)) for name, parts in PRIVATE["caught"]),
]
CAUGHT_WRAPPED = [
    (
        "a design or research record",
        ('text = "kept from the research ', '"\n    "', 'report of 2026"'),
    ),
    ("a design or research record", ("# kept from the research", "\n", "# report of 2026")),
    ("a path into a private notes folder", ('path = "evidence/.m', '"\n    "', 'z/results.jsonl"')),
    ("the work queue of the author", ('text = "listed in the review ', '"\n    "', 'queue Q3"')),
]
ORDINARY_WRAPPED = [
    'names = ["research ",\n    "report"]',
    "research = 1\n# report on it",
    "query = research\nreport = 2",
    'label = "run"\nid_ = "7"',
    "label = review\nqueue = 2",
]
ORDINARY = [
    "a skin of 123 pixels",
    "a kiosk on the quay, shot on a Nikon",
    "a linear fit of words against seconds",
    "sandbox sweep of 2026-10-17 on Resolve Studio 21.1.1.10, project ClaudeTestProject",
    "sweep of 2026-10-17, two runs: GetFairlightPresets() answered {}",
    "plugin design, 2026-10-18",
    "the design of a shot list",
    "the design of the plan is checked, and the review of it is the user's",
    "desk research of 2026-10-18 on delivery rules",
    "desk research of 2026-08-25 on Seedance 2.5 reference assets",
    "earlier pipeline of the same author: screenwriter prompt, dramaturgy section",
    "an earlier pipeline's runs of 2026-08-26 delivered 2 clips of 66",
    "earlier pipeline report, 2026-10-04: every job started within 0.3 s",
    "the test harness of the media plugin",
    "a phone-footage reel build, 2026-10-18, cited as such",
    "the short film's 33-point cube",
    "a short film build: 21 takes covered 11 shots",
    "film-making basics for a short clip",
    "making a film from three clips",
    "the final run of the film, a run of 30 clips",
    "the run name of a delivery, dvr 1019120000",
    "a run identifier is not a stamp",
    "a delivery named ClaudeTestProject_20261019-091500.drp",
    "would last 1758 ms ... outside 3000-120000 ms",
    "a range of 1200-120000 frames and 1000-100000 bytes",
    "the status goes IN_QUEUE, then IN_PROGRESS, then COMPLETED",
    "a sign-in at fal through the browser, then a free get_pricing call",
    "`fal-ai/nano-banana-pro/edit` and `bytedance/seedance-2.5/reference-to-video`",
    "the Python route of the plugin, a capability list of the stubs",
    "the notes folder of the project",
    "a 300 DPI scan, a dp9b in lower case and a 2DP4 chip",
    "the review queue of `dramakit queue` holds the checks that wait for a person",
    "the suite's docs/review_queue.md is not here",
    "a timeline lane 2 above the picture, a lane of 12 clips",
    "repaired by the owner skill; the owner's words; what the owner wants there",
    "the review queue of a film, queued for a person",
]
# Parts of each tree the scan must reach, one or more per kind of folder and file.
REACHED = {
    "plugins/davinci-resolve": (
        ".claude-plugin/plugin.json",
        "CHANGELOG.md",
        "README.md",
        "bin/dvr-deliver",
        "data/platform-specs.json",
        "data/traps.json",
        "evals/assemble-ai-media-positive-1/case.yaml",
        "hooks/guard.sh",
        "hooks/hooks.json",
        "scripts/render_traps.py",
        "skills/resolve-colour/references/choose-method.md",
        "skills/resolve-deliver/references/platform-x.md",
        "skills/resolve-entry/SKILL.md",
        "skills/resolve-render/references/traps.md",
        "src/dvrkit/platform_specs.py",
        "tests/conftest.py",
        "tests/resolve_fakes/timeline.py",
    ),
    "plugins/fal-media": (
        ".claude-plugin/plugin.json",
        ".mcp.json",
        "CHANGELOG.md",
        "README.md",
        "bin/_falkit_run.py",
        "bin/falkit",
        "data/contracts/generation-plan.schema.json",
        "data/hard_rules.md",
        "data/models.json",
        "data/review-page/index.html",
        "data/schemas/index.json",
        "data/tools.json",
        "hooks/guard.py",
        "hooks/hooks.json",
        "scripts/pin_schemas.py",
        "skills/fal-assets/references/plates.md",
        "skills/fal-init/SKILL.md",
        "skills/fal-init/references/sign-in.md",
        "skills/fal-plan/references/media-in-inputs.md",
        "skills/fal-run/references/recovery.md",
        "skills/fal-seedance/references/endpoints-and-parameters.md",
        "src/falkit/config.py",
        "tests/conftest.py",
        "tests/live_claude/recorded/a-free.json",
        "tests/payloads/pre_bash.json",
    ),
    "plugins/dramaturgy": (
        ".claude-plugin/plugin.json",
        "CHANGELOG.md",
        "README.md",
        "data/hard_rules.md",
        "data/rules.json",
        "evals/brief-positive-1/case.yaml",
        "skills/drama-brief/SKILL.md",
        "skills/drama-shots/references/camera-language.md",
        "src/dramakit/rules.py",
        "tests/conftest.py",
    ),
    "plugins/mozg-video-suite": (".claude-plugin/plugin.json",),
    "contracts": (
        "README.md",
        "generation-plan/schema.json",
        "production-package/examples/kitchen-recap.fountain",
        "review-page/review.css",
        "review-page/review.js",
        "review-page/review_page_io.py",
        "review-page/shell.html",
        "review-page/tests/review.test.js",
        "mediarun/mediarun.py",
        "mediaprobe/media_probe.py",
        "mediaprobe/video_probe.py",
    ),
    "tools": ("lint_skills.py", "skill_rules.json"),
}
# A plugin folder with a part no list names yet, and the caches the tools leave beside it.
PLANTED = (
    ".claude-plugin/plugin.json",
    ".mcp.json",
    ".mypy_cache/3.11/cache.json",
    ".ruff_cache/0.6.0/index.json",
    "bin/kit-extra",
    "data/review-page/index.html",
    "hooks/run.sh",
    "media/still.png",
    "scripts/notes.md",
    "src/kit/__pycache__/rules.py",
    "src/kit/rules.py",
)


class Scan(NamedTuple):
    files: frozenset[str]
    # Per mark, each hit in the text, and each hit in a Python file once its seams are joined.
    lines: dict[str, list[Hit]]
    wrapped: dict[str, list[Hit]]


def is_tool_cache(path: Path, root: Path) -> bool:
    return any(
        part == "__pycache__" or (part.startswith(".") and part not in SHIPPED_DOT_ENTRIES)
        for part in path.relative_to(root).parts
    )


def shipped_files(root: Path) -> list[Path]:
    return [
        path
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.suffix in SUFFIXES and not is_tool_cache(path, root)
    ]


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def unwrapped(text: str) -> str:
    return COMMENT_SEAM.sub(" ", STRING_SEAM.sub("", text))


def heading_above(text: str, start: int) -> str:
    at = text.rfind("\n## ", 0, start) + 1
    if at == 0 and not text.startswith("## "):
        return ""
    end = text.find("\n", at)
    return text[at : end if end >= 0 else len(text)]


def hits_in(name: str, text: str) -> dict[str, list[Hit]]:
    folded = text.lower()
    found: dict[str, list[Hit]] = {}
    for mark, pattern in INTERNAL_MARKS.items():
        source = folded if mark in CASELESS_MARKS else text
        found[mark] = []
        for at in pattern.finditer(source):
            line = source.count("\n", 0, at.start()) + 1
            found[mark].append(Hit(name, line, at.group(), heading_above(text, at.start())))
    return found


def marks_in(text: str) -> list[str]:
    return [mark for mark, hits in hits_in("", text).items() if hits]


def unexcused(mark: str, hits: list[Hit]) -> list[str]:
    exemptions = EXEMPT.get(mark, ())
    return [hit.place for hit in hits if not any(rule.covers(hit) for rule in exemptions)]


@pytest.fixture(scope="module")
def scan() -> Scan:
    files: list[str] = []
    lines: dict[str, list[Hit]] = {mark: [] for mark in INTERNAL_MARKS}
    wrapped: dict[str, list[Hit]] = {mark: [] for mark in INTERNAL_MARKS}
    for path in (path for tree in TREES for path in shipped_files(tree)):
        name = path.relative_to(REPO_ROOT).as_posix()
        files.append(name)
        text = read_text(path)
        for mark, hits in hits_in(name, text).items():
            lines[mark].extend(hits)
        for mark, hits in hits_in(name, unwrapped(text)).items() if path.suffix == ".py" else ():
            wrapped[mark].extend(hits)
    return Scan(frozenset(files), lines, wrapped)


@pytest.fixture
def plugin_tree(tmp_path: Path) -> Path:
    for relative in PLANTED:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    return tmp_path


class TestTheScannedFiles:
    @pytest.mark.parametrize("mark", INTERNAL_MARKS)
    def test_none_carries_a_mark(self, scan: Scan, mark: str) -> None:
        assert unexcused(mark, scan.lines[mark]) == []

    @pytest.mark.parametrize("mark", INTERNAL_MARKS)
    def test_no_python_file_hides_a_mark_by_wrapping_it(self, scan: Scan, mark: str) -> None:
        assert unexcused(mark, scan.wrapped[mark]) == []

    @pytest.mark.parametrize(
        "relative", [f"{tree}/{part}" for tree, parts in REACHED.items() for part in parts]
    )
    def test_the_scan_reaches_every_part_a_tree_holds(self, scan: Scan, relative: str) -> None:
        assert relative in scan.files

    def test_a_new_folder_and_the_two_dot_entries_are_read_and_tool_caches_are_not(
        self, plugin_tree: Path
    ) -> None:
        names = [path.relative_to(plugin_tree).as_posix() for path in shipped_files(plugin_tree)]

        assert names == [
            ".claude-plugin/plugin.json",
            ".mcp.json",
            "bin/kit-extra",
            "data/review-page/index.html",
            "hooks/run.sh",
            "scripts/notes.md",
            "src/kit/rules.py",
        ]

    def test_a_wrapper_that_is_not_text_is_read_without_failing(self, tmp_path: Path) -> None:
        wrapper = tmp_path / "kit-binary"
        wrapper.write_bytes(b"\xff\xfe\x00 first line\nsecond line\n")

        assert read_text(wrapper).splitlines()[-1] == "second line"


class TestTheExemptions:
    @pytest.mark.parametrize("mark", EXEMPT)
    def test_each_still_excuses_a_hit(self, scan: Scan, mark: str) -> None:
        stale = [
            rule.prefix for rule in EXEMPT[mark] if not any(map(rule.covers, scan.lines[mark]))
        ]

        assert stale == []

    def test_one_excuses_only_its_own_mark_and_its_own_paths(self) -> None:
        mark = "a path into a private notes folder"
        text = "state in .m" + "z/task/t1/state.md\n"
        inside = hits_in("plugins/dramaturgy/README.md", text)[mark]
        outside = hits_in("plugins/dramaturgy-extra/README.md", text)[mark]

        assert (
            unexcused(mark, inside),
            unexcused(mark, outside),
            unexcused("the tracker by name", inside),
        ) == ([], ["plugins/dramaturgy-extra/README.md:1"], ["plugins/dramaturgy/README.md:1"])

    def test_only_the_run_state_folders_of_dramakit_are_excused(self) -> None:
        mark = "a path into a private notes folder"
        text = (
            "the project root, the folder that holds `.m" + "z/`\n"
            "the gate file in .m" + "z/task/t1/gate.md\n"
            "a film once kept in .m" + "z/dramaturgy/harbour/\n"
            "the plan in .m" + "z/next_releases/plan.md\n"
        )
        hits = hits_in("plugins/dramaturgy/skills/drama-brief/SKILL.md", text)[mark]

        assert unexcused(mark, hits) == ["plugins/dramaturgy/skills/drama-brief/SKILL.md:4"]

    def test_a_released_entry_is_excused_and_one_not_yet_released_is_not(self) -> None:
        mark = "the words for the id of a sweep run"
        entry = "- the run i" + "ds of a sweep are gone\n"
        text = f"# Changelog\n\n## Unreleased\n\n{entry}\n## 0.8.0 - 2026-11-02\n\n{entry}"
        hits = hits_in("plugins/dramaturgy/CHANGELOG.md", text)[mark]

        assert unexcused(mark, hits) == ["plugins/dramaturgy/CHANGELOG.md:5"]


class TestTheMarks:
    @pytest.mark.parametrize(("name", "parts"), CAUGHT)
    def test_a_mark_catches_the_form_it_exists_for(self, name: str, parts: tuple[str, ...]) -> None:
        assert name in marks_in("".join(parts))

    @pytest.mark.parametrize("name", INTERNAL_MARKS)
    def test_every_mark_has_a_sample_it_catches(self, name: str) -> None:
        assert name in {caught for caught, _ in CAUGHT}

    @pytest.mark.parametrize("name", CASELESS_MARKS)
    def test_a_mark_that_ignores_case_is_written_in_lower_case(self, name: str) -> None:
        assert CASELESS_MARKS[name] == CASELESS_MARKS[name].lower()

    @pytest.mark.parametrize("text", ORDINARY)
    def test_no_mark_catches_ordinary_wording_or_the_neutral_source_lines(self, text: str) -> None:
        assert marks_in(text) == []

    @pytest.mark.parametrize(("name", "parts"), CAUGHT_WRAPPED)
    def test_a_mark_catches_a_phrase_wrapped_over_two_lines(
        self, name: str, parts: tuple[str, ...]
    ) -> None:
        assert name in marks_in(unwrapped("".join(parts)))

    @pytest.mark.parametrize("text", ORDINARY_WRAPPED)
    def test_unwrapping_joins_nothing_that_is_not_one_phrase(self, text: str) -> None:
        assert marks_in(unwrapped(text)) == []
